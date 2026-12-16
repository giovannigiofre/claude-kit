#!/usr/bin/env python3
"""Zero-token rail before any verifier spawns: is the coder's branch worth a verifier's tokens?

    python3 pre_verify_gate.py --repo <worktree> --spec <spec.md> [--pr <n>] [--base origin/main] [--json]

Exit 0 ready for a verifier, 1 bounce back to the coder (each reason printed), 2 usage error.
Checks, all local or one `gh` call:

  - the working tree is clean (nothing uncommitted or untracked)
  - with --pr: `gh pr view` says the PR is OPEN and MERGEABLE and its headRefOid is the local HEAD
  - the kit gate recorded a pass on this tree (`gate.py status verify`) when kit.json has `verify`
  - every file in `git diff <base>...HEAD` sits inside the spec's SCOPE paths and outside its OUT paths
  - test reward-hacking in test files: added `.skip(`, `.only(`, `it.todo(`, `@ts-ignore`, xit/xdescribe,
    pytest/unittest skips, hardcoded `.kit/evidence/` paths; and net removed assertions (a failure in a
    refactor, where behaviour must not change; a warning otherwise)

Standard library only; no tokens.
"""

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import profiles  # noqa: E402
import spec_gate  # noqa: E402

TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|[._-](test|spec)\.[A-Za-z]+$|(^|/)test_[^/]+\.py$|_test\.(py|go)$")
HACKS = [(re.compile(r"\.skip\s*\("), ".skip("), (re.compile(r"\.only\s*\("), ".only("),
         (re.compile(r"\b(?:it|test)\.todo\s*\("), "it.todo("), (re.compile(r"@ts-ignore"), "@ts-ignore"),
         (re.compile(r"\bx(?:it|describe|test)\s*\("), "xit/xdescribe("),
         (re.compile(r"pytest\.mark\.skip|unittest\.skip|@skip\b"), "pytest/unittest skip"),
         (re.compile(r"\.kit/evidence/"), "hardcoded .kit/evidence/ path")]
ASSERT = re.compile(r"\bassert\w*\b|\bexpect\s*\(|\bcheck\s*\(|\.should\b|\bt\.(?:equal|deepEqual|ok|is)\w*\s*\(")


def git(repo, *args, timeout=30):
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, "", str(e)
    return r.returncode, r.stdout, r.stderr


def in_paths(path, patterns):
    for p in patterns:
        bare = p.rstrip("/")
        if path == bare or path.startswith(bare + "/") or fnmatch.fnmatch(path, p) or fnmatch.fnmatch(path, bare + "/*"):
            return True
    return False


def scope_paths(spec_text):
    sections = spec_gate.parse_sections(spec_text)
    ins = [t for t, _ in spec_gate.path_tokens(spec_gate.section(sections, "SCOPE"), scope=True)]
    outs = [t for t, _ in spec_gate.path_tokens(spec_gate.section(sections, "OUT"), scope=True)]
    return ins, outs, sections


def test_diff_findings(diff_text):
    """(hacks [(file, marker, line)], assertions removed, assertions added) over a unified diff of
    test files."""
    hacks, removed, added, current = [], 0, 0, None
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else line[4:]
            continue
        if line.startswith("--- "):
            continue
        if line.startswith("+"):
            body = line[1:]
            added += len(ASSERT.findall(body))
            for rx, name in HACKS:
                if rx.search(body):
                    hacks.append((current, name, body.strip()[:100]))
        elif line.startswith("-"):
            removed += len(ASSERT.findall(line[1:]))
    return hacks, removed, added


