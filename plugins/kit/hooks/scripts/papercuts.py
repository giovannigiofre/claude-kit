#!/usr/bin/env python3
"""Kit papercuts: friction a thread hit with the kit itself, reported by the thread, kept for triage.

A kit:implementer or kit:verifier report may carry a FRICTION line: a kit hook, skill, agent rule
or script that blocked harmless work, misled it or cost it a detour, as what it tried, what it
expected, what it got and the fix it would make (idea from Uber Engineering's "papercuts", 2026).
SubagentStop (subagent_stop.py) files each one here. Papercuts are bug reports about the kit, not
lessons: no thread is ever given them. They are kept per machine, not per repo, because the fix
goes into claude-kit:

  <config dir>/kit-lessons/_papercuts.jsonl   one papercut per line

The same papercut again (same kit part, same wording) is counted once per report, not added. One
reported again after it was closed reopens it: the fix did not hold. Text that looks like a key or
token or an email address is refused; this machine's home becomes ~, the repo's own checkout is
made relative and any other absolute path becomes <path>. The rest stays local until someone takes
a papercut into a claude-kit change.

  python3 papercuts.py list [--all]        open papercuts (with --all, closed ones too), by kit part
  python3 papercuts.py close <id> [note]   the fix shipped (or it was not the kit's fault)
  python3 papercuts.py reopen <id>         take a close back
"""

import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402
import lessons  # noqa: E402

SLUG = "_papercuts"
MAX_PER_REPORT = 5
CAP = 500
REPORTS_KEPT = 50  # report ids kept per papercut, so a re-delivered report is not counted twice
# "FRICTION: x", "**Friction:** x", "## FRICTION:"; only markdown marks may come before the word, and
# the colon is required, so "friction.py: ..." or "Frictionless run" is not one. The items under it
# run to a blank line, a code fence, the next label or an unindented line that is not an item.
HEAD = re.compile(r"^[ \t>#_-]*FRICTION[ \t]*:[ \t]*(.*)$", re.M | re.I)
LABEL = re.compile(r"^\W*[A-Z][A-Z _/-]{2,}:")
FENCE = re.compile(r"(?:`{3,}|~{3,})")
ITEM = re.compile(r"^\s*(?:\d+[.)]|[-*])\s+(.*)")
NONE = re.compile(r"^\W*(?:none|n/?a|nothing|no friction)\b", re.I)
# "guard.py - tried ...": the kit part is what comes before the first " - " (or ": ")
PART = re.compile(r"^`?([^`;]{2,60}?)`?\s*(?:[-–—]|:)\s+(.+)$")


def path():
    return lessons.file_of(SLUG)


def parse(report, clean=None):
    """The friction items of a report, as (kit part, text), in the report's own case. `clean`
    rewrites each item before its part is split off (a home path would not fit the part's length);
    an item it returns None for is dropped."""
    found = []
    text = re.sub(r"\*{2,}", "", report or "")
    for head in HEAD.finditer(text):
        items = [[]]
        first = FENCE.split(head.group(1))[0]
        for line in [first] + text[head.end():].splitlines()[1:]:
            item = ITEM.match(line)
            if line is not first and (not line.strip() or LABEL.match(line) or FENCE.match(line.strip())
                                      or not (item or line[:1].isspace())):
                break
            if item:
                items.append([item.group(1)])
            else:
                items[-1].append(line)
        for words in items:
            entry = " ".join(" ".join(words).split())
            if not entry or NONE.match(entry):
                continue
            if clean and (entry := clean(entry)) is None:
                continue
            m = PART.match(entry)
            found.append((m.group(1).strip(), m.group(2)) if m else ("kit", entry))
    return found[:MAX_PER_REPORT]


def scrub(text, info):
    """`text` without this machine: home as ~, the checkout relative, other paths as <path>. None
    when it holds secret-shaped text or an email address."""
    text = lessons.clean_text(text)
    main = str(info.get("main") or "")
    if main:
        text = text.replace(main + "/", "").replace(main, ".")
    home = str(Path.home())
    text = text.replace(home + "/", "~/").replace(home, "~")
    if kitlib.looks_secret(text) or lessons.EMAIL.search(text):
        return None
    return lessons.ABS_PATH.sub("<path>", text)


def key_of(part, body):
    """The kit part (keeping `.` and `:`, as in guard.py or kit:go) plus the whole wording, numbers
    aside: two defects of one part stay two papercuts, the same report filed again is one."""
    words = " ".join(re.findall(r"[a-z]+", body.lower()))
    return "pc-" + re.sub(r"[^a-z0-9.:]+", "-", part.lower())[:30].strip("-") + "-" + \
        hashlib.sha1(words.encode()).hexdigest()[:12]


