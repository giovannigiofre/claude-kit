#!/usr/bin/env python3
"""Self-check for compaction.py (PreCompact hook, the lead's settings) and items.py hold / tidy.

Run: python3 plugins/kit/hooks/tests/test_compaction.py   (exit 0 = all good)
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
for name in ("OMNIGENT_RUNNER_ID", "CLAUDE_CODE_REMOTE", "CLAUDE_CODE_BRIDGE_SESSION_ID", "KIT_HEADLESS",
             "CLAUDE_CODE_AUTO_COMPACT_WINDOW", "CLAUDE_CODE_PROMPT_CACHE_TTL", "FORCE_PROMPT_CACHING_5M",
             "CLAUDE_PROJECT_DIR"):
    os.environ.pop(name, None)
tempfile.tempdir = os.path.realpath(tempfile.gettempdir())

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
FAILS = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"\n     {detail}"))
    if not ok:
        FAILS.append(name)


def make_repo(tmp, name="repo", kit=None):
    repo = Path(tmp) / name
    (repo / ".claude").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".claude" / "kit.json").write_text(json.dumps(kit if kit is not None else {"check": "true"}))
    (repo / ".kit" / "lead").mkdir(parents=True)
    return repo


def hook(repo, home, payload, **env):
    out = subprocess.run([sys.executable, str(SCRIPTS / "compaction.py")],
                         input=json.dumps({"cwd": str(repo), "session_id": "s1", **payload}),
                         capture_output=True, text=True, timeout=30, cwd=str(repo),
                         env={**os.environ, "HOME": str(home), "CLAUDE_CONFIG_DIR": str(Path(home) / ".claude"),
                              "TMPDIR": str(Path(home) / "tmp"), **env})
    return out.returncode, out.stdout, out.stderr


def items(repo, home, *args):
    out = subprocess.run([sys.executable, str(SCRIPTS / "items.py"), *args], capture_output=True, text=True,
                         timeout=30, cwd=str(repo),
                         env={**os.environ, "HOME": str(home), "CLAUDE_CONFIG_DIR": str(Path(home) / ".claude")})
    return out.returncode, out.stdout + out.stderr


def session_start(repo, home, source="startup", **env):
    out = subprocess.run([sys.executable, str(SCRIPTS / "session_start.py")],
                         input=json.dumps({"cwd": str(repo), "source": source, "session_id": "s1"}),
                         capture_output=True, text=True, timeout=30,
                         env={**os.environ, "HOME": str(home), "CLAUDE_CONFIG_DIR": str(Path(home) / ".claude"),
                              "TMPDIR": str(Path(home) / "tmp"), **env})
    assert out.returncode == 0, out.stderr
    return out.stdout


def new_home(tmp, name="home", settings=None):
    home = Path(tmp) / name
    (home / ".claude").mkdir(parents=True)
    (home / "tmp").mkdir()
    (home / ".claude" / "kit.json").write_text(json.dumps({"machineSetup": "declined"}))
    if settings is not None:
        (home / ".claude" / "settings.json").write_text(json.dumps(settings))
    return home


BOARD = """SHIP: pr | MERGE: user | PARALLEL: 2 | BUDGET: none
RULES: reply in Italian
NEEDS YOU: a1: which plan
NOW (29 Nov): nothing running
NOTE (27 Nov): the owner wants staging first
NOTE 2026-11-28: Matteo reviews #12
- NOTE: no date here
note-sync | ship | sync notes | DONE WHEN tests pass | working | agent x | - | from lead
a1 | ship | NOTE: a row that says NOTE | DONE WHEN ok | review | agent y | #3 | from lead
"""


def main():
    os.environ["KIT_TEMP_ROOTS"] = ""
    with tempfile.TemporaryDirectory() as tmp:
        home = new_home(tmp)
        repo = make_repo(tmp)
        board = repo / ".kit" / "lead" / "board.md"
        decisions = repo / ".kit" / "lead" / "DECISIONS.md"
        board.write_text(BOARD)
        decisions.write_text("- 2026-11-01 (owner): older")

        # tidy: NOTE lines out, everything else in place
        code, out, err = hook(repo, home, {"trigger": "manual"})
        text = board.read_text()
        check("manual compaction is never blocked", code == 0, err)
        check("NOTE lines leave the board", "NOTE (27 Nov)" not in text and "NOTE 2026" not in text
              and "- NOTE: no date" not in text, text)
        check("item rows and NOW stay, even with note in the name", "note-sync |" in text and "a1 | ship | NOTE:" in text
              and "NOW (29 Nov)" in text and text.startswith("SHIP:"), text)
        dec = decisions.read_text()
        check("NOTE lines land in DECISIONS.md with their date", "- 2026-11-01 (owner): older\n- 27 Nov: the owner wants staging first\n"
              "- 2026-11-28: Matteo reviews #12\n" in dec and f"- {time.strftime('%Y-%m-%d')}: no date here" in dec, dec)
        check("the summary instructions are printed", "word for word" in out and ".kit/lead/DECISIONS.md" in out, out)
        code, _, _ = hook(repo, home, {"trigger": "manual"})
        check("a second tidy moves nothing more", decisions.read_text() == dec)

        # an open item shows in the summary
        code, msg = items(repo, home, "new", "login fix")
        _, out, _ = hook(repo, home, {"trigger": "auto"})
        check("open items are listed for the summary", "login-fix: queued" in out, out + msg)
        check("the summary stays under Claude Code's cap", len(out) < 10000)

        # hold: blocks auto at most three times, never manual
        code, msg = items(repo, home, "hold", "merging #3")
        check("hold on", code == 0 and "hold on" in msg, msg)
        results = [hook(repo, home, {"trigger": "auto"}) for _ in range(4)]
        check("auto compaction blocked while held, three times", [r[0] for r in results] == [2, 2, 2, 0],
              [r[:1] + r[2:] for r in results])
        check("the block says why and how to end it", "merging #3" in results[0][2] and "hold off" in results[0][2],
              results[0][2])
        check("manual is not blocked by a hold", hook(repo, home, {"trigger": "manual"})[0] == 0)
        check("hold status", "merging #3" in items(repo, home, "hold", "status")[1])
        hold = repo / ".kit" / "lead" / "hold"
        old = time.time() - 31 * 60
        os.utime(hold, (old, old))
        check("a stale hold no longer blocks", hook(repo, home, {"trigger": "auto"}, )[0] == 0)
        items(repo, home, "hold", "deploy")
        check("a new hold blocks again", hook(repo, home, {"trigger": "auto"})[0] == 2)
        code, msg = items(repo, home, "hold", "off")
        check("hold off", code == 0 and not hold.exists() and hook(repo, home, {"trigger": "auto"})[0] == 0, msg)

        # a landing row blocks like a hold
        board.write_text(BOARD.replace("| review |", "| landing |"))
        code, _, err = hook(repo, home, {"trigger": "auto", "session_id": "s2"})
        check("a landing row postpones the auto compaction", code == 2 and "a1 is landing" in err, err)

        # a subagent and a project without the kit get nothing
        code, out, err = hook(repo, home, {"trigger": "auto", "agent_id": "a9", "session_id": "s3"})
        check("a subagent's compaction is left alone", code == 0 and out == "" and err == "", out + err)
        plain = Path(tmp) / "plain"
        plain.mkdir()
        subprocess.run(["git", "init", "-q", str(plain)], check=True)
        code, out, _ = hook(plain, home, {"trigger": "auto"})
        check("no kit project: silent", code == 0 and out == "", out)

        # items.py tidy
        board.write_text(BOARD)
        code, msg = items(repo, home, "tidy")
        check("items.py tidy moves the NOTE lines", code == 0 and "moved 3" in msg and "NOTE (27" not in board.read_text(), msg)

        # session start writes the lead's cache TTL once, into settings.local.json, and no window
        local = repo / ".claude" / "settings.local.json"
        out = session_start(repo, home)
        written = json.loads(local.read_text()) if local.exists() else {}
        check("only the cache TTL is written: Claude Code's own window applies", written == {"promptCacheTtl": "1h"}
              and "promptCacheTtl 1h" in out and "autoCompactWindow" not in out, out)
        status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True).stdout
        check("settings.local.json stays out of git status", "settings.local.json" not in status, status)
        local.write_text(json.dumps({"autoCompactWindow": 500000}))
        out = session_start(repo, home)
        check("the owner's own window is never touched", json.loads(local.read_text())["autoCompactWindow"] == 500000
              and "promptCacheTtl" in json.loads(local.read_text()), local.read_text())

        # the kit's old default window (exactly 300000) is removed once, everything else stays
        local.write_text(json.dumps({"autoCompactWindow": 300000, "promptCacheTtl": "1h", "permissions": {"allow": ["x"]}}))
        out = session_start(repo, home)
        check("the old kit window 300000 is removed, other keys kept",
              json.loads(local.read_text()) == {"promptCacheTtl": "1h", "permissions": {"allow": ["x"]}}
              and "removed the kit's old autoCompactWindow 300000" in out, local.read_text() + out)
        out = session_start(repo, home)
        check("the cleanup runs once: nothing to say next time", "autoCompactWindow" not in out
              and json.loads(local.read_text()) == {"promptCacheTtl": "1h", "permissions": {"allow": ["x"]}}, out)
        local.unlink()
        session_start(repo, home, source="compact")
        check("not after a compaction", not local.exists())

        # a cache TTL set elsewhere, or by env: left alone
        home2 = new_home(tmp, "home2", {"modelSettings": {"claude-opus-5-5": {"autoCompactWindow": 400000}},
                                         "promptCacheTtl": "5m"})
        out = session_start(repo, home2)
        check("a TTL in user settings wins: nothing written", not local.exists() and out.count("kit: set") == 0, out)
        session_start(repo, home, CLAUDE_CODE_PROMPT_CACHE_TTL="5m")
        check("the env var wins", not local.exists(), local.read_text() if local.exists() else "")

        # an explicit lead.compactWindow is the opt-in
        repo3 = make_repo(tmp, "repo3", {"check": "true", "lead": {"compactWindow": 200000}})
        out = session_start(repo3, home)
        check("lead.compactWindow sets a window, and is a known key",
              json.loads((repo3 / ".claude" / "settings.local.json").read_text())["autoCompactWindow"] == 200000
              and "unknown key" not in out, out)
        local3 = repo3 / ".claude" / "settings.local.json"
        local3.write_text(json.dumps({"autoCompactWindow": 300000}))
        session_start(repo3, home)
        check("an explicit window replaces the old kit default in one go",
              json.loads(local3.read_text()) == {"autoCompactWindow": 200000, "promptCacheTtl": "1h"}, local3.read_text())
        repo5 = make_repo(tmp, "repo5", {"check": "true", "lead": {"compactWindow": 300000}})
        local5 = repo5 / ".claude" / "settings.local.json"
        local5.parent.mkdir(parents=True, exist_ok=True)
        local5.write_text(json.dumps({"autoCompactWindow": 300000}))
        session_start(repo5, home)
        check("kit.json asking for 300000 keeps it", json.loads(local5.read_text())["autoCompactWindow"] == 300000,
              local5.read_text())
        repo2 = make_repo(tmp, "repo2", {"check": "true", "lead": {"compactWindow": False}})
        session_start(repo2, home)
        check("lead.compactWindow false: no window, as by default",
              json.loads((repo2 / ".claude" / "settings.local.json").read_text()) == {"promptCacheTtl": "1h"})
        light = new_home(tmp, "light")
        (light / ".claude" / "kit.json").write_text(json.dumps({"machineSetup": "declined", "mode": "light"}))
        repo4 = make_repo(tmp, "repo4")
        session_start(repo4, light)
        check("light mode (no coordinator): nothing written", not (repo4 / ".claude" / "settings.local.json").exists())

    print(f"\n{'FAILED: ' + ', '.join(FAILS) if FAILS else 'all good'}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
