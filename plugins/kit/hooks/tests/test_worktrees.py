#!/usr/bin/env python3
"""Self-check for worktrees.py: each linked worktree classified on a real repository, a plan
printed, nothing removed.

Run: python3 plugins/kit/hooks/tests/test_worktrees.py   (exit 0 = all good)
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

# run alone or through tests/run_all.py, the hooks' opt-in records (kitlib.latch_opt_in) go to a
# temp folder, never the user's config dir: running the test files alone once left 84 records there
if not os.environ.get("KIT_OPT_IN_DIR"):
    os.environ["KIT_OPT_IN_DIR"] = tempfile.mkdtemp(prefix="kit-opt-in-")
    atexit.register(shutil.rmtree, os.environ["KIT_OPT_IN_DIR"], True)

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "worktrees.py"
OLD = "2026-01-01T12:00:00Z"


def git(repo, *args, date=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.invalid")
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env).stdout


def tree(repo, base, name, files=None, date=None, start="main"):
    path = base / name
    git(repo, "worktree", "add", "-q", "-b", name, str(path), start)
    for rel, text in (files or {}).items():
        (path / rel).write_text(text)
        git(path, "add", rel)
    if files:
        git(path, "commit", "-qm", name, date=date)
    return path


def run(cwd, *args, env=None):
    out = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=str(cwd), capture_output=True, text=True,
                         timeout=60, env=env or os.environ)
    return out.returncode, out.stdout, out.stderr


def main():
    failed = 0

    def check(cond, msg):
        nonlocal failed
        if not cond:
            failed += 1
            print("FAIL " + str(msg))

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(os.path.realpath(tmp))  # git lists real paths (macOS: /var is /private/var)
        repo = base / "repo"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        (repo / "app.py").write_text("x = 1\n")
        git(repo, "add", "app.py")
        git(repo, "commit", "-qm", "init")
        code, out, _ = run(repo)
        check(code == 0 and "no linked worktrees" in out, out)

        merged = tree(repo, base, "merged")  # nothing ahead of main
        merged_dirty = tree(repo, base, "merged-dirty")
        (merged_dirty / "notes.txt").write_text("keep me\n")
        ready = tree(repo, base, "ready", {"new.py": "y = 1\n"})
        conflict = tree(repo, base, "conflict", {"app.py": "x = 2\n"})
        active = tree(repo, base, "active", {"a.py": "a\n"})
        (active / "a.py").write_text("a changed\n")
        dirty = tree(repo, base, "dirty", {"d.py": "d\n"})
        (dirty / "d.py").write_text("d changed\n")
        two_hours = time.time() - 7200
        os.utime(dirty / "d.py", (two_hours, two_hours))
        stale = tree(repo, base, "stale", {"s.py": "s\n"}, date=OLD)
        (repo / "app.py").write_text("x = 3\n")  # main moves on: `conflict` no longer merges cleanly
        git(repo, "commit", "-qam", "main moves")
        gone = tree(repo, base, "gone")
        subprocess.run(["rm", "-rf", str(gone)], check=True)

        # run from inside a worktree, with GIT_DIR pointing at another repository: it is ignored
        other = base / "other"
        other.mkdir()
        git(other, "init", "-q")
        env = dict(os.environ, GIT_DIR=str(other / ".git"), GIT_WORK_TREE=str(other), GIT_INDEX_FILE=str(other / "x"))
        code, out, err = run(ready, "--json", env=env)
        check(code == 0, err)
        data = json.loads(out) if code == 0 else {"worktrees": []}
        by = {Path(r["path"]).name: r for r in data["worktrees"]}
        check(data.get("base") == "main" and str(repo) not in by and "repo" not in by, f"the main checkout is not listed: {data}")
        want = {"merged": ("merged", "remove"), "merged-dirty": ("merged", "keep"), "ready": ("ready", "keep"),
                "conflict": ("conflict", "keep"), "active": ("active", "keep"), "dirty": ("dirty", "keep"),
                "stale": ("stale", "salvage"), "gone": ("unknown", "keep")}
        for name, (cls, plan) in want.items():
            row = by.get(name, {})
            check((row.get("class"), row.get("plan")) == (cls, plan), f"{name}: want {cls}/{plan}, got {row}")
        check(by.get("conflict", {}).get("files") == ["app.py"], f"the files in conflict: {by.get('conflict')}")
        check("uncommitted" in by.get("merged-dirty", {}).get("reason", ""), by.get("merged-dirty"))

        code, out, _ = run(repo)
        check(code == 0 and f"remove   merged    {merged}" in out and f"git worktree remove {merged} && git branch -d merged" in out
              and f"salvage  stale     {stale}" in out and "git push -u origin stale" in out
              and "git bundle create stale.bundle main..stale" in out and "Nothing was removed" in out, out)
        listed = git(repo, "worktree", "list")
        check(all(str(p) in listed for p in (merged, stale, conflict)) and merged.is_dir(), "it removes nothing")
        code, _, err = run(base)
        check(code == 2 and "not inside a git repository" in err, err)

        # Claude Code's agent worktree: made on worktree-agent-<id>, then the thread moved to its own
        # branch. The merged agent branch goes with the worktree; an unmerged one, or one for another
        # worktree, stays.
        agent = base / "agent-a1"
        git(repo, "worktree", "add", "-q", "-b", "worktree-agent-a1", str(agent), "main")
        git(agent, "checkout", "-q", "-b", "v2/a1")
        git(repo, "branch", "worktree-agent-b2", "main")  # same commit, so it is this worktree's too
        tree(repo, base, "merged2")  # also at main's commit: worktree-agent-b2 is listed once only
        git(repo, "branch", "worktree-agent-zz", "ready")  # unmerged: never deleted
        git(repo, "branch", "worktree-agent-old", "HEAD~1")  # merged, at the `merged` worktree's commit
        code, out, _ = run(repo)
        check(f"git worktree remove {agent} && git branch -d v2/a1 worktree-agent-a1 worktree-agent-b2\n" in out,
              f"agent branches go with the worktree: {out}")
        check("worktree-agent-zz" not in out, out)
        check(f"git worktree remove {merged} && git branch -d merged worktree-agent-old\n" in out, out)
        check(out.count("worktree-agent-b2") == 1, f"each branch goes with one worktree only: {out}")
        data = json.loads(run(repo, "--json")[1])
        row = [r for r in data["worktrees"] if r["path"] == str(agent)][0]
        check(row["also_delete"] == ["worktree-agent-a1", "worktree-agent-b2"], row)

    failed += sweep_checks()
    print("worktrees: all checks passed" if not failed else f"worktrees: {failed} failures")
    return 1 if failed else 0


def age(path, gitdir=None, seconds=86400):
    """Every file and folder of a worktree (and its git admin files) last changed `seconds` ago."""
    then = time.time() - seconds
    for folder, dirs, files in os.walk(path):
        for name in dirs + files:
            os.utime(Path(folder) / name, (then, then), follow_symlinks=False)
    os.utime(path, (then, then))
    for extra in (Path(gitdir) / "HEAD", Path(gitdir) / "logs" / "HEAD") if gitdir else ():
        if extra.exists():
            os.utime(extra, (then, then))


def sweep_checks():
    """`sweep`: what goes, what stays and why, on a repo with a remote; gh and lsof stubbed."""
    sys.path.insert(0, str(SCRIPT.parent))
    import worktrees as wt

    wt.TEMP_ROOTS = []  # the test repo itself lives in a temp folder

    failed = 0

    def check(cond, msg):
        nonlocal failed
        if not cond:
            failed += 1
            print("FAIL sweep: " + str(msg))

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(os.path.realpath(tmp))
        remote, repo = base / "remote.git", base / "repo"
        git(base, "init", "-q", "--bare", "-b", "main", str(remote))
        git(base, "init", "-q", "-b", "main", str(repo))
        (repo / "app.py").write_text("x = 1\n")
        (repo / ".gitignore").write_text("node_modules/\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "init", date=OLD)
        git(repo, "remote", "add", "origin", str(remote))
        git(repo, "push", "-q", "-u", "origin", "main")
        git(repo, "remote", "set-head", "origin", "main")
        (repo / ".kit" / "lead").mkdir(parents=True)
        places = repo / ".claude" / "worktrees"
        places.mkdir(parents=True)

        def make(name, files=None, where=places, branch=None):
            path = where / name
            git(repo, "worktree", "add", "-q", "-b", branch or name, str(path), "main", date=OLD)
            for rel, text in (files or {}).items():
                (path / rel).write_text(text)
                git(path, "add", rel)
            if files:
                git(path, "commit", "-qm", f"{name} work", date=OLD)
            return path

        merged = make("merged", {"m.py": "m\n"})
        git(merged, "push", "-q", "origin", "merged:main")  # merged on the remote; local main is behind
        (merged / "node_modules").mkdir()
        (merged / "node_modules" / "dep.js").write_text("ignored\n")  # ignored files do not count
        dirty = make("dirty")
        (dirty / "notes.txt").write_text("keep me\n")
        unpushed = make("unpushed", {"u.py": "u\n"})
        pushed = make("pushed", {"p.py": "p\n"})
        git(pushed, "push", "-q", "origin", "pushed")
        squashed = make("squashed", {"q.py": "q\n"})
        opened = make("opened", {"o.py": "o\n"})
        git(opened, "push", "-q", "origin", "opened")
        recent = make("recent")
        busy = make("busy")
        live = make("live-lock")
        dead = make("dead-lock")
        odd = make("odd-lock")
        outside = make("outside", where=base)
        git(repo, "branch", "worktree-agent-old", "main", date=OLD)
        git(repo, "branch", "worktree-agent-wip", "unpushed", date=OLD)
        git(repo, "branch", "worktree-agent-new", "main")  # made just now: may be about to be used
        # worktrees.py reads ps in the C locale; a non-English locale (Wed 16 Dec) would never match
        me = subprocess.run(["ps", "-o", "lstart=", "-p", str(os.getpid())], capture_output=True, text=True,
                            env={**os.environ, "LC_ALL": "C"}).stdout
        git(repo, "worktree", "lock", "--reason", f"claude agent x (pid {os.getpid()} start {' '.join(me.split())})", str(live))
        git(repo, "worktree", "lock", "--reason", "claude agent y (pid 999999 start Mon Jan  1 00:00:00 2024)", str(dead))
        git(repo, "worktree", "lock", "--reason", f"agent z (pid {os.getpid()} start 2026-12-06T09:00Z)", str(odd))
        for path in places.iterdir():
            age(path, git(path, "rev-parse", "--absolute-git-dir").strip())
        age(outside, git(outside, "rev-parse", "--absolute-git-dir").strip())
        (recent / "app.py").write_text("x = 1\n")  # same text: clean, but touched now

        tip = lambda b: git(repo, "rev-parse", b).strip()
        prs = {"squashed": [{"number": 7, "state": "MERGED", "headRefOid": tip("squashed"), "url": "u/7"}],
               "opened": [{"number": 8, "state": "OPEN", "headRefOid": tip("opened"), "url": "u/8"}]}
        wt.pull_requests = lambda root: prs
        cwds = {str(busy / "sub")}
        dry = wt.sweep(str(repo), apply=False, cwds=cwds, orca=(set(), None))
        by = {Path(r["path"]).name: r for r in dry["worktrees"]}
        want = {"merged": "remove", "dirty": "keep", "unpushed": "keep", "pushed": "remove", "squashed": "remove",
                "opened": "keep", "recent": "keep", "busy": "keep", "live-lock": "keep", "dead-lock": "remove", "odd-lock": "keep",
                "outside": "keep"}
        for name, action in want.items():
            check(by.get(name, {}).get("action") == action, f"{name}: want {action}, got {by.get(name)}")
        reasons = {"dirty": "uncommitted", "unpushed": "not pushed", "opened": "PR #8 is open",
                   "recent": "last 6 hours", "busy": "a process works in it", "live-lock": "its process is running",
                   "outside": "--anywhere", "squashed": "PR #7 merged"}
        for name, text in reasons.items():
            check(text in by.get(name, {}).get("reason", ""), f"{name}: reason {by.get(name, {}).get('reason')!r}")
        check(all(p.is_dir() for p in (merged, pushed, squashed)), "a dry run removes nothing")
        fates = {Path(r["path"]).name: r["branch_action"] for r in dry["worktrees"] if r["action"] == "remove"}
        check(fates == {"merged": "delete", "pushed": "keep", "squashed": "delete", "dead-lock": "delete"}, fates)
        check(by["dead-lock"]["stale_lock"] and "pid 999999" in by["dead-lock"]["stale_lock"], by["dead-lock"])
        orphans = {b["branch"]: b["action"] for b in dry["agent_branches"]}
        check(orphans == {"worktree-agent-old": "delete", "worktree-agent-wip": "keep", "worktree-agent-new": "keep"},
              orphans)

        done = wt.sweep(str(repo), apply=True, cwds=cwds, orca=(set(), None))
        gone = {Path(r["path"]).name for r in done["worktrees"] if r.get("result", "").startswith("removed")}
        check(gone == {"merged", "pushed", "squashed", "dead-lock"}, f"removed: {gone}")
        check(all("kept" not in r.get("result", "") for r in done["worktrees"]), done["worktrees"])
        check(not merged.exists() and dirty.is_dir() and unpushed.is_dir() and outside.is_dir(), "the right folders went")
        branches = git(repo, "branch", "--format=%(refname:short)").split()
        check("merged" not in branches and "squashed" not in branches and "dead-lock" not in branches, branches)
        check(all(b in branches for b in ("pushed", "unpushed", "worktree-agent-wip", "worktree-agent-new")), branches)
        check("worktree-agent-old" not in branches, branches)
        log = (repo / ".kit" / "lead" / "worktrees.md").read_text()
        check(log.count("\n- ") == 4 and "PR #7 merged u/7" in log and "branch pushed" in log
              and "squashed work" in log, log)
        check(str(repo) in git(repo, "worktree", "list"), "the main checkout stays")

        again = wt.sweep(str(repo), apply=False, cwds=cwds, orca=(set(), None), anywhere=True)
        out = {Path(r["path"]).name: r["action"] for r in again["worktrees"]}
        check(out.get("outside") == "remove", f"--anywhere includes a sibling folder: {out}")
        code, out, err = run(repo, "sweep", "--aply")
        check(code == 2 and "unknown option --aply" in err, err)
        code, out, _ = run(repo, "sweep", "-h")
        check(code == 0 and "--anywhere" in out, out)
        wt.pull_requests = lambda root: None
        blind = wt.sweep(str(repo), apply=False, cwds=cwds, orca=(set(), None))
        row = {Path(r["path"]).name: r for r in blind["worktrees"]}["unpushed"]
        check("PR state unknown" in row["reason"] and row["action"] == "keep", row)
    return failed


if __name__ == "__main__":
    sys.exit(main())
