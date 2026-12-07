#!/usr/bin/env python3
"""Follow one pull request until it is ready to merge, without a model: the agent that opened it
starts this in the background and is woken only when the PR needs it.

    python3 pr_wait.py <pr number or URL> [--repo owner/name] [--deadline 110m] [--give-up 24h]
                       [--interval 30] [--max-interval 300] [--gate verify|check|none]
                       [--settle 3m] [--ignore-author <login>]... [--once]

Started with Bash run_in_background (Bash timeout 7200000), the agent's turn ends and the session
costs nothing until this exits: there is no model in the loop, only `gh` calls, every 30 s at
first and slower while nothing moves (up to every 5 minutes). It exits, and so wakes the agent,
on the first of:

    0  READY     open, not a draft, no conflict, no check failing or pending, no review asking for
                 changes, every review and comment already reported, and the kit's gate
                 (kit.json `verify`, else `check`) recorded on the PR's head commit, and all of
                 it still so after --settle (3 minutes: a review bot's comment comes first)
    1  ACTION    something new for the agent: a check failed, a conflict, the base branch moved
                 ahead of the PR (rebase on it), new comments or reviews (their text is printed),
                 a draft, the gate not recorded on the head
    3  MERGED / CLOSED
    4  DEADLINE  this wait's --deadline passed with nothing to act on: start it again (the
                 state carries over); a Bash background command ends after 2 hours at most
    5  GAVE UP   --give-up passed since the first wait on this PR: report the PR's state to the
                 coordinator instead of waiting more
    2  error     a usage error, or gh failing 5 times in a row (gh not logged in, no network)

A GitHub Actions job that GitHub never started because of the account's billing or spending
limit (its check-run annotation says so) counts as not run, not failing: the exit says so, and
the local gate record on the head is what counts. With no local gate such a PR is not ready.

Each exit prints `PR_WAIT: <word>` and one line per reason, then what to do. What was reported
is kept in `<git common dir>/kit-pr-wait/<owner>_<repo>_<n>.json`, so the next wait wakes only
for what is new: the same failure or comment never wakes twice. A comment counts as the agent's
own (not new) when it was written by the logged-in gh user between the previous exit and this
start: the replies the agent just posted. `--once` evaluates once and exits with the same codes
(no wait). Standard library only, Python 3.9+.

Why not `gh pr checks --watch`: these repos run their gate locally and have little or no GitHub
CI, so "done" also means mergeable, review answered and the gate on the head, which a check
watcher does not see; and a watcher with no checks exits at once.
"""

import calendar
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

READY, ACTION, ERROR, CLOSED, DEADLINE, GAVE_UP = 0, 1, 2, 3, 4, 5
FAILED = {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR", "STALE"}
PASSED = {"SUCCESS", "NEUTRAL", "SKIPPED"}
GH_FAILS = 5  # gh failing this many polls in a row ends the wait (exit 2)
FIELDS = ("number,url,state,isDraft,mergeable,mergeStateStatus,headRefName,headRefOid,baseRefName,"
          "baseRefOid,reviewDecision,statusCheckRollup,comments,reviews")
NO_GATE = "no gate in kit.json"
BILLING_NOTE = "GitHub CI did not run (billing or spending limit): the local gate on the head is what counts"
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def seconds(text):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([smhd]?)", str(text).strip())
    if not m:
        raise ValueError(f"not a duration: {text!r} (e.g. 90m, 2h, 600)")
    return float(m.group(1)) * UNITS[m.group(2) or "s"]


def gh(args, timeout=60):
    """(exit code, stdout, stderr) of `gh <args>`."""
    try:
        out = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=timeout)
        return out.returncode, out.stdout, out.stderr
    except FileNotFoundError:
        return 127, "", "gh is not installed"
    except subprocess.TimeoutExpired:
        return 124, "", f"gh {' '.join(args[:3])} timed out"


# --- what GitHub says ------------------------------------------------------------------------

