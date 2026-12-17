#!/usr/bin/env python3
"""The coordinator's compaction and prompt cache: when it compacts, what it keeps, and the board's
dated notes.

PreCompact hook (stdin: the hook input; `trigger` is `auto` or `manual`), in a kit project's main
session only (a subagent, or a project without kit.json, gets nothing):

  1. moves the board's dated NOTE lines into DECISIONS.md beside it (`tidy_board`), so the board
     that session_start.py puts back after the compaction is the index, not a diary;
  2. on `auto`, while a hold is on (`items.py hold "<reason>"`: a merge, a deploy or a rebase in
     flight) or a board row is `landing`, blocks the compaction with exit 2, at most MAX_BLOCKS
     times per hold and never for a hold older than HOLD_MAX_MIN: the conversation goes on
     uncompacted and the next proactive compaction tries again. Claude Code fails the request
     when the compaction it blocks was a recovery from a context-limit error; Claude Code's own
     window ("auto", about 400K on a 1M-token model) leaves that limit far off, and the cap
     bounds the rest;
  3. otherwise prints SUMMARY (stdout on exit 0 is the summary's instructions, under 10,000
     characters): what the summary must keep word for word, the open items and their agents.

A `/compact` the owner types (`manual`) is never blocked.

Session start (session_start.py, an interactive start of the coordinator, not after a compaction):
`ensure_settings` writes, once, the lead's prompt-cache TTL into the main checkout's
.claude/settings.local.json (personal, kept out of git), only while no settings file and no
environment variable sets it already: what the owner chose wins.

  promptCacheTtl     "1h": a coordinator waits on threads for longer than five minutes, and a
                     five-minute cache is then written again in full at every notification. On a
                     subscription the main thread has one hour already; on an API key it costs
                     2x per write and pays off from the second read.
  autoCompactWindow  not set: Claude Code's own default ("auto") applies. Only an explicit
                     kit.json `lead.compactWindow` (a token count of 100000 or more) writes one.
                     A local `autoCompactWindow` of exactly OLD_WINDOW (the kit's old default)
                     is removed once, unless kit.json asks for that very value.

The lead's commands are in items.py: `hold "<reason>" | off | status`, and `tidy` (move the
board's NOTE lines now).

Standard library only."""

import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

OLD_WINDOW = 300000  # the kit's old default, removed once from settings.local.json
MIN_WINDOW = 100000  # Claude Code's own minimum for autoCompactWindow
CACHE_TTL = "1h"
HOLD_FILE = "hold"  # beside the board
HOLD_MAX_MIN = 30
MAX_BLOCKS = 3
SUMMARY_MAX = 9000  # Claude Code keeps under 10,000 characters of a hook's instructions
# A board line that is a dated note: `NOTE (27 Nov): ...`, `NOTE 2026-11-27: ...`, `- NOTE: ...`.
# Upper case and a colon, like the board's other headers, so an item row named `note-...` stays.
NOTE_LINE = re.compile(r"^\s*(?:[-*]\s*)?NOTE\b\s*(?:\(([^)]*)\)|(\d{4}-\d{2}-\d{2}))?\s*:\s*(.+)$")

SUMMARY = """Compaction instructions from the kit (this session coordinates the project with kit:lead):
- Keep word for word every decision, preference or answer the owner gave that is not yet written on the board or in {decisions}: quote it with its date. Drop nothing the owner said about an open item.
- Keep the NEEDS YOU questions, each open item's id, status, agent id, branch and PR, and what you were waiting for from each running thread.
- Keep what you were doing at this moment and the next step, exact names, paths, numbers and commands.
- Drop tool output already acted on, finished threads' reports (they are in the item folders) and the board's text (it is put back after the compaction).
- After the compaction: load the kit:lead skill again, write any decision above that is not on the board or in {decisions} at once, then go on."""


def lead_paths(root, config):
    board = kitlib.board_file(root, config)
    return board, board.parent / "DECISIONS.md", board.parent / HOLD_FILE


# --- the board's NOTE lines ------------------------------------------------------------------

