#!/usr/bin/env python3
"""Self-check for night.py: the usage reading, the start gate at the cap, the recap's facts.

Run: python3 plugins/kit/hooks/tests/test_night.py   (exit 0 = all good)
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

if not os.environ.get("KIT_OPT_IN_DIR"):
    os.environ["KIT_OPT_IN_DIR"] = tempfile.mkdtemp(prefix="kit-opt-in-")
    atexit.register(shutil.rmtree, os.environ["KIT_OPT_IN_DIR"], True)

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
FAILS = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f": {detail}"))
    if not cond:
        FAILS.append(name)


def usage_cmd(tmp, text):
    """A stand-in for `claude -p /usage --output-format json` printing `text` as the result."""
    f = Path(tmp) / "usage.json"
    f.write_text(json.dumps({"type": "result", "result": text}), encoding="utf-8")
    return f"cat {f}"


def run(repo, *args, usage=None):
    env = dict(os.environ)
    if usage is not None:
        env["KIT_USAGE_CMD"] = usage
    out = subprocess.run([sys.executable, str(SCRIPTS / "night.py"), *args], cwd=str(repo), env=env,
                         capture_output=True, text=True, timeout=60)
    return out.returncode, out.stdout.strip(), out.stderr.strip()


def items(repo, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / "items.py"), *args], cwd=str(repo), input="ITEM: x\n",
                          capture_output=True, text=True, timeout=60)


REAL = """You are currently using your subscription to power your Claude Code usage

Current session: 12% used · resets 11pm
Current week (all models): 58% used · resets Dec 10 at 3:59pm (Europe/Zurich)
Current week (Fable): 99% used · resets Dec 10 at 3:59pm (Europe/Zurich)

Last 24h · 8356 requests · 19 sessions
  95%  Review sessions active over many hours
"""


def main():
    tmp = tempfile.mkdtemp(prefix="kit-night-")
    atexit.register(shutil.rmtree, tmp, True)
    repo = Path(tmp) / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".claude").mkdir()
    (repo / ".claude" / "kit.json").write_text("{}", encoding="utf-8")

    # the reading: the highest of the session and the all-models weekly line; the Fable line and
    # the per-cause percentages below are not the plan's usage
    code, out, _ = run(repo, "usage", usage=usage_cmd(tmp, REAL))
    check("usage reads the session and weekly lines, not Fable or the causes", code == 0 and out == "58", out)
    code, out, _ = run(repo, "usage", usage="false")
    check("usage that cannot be read says so", code == 1 and out == "unknown", out)

    code, out, _ = run(repo, "gate", usage=usage_cmd(tmp, REAL))
    check("no night run: the gate lets work start", code == 0 and "no night run" in out, out)

    code, out, _ = run(repo, "start", usage=usage_cmd(tmp, REAL))
    check("start states the cap, the recap time and the one-shot recap job",
          code == 0 and "90%" in out and "08:00" in out and "recurring false" in out and '"0 8 ' in out, out)
    state = json.loads((repo / ".kit" / "lead" / "night.json").read_text(encoding="utf-8"))
    check("start records the usage at the start", state.get("usage_start") == 58, state)
    excluded = (repo / ".git" / "info" / "exclude").read_text(encoding="utf-8")
    check("the night's state stays out of git", ".kit/lead" in excluded, excluded)

    code, out, _ = run(repo, "gate", usage=usage_cmd(tmp, REAL))
    check("under the cap: start more work", code == 0 and out.startswith("ok"), out)

    # the cached reading is fresh for 10 minutes: expire it, then cross the cap
    state["usage_at"] = 0
    (repo / ".kit" / "lead" / "night.json").write_text(json.dumps(state), encoding="utf-8")
    over = usage_cmd(tmp, REAL.replace("58% used", "91% used"))
    code, out, _ = run(repo, "gate", usage=over)
    check("at the cap: stop starting, threads go on", code == 1 and "91%" in out and "go on" in out, out)
    code, out, _ = run(repo, "gate", usage=usage_cmd(tmp, REAL))
    check("once stopped, the night stays stopped", code == 1 and "stop starting" in out, out)

    # an unreadable usage does not end the night (the owner would wake to nothing), but it says so
    (repo / ".kit" / "lead" / "night.json").unlink()
    run(repo, "start", "--recap", "07:30", "--usage-cap", "80", usage="false")
    code, out, _ = run(repo, "gate", usage="false")
    check("usage unknown: work goes on, and the line says the cap is not enforced",
          code == 0 and "could not be read" in out and "80%" in out, out)

    # the recap: items that moved since the start, by their last status
    (repo / ".kit" / "lead" / "night.json").unlink()
    items(repo, "new", "before night", "--brief", "-")
    time.sleep(1.1)  # LOG times are to the second
    run(repo, "start", usage=usage_cmd(tmp, REAL))
    for name in ("login fix", "export csv", "flaky test"):
        items(repo, "new", name, "--brief", "-")
    items(repo, "log", "login-fix", "review", "PR #12 ready")
    items(repo, "log", "export-csv", "needs-you", "which delimiter?")
    items(repo, "log", "flaky-test", "working")
    code, out, _ = run(repo, "recap", "--end", usage=usage_cmd(tmp, REAL))
    check("recap groups the night's items by status",
          "review: login-fix (PR #12 ready)" in out and "needs-you: export-csv" in out
          and "working: flaky-test" in out, out)
    check("recap leaves out work from before the night", "before-night" not in out, out)
    check("recap states usage from start to now", "usage 58% -> 58% (cap 90%)" in out, out)
    code, out, _ = run(repo, "gate", usage=usage_cmd(tmp, REAL))
    check("after the recap the night is over", code == 0 and "no night run" in out, out)

    code, _, err = run(repo, "start", "--recap", "8am")
    check("a recap time that is not HH:MM is refused", code == 2 and "HH:MM" in err, err)

    print(f"\n{'FAILED: ' + ', '.join(FAILS) if FAILS else 'all night checks passed'}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