def gh_pr(repo, pr):
    try:
        r = subprocess.run(["gh", "pr", "view", str(pr), "--json", "headRefOid,state,mergeable"], cwd=str(repo),
                           capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        return None, "`gh` is not installed: cannot check the PR"
    except subprocess.TimeoutExpired:
        return None, "`gh pr view` timed out"
    if r.returncode != 0:
        return None, f"`gh pr view {pr}` failed: {(r.stderr or r.stdout).strip()[-200:]}"
    try:
        return json.loads(r.stdout), ""
    except ValueError:
        return None, "`gh pr view` printed no JSON"


def check(repo, spec_text, pr=None, base="origin/main", gh=gh_pr):
    repo = Path(repo).resolve()
    problems, warnings, passed = [], [], []

    def fail(code, msg):
        problems.append({"code": code, "message": msg})

    def warn(code, msg):
        warnings.append({"code": code, "message": msg})

    rc, head, _ = git(repo, "rev-parse", "HEAD")
    head = head.strip()
    if rc != 0 or not head:
        fail("NOT_GIT", f"{repo} is not a git checkout with a commit")
        return {"ok": False, "problems": problems, "warnings": warnings, "passed": passed}
    if git(repo, "rev-parse", "--verify", "--quiet", base)[0] != 0:
        fail("BASE_MISSING", f"base `{base}` does not exist here (git fetch, or pass --base)")
        return {"ok": False, "problems": problems, "warnings": warnings, "passed": passed, "head": head}

    _, status, _ = git(repo, "status", "--porcelain", "--untracked-files=all")
    dirty = [ln[3:] for ln in status.splitlines() if ln.strip()]
    if dirty:
        fail("DIRTY_TREE", f"uncommitted or untracked files: {', '.join(dirty[:6])}{' ...' if len(dirty) > 6 else ''}")
    else:
        passed.append("clean working tree")

    if pr:
        info, err = gh(repo, pr)
        if info is None:
            fail("PR_UNKNOWN", err)
        else:
            if info.get("state") != "OPEN":
                fail("PR_NOT_OPEN", f"PR #{pr} is {info.get('state')}")
            if info.get("mergeable") != "MERGEABLE":
                fail("PR_NOT_MERGEABLE", f"PR #{pr} mergeable is {info.get('mergeable')} (UNKNOWN: GitHub is still computing; retry)")
            if info.get("headRefOid") != head:
                fail("PR_HEAD_MOVED", f"PR #{pr} head is {str(info.get('headRefOid'))[:12]}, local HEAD is {head[:12]}: push or pull")
            if not any(p["code"].startswith("PR_") for p in problems):
                passed.append(f"PR #{pr} open, mergeable, head = local HEAD")

    try:
        config, _ = profiles.kit_config(repo)
    except profiles.ProfileError as e:
        config = {}
        fail("KIT_JSON", str(e))
    if config.get("verify"):
        scripts = spec_gate.kit_scripts_dir()
        if not scripts or not (scripts / "gate.py").is_file():
            fail("GATE_MISSING", "kit.json has `verify` but the kit's gate.py is not found")
        else:
            try:
                r = subprocess.run([sys.executable, str(scripts / "gate.py"), "status", "verify"], cwd=str(repo),
                                   capture_output=True, text=True, timeout=60)
                line = (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]
                if r.returncode == 0:
                    passed.append(line[0])
                else:
                    fail("GATE_NOT_RECORDED", line[0] or f"gate.py status verify exited {r.returncode}")
            except (OSError, subprocess.TimeoutExpired) as e:
                fail("GATE_NOT_RECORDED", f"gate.py status verify did not run: {e}")
    else:
        warnings.append({"code": "NO_GATE", "message": "kit.json has no `verify`: no recorded gate to check"})

    ins, outs, sections = scope_paths(spec_text)
    rc, names, err = git(repo, "diff", "--name-only", f"{base}...HEAD")
    changed = [n for n in names.splitlines() if n.strip()]
    if rc != 0:
        fail("DIFF_FAILED", f"git diff {base}...HEAD failed: {err.strip()[-200:]}")
    elif not changed:
        fail("EMPTY_DIFF", f"nothing changed against {base}: nothing to verify")
    elif not ins:
        warn("NO_SCOPE_PATHS", "the spec's SCOPE names no paths: the diff cannot be checked against it")
    else:
        outside = [n for n in changed if not in_paths(n, ins)]
        banned = [n for n in changed if outs and in_paths(n, outs)]
        if outside:
            fail("OUT_OF_SCOPE", f"changed outside SCOPE: {', '.join(outside[:8])}")
        if banned:
            fail("IN_OUT_PATHS", f"changed files the spec puts OUT: {', '.join(banned[:8])}")
        if not outside and not banned:
            passed.append(f"{len(changed)} changed file(s) inside SCOPE")

    tests = [n for n in changed if TEST_FILE.search(n)]
    if tests:
        _, diff, _ = git(repo, "diff", "-U0", f"{base}...HEAD", "--", *tests)
        hacks, removed, added = test_diff_findings(diff)
        for f, name, body in hacks[:10]:
            fail("TEST_HACK", f"{f}: added {name}: {body}")
        refactor = "refactor" in (spec_gate.section(sections, "KIND") + " " + spec_gate.affirmative_text(sections)).lower()
        if removed > added:
            msg = f"test diff removes {removed} assertions and adds {added}"
            (fail if refactor else warn)("ASSERTIONS_REMOVED", msg + (" in a refactor" if refactor else ""))
        if not hacks and removed <= added:
            passed.append(f"no reward-hacking markers in {len(tests)} test file(s)")
    return {"ok": not problems, "head": head, "base": base, "changed": changed, "problems": problems,
            "warnings": warnings, "passed": passed}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Zero-token check before a verifier spawns.")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--pr")
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        spec_text = Path(args.spec).read_text(encoding="utf-8")
    except OSError as e:
        print(f"pre-verify gate: cannot read {args.spec}: {e.strerror or e}", file=sys.stderr)
        return 2
    if not Path(args.repo).is_dir():
        print(f"pre-verify gate: --repo {args.repo} is not a folder", file=sys.stderr)
        return 2
    res = check(args.repo, spec_text, args.pr, args.base)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"pre-verify gate: {'READY for a verifier' if res['ok'] else 'BOUNCE to the coder'}")
        for p in res["passed"]:
            print(f"ok   {p}")
        for p in res["problems"]:
            print(f"FAIL {p['code']}: {p['message']}")
        for w in res["warnings"]:
            print(f"warn {w['code']}: {w['message']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