def tidy_board(root, config, today=None):
    """Move the board's NOTE lines to DECISIONS.md (appended as `- <date>: <text>`), and rewrite
    the board without them. Returns how many moved; 0 when there is nothing or no board."""
    board, decisions, _ = lead_paths(root, config)
    try:
        text = board.read_text(encoding="utf-8")
    except OSError:
        return 0
    keep, moved = [], []
    for line in text.splitlines():
        m = NOTE_LINE.match(line)
        if m and line.count("|") < 4:  # never an item row
            moved.append(((m.group(1) or m.group(2) or "").strip(), m.group(3).strip()))
        else:
            keep.append(line)
    if not moved:
        return 0
    today = today or time.strftime("%Y-%m-%d")
    entries = "".join(f"- {date or today}: {body}\n" for date, body in moved)
    try:
        old = decisions.read_text(encoding="utf-8") if decisions.exists() else ""
        kitlib.write_text_atomic(decisions, old + ("" if not old or old.endswith("\n") else "\n") + entries)
        kitlib.write_text_atomic(board, "\n".join(keep) + ("\n" if text.endswith("\n") else ""))
    except OSError:
        return 0
    return len(moved)


# --- the hold --------------------------------------------------------------------------------

def hold_state(root, config, now=None):
    """(reason, age in minutes) of the hold, or None. A hold older than HOLD_MAX_MIN is stale and
    counts as off: a lead that forgot `hold off` must not keep its context from compacting."""
    _, _, hold = lead_paths(root, config)
    try:
        reason = hold.read_text(encoding="utf-8").strip() or "held"
        age = ((now or time.time()) - hold.stat().st_mtime) / 60
    except OSError:
        return None
    return (reason, age) if age <= HOLD_MAX_MIN else None


def set_hold(root, config, reason):
    _, _, hold = lead_paths(root, config)
    if reason is None:
        try:
            hold.unlink()
        except FileNotFoundError:
            pass
        return "kit: hold off; the next automatic compaction runs as usual."
    hold.parent.mkdir(parents=True, exist_ok=True)
    kitlib.write_text_atomic(hold, reason.strip() + "\n")
    return (f"kit: hold on ({reason.strip()}): automatic compactions wait, at most {MAX_BLOCKS} times and "
            f"{HOLD_MAX_MIN} minutes. Run `hold off` as soon as it has landed.")


def landing_rows(root, config):
    board, _, _ = lead_paths(root, config)
    try:
        lines = board.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [ln.split("|", 1)[0].strip() for ln in lines
            if ln.count("|") >= 4 and any(c.strip() == "landing" for c in ln.split("|"))]


def should_block(root, config, session_id, now=None):
    """The reason to block this automatic compaction, or "" to let it run. Counts the blocks per
    session and hold, so a hold that never ends lets the compaction through after MAX_BLOCKS."""
    hold = hold_state(root, config, now)
    landing = landing_rows(root, config)
    if not hold and not landing:
        kitlib.save_state(session_id, "compact-blocks", {})
        return ""
    key = hold[0] if hold else "landing " + ", ".join(landing)
    seen = kitlib.load_state(session_id, "compact-blocks")
    count = seen.get("count", 0) if seen.get("key") == key else 0
    if count >= MAX_BLOCKS:
        return ""
    kitlib.save_state(session_id, "compact-blocks", {"key": key, "count": count + 1})
    what = f"a hold is on ({hold[0]})" if hold else f"{', '.join(landing)} is landing"
    return (f"kit: automatic compaction postponed ({count + 1} of {MAX_BLOCKS}): {what}. Finish that step, "
            "write any owner decision still only in this chat to the board or DECISIONS.md, then run "
            "`I hold off` (items.py), or move the row on from `landing`.")


# --- the summary's instructions --------------------------------------------------------------

def open_items(root):
    try:
        import items
        rows = items.list_items(root)
    except Exception:
        return []
    out = []
    for row in rows:
        if row["status"] in ("done", ""):
            continue
        out.append(f"  {row['id']}: {row['status']}" + (f" ({row['note'][:120]})" if row.get("note") else ""))
    return out


def summary(root, config):
    _, decisions, _ = lead_paths(root, config)
    try:
        rel = decisions.relative_to(root).as_posix()
    except ValueError:
        rel = str(decisions)
    text = SUMMARY.format(decisions=rel)
    rows = open_items(root)
    if rows:
        text += "\nOpen items on disk (keep each one's agent id and what you were waiting for):\n" + "\n".join(rows)
    return text[:SUMMARY_MAX]


# --- the lead's settings ---------------------------------------------------------------------

