#!/usr/bin/env python3
"""Stop and SessionEnd: a session Orca started (kitlib.under_orca) leaves one cost record in the
main checkout's <state>/costs/<session id>.json, so models.py sees Orca workers too. A kit thread's
cost goes on its item through subagent_stop.py; an Orca worker is a session of its own, with no
item and no SubagentStop, so before this its model, effort and dollars were recorded nowhere.

The record holds what subagent_stop.usage_of reads from the session's transcript (tokens, tool
calls, active minutes, the model most replies ran on, the last effort, list-price dollars), plus
`type` (the session's agent type when it runs one, else orca-worker, orca-bot or orca-session),
the Orca task id from the worker's preamble, the last PR its `gh pr create` opened, and `ended`
(epoch seconds). Each Stop rewrites it with the total so far, at most once per THROTTLE seconds,
and SessionEnd always: a worker that goes idle after worker_done and is closed later still has
its record from the Stop that ended its turn. A Stop right after a new `worker_done` is never
skipped: that is when the worker's row goes into the outcome ledger (outcomes.py), so no worker
depends on its bot remembering to record it.

Silent, and nothing outside Orca, in a subagent, or in a project that has not opted in
(kitlib.load_config). Standard library only.
"""

import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

THROTTLE = 120  # seconds between two Stop rewrites of the same record
TAIL = 512 * 1024  # bytes of the transcript searched for a new worker_done
TASK = re.compile(r"Your task ID is: (task_\w+)")
PULL = re.compile(r"github\.com/[\w.-]+/[\w.-]+/pull/(\d+)")


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(text_of(c.get("text") if c.get("type") == "text" else c.get("content"))
                         for c in content if isinstance(c, dict))
    return ""


def session_facts(path):
    """(task id, worker preamble seen, last PR a `gh pr create` printed) from the transcript."""
    task, worker, pr, creates = "", False, "", set()
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if "task ID" not in line and "gh pr create" not in line and "/pull/" not in line \
                        and "dispatched worker" not in line:
                    continue  # most lines: no JSON parse
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                message = row.get("message") if isinstance(row, dict) else None
                if not isinstance(message, dict):
                    continue
                content = message.get("content")
                if row.get("type") == "assistant" and isinstance(content, list):
                    for c in content:
                        if isinstance(c, dict) and c.get("type") == "tool_use" and \
                                "gh pr create" in str((c.get("input") or {}).get("command") or ""):
                            creates.add(c.get("id"))
                elif row.get("type") == "user":
                    if isinstance(content, list):
                        for c in content:
                            if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") in creates:
                                found = PULL.findall(text_of(c.get("content")))
                                pr = found[-1] if found else pr
                    said = text_of(content)
                    if not task and TASK.search(said):
                        task = TASK.search(said).group(1)
                    worker = worker or "dispatched worker" in said
    except OSError:
        pass
    return task, worker, pr


def kind(data, worker, environ=None):
    env = os.environ if environ is None else environ
    if data.get("agent_type"):
        return str(data["agent_type"])
    if env.get("ORCA_BOT_TOOLS_TOKEN"):
        return "orca-bot"
    return "orca-worker" if worker else "orca-session"


def done_since(path, since):
    """True when the end of the transcript holds a worker_done sent after `since` (epoch seconds)."""
    import outcomes
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - TAIL))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return False
    for line in lines:
        if "worker_done" in line:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and (outcomes.seconds(row.get("timestamp")) or 0) > since:
                return True
    return False


def record(root, data, environ=None, now=None):
    """Write the session's record, and a worker's rows in the outcome ledger; returns the record's
    path, or None when there is nothing to write."""
    now = time.time() if now is None else now
    session = re.sub(r"[^\w-]", "", str(data.get("session_id") or ""))
    transcript = data.get("transcript_path")
    if not session or not transcript:
        return None
    main = kitlib.main_checkout(str(root)) or Path(root)
    target = kitlib.state_dir(main) / "costs" / f"{session}.json"
    if data.get("hook_event_name") == "Stop":
        try:
            written = target.stat().st_mtime
            if now - written < THROTTLE and not done_since(transcript, written):
                return None
        except OSError:
            pass
    import subagent_stop
    use = subagent_stop.usage_of(transcript)
    if not use or not use.get("model"):
        return None
    task, worker, pr = session_facts(transcript)
    env = os.environ if environ is None else environ
    rec = {**use, "type": kind(data, worker, env), "session": session, "ended": round(now),
           **({"task": task} if task else {}), **({"pr": pr} if pr else {}),
           **({"orca_session": env["ORCA_AGENT_SESSION_ID"]} if env.get("ORCA_AGENT_SESSION_ID") else {})}
    kitlib.write_text_atomic(target, json.dumps(rec, sort_keys=True) + "\n")
    try:
        kitlib.exclude_dir(main, target.parent.relative_to(main).as_posix())
    except ValueError:
        pass
    if worker:
        try:
            import outcomes
            outcomes.file_worker(main, root, transcript, rec)
        except Exception:  # measurement only: never in the worker's way
            pass
    return target


def main():
    data = kitlib.read_input()
    if data.get("agent_id") or not kitlib.under_orca():
        return 0
    root = kitlib.project_root(data)
    config, _ = kitlib.load_config(root)
    if config is None:
        return 0
    try:
        record(root, data)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
