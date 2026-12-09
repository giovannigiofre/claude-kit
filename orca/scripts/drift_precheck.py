#!/usr/bin/env python3
"""Precheck of the living-doc drift audit (routines/drift-audit.md): exit 0 runs it, 1 skips it at
no token cost because the living specs still match the code.

    python3 drift_precheck.py [<checkout>] [--days 14] [--min-commits 3] [--stale-days 60] [--json]

Living specs: kit.json `lead.read`, `docs/architecture/*.md`, `docs/product/**/*.md`,
`plans/active/*.md` and progress JSON files (`*progress*.json` at the root, under docs/ or plans/),
never under `archivio/` nor a `review-v1.md`. Drift signals:

  - dead spec->code paths: a file path a living spec names that exists neither from the repo root,
    the spec's own folder, a workspace package (apps/*/, services/*/, packages/*/, experiments/*/)
    nor as the tail of any tracked file
  - broken relative markdown links
  - --min-commits or more code commits in the last --days days and no living spec touched
  - a key spec untouched for --stale-days days while code commits landed after its last edit

Run by Orca in the project's checkout. As the other prechecks, a checkout it cannot read counts as
"run" (exit 0) and says why.
"""

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import profiles  # noqa: E402
import spec_gate  # noqa: E402

GLOBS = ("docs/architecture/*.md", "docs/product/**/*.md", "plans/active/*.md", "*progress*.json",
         "docs/**/*progress*.json", "plans/**/*progress*.json")
WORKSPACES = ("apps", "services", "packages", "experiments")
DOC_LIKE = re.compile(r"\.(?:md|mdx|txt|rst)$|^(?:docs|plans)/")
DOMAIN = re.compile(r"^[\w-]+\.(?:com|org|net|io|dev|it|ch|app|ai|co|eu|gov|edu)$", re.I)
ZIP_INTERNAL = re.compile(r"^(?:xl|word|ppt|_rels|docProps|META-INF)/", re.I)
PLACEHOLDER = re.compile(r"[<>{}]|YYYY|(?<![A-Za-z])(?:MM|DD)(?![A-Za-z])")
ABBREV_SEG = re.compile(r"^(?:[A-Za-z]{1,3}\.\d+[A-Za-z0-9._-]*|[A-Z]{1,3}\.[A-Z]{2,8})$")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def is_non_path_token(tok):
    """Filter out non-path slash abbreviations (CF/P.IVA, c.2/c.3, AV.1/AV.2/AV.4, RAL/13.5),
    zip-internal XML paths (xl/workbook.xml), and placeholder templates (YYYY/MM/DD/<...>)."""
    last = tok.rsplit("/", 1)[-1]
    if re.search(r"\.\d+$", last):
        return True
    if ZIP_INTERNAL.match(tok):
        return True
    if PLACEHOLDER.search(tok):
        return True
    segs = tok.split("/")
    if any(ABBREV_SEG.match(s) for s in segs):
        return True
    if all(re.match(r"^[A-Z0-9._-]{1,8}$", s) for s in segs) and re.search(r"\.[A-Z]{2,8}$", last):
        return True
    return False


def excluded(rel):
    parts = Path(rel).parts
    return "archivio" in parts or Path(rel).name == "review-v1.md"


def living_docs(repo, config):
    repo = Path(repo)
    lead = config.get("lead") if isinstance(config.get("lead"), dict) else {}
    reads = lead.get("read") or []
    reads = [reads] if isinstance(reads, str) else [r for r in reads if isinstance(r, str)]
    found = []
    for pattern in [*reads, *GLOBS]:
        try:
            hits = sorted(repo.glob(pattern)) if any(c in pattern for c in "*?[") else [repo / pattern]
        except (ValueError, OSError):
            continue
        for p in hits:
            if p.is_file():
                rel = p.relative_to(repo).as_posix()
                if not excluded(rel) and rel not in found:
                    found.append(rel)
    return found


def git(repo, *args):
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return r.returncode, r.stdout


def path_alive(repo, doc_rel, tok, tracked):
    repo = Path(repo)
    bases = [repo, (repo / doc_rel).parent]
    for ws in WORKSPACES:
        if (repo / ws).is_dir():
            bases += [p for p in (repo / ws).iterdir() if p.is_dir()]
    if any((b / tok).exists() for b in bases):
        return True
    return tok in tracked or any(t.endswith("/" + tok) for t in tracked)


