#!/usr/bin/env python3
"""The ledger of Orca workers' outcomes (~/.local/share/claude-kit/orca-outcomes.jsonl, override
with KIT_ORCA_OUTCOMES): one JSON row per `worker_done` a worker sends, written by the worker's own
Stop hook (worker_cost.py), plus the rows a bot adds by hand with orca/scripts/record_outcome.py.

The hook writes them because a bot forgets to. Until 2.4.8 the row was a step in the bot's
project-lead skill; on 23 December 2026 the summary of a compacted bot chat no longer named that
step, and a day of verdicts (15 coders and their verifiers) left no row.

A row: ts, repo (the main checkout), item, verdict, role, agent, model, effort, cost_usd, defect,
defect_key, round, commit, spec, source ("hook" or "manual"); the hook's also carry id, task and
session. Rows from before 2.4.8 have only the first eleven: read the others with .get().
  verdict   a verifier's pass, fail or cannot_verify, `unclear` when its message states none; any
            other worker's `done`, or `not_done` when it sent --outcome failed
  cost_usd  the list price of that worker's session up to that message: a session with several rows
            repeats its running total, so take the last row per session, never the sum
  round     how many commits a verifier had failed before this one, on the same item: 0 is the
            first try, 1 the first fix
  same_as   the id (a manual row's ts) of the row that says the same thing: count one of the two

This is measurement: nothing here blocks, stops or fails an agent, over money or anything else.
Standard library only.
"""

import hashlib
import json
import os
import re
import shlex
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

LEDGER = Path.home() / ".local" / "share" / "claude-kit" / "orca-outcomes.jsonl"
FIELDS = ("ts", "repo", "item", "verdict", "role", "agent", "model", "effort", "cost_usd", "defect",
          "defect_key", "round", "commit", "spec", "source")
TASK_MARK = "=== TASK ==="
DONE = re.compile(r"--type[ =]['\"]?worker_done\b")
WORD = r"""((?:'[^']*'|"(?:\\.|[^"\\])*"|\\.|[^\s'"\\;|&])+)"""  # one shell word, its quotes included
STATED = re.compile(r"\bVERDICT\b\W*(PASS|FAIL|CANNOT_VERIFY)\b", re.I)
BARE = re.compile(r"\b(PASS|FAIL|CANNOT_VERIFY)(?:E?[SD])?\b")
SHA = re.compile(r"\b(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b")
REVIEWED = re.compile(r"^\W*REVIEWED\b.*$", re.M)
OPENS = re.compile(r"\W*(?:VERDICT\W+)?(?:PASS|FAIL|CANNOT_VERIFY)\b")
TWIN_SECONDS = 48 * 3600


def ledger():
    env = os.environ.get("KIT_ORCA_OUTCOMES")
    return Path(env) if env else LEDGER


def read_rows(path=None):
    try:
        lines = Path(path or ledger()).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def append(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, separators=(",", ":")) + "\n")


def defect_key(text):
    clean = re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()
    slug = "-".join(clean.split()[:5])[:40] or "defect"
    return f"orca-{slug}-{hashlib.sha1(clean.encode('utf-8')).hexdigest()[:10]}"