def fetch(pr, repo=None):
    """The PR as `gh pr view --json` gives it, or raises RuntimeError."""
    args = ["pr", "view", str(pr), "--json", FIELDS] + (["-R", repo] if repo else [])
    code, out, err = gh(args)
    if code:
        raise RuntimeError((err or out).strip()[:300] or f"gh exited {code}")
    return json.loads(out)


def behind_by(repo, base_oid, head_oid):
    """How many commits the base has that the head lacks, or None when GitHub cannot say."""
    code, out, _ = gh(["api", f"repos/{repo}/compare/{head_oid}...{base_oid}", "--jq", ".ahead_by"])
    try:
        return int(out.strip()) if code == 0 else None
    except ValueError:
        return None


def inline_comments(repo, number):
    """The PR's review comments on lines of code (not in `gh pr view`), oldest first."""
    code, out, _ = gh(["api", f"repos/{repo}/pulls/{number}/comments", "--paginate"])
    if code:
        return []
    try:
        rows = json.loads(out)
    except ValueError:  # --paginate joins pages as `][`
        try:
            rows = json.loads("[" + out.strip()[1:-1].replace("]\n[", ",").replace("][", ",") + "]")
        except ValueError:
            return []
    return [{"id": f"rc{r.get('id')}", "author": (r.get("user") or {}).get("login", "?"), "at": r.get("created_at", ""),
             "body": r.get("body") or "", "where": f"{r.get('path')}:{r.get('line') or r.get('original_line') or '?'}"}
            for r in rows if isinstance(r, dict)]


def job_id(check):
    """The check-run id of a GitHub Actions job (it ends its detailsUrl), or "" for other checks."""
    m = re.search(r"/actions/runs/\d+/job/(\d+)", check.get("detailsUrl") or "")
    return m.group(1) if m else ""


def not_started_for_billing(annotations):
    """True when every failure annotation says GitHub did not start the job for billing."""
    said = [str(a.get("message") or "").lower() for a in annotations
            if isinstance(a, dict) and a.get("annotation_level") == "failure"]
    return bool(said) and all("job was not started" in m and ("payments have failed" in m or "spending limit" in m)
                              for m in said)


def billing_blocked(repo, view, cache):
    """(ids of failed jobs GitHub never started for billing, the cache for this head's jobs). One
    call per failed job: a new head or a re-run has new ids. An unanswered call is not cached,
    and the job counts as failing meanwhile."""
    known = {}
    for c in view.get("statusCheckRollup") or []:
        cid = job_id(c)
        if not cid or (c.get("conclusion") or "").upper() != "FAILURE":
            continue
        if cid in cache:
            known[cid] = cache[cid]
            continue
        code, out, _ = gh(["api", f"repos/{repo}/check-runs/{cid}/annotations"])
        try:
            rows = json.loads(out) if code == 0 else None
        except ValueError:
            rows = None
        if isinstance(rows, list):
            known[cid] = not_started_for_billing(rows)
    return {cid for cid, blocked in known.items() if blocked}, known


def login():
    code, out, _ = gh(["api", "user", "--jq", ".login"])
    return out.strip() if code == 0 else ""


def repo_of(view):
    m = re.match(r"https?://[^/]+/([^/]+/[^/]+)/pull/\d+", view.get("url") or "")
    return m.group(1) if m else ""


# --- the verdict -----------------------------------------------------------------------------

def checks(view, not_run=()):
    """(failing names, pending names) from the status check rollup. A job whose id is in
    `not_run` never started: neither failing nor pending."""
    failing, pending = [], []
    for c in view.get("statusCheckRollup") or []:
        name = c.get("name") or c.get("context") or "?"
        if c.get("__typename") == "StatusContext" or "state" in c and "status" not in c:
            state = (c.get("state") or "").upper()
            if state in FAILED:
                failing.append(name)
            elif state not in PASSED:
                pending.append(name)
            continue
        if (c.get("status") or "").upper() != "COMPLETED":
            pending.append(name)
        elif (c.get("conclusion") or "").upper() in FAILED and job_id(c) not in not_run:
            failing.append(name)
    return failing, pending


