#!/usr/bin/env python3
"""Zero-token gate on a worker spec, before any coder or verifier token is spent.

    python3 spec_gate.py <spec.md|-> [--repo <checkout>] [--json]

Exit 0 when the spec passes (warnings allowed), 1 when it fails, 2 on a usage error. Checks:

  - the kit's own brief lint (plugins/kit/hooks/scripts/items.py brief_problems, read-only; a
    standalone copy of its SCOPE/OUT check when the kit is not beside this script)
  - DONE WHEN present and judgeable from outside the worker (a command, exit code, file, PR, number)
  - OUTCOME present on a spec longer than 150 words (warning)
  - Traffic-Light tier GREEN / YELLOW / RED, read from the affirmative sections only: OUT, Context,
    CHECKS and the negative lines of Rules ("never read ...") never raise the tier. `TIER: <x>` wins.
  - YELLOW and RED specs name concrete write boundaries in SCOPE (paths or globs)
  - a spec that sends the gate through slot.mjs and also asks to run it in parallel
  - OVER_GATING: a study or docs-only spec that asks for e2e, verifiers or the full gate
  - with --repo: each repo-relative path exists on disk or in `git ls-files` unless the spec marks
    it new (a line that creates/adds it), each `origin/<branch>` exists (read up to a `..` or `...`
    range operator), and a cited branch already merged into the default branch is a warning

Standard library only; no network, no tokens.
"""

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def kit_scripts_dir():
    """The kit's hooks/scripts: KIT_PLUGIN_DIR, else the kit beside this script (orca/scripts in the
    kit, or ~/.local/share/claude-kit/bin next to main/), else the installed checkout."""
    candidates = []
    if os.environ.get("KIT_PLUGIN_DIR"):
        candidates.append(Path(os.environ["KIT_PLUGIN_DIR"]))
    candidates += [HERE.parent.parent / "plugins" / "kit", HERE.parent / "main" / "plugins" / "kit",
                   Path.home() / ".local" / "share" / "claude-kit" / "main" / "plugins" / "kit"]
    for c in candidates:
        if (c / "hooks" / "scripts").is_dir():
            return c / "hooks" / "scripts"
    return None


def _fallback_brief_problems(brief):
    text = brief or ""
    if not re.search(r"^\W*SCOPE\b", text, re.M):
        return ["it has no SCOPE line: every brief says `SCOPE: <in> | OUT: <not now>`"]
    if not re.search(r"\bOUT\s*:", text):
        return ["its SCOPE has no OUT: every brief says `SCOPE: <in> | OUT: <not now>`"]
    return []


def kit_brief_problems():
    """(brief_problems function, where it came from). items.py is imported, never edited."""
    scripts = kit_scripts_dir()
    if scripts and (scripts / "items.py").is_file():
        sys.path.insert(0, str(scripts))
        try:
            import items  # noqa: E402
            return items.brief_problems, "kit items.py"
        except Exception:  # an older or broken kit: the standalone check still runs
            pass
        finally:
            if sys.path and sys.path[0] == str(scripts):
                sys.path.pop(0)
    return _fallback_brief_problems, "standalone SCOPE/OUT check"


FIELDS = ("ITEM", "KIND", "OUTCOME", "GOAL", "SCOPE", "OUT", "DONE WHEN", "CHECKS", "CONTEXT", "RULES",
          "TIER", "DEPENDS", "UNATTENDED", "SHIP", "REPO", "BRANCH", "NOTES", "RISK", "OPEN", "PITFALLS")
FIELD_LINE = re.compile(r"^\s*(?:[-*]\s*)?(?:\*\*)?(" + "|".join(f.replace(" ", r"\s+") for f in FIELDS)
                        + r")(?:\*\*)?\s*:\s?(.*)$", re.I)