def seconds(stamp):
    """Epoch seconds of a ledger or transcript time, else None."""
    try:
        when = datetime.fromisoformat(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", str(stamp)).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()


def run(cmd):
    """The command's stdout, or "" when it fails or takes over 5 seconds."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""
    return r.stdout if r.returncode == 0 else ""


def commit_of(repo, name):
    """The full id of a commit `repo` holds, else ""."""
    return run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}"]).strip() if name else ""


def is_ancestor(repo, old, new):
    try:
        return subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", old, new],
                              capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def same_repo(row, repo):
    """A bot's `--repo ciaohost` used to be stored as <its own folder>/ciaohost, which does not exist:
    such an old row counts for the repository of that name."""
    old = str(row.get("repo") or "")
    return old == str(repo) or (Path(old).name == Path(str(repo)).name and not Path(old).exists())


def row_id(row):
    return row.get("id") or row.get("ts")


def rounds(rows, repo, item, commit="", session="", ancestor=is_ancestor):
    """How many commits a verifier failed before this one: the FAIL rows on the same item whose
    commit this one comes after, and those of the same session (a rebase breaks the first link).
    Without a commit of its own, every FAIL on the item. One item can hold several pieces of work
    side by side, so another branch's FAIL is not counted."""
    failed, taken = set(), {r.get("same_as") for r in rows}
    for r in rows:
        if r.get("verdict") != "fail" or not same_repo(r, repo):
            continue
        old = r.get("commit") or ""
        if not old and (r.get("same_as") or row_id(r) in taken):
            continue  # its twin is counted
        mine = bool(session) and r.get("session") == session
        on_item = bool(item) and str(r.get("item") or "") == str(item)
        if commit and old == commit:
            continue
        if mine or (on_item and (not commit or (old and ancestor(repo, old, commit)))):
            failed.add(old or r.get("ts"))
    return len(failed)


def twin(rows, repo, item, verdict, source, when, commit=""):
    """The latest row from `source` that records the same verdict on the same item (or commit)
    within two days, and that no other row points to."""
    taken = {r.get("same_as") for r in rows}
    for r in reversed(rows):
        at = seconds(r.get("ts"))
        if (r.get("source") or "manual") != source or r.get("verdict") != verdict or r.get("same_as") or not same_repo(r, repo) \
                or at is None or abs(when - at) > TWIN_SECONDS or row_id(r) in taken:
            continue
        old = r.get("commit") or ""
        if commit and old:
            if old.startswith(commit) or commit.startswith(old):
                return r
        elif item and str(r.get("item") or "") == str(item):
            return r
    return None


# ---- what a worker's transcript says ----

def option(text, name):
    m = re.search(rf"--{name}[ =]{WORD}", text)
    if not m:
        return ""
    try:
        return " ".join(shlex.split(m.group(1)))
    except ValueError:
        return m.group(1).strip("'\"")


def body_of(send, cwd):
    """The message body: inline, or the file it was sent from while that file exists."""
    body, name = option(send, "body"), option(send, "body-file")
    if not name:
        m = re.fullmatch(r"\$\((?:cat\s+|<\s*)([^\s|;&)]+)\)", body)
        name = m.group(1) if m else ""
    if not name or "$" in name:
        return "" if name else body
    try:
        path = Path(cwd or ".") / Path(name).expanduser()
        return path.read_text(encoding="utf-8", errors="replace")[:100_000] if path.is_file() else ""
    except OSError:
        return ""


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(str(c.get("text") or "") for c in content or [] if isinstance(c, dict) and c.get("type") == "text")


def worker_dones(transcript):
    """(brief, [each worker_done the session sent, in order]). A send that failed is left out."""
    brief, sent, failed = "", [], set()
    try:
        fh = open(transcript, encoding="utf-8", errors="replace")
    except OSError:
        return "", []
    with fh:
        ids = set()
        for line in fh:
            if brief and "worker_done" not in line and not any(i in line for i in ids):
                continue  # most lines: no JSON parse
            try:
                row = json.loads(line)
            except ValueError:
                continue
            message = row.get("message") if isinstance(row, dict) else None
            if not isinstance(message, dict):
                continue
            content = message.get("content")
            if row.get("type") == "user":
                said = text_of(content)
                if not brief and TASK_MARK in said:
                    brief = said.split(TASK_MARK, 1)[1].strip()
                for c in content if isinstance(content, list) else []:
                    if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") in ids and c.get("is_error"):
                        failed.add(c["tool_use_id"])
            elif row.get("type") == "assistant" and isinstance(content, list):
                for c in content:
                    if not isinstance(c, dict) or c.get("type") != "tool_use" or c.get("id") in ids:
                        continue
                    command = str((c.get("input") or {}).get("command") or "")
                    for m in reversed(list(DONE.finditer(command))):
                        start = command.rfind("orchestration send", 0, m.start())
                        if start < 0:
                            continue  # the words in a note or a test, not a send
                        send = command[start:]
                        ids.add(c.get("id"))
                        sent.append({"id": c.get("id"), "ts": row.get("timestamp"), "subject": option(send, "subject"),
                                     "body": body_of(send, row.get("cwd")), "task": option(send, "task-id"),
                                     "failed": option(send, "outcome") == "failed"})
                        break
    return brief, [s for s in sent if s["id"] not in failed]


def verdict_of(subject, body):
    """What a verifier's message says: its VERDICT line, else the subject's own word (one FAIL among
    several readings is a FAIL), else the word the body opens with."""
    m = STATED.search(subject) or STATED.search(body)
    if m:
        return m.group(1).lower()
    words = BARE.findall(subject) or BARE.findall(body[:200])[:1]
    for v in ("FAIL", "CANNOT_VERIFY", "PASS"):
        if v in words:
            return v.lower()
    return "unclear"


def named_commit(subject, body, repo):
    """The commit a message is about, among those `repo` holds: the subject's, else the REVIEWED
    line's, else the end of a range it read (`a..b` is about b), else the first one named."""
    reviewed = REVIEWED.search(body)
    for text in (subject, reviewed.group(0) if reviewed else "", *re.findall(r"\.\.\.?([0-9a-f]{7,40})\b", body)[:2], body):
        for name in SHA.findall(text)[:4]:
            found = commit_of(repo, name)
            if found:
                return found
    return ""


def spec_path(brief, folders):
    """The spec file this worker was started from: the one whose text is the brief."""
    key = lambda s: " ".join(s.split())[:400]
    want = key(brief)
    if not want:
        return ""
    for folder in folders:
        for p in sorted(Path(folder).rglob("*.md")) if Path(folder).is_dir() else []:
            try:
                with p.open(encoding="utf-8", errors="replace") as fh:
                    if key(fh.read(4000)) == want:
                        return str(p)
            except OSError:
                continue
    return ""


def item_of(task):
    """The number of the Orca item the task was started for, asked to the local Orca, else ""."""
    orca = os.environ.get("ORCA_CLI_COMMAND") or "orca"
    m = re.search(r'"origin_ref":\s*"bot-item:([\w-]+)"',
                  run([orca, "orchestration", "dispatch-show", "--task", task, "--full", "--json"])) if task else None
    if not m:
        return ""
    try:
        return str(json.loads(run([orca, "bot", "item", "show", m.group(1), "--json"]))["result"]["item"]["number"])
    except (ValueError, KeyError, TypeError):
        return ""


def worker_rows(main, cwd, transcript, facts, rows, find_item=item_of):
    """The ledger rows this session's worker_done messages are due and `rows` does not hold yet.
    `facts` is the session's cost record (worker_cost.py)."""
    import subagent_stop
    session = facts["session"]
    known = {r.get("id") for r in rows}
    brief, dones = worker_dones(transcript)
    due = [(n, d) for n, d in enumerate(dones) if f"{session[:8]}-{d['id']}" not in known]
    if not due:
        return []
    verifier = str(facts.get("type") or "").endswith("verifier") or "agents/verifier.md" in brief
    spec = spec_path(brief, [Path(main) / ".kit" / "specs", Path(cwd) / ".kit" / "specs"])
    rows, new, items = list(rows), [], {}
    for n, d in due:
        last = n == len(dones) - 1
        task = d["task"] or facts.get("task") or ""
        if task not in items:
            items[task] = find_item(task)
        head = commit_of(cwd, "HEAD") if last else ""
        judges = verifier or bool(OPENS.match(d["subject"]))  # a reader whose brief does not name verifier.md
        named = named_commit(d["subject"], d["body"], cwd) if judges or not head else ""
        commit = named or head
        verdict = verdict_of(d["subject"], d["body"]) if judges else "not_done" if d["failed"] else "done"
        defect = " ".join(f"{d['subject']}. {d['body']}".split())[:500] if verdict == "fail" else None
        use = facts if last else subagent_stop.usage_of(transcript, until=d["ts"]) or {}
        when = seconds(d["ts"]) or time.time()
        row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(when)), "repo": str(main), "item": items[task],
               "verdict": verdict, "role": "verifier" if judges else "worker", "agent": "claude",
               "model": facts.get("model") or "", "effort": facts.get("effort") or "", "cost_usd": use.get("usd"),
               "defect": defect, "defect_key": defect_key(defect) if defect else None,
               "round": rounds(rows, main, items[task], commit, session), "commit": commit, "spec": spec,
               "source": "hook", "id": f"{session[:8]}-{d['id']}", "task": task, "session": session}
        by_hand = twin(rows, main, items[task], verdict, "manual", when, commit)
        if by_hand and judges and (seconds(by_hand["ts"]) or 0) >= when:  # the bot was faster than this hook
            row["same_as"] = row_id(by_hand)
        rows.append(row)
        new.append(row)
    return new


def file_worker(main, cwd, transcript, facts):
    """Append the session's missing rows. Only where the kit's Orca part is installed (the ledger's
    folder exists)."""
    path = ledger()
    if not path.parent.is_dir():
        return []
    new = worker_rows(main, cwd, transcript, facts, read_rows(path))
    for row in new:
        append(path, row)
    return new