def talk(view, extra=()):
    """Every comment and review with words in it, as {id, author, at, body, where}."""
    rows = []
    for c in view.get("comments") or []:
        rows.append({"id": f"c{c.get('id')}", "author": (c.get("author") or {}).get("login", "?"),
                     "at": c.get("createdAt", ""), "body": c.get("body") or "", "where": "conversation"})
    for r in view.get("reviews") or []:
        state = (r.get("state") or "").upper()
        if not (r.get("body") or "").strip() and state not in ("CHANGES_REQUESTED", "APPROVED"):
            continue  # an empty COMMENTED review only holds line comments, listed on their own
        rows.append({"id": f"r{r.get('id')}", "author": (r.get("author") or {}).get("login", "?"),
                     "at": r.get("submittedAt", ""), "body": (r.get("body") or "").strip() or state.lower().replace("_", " "),
                     "where": f"review ({state.lower().replace('_', ' ')})"})
    rows.extend(extra)
    return rows


def gate_on_head(root, config, view, which="auto"):
    """(ok, reason) for the kit's gate on the PR's head commit; ok when the project has no gate."""
    names = [n for n in (("verify", "check") if which == "auto" else (which,)) if (config or {}).get(n)]
    if which == "none" or not names:
        return True, NO_GATE
    import gate
    name, head = names[0], view.get("headRefOid") or ""
    rec = gate.read_record(root, name, view.get("headRefName"))
    if not rec:
        return False, f"no `{name}` record for {view.get('headRefName')}: run gate.py {name} on the head and push"
    if not rec.get("ok"):
        return False, f"the last `{name}` run failed (exit {rec.get('exit')})"
    tree = gate.head_tree(root, head) if head else None
    if rec.get("head") == head or (tree and rec.get("tree") == tree):
        return True, f"`{name}` passed on {head[:10]}"
    return False, f"`{name}` last passed on {str(rec.get('head'))[:10]}, not on the head {head[:10]}: run it again"


def evaluate(view, state, gate_state=(True, ""), behind=None, extra=(), ignore=(), not_run=()):
    """(code or None to keep waiting, reasons, new keys to remember). Pure: no I/O."""
    told = set(state.get("told") or [])
    status = (view.get("state") or "").upper()
    if status == "MERGED":
        return CLOSED, ["merged"], []
    if status == "CLOSED":
        return CLOSED, ["closed without merging"], []
    head = view.get("headRefOid") or ""
    actions, blockers = [], []  # (key, line) to act on now; what keeps it from READY

    def act(key, line):
        if key not in told:
            actions.append((key, line))

    if view.get("isDraft"):
        blockers.append("draft")
        act(f"draft:{head}", "the PR is a draft: mark it ready (gh pr ready) when it is")
    mergeable = (view.get("mergeable") or "UNKNOWN").upper()
    if mergeable == "CONFLICTING":
        blockers.append("conflict")
        act(f"conflict:{head}:{view.get('baseRefOid')}",
            f"conflict with {view.get('baseRefName')}: rebase on origin/{view.get('baseRefName')}, run the gate, push")
    elif mergeable != "MERGEABLE":
        blockers.append("GitHub is still computing mergeability")
    if behind and mergeable != "CONFLICTING":
        act(f"behind:{view.get('baseRefOid')}",
            f"{view.get('baseRefName')} moved {behind} commit(s) ahead (something merged): rebase on it, run the gate, push")
    failing, pending = checks(view, not_run)
    if not_run and gate_state[1] == NO_GATE:  # nothing verified this head, on GitHub or here
        blockers.append("GitHub CI did not run (billing) and there is no local gate")
        act(f"nogate:{head}", "GitHub CI did not run (billing) and there is no local gate: "
                              "nothing verified this head, report it")
    for name in failing:
        blockers.append(f"check {name} failing")
        act(f"fail:{head}:{name}", f"check failed: {name} (gh run view <id> --log-failed)")
    if pending:
        blockers.append("checks pending: " + ", ".join(pending[:5]))
    if (view.get("reviewDecision") or "").upper() == "CHANGES_REQUESTED":
        blockers.append("a review asks for changes")
    seen = set(state.get("seen") or [])
    for c in talk(view, extra):
        if c["id"] in seen or c["author"] in ignore:
            continue
        body = re.sub(r"\s+", " ", c["body"]).strip()
        act(f"say:{c['id']}", f"{c['author']} on {c['where']}: {body[:400]}")
    ok, why = gate_state
    if not ok:
        blockers.append(why)
        act(f"gate:{head}", why)
    if actions:
        return ACTION, [line for _, line in actions], [key for key, _ in actions]
    if not blockers:
        return READY, [f"ready to merge at {head[:10]} ({gate_state[1] or 'no gate'})"], []
    return None, blockers, []