NOT_AFFIRMATIVE = {"OUT", "CONTEXT", "CHECKS", "OPEN", "PITFALLS"}
NEGATIVE = re.compile(r"\b(never|not|don'?t|no|without|avoid)\b", re.I)


def parse_sections(text):
    """[(FIELD, body)] in order; text before the first field is PREAMBLE. A `SCOPE: a | OUT: b` line
    gives a SCOPE and an OUT section."""
    sections = [["PREAMBLE", []]]
    for line in (text or "").splitlines():
        m = FIELD_LINE.match(line)
        if m and (line.lstrip()[:1].isupper() or line.lstrip().startswith(("-", "*"))):
            name = " ".join(m.group(1).upper().split())
            rest = m.group(2)
            if name == "SCOPE":
                parts = re.split(r"\|?\s*\bOUT\s*:", rest, maxsplit=1)
                sections.append(["SCOPE", [parts[0]]])
                if len(parts) > 1:
                    sections.append(["OUT", [parts[1]]])
                continue
            sections.append([name, [rest]])
        else:
            sections[-1][1].append(line)
    return [(name, "\n".join(body).strip("\n")) for name, body in sections]


def section(sections, name):
    return "\n".join(body for n, body in sections if n == name).strip()


def affirmative_text(sections):
    """What the spec asks for: every section but OUT, Context, CHECKS, OPEN and PITFALLS, and Rules
    without its negative lines (`Rules: never read ...` names what not to touch)."""
    keep = []
    for name, body in sections:
        if name in NOT_AFFIRMATIVE:
            continue
        if name == "RULES":
            body = "\n".join(ln for ln in body.splitlines() if not NEGATIVE.search(ln))
        keep.append(body)
    return "\n".join(keep)


RED = [r"\bmigrat(?:e|es|ion|ions)\b", r"\bschema\s+change", r"\bdrop\s+(?:table|column)", r"\bauth(?:entication|orization)?\b",
       r"\bpayments?\b", r"\bbilling\b", r"\bsecrets?\b", r"\bcredentials?\b", r"\bencrypt\w*", r"\bsecurity\b",
       r"\bdeploy(?:s|ment|ing)?\b", r"\bproduction\b", r"\bdelet\w*\s+(?:user\s+)?data\b", r"\bgdpr\b", r"\bprivacy\b",
       r"\bpii\b", r"\bpermissions?\b", r"\bmoney\b"]
YELLOW = [r"\bapi\b", r"\bdatabase\b", r"\bsql\b", r"\brefactor\w*", r"\bconcurren\w*", r"\brace\s+condition", r"\block(?:s|ing)?\b",
          r"\bcache\b", r"\bhooks?\b", r"\binstall(?:er|s)?\b", r"\bci\b", r"\bdependenc(?:y|ies)\b", r"\bperformance\b",
          r"\bpublic\s+interface\b", r"\bcli\b", r"\bparser\b", r"\bsubprocess\b"]
TIERS = ("GREEN", "YELLOW", "RED")


PATH_BARE = re.compile(r"(?<![\w/~$:.@-])(\.?[A-Za-z0-9_@+-][\w@+.*-]*(?:/[\w@*+.-]+)+/?)")
PATH_TICK = re.compile(r"`([^`\s]+)`")
STATE_DIRS = (".kit/", ".claude/", ".git/")


SCOPE_WORD = re.compile(r"(?<![\w/~$:.@-])([A-Za-z0-9_@+-][\w@+.-]*\.[A-Za-z][A-Za-z0-9]{0,7}|[A-Za-z0-9_@+.-]+/)(?![\w/.-])")
ROOT_FILE = re.compile(r"^[A-Za-z0-9_@+-][\w@+.-]*\.[A-Za-z][A-Za-z0-9]{0,7}$|^[A-Za-z0-9_@+.-]+/$")
NOT_FILES = {"e.g", "i.e", "etc", "vs"}


