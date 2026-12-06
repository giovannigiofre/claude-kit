#!/usr/bin/env python3
"""Self-check for corrections.py: the owner's corrections become lessons at SessionEnd and before
a compaction, with no one running /kit:learn. Synthetic transcripts only, in the owner's real
phrasings (Italian, dictated, and English), under a temporary CLAUDE_CONFIG_DIR.

Run: python3 plugins/kit/hooks/tests/test_corrections.py   (exit 0 = all good)
"""

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

if not os.environ.get("KIT_OPT_IN_DIR"):
    os.environ["KIT_OPT_IN_DIR"] = tempfile.mkdtemp(prefix="kit-opt-in-")
    atexit.register(shutil.rmtree, os.environ["KIT_OPT_IN_DIR"], True)

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
TMP = Path(os.path.realpath(tempfile.mkdtemp()))
atexit.register(shutil.rmtree, str(TMP), True)
os.environ["CLAUDE_CONFIG_DIR"] = str(TMP / "config")
os.environ["KIT_LEARN_MODEL"] = "0"
os.environ["TMPDIR"] = str(TMP / "tmp")
for name in ("CLAUDE_CODE_SESSION_ATTENDED", "KIT_HEADLESS"):
    os.environ.pop(name, None)
os.environ["CLAUDE_CODE_ENTRYPOINT"] = "cli"
(TMP / "tmp").mkdir()
sys.path.insert(0, str(SCRIPTS))
import corrections  # noqa: E402
import lessons  # noqa: E402

FAILS = []
GIT = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f": {detail}"))
    if not cond:
        FAILS.append(name)


def make_repo(name):
    repo = TMP / name
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), *GIT, "commit", "-q", "--allow-empty", "-m", "init"], check=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", f"git@example.com:acme/{name}.git"], check=True)
    (repo / ".claude").mkdir()
    (repo / ".claude" / "kit.json").write_text("{}")
    return repo


def transcript(path, turns):
    """A Claude Code transcript: each turn a user row (a str is typed text) between assistant rows."""
    with open(path, "w", encoding="utf-8") as fh:
        for t in turns:
            row = t if isinstance(t, dict) else {"type": "user", "message": {"role": "user", "content": t}}
            fh.write(json.dumps(row) + "\n")
            fh.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}}) + "\n")
    return str(path)


def hook(script, payload, **env):
    return subprocess.run([sys.executable, str(SCRIPTS / script)], input=json.dumps(payload), capture_output=True,
                          text=True, timeout=60, env={**os.environ, **env})


def rows(repo):
    info = lessons.repo(str(repo))
    return lessons.read_rows(lessons.file_of(info["slug"]))


OWNER = [
    "Lavora sulle issue aperte",
    "Comunque, per favore, d'ora in poi uso solo e soltanto le API di Claude, non di Open Router più",
    "Rifai perché lo stai facendo nell'account Google sbagliato.",
    "E poi questo problema che ha avuto perché ha inventato i colori, cioè non va bene questa cosa.",
    "Why don't we use the same system as the repo I told you?",
    # not corrections: plain requests, and text the owner did not type
    "Allora, rifai A, E e D, facendo il sito completamente",
    "Make sure you keep updated docs and issues",
    "The kit plugin sent a message:\nkit: thread x stopped. Don't do that again, it is wrong",
    "This session is being continued from a previous conversation. d'ora in poi usa sonnet",
    {"type": "user", "isMeta": True, "message": {"content": "from now on use pnpm"}},
    {"type": "user", "message": {"content": [{"type": "tool_result", "content": "that's wrong"}]}},
]


def main():
    repo = make_repo("shop")
    path = transcript(TMP / "s1.jsonl", OWNER)
    found = corrections.find(path)
    quotes = [q for q, _ in found]
    check("the owner's Italian and English corrections are found", len(found) == 4 and
          any("account Google sbagliato" in q for q in quotes) and any("inventato i colori" in q for q in quotes)
          and any("repo I told you" in q for q in quotes), quotes)
    check("a standing rule comes first and is marked standing", found and found[0][1] and "d'ora in poi" in found[0][0],
          found[:1])
    check("plain requests, kit notices, summaries, meta rows and tool results are not corrections",
          not any(w in " ".join(quotes) for w in ("rifai A", "keep updated", "kit plugin", "pnpm", "sonnet")), quotes)

    out = hook("session_end.py", {"session_id": "s1", "transcript_path": path, "cwd": str(repo)})
    check("SessionEnd runs quietly", out.returncode == 0 and not out.stdout.strip(), out.stdout + out.stderr)
    got = [r for r in rows(repo) if r.get("origin_src") == "correction"]
    standing = [r for r in got if "d'ora in poi" in r["text"]]
    check("each correction is a lesson for the coordinator and threads", len(got) == 4 and
          all(set(r["applies"]["agents"]) == {"lead", "implementer"} for r in got), got)
    check("a standing rule is active at once, a one-off correction waits as a candidate",
          standing and standing[0]["status"] == "active" and
          all(r["status"] == "candidate" for r in got if r not in standing), [(r["text"][:40], r["status"]) for r in got])
    news = lessons.take_news(str(repo))
    check("one news line tells the owner what was noted and how to undo it",
          len(news) == 1 and "noted 4 correction" in news[0] and "undo" in news[0], news)

    # PreCompact then SessionEnd on the same session: counted once
    hook("compaction.py", {"session_id": "s1", "transcript_path": path, "cwd": str(repo), "trigger": "auto"})
    hook("session_end.py", {"session_id": "s1", "transcript_path": path, "cwd": str(repo)})
    again = [r for r in rows(repo) if r.get("origin_src") == "correction"]
    check("the same session is counted once, whichever hook sees it first",
          all(int(r["seen"]) == 1 for r in again) and not lessons.take_news(str(repo)), [(r["id"], r["seen"]) for r in again])

    # the same correction in a later session: the candidate turns active
    path2 = transcript(TMP / "s2.jsonl", ["Rifai perché lo stai facendo nell'account Google sbagliato."])
    hook("session_end.py", {"session_id": "s2", "transcript_path": path2, "cwd": str(repo)})
    google = [r for r in rows(repo) if "account Google" in r.get("text", "")]
    check("a correction seen in a second session turns active", google and google[0]["status"] == "active"
          and int(google[0]["seen"]) == 2, google)

    # a headless run and an Orca worker have no owner typing
    repo2 = make_repo("api")
    hook("session_end.py", {"session_id": "h", "transcript_path": path, "cwd": str(repo2)},
         CLAUDE_CODE_ENTRYPOINT="sdk-cli")
    worker = transcript(TMP / "w.jsonl", ["You are working inside Orca, a multi-agent IDE. You are a dispatched worker.",
                                          "d'ora in poi usa pnpm"])
    hook("session_end.py", {"session_id": "w", "transcript_path": worker, "cwd": str(repo2)})
    info = lessons.repo(str(repo2))
    check("headless sessions and Orca workers capture nothing",
          not [r for r in lessons.read_rows(lessons.file_of(info["slug"])) if r.get("origin_src") == "correction"])

    print(f"\n{'FAILED: ' + ', '.join(FAILS) if FAILS else 'all correction checks passed'}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