def dead_paths(repo, doc_rel, text, tracked):
    out = []
    for tok, _ in spec_gate.path_tokens(text):
        last = tok.rsplit("/", 1)[-1]
        if "*" in tok or tok.endswith("/") or not re.search(r"\.[A-Za-z][A-Za-z0-9]{0,7}$", last):
            continue
        if DOMAIN.match(tok.split("/", 1)[0]) or tok.startswith(spec_gate.STATE_DIRS):
            continue
        if is_non_path_token(tok):
            continue
        if not path_alive(repo, doc_rel, tok, tracked) and tok not in out:
            out.append(tok)
    return out


def broken_links(repo, doc_rel, text):
    out = []
    base = (Path(repo) / doc_rel).parent
    for m in LINK.finditer(text):
        target = m.group(1)
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith(("#", "/", "<")):
            continue
        target = unquote(target.split("#", 1)[0].split("?", 1)[0])
        if target and not (base / target).exists() and target not in out:
            out.append(target)
    return out


def commits(repo, since):
    """[(sha, ct, [files])] since `since` (git's --since syntax)."""
    rc, out = git(repo, "log", f"--since={since}", "--name-only", "--format=@@%H %ct")
    res = []
    for line in out.splitlines() if rc == 0 else []:
        if line.startswith("@@"):
            sha, ct = line[2:].split()
            res.append((sha, int(ct), []))
        elif line.strip() and res:
            res[-1][2].append(line.strip())
    return res


def is_code(path, docs):
    return path not in docs and not DOC_LIKE.search(path) and not excluded(path)


def scan(repo, days=14, min_commits=3, stale_days=60, now=None):
    repo = Path(repo).resolve()
    now = now or time.time()
    config, _ = profiles.kit_config(repo)
    docs = living_docs(repo, config)
    signals = []
    tracked = [p for p in git(repo, "ls-files")[1].splitlines() if p]
    for rel in docs:
        try:
            text = (repo / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for tok in dead_paths(repo, rel, text, tracked)[:10]:
            signals.append({"kind": "dead-path", "doc": rel, "detail": tok})
        if rel.endswith((".md", ".mdx")):
            for target in broken_links(repo, rel, text)[:10]:
                signals.append({"kind": "broken-link", "doc": rel, "detail": target})
    recent = commits(repo, f"{days} days ago")
    code_recent = [c for c in recent if any(is_code(f, docs) for f in c[2])]
    doc_touched = any(f in docs for c in recent for f in c[2])
    if docs and len(code_recent) >= min_commits and not doc_touched:
        signals.append({"kind": "code-without-spec", "doc": "",
                        "detail": f"{len(code_recent)} code commits in {days} days, no living spec updated"})
    for rel in docs:
        rc, ct = git(repo, "log", "-1", "--format=%ct", "--", rel)
        if rc != 0 or not ct.strip():
            continue
        ct = int(ct.strip())
        age = (now - ct) / 86400
        if age < stale_days:
            continue
        after = [c for c in commits(repo, f"@{ct + 1}") if c[1] > ct and any(is_code(f, docs) for f in c[2])]
        if after:
            signals.append({"kind": "stale-spec", "doc": rel,
                            "detail": f"untouched {int(age)} days, {len(after)} code commits since"})
    return {"repo": str(repo), "docs": docs, "signals": signals}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Zero-token precheck of the living-doc drift audit.")
    ap.add_argument("repo", nargs="?", default=".")
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--min-commits", type=int, default=3)
    ap.add_argument("--stale-days", type=int, default=60)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if git(args.repo, "rev-parse", "--git-dir")[0] != 0:
        print(f"drift precheck: {args.repo} is not a readable git checkout: run the audit to look")
        return 0
    try:
        res = scan(args.repo, args.days, args.min_commits, args.stale_days)
    except profiles.ProfileError as e:
        print(f"drift precheck: {e}: run the audit to look")
        return 0
    if args.json:
        print(json.dumps(res, indent=2))
    elif not res["docs"]:
        print("drift precheck: no living specs found: skip")
    elif res["signals"]:
        print(f"drift precheck: {len(res['signals'])} drift signal(s) in {len(res['docs'])} living spec(s): run the audit")
        for s in res["signals"][:30]:
            print(f"  {s['kind']}: {s['doc'] + ': ' if s['doc'] else ''}{s['detail']}")
    else:
        print(f"drift precheck: {len(res['docs'])} living spec(s) match the code: skip")
    return 0 if res["signals"] else 1


if __name__ == "__main__":
    sys.exit(main())
