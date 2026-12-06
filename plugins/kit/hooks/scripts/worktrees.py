#!/usr/bin/env python3
"""Every linked worktree of this repository, classified, with a clean-up plan it only prints.

A coordinator leaves one worktree per thread behind, and after a few days nobody remembers which
hold work that is not merged anywhere. This says, for each linked worktree (the main checkout is
never listed):

    merged    its branch has nothing ahead of the default branch
    stale     unmerged, and no commit or file change for 7 days
    active    uncommitted changes, one of them made in the last hour
    dirty     uncommitted changes, none that recent
    conflict  committed work that would not merge cleanly into the default branch
    ready     committed work that merges cleanly
    unknown   committed work whose merge could not be tested (an old git, say)

and the plan: `remove` only for a merged worktree with nothing uncommitted, `salvage` (push the
branch or bundle it first) for stale unmerged work, `keep` for the rest; a `remove` also deletes
the merged `worktree-agent-*` branch Claude Code left for that worktree. It removes nothing.
git runs with GIT_DIR, GIT_WORK_TREE and the like cleared (kitlib.hermetic_env), so a run from
inside a git hook reads this repository and not the one the hook was started for.

`sweep` removes the worktrees whose work is finished, and prints what it does (a dry run unless
`--apply`). A linked worktree goes only when all of these hold, else it is kept with the reason:

    - nothing uncommitted or untracked (ignored files do not count)
    - no process has its working directory inside it (lsof)
    - nothing in it (files, commits, its HEAD log) changed in the last 6 hours
    - not locked, or locked by a process that is gone (that stale lock is named in the output)
    - its commits are safe: in the default branch, on a remote branch, or the head of a merged or
      closed PR; and no PR from its branch is open

Its branch is kept, unless it is merged into the default branch, or its PR was merged or closed
and the branch has nothing that PR does not hold; then it is deleted too. A `worktree-agent-*`
branch no worktree has checked out follows the same rule. An Orca workspace goes through
`orca worktree rm` so Orca stays in sync. Before a worktree goes, one line (date, branch, PR,
outcome, last commit) is appended to the project's `<state>/lead/worktrees.md` (the kit data
folder's `worktree-archive/<repo>.md` when the project has no lead folder). It ends with
`git worktree prune`. PR states come from `gh pr list`; without gh, only work already in the
default branch counts as finished. The main checkout is never touched.

    python3 worktrees.py [--json]
    python3 worktrees.py sweep [--apply] [--json] [--anywhere] [--all | REPO ...]
        default: this repo; --all: every git repo registered in Orca. Only the places the kit
        makes worktrees are swept: <repo>/.claude/worktrees, Orca workspaces and temp folders;
        --anywhere includes the others (a sibling folder, say). The kit's data folder (its
        routines' checkout) never is.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

STALE_DAYS = 7
ACTIVE_MINUTES = 60
QUIET_HOURS = 6  # sweep: a worktree touched more recently than this may be in use
TEMP_ROOTS = ["/tmp", "/private/tmp", "/var/folders", "/private/var/folders", os.environ.get("TMPDIR") or "/tmp"]
DATA_DIR = Path(os.environ.get("KIT_DATA_DIR") or Path.home() / ".local/share/claude-kit")


def git(cwd, *args):
    code, out, _ = kitlib.git_run(cwd, *args)
    return out if code == 0 else ""


def linked(root):
    """[{"path", "head", "branch", "prunable"}] of the linked worktrees, from `git worktree list
    --porcelain`; the first entry is the main checkout and is left out."""
    entries, current = [], None
    for line in git(root, "worktree", "list", "--porcelain").splitlines() + [""]:
        if not line.strip():
            if current:
                entries.append(current)
            current = None
            continue
        key, _, value = line.partition(" ")
        if key == "worktree":
            current = {"path": value, "head": "", "branch": "", "prunable": False, "bare": False, "locked": None}
        elif current is not None and key == "HEAD":
            current["head"] = value
        elif current is not None and key == "branch":
            current["branch"] = value[len("refs/heads/"):] if value.startswith("refs/heads/") else value
        elif current is not None and key == "prunable":
            current["prunable"] = True
        elif current is not None and key == "bare":
            current["bare"] = True
        elif current is not None and key == "locked":
            current["locked"] = value
    return [e for e in entries[1:] if not e["bare"]]


def uncommitted(path):
    """[(relative path, mtime)] of the modified and untracked files in a worktree."""
    files = []
    for entry in git(path, "status", "--porcelain=v1", "-z", "--untracked-files=all").split("\0"):
        if len(entry) < 4:
            continue
        rel = entry[3:]
        try:
            files.append((rel, os.stat(Path(path) / rel).st_mtime))
        except OSError:
            files.append((rel, 0.0))  # deleted: the change has no time of its own
    return files


def classify(root, entry, base, now=None):
    now = time.time() if now is None else now
    head = entry["head"]
    row = {"path": entry["path"], "branch": entry["branch"] or "(detached)", "head": head[:12],
           "ahead": None, "dirty": 0, "last_change_days": None, "class": "", "plan": "keep",
           "reason": "", "files": []}
    if entry["prunable"] or not Path(entry["path"]).is_dir():
        row.update({"class": "unknown", "reason": "its folder is gone (git worktree prune clears the entry)"})
        return row
    files = uncommitted(entry["path"])
    row["dirty"] = len(files)
    committed = git(entry["path"], "log", "-1", "--format=%ct", "HEAD").strip()
    last = max([float(committed or 0)] + [t for _, t in files])
    row["last_change_days"] = round((now - last) / 86400, 1) if last else None
    if not base:
        row.update({"class": "unknown", "reason": "no default branch (origin/HEAD, main or master) here"})
        return row
    ahead = git(root, "rev-list", "--count", f"{base}..{head}").strip()
    if not ahead.isdigit():
        row.update({"class": "unknown", "reason": f"cannot compare {head[:12]} with {base}"})
        return row
    row["ahead"] = int(ahead)
    if row["ahead"] == 0:
        row["class"] = "merged"
        if files:
            row["reason"] = f"merged, but {len(files)} uncommitted file(s) would be lost"
        else:
            row.update({"plan": "remove", "reason": f"nothing ahead of {base}"})
        return row
    if last and now - last > STALE_DAYS * 86400:
        row.update({"class": "stale", "plan": "salvage",
                    "reason": f"{row['ahead']} commit(s) not in {base}, untouched for {int((now - last) // 86400)} days"
                              + (f", {len(files)} uncommitted file(s)" if files else "")})
        return row
    if files:
        recent = any(now - t < ACTIVE_MINUTES * 60 for _, t in files)
        row.update({"class": "active" if recent else "dirty",
                    "reason": f"{len(files)} uncommitted file(s)" + (", changed in the last hour" if recent else "")})
        return row
    state, conflicted, why = kitlib.merge_tree(root, base, head)
    if state == "conflict":
        row.update({"class": "conflict", "files": conflicted,
                    "reason": f"would not merge into {base}: {', '.join(conflicted) or '(no file named)'}"})
    elif state == "clean":
        row.update({"class": "ready", "reason": f"{row['ahead']} commit(s), merges cleanly into {base}"})
    else:
        row.update({"class": "unknown", "reason": f"merge not tested: {why}"})
    return row


def main_root(cwd):
    """The main checkout of the repository cwd is in, found hermetically; None outside git."""
    top = git(cwd, "rev-parse", "--show-toplevel").strip()
    if not top:
        return None
    common = Path(git(top, "rev-parse", "--path-format=absolute", "--git-common-dir").strip() or ".")
    return str(common.parent) if common.name == ".git" and common.parent.is_dir() else top


def agent_branches(root, base, rows, entries):
    """For each `remove` row, the `worktree-agent-<id>` branches to delete with it. Claude Code makes
    one per agent worktree; when the thread then works on a branch of its own, the agent branch stays
    behind after the sweep. One goes with a row when it is at the row's commit or named after the
    row's folder (`agent-<id>`), is merged into base, and no worktree has it checked out."""
    checked_out = {e["branch"] for e in entries if e["branch"]}  # grows: each branch goes with one row
    refs = git(root, "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads/worktree-agent-*")
    tips = dict(line.split(" ", 1) for line in refs.splitlines() if " " in line)
    for row, entry in zip(rows, entries):
        row["also_delete"] = []
        if row["plan"] != "remove" or not base:
            continue
        for name, tip in sorted(tips.items()):
            if name in checked_out or name == row["branch"]:
                continue
            if tip != entry["head"] and name != "worktree-" + Path(row["path"]).name:
                continue
            if git(root, "rev-list", "--count", f"{base}..{tip}").strip() == "0":
                row["also_delete"].append(name)
                checked_out.add(name)