def reopen(row):
    row["status"] = "open"
    row.pop("closed", None)
    row.pop("note", None)


def capture(cwd, report, agent_type, once_per=""):
    """File the report's friction items. Returns the ids touched. Never raises."""
    try:
        info = lessons.repo(cwd) if HEAD.search(report or "") else None
        if not info:
            return []
        cuts = [(part, body, key_of(part, body)) for part, body in parse(report, lambda t: scrub(t, info))]
        touched = []
        with lessons.change(SLUG, log=False) as state:
            rows = state["rows"]
            by_key = {r.get("key"): r for r in rows}
            for part, body, key in cuts:
                row = by_key.get(key)
                if row and once_per and once_per in row.get("reports", []):
                    continue
                if row is None:
                    row = by_key[key] = {"id": lessons.next_id(rows, "P"), "key": key, "part": part, "body": body,
                                         "first": lessons.today(), "seen": 0, "status": "open", "repos": [],
                                         "agents": [], "reports": []}
                    rows.append(row)
                row["seen"] += 1
                row["last"] = lessons.today()
                for field, value in (("repos", info["slug"]), ("agents", agent_type)):
                    if value not in row[field]:
                        row[field].append(value)
                if once_per:
                    row["reports"] = (row["reports"] + [once_per])[-REPORTS_KEPT:]
                if row["status"] == "closed":  # reported again after its fix: the fix did not hold
                    reopen(row)
                    row["reopened"] = lessons.today()
                touched.append(row["id"])
            if len(rows) > CAP:  # the oldest closed ones go first, then the oldest open ones
                for r in sorted(rows, key=lambda r: (r["status"] != "closed", r.get("last", "")))[:len(rows) - CAP]:
                    rows.remove(r)
        return touched
    except Exception:
        return []


def text_of(row):
    return f"{row['part']} - {row['body']}"


def open_rows():
    return [r for r in lessons.read_rows(path()) if r.get("status") == "open"]


def summary():
    """One line for the lesson review, or None when nothing is open."""
    rows = open_rows()
    if not rows:
        return None
    top = max(rows, key=lambda r: (r.get("seen", 0), r.get("last", "")))
    return (f"kit papercuts: {len(rows)} open, most reported {top['id']} ({top['part']}, seen {top['seen']}) "
            f"- /kit:learn papercuts")


def listing(show_all=False):
    rows = lessons.read_rows(path()) if show_all else open_rows()
    if not rows:
        return ["no open kit papercuts"]
    groups = {}
    for r in rows:
        groups.setdefault(r["part"], []).append(r)
    out = []
    for part, group in sorted(groups.items(), key=lambda g: (-sum(r["seen"] for r in g[1]), g[0])):
        out.append(f"{part}:")
        for r in sorted(group, key=lambda r: (-r["seen"], r["id"])):
            flags = [f"seen {r['seen']}", f"{len(r['repos'])} repo(s)", f"last {r.get('last', '?')}"]
            if r.get("reopened") and r["status"] == "open":
                flags.append(f"reopened {r['reopened']}")
            if r["status"] == "closed":
                flags.append(f"closed {r.get('closed', '?')}" + (f": {r['note']}" if r.get("note") else ""))
            out.append(f"  {r['id']:>5} {text_of(r)}  ({', '.join(flags)})")
    return out


def set_status(pid, status, note=""):
    """Close or reopen papercut `pid`; the line to print, or None when there is no such papercut."""
    with lessons.change(SLUG, log=False) as state:
        row = next((r for r in state["rows"] if r.get("id") == pid), None)
        if row is None:
            return None
        if status == "open":
            reopen(row)
            return f"{pid} open"
        row["status"], row["closed"] = "closed", lessons.today()
        if note:
            row["note"] = lessons.clean_text(note)[:120]
    return f"{pid} closed (a new report of it reopens it)"


def main(argv):
    cmd, rest = (argv[0], argv[1:]) if argv else ("list", [])
    if cmd == "list":
        print("\n".join(listing("--all" in rest)))
    elif cmd in ("close", "reopen") and rest:
        done = set_status(rest[0], "closed" if cmd == "close" else "open", " ".join(rest[1:]))
        print(done or f"no papercut {rest[0]}")
        return 0 if done else 1
    else:
        print(__doc__.split("\n\n")[-1])
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