def path_tokens(text, scope=False):
    """[(token, line)] of repo-relative paths in `text`: in backticks or bare with a slash, a file
    extension, a trailing slash or a glob. URLs, ~/ and absolute paths, placeholders (<id>, $D, {x})
    and origin/<branch> refs are not paths. With scope=True (the text of a SCOPE or OUT line, which
    lists paths) a file at the repo root (`cli.py`) and a top folder (`tests/`) count too: elsewhere
    a slashless word with a dot (`cfg.port`, `Node.js`) is prose, not a path."""
    out, seen = [], set()
    for line in (text or "").splitlines():
        cands = [(m.group(1), True) for m in PATH_TICK.finditer(line)]
        bare_line = PATH_TICK.sub(" ", line)
        cands += [(m.group(1), False) for m in PATH_BARE.finditer(bare_line)]
        if scope:
            cands += [(m.group(1), False) for m in SCOPE_WORD.finditer(bare_line)]
        for tok, ticked in cands:
            tok = tok.rstrip(".,;:)'\"").lstrip("(")
            if tok.startswith("./"):
                tok = tok[2:]
            if scope and "/" not in tok.rstrip("/") and ROOT_FILE.match(tok) and tok.lower() not in NOT_FILES:
                if (tok, line) not in seen:
                    seen.add((tok, line))
                    out.append((tok, line))
                continue
            if not tok or "/" not in tok or tok.startswith(("/", "~", "-", "origin/", "http", "$")):
                continue
            if "://" in tok or re.search(r"[<>{}$=|\\]", tok) or ".." in tok.split("/") or not re.search(r"[A-Za-z]", tok):
                continue
            last = tok.rstrip("/").rsplit("/", 1)[-1]
            looks = tok.endswith("/") or "*" in tok or re.search(r"\.[A-Za-z0-9]{1,8}$", last)
            if not looks and not ticked:
                continue  # "and/or", "GREEN/YELLOW": words, not paths
            if (tok, line) not in seen:
                seen.add((tok, line))
                out.append((tok, line))
    return out


NEW_WORDS = re.compile(r"\b(new|create[sd]?|creating|add(?:s|ed|ing)?|introduc\w+|scaffold\w*)\b|\(new\)", re.I)


def git(repo, *args, timeout=20):
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return r.returncode, r.stdout


def ls_files(repo):
    rc, out = git(repo, "ls-files", "-z")
    return [p for p in out.split("\0") if p] if rc == 0 else []


def path_exists(repo, tok, tracked):
    clean = tok.rstrip("/")
    if "*" in tok:
        pat = tok if not tok.endswith("/") else tok + "*"
        if any(fnmatch.fnmatch(p, pat) for p in tracked):
            return True
        try:
            return any(Path(repo).glob(tok.rstrip("/")))
        except (ValueError, OSError):
            return False
    if (Path(repo) / clean).exists():
        return True
    # a path given relative to a sub-package (`skills/lead/briefs.md` of plugins/kit) still grounds
    return clean in tracked or any(p.startswith(clean + "/") or p.endswith("/" + clean) or ("/" + clean + "/") in p
                                   for p in tracked)


