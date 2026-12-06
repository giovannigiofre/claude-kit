#!/usr/bin/env python3
"""Self-check for pr_wait.py: what wakes the agent, what never wakes it twice, when the PR is
ready, and that a wait gives up on its deadline. GitHub is a fake `gh` on PATH that answers from
files, so no network and no tokens.

Run: python3 plugins/kit/hooks/tests/test_pr_wait.py   (exit 0 = all good)
"""

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if not os.environ.get("KIT_OPT_IN_DIR"):
    os.environ["KIT_OPT_IN_DIR"] = tempfile.mkdtemp(prefix="kit-opt-in-")
    atexit.register(shutil.rmtree, os.environ["KIT_OPT_IN_DIR"], True)
tempfile.tempdir = os.path.realpath(tempfile.gettempdir())

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import pr_wait  # noqa: E402

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["FAKE_GH"]
with open(os.path.join(d, "calls"), "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\n")
a = sys.argv[1:]
if a[:2] == ["pr", "view"]:
    p = os.path.join(d, "view.json")
    if not os.path.exists(p):
        sys.stderr.write("no pull requests found\n"); sys.exit(1)
    print(open(p).read())
elif a[:2] == ["api", "user"]:
    print(open(os.path.join(d, "login")).read().strip())
elif a[0] == "api" and "/compare/" in a[1]:
    print(open(os.path.join(d, "behind")).read().strip() if os.path.exists(os.path.join(d, "behind")) else "0")
elif a[0] == "api" and a[1].endswith("/comments"):
    p = os.path.join(d, "inline.json")
    print(open(p).read() if os.path.exists(p) else "[]")
else:
    sys.exit(1)
