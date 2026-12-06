#!/usr/bin/env python3
"""The owner's corrections in a session, captured into the lesson ledger without anyone asking.

kit:learn was run 0 times in 30 days (2026-12 audit) although the owner corrects the work in
almost every long session ("d'ora in poi uso solo le API di Claude", "rifai perché lo stai facendo
nell'account Google sbagliato"): a skill that waits for the model to notice a correction never
fires. This runs at SessionEnd and before each compaction (the coordinator's session can last
days), reads the session's transcript, and counts each owner turn that corrects or sets a
standing rule as a lesson (lessons.capture, src "correction"):

  - a standing rule ("d'ora in poi", "from now on", "la prossima volta", "non farlo più") is
    active at once: threads and the coordinator get it from the next start;
  - any other correction ("te l'ho già detto", "è sbagliato", "not what I asked") is a candidate,
    active on its second sighting, merged and reworded by the distiller (distill.py), which
    SessionEnd runs once enough events wait.

At most MAX_PER_SESSION a session, each once per session; one news line tells the owner what was
noted and how to undo it, at the next session start or after the compaction. Owner turns only: the
kit's own notices, compaction summaries, pasted briefs and an Orca coordinator's dispatch are
skipped, and so are headless sessions (`claude -p`, the overnight runner). Text that looks like a
secret is refused by the ledger. No model call. Standard library only.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lessons  # noqa: E402

MAX_PER_SESSION = 5
MAX_QUOTE = 240
STANDING = re.compile(
    r"\b(d'ora in poi|d’ora in poi|da ora in poi|da adesso in poi|d'ora innanzi|la prossima volta|non farlo pi[uù]|"
    r"non fare pi[uù]|mai pi[uù]|ricordati (sempre|di)|ricorda che|tieni a mente|from now on|next time|never again|"
    r"always remember|don't ever|do not ever)\b", re.I)
CORRECTION = re.compile(
    r"(te l['’]ho gi[aà] detto|ti (avevo|ho) gi[aà] detto|ancora una volta|di nuovo lo stesso|stesso errore|"
    r"non [eè] quello che (ti )?ho chiesto|non va bene|[eè] sbagliat[oa]|hai sbagliato|hai inventato|non inventare|"
    r"(account|profilo|repo|branch|file|progetto|modello|cartella) sbagliat[oa]|perch[eé] hai\b|rifai perch[eé]|"
    r"i told you|i already said|that'?s wrong|not what i asked|you keep (doing|making|forgetting|ignoring|using)|"
    r"stop doing|why did you)", re.I)
NOISE = re.compile(r"^\s*(<|The kit plugin sent a message|This session is being continued|ROUTINE:|GOAL:|ITEM:|"
                   r"\[Image|You are working inside Orca|Background \(from)")
SENTENCE = re.compile(r"[^.!?\n]*(?:[.!?]+|\n|$)")


def owner_turns(path):
    """Text of each turn the person typed, in order. A session an Orca coordinator dispatched (its
    first turn is the worker preamble) has no owner turns."""
    turns = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"user"' not in line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("type") != "user" or row.get("isMeta") or row.get("isSidechain"):
                    continue
                content = (row.get("message") or {}).get("content")
                if isinstance(content, list):
                    content = "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
                if not isinstance(content, str) or not content.strip():
                    continue
                if not turns and "dispatched worker" in content:
                    return []
                turns.append(content)
    except OSError:
        return []
    return [t for t in turns if not NOISE.match(t)]


def quote(text, match):
    """The sentence the match is in, trimmed to MAX_QUOTE characters."""
    for m in SENTENCE.finditer(text):
        if m.start() <= match.start() < max(m.end(), m.start() + 1):
            s = " ".join(m.group(0).split())
            return s if len(s) <= MAX_QUOTE else s[:MAX_QUOTE - 3].rstrip() + "..."
    return " ".join(text[match.start():match.start() + MAX_QUOTE].split())


def find(path):
    """[(quote, standing)] for the session's corrections, at most MAX_PER_SESSION, standing rules first."""
    found, seen = [], set()
    for text in owner_turns(path):
        for pattern, standing in ((STANDING, True), (CORRECTION, False)):
            m = pattern.search(text)
            if m:
                q = quote(text, m)
                if q.lower() not in seen and len(q) >= 12:
                    seen.add(q.lower())
                    found.append((q, standing))
                break
    found.sort(key=lambda f: not f[1])
    return found[:MAX_PER_SESSION]


def capture(data):
    """From a SessionEnd or PreCompact hook input: count the corrections, queue one news line.
    Returns the lesson ids noted (new or counted again). Never raises."""
    try:
        if lessons.headless() or data.get("agent_id"):
            return []
        path, session = data.get("transcript_path"), str(data.get("session_id") or "")
        cwd = data.get("cwd") or "."
        if not path or not session:
            return []
        noted = []
        for text, standing in find(path):
            key = lessons.key_of(text, "correction")
            lesson = lessons.capture(cwd, "correction", key, f'The owner said: "{text}"', kind="preference",
                                     agents=("lead", "implementer"), once_per=session,
                                     activate_at=1 if standing else 2)
            if lesson:
                noted.append(lesson)
        info = lessons.repo(cwd)
        if noted and info:
            with lessons.change(info["slug"], log=False) as state:
                state["news"].append(f"noted {len(noted)} correction(s) from your messages as lessons "
                                     f"({', '.join(noted)}): /kit:learn list; undo: /kit:learn undo <id>")
        return noted
    except Exception:
        return []


if __name__ == "__main__":
    import kitlib  # noqa: E402
    print(json.dumps(capture(kitlib.read_input())))