def default_branch(repo):
    rc, out = git(repo, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
    if rc == 0 and out.strip():
        return out.strip().rsplit("refs/remotes/origin/", 1)[-1]
    for b in ("main", "master"):
        if git(repo, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{b}")[0] == 0:
            return b
    return "main"


ORIGIN_REF = re.compile(r"(?<![\w/])origin/([A-Za-z0-9._/-]+)")


def origin_refs(text):
    """Branch names cited as origin/<branch>, cut before a `..` or `...` range operator."""
    out = []
    for m in ORIGIN_REF.finditer(text or ""):
        name = m.group(1).split("..", 1)[0].rstrip("./,;:")
        if name and name not in out and "<" not in name:
            out.append(name)
    return out


def classify(sections):
    """(tier, reasons) from the affirmative text, or the spec's own TIER line."""
    explicit = section(sections, "TIER").split()
    if explicit and explicit[0].upper().strip("`*") in TIERS:
        return explicit[0].upper().strip("`*"), ["TIER line"]
    # code spans (`--permission-mode plan`, `auth.ts`) name things, they do not say what the work does
    text = re.sub(r"`[^`]*`", " ", affirmative_text(sections)).lower()
    red = sorted({m.group(0) for p in RED for m in re.finditer(p, text)})
    if red:
        return "RED", red
    yellow = sorted({m.group(0) for p in YELLOW for m in re.finditer(p, text)})
    scope_paths = path_tokens(section(sections, "SCOPE"), scope=True)
    if len(scope_paths) >= 6:
        yellow.append(f"{len(scope_paths)} paths in SCOPE")
    if yellow:
        return "YELLOW", yellow
    return "GREEN", []


CONCRETE = re.compile(r"`|\bexit(?:s)?\b|\bPR\b|\bpass(?:es|ing)?\b|\bfail(?:s)?\b|\d|https?://|/|\.[a-z]{1,5}\b|\breturns?\b"
                      r"|\bprints?\b|\bshows?\b|\bmerged\b|\bgreen\b|\btests?\b|\bcommand\b|\bopened\b|\bfiles?\b"
                      r"|\blists?\b|\bresponds?\b|\bcontains?\b", re.I)
SELF_JUDGED = re.compile(r"\b(?:i|you|the worker|the implementer)\s+(?:think|believe|feel|am satisfied|are satisfied)\b"
                         r"|\blooks?\s+(?:good|right|fine|done)\b|\bto\s+(?:my|your)\s+satisfaction\b", re.I)
HEAVY = re.compile(r"\be2e\b|\bplaywright\b|\bverifier\b|slot\.mjs\s+heavy|\bmutation\b|\bfull\s+(?:test\s+)?(?:suite|gate)\b", re.I)
STUDY_GATE = re.compile(r"gate\.py\s+verify|run_all\.py|\bopen\s+(?:a\s+)?PR\b|\bpr_wait\b", re.I)
PARALLEL = re.compile(r"\b(?:in\s+parallel|parallel(?:ly)?|concurrent(?:ly)?|simultaneous(?:ly)?|at\s+the\s+same\s+time)\b", re.I)
GATE_WORDS = re.compile(r"\b(?:gate|tests?|suite|run_all|e2e|build|vitest|pytest|jest)\b", re.I)


def check(text, repo=None, brief_problems=None):
    """The gate's result: {ok, tier, tier_reasons, problems: [{code, message}], warnings: [...]}."""
    sections = parse_sections(text)
    aff = affirmative_text(sections)
    problems, warnings = [], []

    def fail(code, msg):
        problems.append({"code": code, "message": msg})

    def warn(code, msg):
        warnings.append({"code": code, "message": msg})

    lint, lint_source = brief_problems or kit_brief_problems()
    for p in lint(text):
        fail("BRIEF_LINT", p)

    done = section(sections, "DONE WHEN")
    if not done:
        fail("DONE_WHEN_MISSING", "no DONE WHEN: say what someone outside the worker checks to call it done")
    else:
        if SELF_JUDGED.search(done):
            fail("DONE_WHEN_SELF_JUDGED", f"DONE WHEN is judged by the worker's opinion: \"{SELF_JUDGED.search(done).group(0)}\"")
        if not CONCRETE.search(done):
            fail("DONE_WHEN_NOT_JUDGEABLE", "DONE WHEN names nothing an outside judge can check (a command and its exit, a file, a PR, a number)")

    words = len(re.findall(r"\S+", text or ""))
    if words > 150 and not section(sections, "OUTCOME"):
        warn("OUTCOME_MISSING", f"a {words}-word spec with no OUTCOME line one level above the task")

    tier, reasons = classify(sections)
    scope = section(sections, "SCOPE")
    scope_paths = [t for t, _ in path_tokens(scope, scope=True)]
    if tier in ("YELLOW", "RED") and not scope_paths:
        fail("SCOPE_NOT_CONCRETE", f"a {tier} spec needs concrete write boundaries in SCOPE (paths or globs)")

    if re.search(r"slot\.mjs", text or ""):
        for line in aff.splitlines():
            if PARALLEL.search(line) and GATE_WORDS.search(line) and "slot.mjs" not in line:
                fail("SLOT_CONTRADICTION", f"the gate goes through slot.mjs (one heavy run at a time) but a line runs it in parallel: \"{line.strip()[:90]}\"")
                break

    kind = (section(sections, "KIND").split() or [""])[0].lower().strip("`*")
    docs_only = bool(scope_paths) and all(re.search(r"\.(?:md|mdx|txt|rst)$|^docs/", p) for p in scope_paths)
    if kind in ("study", "research", "scout") and (HEAVY.search(aff) or STUDY_GATE.search(aff)):
        fail("OVER_GATING", f"a {kind} spec asks for a gate, PR or verifier: a study returns findings, not a shipped change")
    elif (kind in ("docs", "doc") or docs_only) and HEAVY.search(aff):
        fail("OVER_GATING", f"a docs-only spec asks for {HEAVY.search(aff).group(0)}: run the docs check, not the heavy gate")

    if repo:
        repo = Path(repo).resolve()
        if git(repo, "rev-parse", "--git-dir")[0] != 0:
            fail("REPO_NOT_GIT", f"{repo} is not a git checkout")
        else:
            tracked = ls_files(repo)
            toks = path_tokens(aff)
            declared_new = {t for t, line in toks if NEW_WORDS.search(line)}
            for tok, _line in toks:
                if tok in declared_new or tok.startswith(STATE_DIRS) or path_exists(repo, tok, tracked):
                    continue
                if any(fnmatch.fnmatch(n, tok) for n in declared_new):
                    continue
                if "*" in tok or tok.endswith("/"):
                    warn("PATH_UNMATCHED", f"`{tok}` matches nothing in {repo.name} (mark it new if the work creates it)")
                else:
                    fail("PATH_MISSING", f"`{tok}` is neither on disk nor in git ls-files of {repo.name}; mark it new if the work creates it")
            base = default_branch(repo)
            for name in origin_refs(aff):
                if git(repo, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{name}")[0] != 0:
                    fail("REF_MISSING", f"origin/{name} does not exist (git fetch, or fix the name)")
                elif name != base and git(repo, "merge-base", "--is-ancestor", f"origin/{name}", f"origin/{base}")[0] == 0:
                    warn("BRANCH_MERGED", f"origin/{name} is already merged into origin/{base}")
    return {"ok": not problems, "tier": tier, "tier_reasons": reasons, "problems": problems, "warnings": warnings,
            "lint": lint_source, "words": words}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Zero-token gate on a worker spec.")
    ap.add_argument("spec", help="spec file, or - for stdin")
    ap.add_argument("--repo", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        text = sys.stdin.read() if args.spec == "-" else Path(args.spec).read_text(encoding="utf-8")
    except OSError as e:
        print(f"spec gate: cannot read {args.spec}: {e.strerror or e}", file=sys.stderr)
        return 2
    if args.repo and not Path(args.repo).is_dir():
        print(f"spec gate: --repo {args.repo} is not a folder", file=sys.stderr)
        return 2
    res = check(text, args.repo)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"spec gate: {'PASS' if res['ok'] else 'FAIL'}  tier {res['tier']}"
              + (f" ({', '.join(res['tier_reasons'][:6])})" if res["tier_reasons"] else ""))
        for p in res["problems"]:
            print(f"FAIL {p['code']}: {p['message']}")
        for w in res["warnings"]:
            print(f"warn {w['code']}: {w['message']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