def plan(root, now=None):
    base = kitlib.git_base(root)
    entries = linked(root)
    rows = [classify(root, e, base, now) for e in entries]
    agent_branches(root, base, rows, entries)
    return {"repo": str(root), "base": base, "worktrees": rows}


def how(row, base):
    """The command a person would run for a plan, printed, never run."""
    path, branch = row["path"], row["branch"]
    if row["plan"] == "remove":
        names = ([branch] if branch != "(detached)" else []) + row.get("also_delete", [])
        return f"git worktree remove {path}" + (f" && git branch -d {' '.join(names)}" if names else "")
    if row["plan"] == "salvage":
        if branch == "(detached)":
            return f"git -C {path} branch salvage/{row['head']} (then push or bundle it)"
        return f"git push -u origin {branch}  (or: git bundle create {branch.replace('/', '-')}.bundle {base}..{branch})"
    return ""


# --- sweep -------------------------------------------------------------------------------------


def run_cmd(args, cwd=None, timeout=60, env=None):
    """(returncode, stdout, stderr); (None, "", reason) when the command cannot run."""
    try:
        out = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                             env=dict(kitlib.hermetic_env(), **(env or {})))
        return out.returncode, out.stdout, out.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "", str(exc)


def process_cwds():
    """The working directories of every process this user can see (lsof), or None when lsof
    cannot tell: then nothing counts as unused."""
    code, out, _ = run_cmd(["lsof", "-a", "-d", "cwd", "-Fn", "-w"], timeout=60)
    if code is None or (code != 0 and not out):
        return None
    return {line[1:] for line in out.splitlines() if line.startswith("n/")}


