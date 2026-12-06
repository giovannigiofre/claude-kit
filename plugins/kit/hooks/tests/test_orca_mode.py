#!/usr/bin/env python3
"""Self-check for Orca mode (kitlib.orca_mode): a project whose Orca bot coordinates
(kit.json `lead.coordinator` "orca") gets no kit:lead routing, board, items or overnight push in a
session Orca started, and keeps them in a terminal or cloud session; the gates stay.

Run: python3 plugins/kit/hooks/tests/test_orca_mode.py   (exit 0 = all good)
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
sys.path.insert(0, str(SCRIPTS))
import kitlib  # noqa: E402

# this test may itself run in Orca, Omnigent or a cloud session: start from a plain terminal
for name in (*kitlib.ORCA_ENV, "CLAUDE_CODE_ENTRYPOINT", "OMNIGENT_RUNNER_ID", "CLAUDE_CODE_REMOTE",
             "CLAUDE_CODE_BRIDGE_SESSION_ID", "KIT_HEADLESS"):
    os.environ.pop(name, None)
tempfile.tempdir = os.path.realpath(tempfile.gettempdir())

HOME = Path(tempfile.mkdtemp())
(HOME / ".claude").mkdir()
(HOME / ".claude" / "kit.json").write_text(json.dumps({"machineSetup": "declined"}))
atexit.register(shutil.rmtree, str(HOME), True)
ORCA = {"ORCA_AGENT_SESSION_ID": "353007c0-65d2-4054-ad4a-86431d0dae48"}  # what an Orca worker has


def hook(script, payload, cwd=None, **env):
    out = subprocess.run([sys.executable, str(SCRIPTS / script)], input=json.dumps(payload), capture_output=True, text=True, timeout=60, cwd=cwd,
                         env={**os.environ, "HOME": str(HOME), "CLAUDE_CONFIG_DIR": str(HOME / ".claude"), **env})
    return out.returncode, out.stdout + out.stderr


def items(repo, *args, **env):
    out = subprocess.run([sys.executable, str(SCRIPTS / "items.py"), *args], cwd=str(repo), input="DONE WHEN ok\n",
                         capture_output=True, text=True, timeout=60,
                         env={**os.environ, "HOME": str(HOME), "CLAUDE_CONFIG_DIR": str(HOME / ".claude"), **env})
    return out.returncode, out.stdout + out.stderr


def detection():
    orca = {"lead": {"coordinator": "orca"}}
    assert not kitlib.under_orca({}), "a terminal is not Orca"
    for name in kitlib.ORCA_ENV:
        assert kitlib.under_orca({name: "x"}), name
    assert kitlib.under_orca({"CLAUDE_CODE_ENTRYPOINT": "orca"})
    assert not kitlib.under_orca({"CLAUDE_CODE_ENTRYPOINT": "cli", "ORCA_ENVIRONMENT": ""}), "an empty variable is no sign"
    assert kitlib.orca_mode(orca, ORCA), "both: Orca mode"
    assert not kitlib.orca_mode(orca, {}), "the same project in a terminal or the cloud keeps the kit's coordinator"
    assert not kitlib.orca_mode({}, ORCA), "a project with no bot opened in Orca keeps it too"
    assert not kitlib.orca_mode({"lead": {"coordinator": "kit"}}, ORCA)
    assert kitlib.orca_mode({"lead": {"coordinator": " Orca "}}, ORCA), "case and spaces do not matter"
    assert not kitlib.orca_mode(None, ORCA) and not kitlib.orca_mode({"lead": "orca"}, ORCA), "a bad shape is not orca"
    print("ok  detection: Orca's variables and lead.coordinator, both needed")


def project(tmp, coordinator="orca"):
    repo = Path(tmp) / "repo"
    (repo / ".claude").mkdir(parents=True)
    (repo / ".kit" / "lead" / "items").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    lead = {"coordinator": coordinator} if coordinator else {}
    (repo / ".claude" / "kit.json").write_text(json.dumps({"check": "true", "verify": "true", "lead": lead}))
    (repo / ".kit" / "lead" / "board.md").write_text(
        "SHIP: pr\nNOTE (1 Dec): a dated note\nA1 | ship | login | DONE WHEN e2e | queued | agent - | - | -\n")
    return repo


def session_start():
    with tempfile.TemporaryDirectory() as tmp:
        repo = project(tmp)
        code, out = hook("session_start.py", {"cwd": str(repo), "source": "startup"}, **ORCA)
        assert code == 0, out
        assert "Orca mode" in out and "pr_wait.py" in out, out
        assert "kit:lead skill" not in out and "coordinates this project" not in out, "no routing line under Orca"
        assert "fast check" in out and "full verify" in out, "the gates are still announced"
        code, out = hook("session_start.py", {"cwd": str(repo), "source": "compact"}, **ORCA)
        assert "A1 | ship" not in out and "just compacted" not in out, "no board after a compaction in Orca mode"
        assert "Orca mode" in out, "the line comes back after a compaction"
        (HOME / ".claude" / "kit.json").write_text("{}")  # a machine not set up yet
        code, out = hook("session_start.py", {"cwd": str(repo), "source": "compact"}, **ORCA)
        assert "settings.json is missing the kit" not in out, "no setup offer after a compaction"
        code, out = hook("session_start.py", {"cwd": str(repo), "source": "startup"}, **ORCA)
        assert "settings.json is missing the kit" in out, "the offer at a start, as before"
        (HOME / ".claude" / "kit.json").write_text(json.dumps({"machineSetup": "declined"}))
        code, out = hook("session_start.py", {"cwd": str(repo), "source": "startup", "agent_id": "a1"}, **ORCA)
        assert "Orca mode" not in out and "kit:lead" not in out, "a subagent gets neither line"
        code, out = hook("session_start.py", {"cwd": str(repo), "source": "startup"}, CLAUDE_CODE_ENTRYPOINT="orca")
        assert "Orca mode" in out, "Claude Code's own entry point says Orca too"
        # outside Orca (a terminal, a cloud session): exactly as before
        code, out = hook("session_start.py", {"cwd": str(repo), "source": "startup"})
        assert "kit:lead skill" in out and "Orca mode" not in out, out
        code, out = hook("session_start.py", {"cwd": str(repo), "source": "compact"})
        assert "A1 | ship" in out, "the board after a compaction, outside Orca"
        # Orca, but a project with no bot: the kit's coordinator as before
        (repo / ".claude" / "kit.json").write_text(json.dumps({"check": "true"}))
        code, out = hook("session_start.py", {"cwd": str(repo), "source": "startup"}, **ORCA)
        assert "kit:lead skill" in out and "Orca mode" not in out, out
    print("ok  session start: the Orca line in place of kit:lead, no board; unchanged outside Orca")


def board_writes():
    with tempfile.TemporaryDirectory() as tmp:
        repo = project(tmp)
        board = (repo / ".kit" / "lead" / "board.md").read_text()
        code, out = items(repo, "new", "fix login", "--brief", "-", **ORCA)
        assert code == 2 and "Orca mode" in out, out
        code, out = items(repo, "tidy", **ORCA)
        assert code == 2, out
        assert (repo / ".kit" / "lead" / "board.md").read_text() == board, "the board is untouched"
        code, out = items(repo, "list", **ORCA)
        assert code == 0, "reading still works, for the bot moving the board over"
        code, _ = hook("compaction.py", {"cwd": str(repo), "trigger": "auto", "session_id": "s"}, **ORCA)
        assert code == 0 and (repo / ".kit" / "lead" / "board.md").read_text() == board, "no tidy, no block"
        code, out = items(repo, "new", "fix login", "--brief", "-")
        assert code == 0 and "fix-login" in out, "outside Orca the board works as before"
        import subagent_start
        old = dict(os.environ)
        try:
            os.environ.update(ORCA)
            assert subagent_start.item_line(str(repo)) == "", "no item logging line for a thread in Orca mode"
        finally:
            os.environ.clear()
            os.environ.update(old)
        assert "items.py" in subagent_start.item_line(str(repo)), "outside Orca the thread logs on its item"
    print("ok  board and items: refused in Orca mode, unchanged outside it")


def main():
    detection()
    session_start()
    board_writes()
    print("all Orca mode checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