# --- state between waits ---------------------------------------------------------------------

def state_path(root, repo, number):
    base = kitlib.git_common_path(root, "kit-pr-wait")
    if base is None:
        base = Path(root) / ".kit" / "pr-wait"
    return base / f"{repo.replace('/', '_')}_{number}.json"


def load_state(path):
    value, _ = kitlib.read_json(path)
    return value if isinstance(value, dict) else {}


def save_state(path, state):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        kitlib.write_text_atomic(path, json.dumps(state, indent=1) + "\n")
    except OSError:
        pass  # the next wait may wake once more for the same thing; never a reason to fail


def ids_of(view, extra):
    return [c["id"] for c in talk(view, extra)]


def own_replies(view, extra, me, since):
    """Comments by the gh user written since the previous wait ended: the agent's own answers."""
    if not me or not since:
        return []
    return [c["id"] for c in talk(view, extra) if c["author"] == me and c["at"] and c["at"] >= since]


# --- the wait --------------------------------------------------------------------------------

def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def iso_seconds(text):
    try:
        return calendar.timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return time.time()


def report(code, reasons, view, once=False):
    word = {READY: "READY", ACTION: "ACTION", CLOSED: "MERGED" if reasons == ["merged"] else "CLOSED",
            DEADLINE: "WAITING" if once else "DEADLINE", GAVE_UP: "GAVE UP", ERROR: "ERROR"}[code]
    print(f"PR_WAIT: {word} {view.get('url') or ''}".rstrip())
    for line in reasons:
        print(f"- {line}")
    print({READY: "Next: report the PR as ready to merge; if anything changes later, run this wait again.",
           ACTION: "Next: act on each line (answer a comment on GitHub, fix and push), then start this wait again.",
           CLOSED: "Next: nothing to follow; report it.",
           DEADLINE: "Next: nothing needs you yet." + ("" if once else " Start this wait again (the state carries over)."),
           GAVE_UP: "Next: stop waiting; report the PR's state and what it still waits on to the coordinator.",
           ERROR: "Next: fix what gh says (gh auth status), then start this wait again."}[code])


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    opts = {"--repo": None, "--deadline": "110m", "--give-up": "24h", "--interval": "30",
            "--max-interval": "300", "--gate": "auto", "--settle": "3m"}
    ignore, once, pr = [], False, None
    i = 0
    try:
        while i < len(argv):
            a = argv[i]
            if a in opts:
                opts[a] = argv[i + 1]
                i += 2
            elif a == "--ignore-author":
                ignore.append(argv[i + 1])
                i += 2
            elif a == "--once":
                once, i = True, i + 1
            elif pr is None and not a.startswith("-"):
                pr, i = a, i + 1
            else:
                raise ValueError(f"unknown argument {a!r}")
        if pr is None:
            raise ValueError("needs a PR number or URL")
        deadline, give_up = seconds(opts["--deadline"]), seconds(opts["--give-up"])
        interval, max_interval = seconds(opts["--interval"]), seconds(opts["--max-interval"])
        settle = seconds(opts["--settle"])
        if opts["--gate"] not in ("auto", "verify", "check", "none"):
            raise ValueError("--gate takes verify, check or none")
    except (IndexError, ValueError) as exc:
        print(f"pr_wait: {exc}", file=sys.stderr)
        return ERROR
    root = kitlib.project_root({"cwd": str(Path.cwd())})
    config = kitlib.load_config(root)[0] or {}
    started, fails, wait_s, shape_before = time.time(), 0, interval, None
    view, state, path, ready_since = {}, None, None, None
    while True:
        try:
            view = fetch(pr, opts["--repo"])
            fails = 0
        except (RuntimeError, ValueError) as exc:
            fails += 1
            if fails >= GH_FAILS or once:
                report(ERROR, [f"gh pr view failed {fails} time(s): {exc}"], view)
                return ERROR
            time.sleep(min(wait_s, max_interval))
            continue
        repo = opts["--repo"] or repo_of(view)
        number = view.get("number") or pr
        reviews = sorted(str(r.get("id")) for r in view.get("reviews") or [])
        if state is None:  # the first poll: what earlier waits reported, and this start
            path = state_path(root, repo, number)
            state = load_state(path)
            extra = inline_comments(repo, number) if reviews else []
            state.update(extra=extra, reviews_seen=reviews)
            if not state.get("first"):  # the first wait on this PR: what is there was seen when it opened
                state.update(first=now_iso(), seen=ids_of(view, extra), told=[])
            elif state.get("ended"):  # the agent's replies since the last wait are its own, not news
                mine = own_replies(view, extra, login(), state["ended"])
                state["seen"] = sorted(set(state.get("seen") or []) | set(mine))
        elif reviews != state.get("reviews_seen"):  # a new review: its line comments too
            state.update(extra=inline_comments(repo, number), reviews_seen=reviews)
        extra = state.get("extra") or []
        base = view.get("baseRefOid")
        if base and repo and base != state.get("base_checked"):
            state.update(base_checked=base, behind=behind_by(repo, base, view.get("headRefOid") or ""))
        gate_state = gate_on_head(root, config, view, opts["--gate"])
        not_run, state["billing"] = billing_blocked(repo, view, state.get("billing") or {})
        code, reasons, keys = evaluate(view, state, gate_state, state.get("behind"), extra, set(ignore), not_run)
        if code == READY and not once:  # ready, and still so after --settle: a bot's review comes first
            ready_since = ready_since or (time.time(), view.get("headRefOid"))
            if ready_since[1] != view.get("headRefOid"):
                ready_since = (time.time(), view.get("headRefOid"))
            if time.time() - ready_since[0] < settle:
                code, reasons = None, [f"ready, settling for {opts['--settle']}"]
        elif code is None:
            ready_since = None
        if code is None and time.time() - iso_seconds(state["first"]) >= give_up:
            code, reasons = GAVE_UP, [f"followed since {state['first']}; still waiting on: " + "; ".join(reasons)]
        elif code is None and (once or time.time() - started >= deadline):
            code, reasons = DEADLINE, ["still waiting on: " + "; ".join(reasons)]
        if code is not None:
            state["told"] = sorted(set(state.get("told") or []) | set(keys))
            state["seen"] = sorted(set(state.get("seen") or []) | {k[4:] for k in keys if k.startswith("say:")})
            state["ended"] = now_iso()
            if code == CLOSED:
                try:
                    path.unlink()  # nothing left to follow
                except OSError:
                    pass
            else:
                save_state(path, state)
            if not_run and code != CLOSED and gate_state[1] != NO_GATE:
                reasons = reasons + [BILLING_NOTE]
            report(code, reasons, view, once)
            return code
        shape = (view.get("headRefOid"), view.get("mergeable"), json.dumps(checks(view)), len(reviews))
        wait_s = interval if shape != shape_before else min(wait_s * 1.5, max_interval)  # slower while quiet
        shape_before = shape
        time.sleep(wait_s)

if __name__ == "__main__":
    sys.exit(main())