def in_use(path, cwds):
    real = os.path.realpath(path)
    for cwd in cwds:
        c = os.path.realpath(cwd)
        if c == real or c.startswith(real.rstrip("/") + "/"):
            return cwd
    return None


def lock_owner(reason):
    """For a `locked` reason naming `pid N` (Claude Code writes `claude agent <id> (pid N start
    <date>)`): "live", "gone" or "unknown"; a pid that now runs a process started at another
    time is gone."""
    m = re.search(r"\bpid (\d+)(?: start ([^)]+))?", reason or "")
    if not m:
        return "unknown"
    code, out, _ = run_cmd(["ps", "-o", "lstart=", "-p", m.group(1)], timeout=10, env={"LC_ALL": "C"})
    if code is None:
        return "unknown"
    if code != 0 or not out.strip():
        return "gone"
    if not m.group(2):
        return "live"

    def when(text):
        try:
            return datetime.strptime(" ".join(text.split()), "%a %b %d %H:%M:%S %Y")
        except ValueError:
            return None

    locked, running = when(m.group(2)), when(out)
    if locked and running and locked != running:
        return "gone"  # the pid now belongs to a process started at another time
    return "live" if locked and running else "unknown"


def touched_since(path, gitdir, since):
    """True when the worktree or its commits changed after `since` (epoch seconds); True as well
    when its git folder is unknown (doubt counts as touched)."""
    if not gitdir:
        return True
    stamps = [git(path, "log", "-1", "--format=%ct", "HEAD").strip() or "0"]
    for p in (Path(path), Path(gitdir) / "logs" / "HEAD", Path(gitdir) / "HEAD"):
        try:
            stamps.append(str(p.stat().st_mtime))
        except OSError:
            pass
    if max(float(x) for x in stamps) > since:
        return True
    minutes = max(1, int((time.time() - since) // 60))
    code, out, _ = run_cmd(["find", str(path), "-name", ".git", "-prune", "-o", "-mmin", f"-{minutes}",
                            "-print", "-quit"], timeout=300)
    return code is None or bool(out.strip())  # find failing is doubt: count it as touched


def pull_requests(root):
    """{branch: [pr, ...]} from gh (number, state, headRefOid, url), newest first; None when gh
    cannot tell."""
    if not shutil.which("gh"):
        return None
    prs, seen = {}, set()
    for state in ("open", "all"):  # open ones on their own: an old open PR never falls off the list
        code, out, _ = run_cmd(["gh", "pr", "list", "--state", state, "--limit", "1000", "--json",
                                "number,state,headRefName,headRefOid,url"], cwd=root, timeout=120)
        if code != 0:
            return None
        try:
            for pr in json.loads(out):
                if pr["number"] not in seen:
                    seen.add(pr["number"])
                    prs.setdefault(pr["headRefName"], []).append(pr)
        except (ValueError, KeyError, TypeError):
            return None
    return prs


def contains(root, ancestor, ref):
    return kitlib.git_run(root, "merge-base", "--is-ancestor", ancestor, ref)[0] == 0


def on_remote(root, commit):
    return bool(git(root, "branch", "-r", "--contains", commit).strip())


def finished_pr(root, branch, tip, prs):
    """The merged or closed PR of `branch` that holds `tip`, else None; for a detached HEAD (no
    branch: a review checkout, say), any finished PR that holds it."""
    candidates = (prs or {}).get(branch, []) if branch else [pr for rows in (prs or {}).values() for pr in rows]
    for pr in candidates:
        if pr.get("state") in ("MERGED", "CLOSED") and pr.get("headRefOid") and (
                pr["headRefOid"] == tip or contains(root, tip, pr["headRefOid"])):
            return pr
    return None


def open_pr(branch, prs):
    return next((pr for pr in (prs or {}).get(branch, []) if pr.get("state") == "OPEN"), None)


def branch_fate(root, branch, base, prs):
    """("delete", why) when the branch holds nothing that is not merged or in a finished PR,
    else ("keep", why)."""
    tip = git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").strip()
    if not tip:
        return "keep", "branch not found"
    pr = open_pr(branch, prs)
    if pr:
        return "keep", f"PR #{pr['number']} open"
    if base and contains(root, tip, base):
        return "delete", f"merged into {base}"
    pr = finished_pr(root, branch, tip, prs)
    if pr:
        return "delete", f"PR #{pr['number']} {pr['state'].lower()}"
    if prs is None:
        return "keep", "not in the default branch, and PR state unknown (gh)"
    return "keep", f"not merged into {base}" + ("" if on_remote(root, tip) else ", commits not pushed")


def orca_paths():
    """Paths of the worktrees Orca manages, or an empty set without Orca."""
    exe = os.environ.get("ORCA_CLI_COMMAND") or shutil.which("orca")
    if not exe:
        return set(), None
    code, out, _ = run_cmd([exe, "worktree", "list", "--json"], timeout=60)
    try:
        rows = json.loads(out)["result"]["worktrees"] if code == 0 else []
    except (ValueError, KeyError, TypeError):
        rows = []
    return {os.path.realpath(r["path"]) for r in rows if r.get("path") and not r.get("isMainWorktree")}, exe


def kit_place(root, path, orca_set):
    """Where a worktree lives: "threads" (<repo>/.claude/worktrees, Claude Code's agent
    worktrees), "orca" (an Orca workspace), "temp" (a scratch checkout under a temp folder),
    "elsewhere", or None for the kit's own data folder (the routines' checkout), never swept."""
    real = os.path.realpath(path)

    def under(folder):
        folder = os.path.realpath(folder).rstrip("/")
        return real.startswith(folder + "/")

    if under(DATA_DIR):
        return None
    if under(Path(root) / ".claude" / "worktrees"):
        return "threads"
    if real in orca_set:
        return "orca"
    if any(under(t) for t in TEMP_ROOTS):
        return "temp"
    return "elsewhere"


def decide(root, entry, base, prs, cwds, now, orca_set=frozenset(), anywhere=False):
    """A sweep row: the worktree, "remove" or "keep" with the reason, and the branch's fate."""
    path, branch, head = entry["path"], entry["branch"], entry["head"]
    row = {"path": path, "branch": branch or "(detached)", "head": head[:12], "action": "keep",
           "reason": "", "branch_action": "keep", "branch_reason": "", "pr": None, "stale_lock": None}
    if entry["prunable"] or not Path(path).is_dir():
        row.update({"action": "prune", "reason": "its folder is gone"})
        return row
    place = kit_place(root, path, orca_set)
    if place is None or (place == "elsewhere" and not anywhere):
        row["reason"] = ("the kit's own checkout" if place is None
                         else "not in a place the kit makes worktrees (--anywhere includes it)")
        return row
    if entry["locked"] is not None:
        owner = lock_owner(entry["locked"])
        if owner != "gone":
            row["reason"] = f"locked ({entry['locked'] or 'no reason given'})" + (
                ", its process is running" if owner == "live" else "")
            return row
        row["stale_lock"] = entry["locked"]
    code, _, err = kitlib.git_run(path, "status", "--porcelain", timeout=300)
    if code != 0:
        row["reason"] = f"git status failed ({(err or 'timeout').strip()[:80]})"
        return row
    files = uncommitted(path)
    if files:
        row["reason"] = f"{len(files)} uncommitted file(s): " + ", ".join(f for f, _ in files[:3]) + (
            ", ..." if len(files) > 3 else "")
        return row
    if cwds is None:
        row["reason"] = "lsof could not list the processes' folders"
        return row
    user = in_use(path, cwds)
    if user:
        row["reason"] = f"a process works in it ({user})"
        return row
    gitdir = git(path, "rev-parse", "--absolute-git-dir").strip()
    if touched_since(path, gitdir, now - QUIET_HOURS * 3600):
        row["reason"] = f"changed in the last {QUIET_HOURS} hours"
        return row
    pr = open_pr(branch, prs) if branch else None
    if pr:
        row.update({"reason": f"PR #{pr['number']} is open", "pr": pr})
        return row
    done = None if base and contains(root, head, base) else finished_pr(root, branch, head, prs)
    row["pr"] = done
    if base and contains(root, head, base):
        why = f"merged into {base}"
    elif done:
        why = f"PR #{done['number']} {done['state'].lower()}"
    elif on_remote(root, head):
        why = "its commits are on a remote branch"
    elif prs is None and branch:
        row["reason"] = "not in the default branch, and PR state unknown (gh)"
        return row
    else:
        row["reason"] = "commits not merged and not pushed"
        return row
    row.update({"action": "remove", "reason": why})
    if branch:
        row["branch_action"], row["branch_reason"] = branch_fate(root, branch, base, prs)
    return row


def journal_path(root):
    lead = Path(kitlib.state_entry(root, "lead"))
    if lead.is_dir():
        return lead / "worktrees.md"
    tag = hashlib.sha1(os.path.realpath(root).encode()).hexdigest()[:8]
    return DATA_DIR / "worktree-archive" / f"{Path(root).name}-{tag}.md"


def journal(root, row, subject):
    """One line that outlives the worktree: what it was and how it ended."""
    path = journal_path(root)
    pr = row.get("pr")
    line = (f"- {datetime.now():%Y-%m-%d %H:%M} {row['path']} | branch {row['branch']} @ {row['head'][:8]}"
            f" | {'PR #%s %s %s' % (pr['number'], pr['state'].lower(), pr['url']) if pr else 'no PR'}"
            f" | {row['reason']} | {row['result']} | last commit: {subject}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", encoding="utf-8") as fh:
        if new:
            fh.write("# Worktrees removed by `worktrees.py sweep`\n\n")
        fh.write(line)
    return str(path)


def remove(root, row, orca):
    """Removes one worktree (Orca's own command for an Orca workspace) and, when its fate says so,
    its branch. Returns what happened, as text."""
    paths, exe = orca
    if row["stale_lock"] is not None:
        code, _, err = kitlib.git_run(root, "worktree", "unlock", row["path"])
        if code != 0:
            return f"kept: unlock failed ({err.strip()})"
    if os.path.realpath(row["path"]) in paths and exe:
        code, out, err = run_cmd([exe, "worktree", "rm", "--worktree", f"path:{row['path']}", "--json"], timeout=180)
        how = "orca worktree rm"
    else:
        code, out, err = kitlib.git_run(root, "worktree", "remove", row["path"], timeout=180)
        how = "git worktree remove"
    if code != 0 or Path(row["path"]).exists():
        return f"kept: {how} failed ({(err or out).strip()[:200]})"
    done = "removed"
    if row["branch_action"] == "delete":
        # -D: merged into the default branch or held by a finished PR was proven above; -d would
        # test against the main checkout's HEAD, which may be behind or on another branch
        code, _, err = kitlib.git_run(root, "branch", "-D", row["branch"])
        done += f", branch {row['branch']} deleted" if code == 0 else f", branch kept ({err.strip()[:120]})"
    return done


def orphan_agent_branches(root, base, prs, now):
    """`worktree-agent-*` branches no worktree has checked out, each with its fate."""
    checked_out = {e["branch"] for e in linked(root)} | {git(root, "branch", "--show-current").strip()}
    rows = []
    for name in git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads/worktree-agent-*").split():
        if name in checked_out:
            continue
        moved = re.search(r"@\{(\d+)\}", git(root, "reflog", "show", "-1", "--date=unix", "--format=%gd",
                                              f"refs/heads/{name}"))
        if not moved or now - float(moved.group(1)) < QUIET_HOURS * 3600:
            rows.append({"branch": name, "action": "keep", "reason": f"moved in the last {QUIET_HOURS} hours"
                         if moved else "no reflog to tell when it last moved"})
            continue
        action, why = branch_fate(root, name, base, prs)
        rows.append({"branch": name, "action": action, "reason": why})
    return rows


def sweep(root, apply=False, now=None, cwds=None, orca=None, anywhere=False):
    now = time.time() if now is None else now
    base = kitlib.git_base(root)
    if apply and base and base.startswith("origin/"):
        kitlib.git_run(root, "fetch", "--quiet", "--prune", "origin", timeout=120)
    prs = pull_requests(root)
    cwds = process_cwds() if cwds is None else cwds
    orca = orca_paths() if orca is None else orca
    rows = [decide(root, e, base, prs, cwds, now, orca[0], anywhere) for e in linked(root)]
    branches = orphan_agent_branches(root, base, prs, now)
    if apply:
        for row in rows:
            if row["action"] == "remove":
                subject = git(root, "log", "-1", "--format=%s", row["head"] or "HEAD").strip()
                row["result"] = remove(root, row, orca)
                if row["result"].startswith("removed"):
                    row["journal"] = journal(root, row, subject)
        for b in branches:
            if b["action"] == "delete":
                code, _, err = kitlib.git_run(root, "branch", "-D", b["branch"])
                b["result"] = "deleted" if code == 0 else f"kept ({err.strip()[:120]})"
        kitlib.git_run(root, "worktree", "prune")
    return {"repo": str(root), "base": base, "applied": apply, "prs_known": prs is not None,
            "worktrees": rows, "agent_branches": branches}


def all_repos():
    exe = os.environ.get("ORCA_CLI_COMMAND") or shutil.which("orca")
    if not exe:
        return []
    code, out, _ = run_cmd([exe, "repo", "list", "--json"], timeout=60)
    try:
        repos = json.loads(out)["result"]["repos"] if code == 0 else []
    except (ValueError, KeyError, TypeError):
        return []
    return [r["path"] for r in repos if r.get("kind") == "git" and Path(r.get("path", "")).is_dir()]


def print_sweep(result):
    rows, branches = result["worktrees"], result["agent_branches"]
    verb = "" if result["applied"] else " (dry run: nothing removed; --apply to do it)"
    print(f"sweep of {result['repo']} against {result['base'] or '(no default branch)'}{verb}:")
    if not result["prs_known"]:
        print("  gh could not list the PRs: only work in the default branch counts as finished")
    for r in rows:
        extra = ""
        if r["action"] == "remove":
            extra = f"; branch {r['branch_action']} ({r['branch_reason']})" if r["branch"] != "(detached)" else ""
            if r["stale_lock"] is not None:
                extra += f"; stale lock ({r['stale_lock']})"
        line = f"  {r['action']:<6} {r['path']}  [{r['branch']}]  {r['reason']}{extra}"
        print(line + (f"  -> {r['result']}" if r.get("result") else ""))
    deleted = [b for b in branches if b["action"] == "delete"]
    kept = [b for b in branches if b["action"] != "delete"]
    if branches:
        print(f"  worktree-agent-* branches without a worktree: {len(deleted)} to delete, {len(kept)} kept")
        for b in kept:
            print(f"    keep   {b['branch']}  {b['reason']}")
        failed = [b for b in deleted if b.get("result", "deleted") != "deleted"]
        for b in failed:
            print(f"    {b['branch']}: {b['result']}")


def sweep_main(argv):
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__.strip())
        return 0
    unknown = [a for a in argv if a.startswith("-") and a not in ("--apply", "--json", "--all", "--anywhere")]
    if unknown:
        print(f"worktrees sweep: unknown option {unknown[0]} (see --help)", file=sys.stderr)
        return 2
    apply, as_json = "--apply" in argv, "--json" in argv
    targets = [a for a in argv if not a.startswith("-")]
    if "--all" in argv:
        targets = all_repos()
        if not targets:
            print("worktrees sweep: --all needs Orca's repo list; name the repos instead", file=sys.stderr)
            return 2
    roots = []
    for t in targets or [os.getcwd()]:
        root = main_root(t)
        if not root:
            print(f"worktrees sweep: {t} is not inside a git repository", file=sys.stderr)
            return 2
        if root not in roots:
            roots.append(root)
    cwds, orca = process_cwds(), orca_paths()
    results = [sweep(r, apply=apply, cwds=cwds, orca=orca, anywhere="--anywhere" in argv) for r in roots]
    if as_json:
        print(json.dumps(results if len(results) > 1 else results[0], indent=2))
    else:
        for res in results:
            print_sweep(res)
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    if argv and argv[0] == "sweep":
        return sweep_main(argv[1:])
    root = main_root(os.getcwd())
    if not root:
        print("worktrees: not inside a git repository", file=sys.stderr)
        return 2
    result = plan(root)
    if "--json" in argv:
        print(json.dumps(result, indent=2))
        return 0
    rows = result["worktrees"]
    if not rows:
        print("worktrees: no linked worktrees")
        return 0
    print(f"worktrees of {result['repo']} against {result['base'] or '(no default branch)'}:")
    for r in rows:
        print(f"{r['plan']:<8} {r['class']:<9} {r['path']}  [{r['branch']}]  {r['reason']}")
        cmd = how(r, result["base"])
        if cmd:
            print(f"         {cmd}")
    print("Nothing was removed: this only prints the plan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