'''


def view(**over):
    v = {"number": 7, "url": "https://github.com/o/r/pull/7", "state": "OPEN", "isDraft": False,
         "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "headRefName": "feat/x", "headRefOid": "a" * 40,
         "baseRefName": "main", "baseRefOid": "b" * 40, "reviewDecision": "", "statusCheckRollup": [],
         "comments": [], "reviews": []}
    v.update(over)
    return v


def comment(i, author, body, at="2026-12-06T10:00:00Z"):
    return {"id": f"IC_{i}", "author": {"login": author}, "body": body, "createdAt": at}


def pure():
    ok = (True, "no gate in kit.json")
    code, reasons, _ = pr_wait.evaluate(view(), {}, ok)
    assert code == pr_wait.READY, reasons
    code, reasons, _ = pr_wait.evaluate(view(state="MERGED"), {}, ok)
    assert code == pr_wait.CLOSED and reasons == ["merged"]
    code, reasons, _ = pr_wait.evaluate(view(mergeable="UNKNOWN"), {}, ok)
    assert code is None, "GitHub still computing: keep waiting"
    run = {"__typename": "CheckRun", "name": "test", "status": "IN_PROGRESS", "conclusion": ""}
    code, reasons, _ = pr_wait.evaluate(view(statusCheckRollup=[run]), {}, ok)
    assert code is None and "pending" in reasons[0], reasons
    failed = dict(run, status="COMPLETED", conclusion="FAILURE")
    code, reasons, keys = pr_wait.evaluate(view(statusCheckRollup=[failed]), {}, ok)
    assert code == pr_wait.ACTION and "check failed: test" in reasons[0], reasons
    code, reasons, _ = pr_wait.evaluate(view(statusCheckRollup=[failed]), {"told": keys}, ok)
    assert code is None, "the same failure on the same head never wakes twice, and it is not ready either"
    status = {"__typename": "StatusContext", "context": "ci/legacy", "state": "ERROR"}
    assert pr_wait.checks(view(statusCheckRollup=[status])) == (["ci/legacy"], [])
    code, reasons, _ = pr_wait.evaluate(view(mergeable="CONFLICTING"), {}, ok)
    assert code == pr_wait.ACTION and "conflict with main" in reasons[0], reasons
    code, reasons, keys = pr_wait.evaluate(view(), {}, ok, behind=2)
    assert code == pr_wait.ACTION and "moved 2 commit(s)" in reasons[0], reasons
    code, _, _ = pr_wait.evaluate(view(), {"told": keys}, ok, behind=2)
    assert code == pr_wait.READY, "behind is news once, not a blocker"
    code, reasons, _ = pr_wait.evaluate(view(), {}, (False, "no `verify` record"))
    assert code == pr_wait.ACTION and "verify" in reasons[0]
    say = view(comments=[comment(1, "kimi[bot]", "  please\n rename x  ")])
    code, reasons, keys = pr_wait.evaluate(say, {}, ok)
    assert code == pr_wait.ACTION and reasons == ["kimi[bot] on conversation: please rename x"], reasons
    assert pr_wait.evaluate(say, {"seen": ["cIC_1"]}, ok)[0] == pr_wait.READY, "a seen comment is not news"
    assert pr_wait.evaluate(say, {}, ok, ignore={"kimi[bot]"})[0] == pr_wait.READY, "--ignore-author"
    changes = view(reviewDecision="CHANGES_REQUESTED",
                   reviews=[{"id": "PRR_1", "author": {"login": "owner"}, "state": "CHANGES_REQUESTED", "body": ""}])
    code, reasons, keys = pr_wait.evaluate(changes, {}, ok)
    assert code == pr_wait.ACTION and "changes requested" in reasons[0], reasons
    code, reasons, _ = pr_wait.evaluate(changes, {"told": keys, "seen": ["rPRR_1"]}, ok)
    assert code is None and "asks for changes" in reasons[0], "not ready until the review is answered"
    code, reasons, _ = pr_wait.evaluate(view(isDraft=True), {}, ok)
    assert code == pr_wait.ACTION and "draft" in reasons[0]
    line = [{"id": "rc9", "author": "owner", "at": "", "body": "why?", "where": "a.py:3"}]
    code, reasons, _ = pr_wait.evaluate(view(), {}, ok, extra=line)
    assert reasons == ["owner on a.py:3: why?"], reasons
    print("ok  evaluate: ready, merged, pending, failed once, conflict, base moved, gate, comments, review, draft")


def sh(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def cli():
    tmp = Path(tempfile.mkdtemp())
    atexit.register(shutil.rmtree, str(tmp), True)
    fake, bindir, repo = tmp / "gh", tmp / "bin", tmp / "repo"
    fake.mkdir(), bindir.mkdir()
    (bindir / "gh").write_text(FAKE_GH)
    (bindir / "gh").chmod(0o755)
    (fake / "login").write_text("owner\n")
    repo.mkdir()
    sh(repo, "init", "-q", "-b", "feat/x")
    sh(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
    env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "FAKE_GH": str(fake)}

    def wait(*args):
        out = subprocess.run([sys.executable, str(SCRIPTS / "pr_wait.py"), "7", *args], cwd=str(repo), env=env,
                             capture_output=True, text=True, timeout=60)
        return out.returncode, out.stdout + out.stderr

    def put(v):
        (fake / "view.json").write_text(json.dumps(v))

    code, out = wait("--once")
    assert code == pr_wait.ERROR and "gh pr view failed" in out, out
    old = comment(0, "kimi[bot]", "an old comment, there before the first wait")
    run = {"__typename": "CheckRun", "name": "lint", "status": "IN_PROGRESS", "conclusion": ""}
    put(view(statusCheckRollup=[run], comments=[old]))
    code, out = wait("--once")
    assert code == pr_wait.DEADLINE and "PR_WAIT: WAITING" in out and "lint" in out, out
    state = next((repo / ".git" / "kit-pr-wait").glob("*.json"))
    assert state.name == "o_r_7.json", state
    put(view(statusCheckRollup=[dict(run, status="COMPLETED", conclusion="FAILURE")], comments=[old]))
    code, out = wait("--once")
    assert code == pr_wait.ACTION and "check failed: lint" in out and "old comment" not in out, out
    code, out = wait("--once")
    assert code == pr_wait.DEADLINE, "told once: the same failure does not wake the next wait"
    # the agent fixed it (new head) and answered on GitHub; then the owner writes
    time.sleep(1.1)  # the agent's reply is after the last wait ended (second-precision stamps)
    mine = comment(1, "owner", "fixed in the new commit", at=pr_wait.now_iso())
    put(view(headRefOid="c" * 40, comments=[old, mine]))
    code, out = wait("--once")
    assert code == pr_wait.READY and "fixed in" not in out, "the agent's own reply between two waits is not news"
    theirs = comment(2, "kimi[bot]", "one more: add a test")
    put(view(headRefOid="c" * 40, comments=[old, mine, theirs]))
    code, out = wait("--once")
    assert code == pr_wait.ACTION and "add a test" in out, out
    # a real wait (no --once) returns as soon as something changes, and on its deadline otherwise
    put(view(headRefOid="c" * 40, comments=[old, mine, theirs], statusCheckRollup=[run]))
    started = time.time()
    code, out = wait("--deadline", "2", "--interval", "0.2", "--max-interval", "0.5")
    assert code == pr_wait.DEADLINE and "PR_WAIT: DEADLINE" in out and time.time() - started < 20, out
    calls = (fake / "calls").read_text().count("pr view")
    assert calls < 40, f"{calls} gh calls: the wait backs off"
    put(view(headRefOid="c" * 40, comments=[old, mine, theirs]))
    code, out = wait("--settle", "1", "--interval", "0.2")
    assert code == pr_wait.READY, "ready after it stayed so for --settle"
    code, out = wait("--settle", "60", "--deadline", "1", "--interval", "0.2")
    assert code == pr_wait.DEADLINE and "settling" in out, out
    put(view(headRefOid="c" * 40, comments=[old, mine, theirs], state="MERGED"))
    code, out = wait("--once")
    assert code == pr_wait.CLOSED and "PR_WAIT: MERGED" in out, out
    assert not state.exists(), "nothing left to follow: its state is removed"
    put(view())
    code, out = wait("--once", "--give-up", "0")
    assert code == pr_wait.READY, "ready wins over giving up"
    put(view(statusCheckRollup=[run]))
    code, out = wait("--once", "--give-up", "0")
    assert code == pr_wait.GAVE_UP and "followed since" in out, out
    code, out = wait("--bogus")
    assert code == pr_wait.ERROR and "unknown argument" in out
    print("ok  cli: error, waiting, action once, own replies, new comment, deadline with backoff, merged, give up")


def gate_on_head():
    tmp = Path(tempfile.mkdtemp())
    atexit.register(shutil.rmtree, str(tmp), True)
    repo = tmp / "repo"
    (repo / ".claude").mkdir(parents=True)
    sh(repo, "init", "-q", "-b", "feat/x")
    (repo / ".claude" / "kit.json").write_text(json.dumps({"verify": "true"}))
    sh(repo, "add", "-A")
    sh(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x")
    config = {"verify": "true"}
    head = sh(repo, "rev-parse", "HEAD")
    ok, why = pr_wait.gate_on_head(repo, config, view(headRefOid=head))
    assert not ok and "no `verify` record" in why, why
    subprocess.run([sys.executable, str(SCRIPTS / "gate.py"), "verify"], cwd=str(repo), check=True,
                   capture_output=True, timeout=60)
    ok, why = pr_wait.gate_on_head(repo, config, view(headRefOid=head))
    assert ok, why
    ok, why = pr_wait.gate_on_head(repo, config, view(headRefOid="d" * 40))
    assert not ok and "not on the head" in why, why
    assert pr_wait.gate_on_head(repo, {}, view())[0], "no gate in kit.json: nothing to record"
    assert pr_wait.gate_on_head(repo, config, view(), "none")[0], "--gate none"
    print("ok  gate: recorded on the head, or not")


def main():
    pure()
    cli()
    gate_on_head()
    print("all pr_wait checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
