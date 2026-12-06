#!/usr/bin/env python3
"""A night run of the coordinator: the owner leaves the board working until morning.

The owner says "lavora stanotte", "fino a domani mattina", "work along the night, recap at 8" almost
every night (30-day audit, 2026-12): the coordinator keeps starting the board's work while he
sleeps, stops starting new work when the plan's usage reaches his cap (90 % unless he names
another), and posts a recap in the morning. This script holds the state and the two checks a
model should not eyeball: the usage reading and the recap's facts.

    python3 night.py start [--recap HH:MM] [--usage-cap PCT]   begin (defaults 08:00 and 90)
    python3 night.py gate        exit 0: start more work (also when the usage cannot be read: it says so); exit 1: the cap is reached
    python3 night.py usage       the plan's usage now, in percent (the highest "Current ..." line)
    python3 night.py recap [--end]  what happened since the start: items by status, usage, why it stopped
    python3 night.py status      the night's state, or "no night run"

State: `<lead dir>/night.json` (the lead's folder, out of git like the board). `start` prints the
CronCreate line for the recap: a one-shot job in the coordinator's own session, which in an Orca chat
is the same Claude Code session, so the recap lands in that chat and its notification reaches the
phone. The usage comes from `claude -p /usage --output-format json`, which costs no tokens and takes
about 6 s; it is read again at most every USAGE_TTL seconds (KIT_USAGE_CMD replaces the command in
tests). Standard library only.
"""

import datetime
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import items  # noqa: E402
import kitlib  # noqa: E402

USAGE_TTL = 600
DEFAULT_CAP = 90
DEFAULT_RECAP = "08:00"
USAGE_LINE = re.compile(r"^Current (session|week \(all models\))[^:]*:\s*(\d+(?:\.\d+)?)%\s*used", re.M)


def state_file(root):
    return items.lead_dir(root) / "night.json"