def window_wanted(config):
    """The window kit.json asks for explicitly (`lead.compactWindow`, 100000 or more), else None:
    Claude Code's own default applies."""
    lead = config.get("lead") if isinstance(config, dict) else None
    value = lead.get("compactWindow") if isinstance(lead, dict) else None
    if isinstance(value, bool) or not isinstance(value, int) or value < MIN_WINDOW:
        return None
    return value


def has_window(settings):
    if not isinstance(settings, dict):
        return False
    if "autoCompactWindow" in settings:
        return True
    models = settings.get("modelSettings")
    return isinstance(models, dict) and any(isinstance(v, dict) and "autoCompactWindow" in v for v in models.values())


def settings_files(checkout):
    return [kitlib.user_settings(), Path(checkout) / ".claude" / "settings.json",
            Path(checkout) / kitlib.LOCAL_SETTINGS]


def ensure_settings(root, config):
    """One line when the kit changed the lead's settings, else "". Never overwrites a value; the
    one key it removes is the kit's old default window, OLD_WINDOW."""
    checkout = Path(kitlib.main_checkout(root) or root)
    path = checkout / kitlib.LOCAL_SETTINGS
    window = window_wanted(config)
    present = []
    drop = False
    for p in settings_files(checkout):
        settings = kitlib.read_json(p)[0] if p.exists() else None
        if p == path and window != OLD_WINDOW and isinstance(settings, dict) \
                and settings.get("autoCompactWindow") == OLD_WINDOW:
            drop = True
            settings = {k: v for k, v in settings.items() if k != "autoCompactWindow"}
        if settings is not None:
            present.append(settings)
    add = {}
    if window and not os.environ.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW") and not any(has_window(s) for s in present):
        add["autoCompactWindow"] = window
    if (not os.environ.get("CLAUDE_CODE_PROMPT_CACHE_TTL") and not os.environ.get("FORCE_PROMPT_CACHING_5M")
            and not any(isinstance(s, dict) and "promptCacheTtl" in s for s in present)):
        add["promptCacheTtl"] = CACHE_TTL
    if not add and not drop:
        return ""

    def change(settings):
        removing = drop and settings.get("autoCompactWindow") == OLD_WINDOW
        if removing:
            del settings["autoCompactWindow"]
        todo = {k: v for k, v in add.items() if k not in settings}
        if not todo and not removing:
            return False
        settings.update(todo)

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("{}\n", encoding="utf-8")
        result = kitlib.update_settings(path, change)
        kitlib.exclude_local_settings(checkout)
    except Exception:
        return ""  # a busy lock or a read-only folder: the next session start tries again
    if result != "written":
        return ""
    said = []
    if add:
        said.append("set the coordinator's " + ", ".join(f"{k} {v}" for k, v in add.items()))
    if drop:
        said.append(f"removed the kit's old autoCompactWindow {OLD_WINDOW}")
    return (f"kit: {' and '.join(said)} in {kitlib.LOCAL_SETTINGS}. It applies from the next session.")


# --- entry points ----------------------------------------------------------------------------

def pre_compact(data):
    root = kitlib.project_root(data)
    config, err = kitlib.load_config(root)
    if config is None and not data.get("agent_id"):
        try:  # an Orca bot's chat: no kit.json, but its owner's corrections count before they are compacted
            import lessons
            if lessons.bot_name(data.get("cwd") or root):
                import corrections
                corrections.capture(data)
        except Exception:
            pass
    if err or config is None or data.get("agent_id"):
        return 0
    orca = kitlib.orca_mode(config)
    if not orca:  # Orca mode: no board to tidy, no hold, no coordinator summary (the bot coordinates)
        tidy_board(root, config)
    try:
        import corrections
        corrections.capture(data)  # the coordinator's session can last days: count corrections now
    except Exception:
        pass
    if orca:
        return 0
    if data.get("trigger") == "auto":
        reason = should_block(root, config, data.get("session_id"))
        if reason:
            print(reason, file=sys.stderr)
            return 2
    print(summary(root, config))
    return 0


def main():
    try:
        return pre_compact(kitlib.read_input())
    except Exception as exc:  # never in the way of a compaction
        print(f"kit: compaction hook skipped: {exc}", file=sys.stderr)
        return 0


if __name__ == "__main__":
    sys.exit(main())