def load(root):
    try:
        return json.loads(state_file(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save(root, state):
    path = state_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")


def read_usage():
    """The plan's usage in percent (the higher of the session and the weekly all-models line), or None."""
    cmd = os.environ.get("KIT_USAGE_CMD")
    argv = shlex.split(cmd) if cmd else ["claude", "-p", "/usage", "--output-format", "json"]
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        text = json.loads(out).get("result", "")
    except ValueError:
        text = out
    values = [float(m.group(2)) for m in USAGE_LINE.finditer(text or "")]
    return max(values) if values else None


def usage(root, state=None, fresh=False):
    """The usage, cached in the night's state for USAGE_TTL seconds."""
    if state and not fresh and time.time() - state.get("usage_at", 0) < USAGE_TTL:
        return state.get("usage")
    value = read_usage()
    if state is not None:
        state["usage"], state["usage_at"] = value, time.time()
        save(root, state)
    return value


def recap_time(hhmm, now=None):
    """The next local time at hh:mm after now, as a datetime."""
    now = now or datetime.datetime.now()
    h, m = (int(x) for x in hhmm.split(":"))
    at = now.replace(hour=h, minute=m, second=0, microsecond=0)
    return at if at > now else at + datetime.timedelta(days=1)


def start(root, recap="08:00", cap=DEFAULT_CAP):
    at = recap_time(recap)
    state = {"started": items.now(), "recap_at": at.strftime("%Y-%m-%d %H:%M"), "usage_cap": cap,
             "stopped": None}
    save(root, state)
    items.ensure_excluded(root)
    start_usage = usage(root, state, fresh=True)
    state["usage_start"] = start_usage
    save(root, state)
    seen = "unknown" if start_usage is None else f"{start_usage:g}%"
    return [f"night run on: usage {seen} now; new work stops at {cap:g}%; recap {state['recap_at']}",
            f'recap job: CronCreate cron "{at.minute} {at.hour} {at.day} {at.month} *" recurring false, '
            f'prompt "/kit:lead night recap"']


def gate(root):
    """(ok, line): whether the coordinator may start another piece of work tonight."""
    state = load(root)
    if not state or state.get("ended"):
        return True, "no night run: start as usual"
    if state.get("stopped"):
        return False, f"stop starting: {state['stopped']}"
    value = usage(root, state)
    cap = float(state.get("usage_cap", DEFAULT_CAP))
    if value is None:  # a night that stops on a failed reading leaves the owner nothing by morning
        return True, (f"ok, but the plan's usage could not be read (claude -p /usage): the {cap:g}% stop is not "
                      "enforced until a reading works; Claude Code's own limit still stops the threads")
    if value >= cap:
        state["stopped"] = f"usage {value:g}% reached the {cap:g}% cap at {items.now()}"
        save(root, state)
        return False, f"stop starting: {state['stopped']}; working threads go on"
    return True, f"ok: usage {value:g}% < {cap:g}%"


def events_since(root, since):
    """{item id: [(time, status, note), ...]} for LOG lines at or after `since`, open and archived items."""
    out = {}
    base = items.items_dir(root)
    folders = [p for p in base.glob("*") if p.is_dir() and p.name != "done"] + \
        [p for p in (base / "done").glob("*") if p.is_dir()]
    for folder in folders:
        try:
            lines = (folder / "LOG.md").read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            parts = [x.strip() for x in line[2:].split("|", 2)] if line.startswith("- ") else []
            if len(parts) >= 2 and parts[0] >= since and parts[1] != "cost":
                out.setdefault(folder.name, []).append((parts[0], parts[1], parts[2] if len(parts) > 2 else ""))
    return out


ORDER = ("done", "review", "needs-you", "working", "landing", "queued", "parked")


def recap(root, end=False):
    state = load(root)
    if not state:
        return ["no night run"]
    events = events_since(root, state["started"])
    groups = {}
    for item_id, rows in sorted(events.items()):
        last = rows[-1]
        status = last[1] if last[1] in ORDER else "other"
        groups.setdefault(status, []).append(f"{item_id}" + (f" ({last[2][:90]})" if last[2] else ""))
    now_usage = usage(root, state, fresh=True)
    pct = lambda v: "unknown" if v is None else f"{float(v):g}%"  # noqa: E731
    lines = [f"night {state['started']} -> {items.now()}: {len(events)} items moved; usage "
             f"{pct(state.get('usage_start'))} -> {pct(now_usage)} (cap {pct(state.get('usage_cap'))})"]
    if state.get("stopped"):
        lines.append(f"stopped starting new work: {state['stopped']}")
    for status in ORDER + ("other",):
        if groups.get(status):
            lines.append(f"{status}: " + "; ".join(groups[status]))
    if end:
        state["ended"] = items.now()
        save(root, state)
    return lines


def main(argv):
    root = kitlib.project_root({"cwd": str(Path.cwd())})
    cmd = argv[0] if argv else "status"
    rest = argv[1:]

    def opt(name, default):
        return rest[rest.index(name) + 1] if name in rest and rest.index(name) + 1 < len(rest) else default

    if cmd == "start":
        recap_at = opt("--recap", DEFAULT_RECAP)
        if not re.fullmatch(r"\d{1,2}:\d\d", recap_at):
            print("night: --recap takes HH:MM", file=sys.stderr)
            return 2
        print("\n".join(start(root, recap_at, float(opt("--usage-cap", DEFAULT_CAP)))))
        return 0
    if cmd == "gate":
        ok, line = gate(root)
        print(line)
        return 0 if ok else 1
    if cmd == "usage":
        value = read_usage()
        print("unknown" if value is None else f"{value:g}")
        return 0 if value is not None else 1
    if cmd == "recap":
        print("\n".join(recap(root, end="--end" in rest)))
        return 0
    if cmd == "status":
        state = load(root)
        print(json.dumps(state) if state else "no night run")
        return 0
    print(__doc__.strip().split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
