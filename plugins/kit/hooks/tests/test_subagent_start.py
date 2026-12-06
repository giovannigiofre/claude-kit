#!/usr/bin/env python3
"""Self-check for subagent_start.py.

Run: python3 plugins/kit/hooks/tests/test_subagent_start.py   (exit 0 = all good)
"""

import atexit
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# run alone or through tests/run_all.py, the hooks' opt-in records (kitlib.latch_opt_in) go to a
# temp folder, never the user's config dir: running the test files alone once left 84 records there
if not os.environ.get("KIT_OPT_IN_DIR"):
    os.environ["KIT_OPT_IN_DIR"] = tempfile.mkdtemp(prefix="kit-opt-in-")
    atexit.register(shutil.rmtree, os.environ["KIT_OPT_IN_DIR"], True)

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "subagent_start.py"
sys.path.insert(0, str(SCRIPT.parent))
import subagent_start  # noqa: E402
import kitlib  # noqa: E402


def run(cwd, config_dir, agent="kit:implementer"):
    out = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, timeout=30,
                         input=json.dumps({"cwd": str(cwd), "agent_type": agent}),
                         env={**os.environ, "CLAUDE_CONFIG_DIR": str(config_dir)})
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"] if out.stdout.strip() else ""


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(os.path.realpath(tmp))
        repo, tree, config = tmp / "app", tmp / "app-t1", tmp / "config"
        repo.mkdir()
        for args in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                      "commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", "-C", str(repo), *args], check=True)
        subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-b", "t1", str(tree)], check=True)
        assert run(tree, config) == "", "no kit.json: nothing"
        (repo / ".claude").mkdir()
        (repo / ".claude" / "kit.json").write_text('{}')
        assert run(tree, config) == "", "no gate, no memory files: nothing, and no error"
        (repo / ".claude" / "kit.json").write_text('{"check": "true"}')
        gate_only = run(tree, config)
        assert gate_only.startswith(f"kit: in {repo} and its worktrees, run the project's gate with `python3 ") and "gate.py\" check`" in gate_only \
            and gate_only.count("\n") == 0, gate_only
        # proof goes where the gate's record goes, named in full: the main checkout's .kit/evidence
        assert f"in {repo}/.kit/evidence/<branch>/, and other proof goes in `.kit/evidence/<branch>/` of the worktree you work in" in gate_only, gate_only
        assert "/.kit/evidence/" in (repo / ".git" / "info" / "exclude").read_text().splitlines()
        assert not (repo / ".kit").exists(), "the line names the folder; the gate makes it"
        # with items on the board, a thread is told how to log without writing in .claude itself
        (repo / ".claude" / "lead" / "items").mkdir(parents=True)
        both = run(tree, config).splitlines()
        # a project not moved yet: the gate's record stays in .claude/, and the thread is not sent there
        assert f"in {repo}/.claude/evidence/<branch>/, which only the gate writes" in both[0], both[0]
        gate_only = both[0]
        assert len(both) == 2 and both[0] == gate_only and "items.py\" log <id> <status>" in both[1] \
            and f"any write inside {repo}/.claude" in both[1] and "put <id> <file>" in both[1], both
        # the kit's own words are bounded; the two paths are as long as where the kit and the project live
        words = both[1].replace(str(SCRIPT.parent / "items.py"), "").replace(str(repo), "")
        assert len(words) < 560, (len(words), both)
        (repo / ".claude" / "lead" / "items").rmdir()
        (repo / ".claude" / "lead").rmdir()
        (repo / ".claude" / "kit.json").write_text('{"check": "true", "verify": "make test"}')
        assert "gate.py\" verify` (kit.json `verify`: `make test`)" in run(tree, config), "verify wins over check"

        pitfalls = repo / ".claude" / "agent-memory" / "kit-verifier" / "MEMORY.md"
        pitfalls.parent.mkdir(parents=True)
        pitfalls.write_text("".join(f"- [Pitfall {i}](pitfall_{i}.md) — {'detail ' * 25}\n" for i in range(40))
                            + "- [Key](ref.md) — staging token: ghp_" + "a1B2" * 9 + "\n")
        memory = config / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(repo)) / "memory" / "MEMORY.md"
        memory.parent.mkdir(parents=True)
        memory.write_text("- [Lean tests](feedback_lean-tests.md) — one test per behaviour\n"
                          "- [Deploy notes](project_deploy.md) — not a preference\n")

        delivered = run(tree, config)
        assert "one test per behaviour" in delivered, "the hook imports the memories and delivers them"
        assert delivered.startswith(f"kit: in {repo} and"), "the gate line comes first"
        assert f"past sessions in {repo} (" in delivered, "the lessons name their repo too"
        text = subagent_start.lessons(tree, config)  # the fallback reading, from a worktree: the main checkout's
        assert len(text) <= subagent_start.MAX_CHARS, len(text)
        assert "- feedback_lean-tests.md: one test per behaviour" in text and "pitfall_39.md" in text, text
        assert "pitfall_0.md" not in text, "the oldest pitfalls are the ones cut"
        assert "project_deploy" not in text and "ghp_" not in text, "feedback lines only, no secrets"
        assert re.search(r"\(cut \d+ of 41 lines", text), "the cut is said"

        # the verifier's memory: one absolute folder in the main checkout, named from a worktree's
        # subfolder too, in a repo without kit.json, made and kept out of git; nothing at the cwd
        other, otree = tmp / "site", tmp / "site-wt"
        other.mkdir()
        for args in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                      "commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", "-C", str(other), *args], check=True)
        subprocess.run(["git", "-C", str(other), "worktree", "add", "-q", "-b", "w", str(otree)], check=True)
        (otree / "services" / "api").mkdir(parents=True)
        folder = other / ".kit" / "agent-memory" / "kit-verifier"  # a fresh project: the state goes to .kit
        for cwd in (otree / "services" / "api", otree, other):
            got = run(cwd, config, "kit:verifier")
            assert got.startswith(f"kit: your memory folder is {folder} (") and "is empty so far" in got, got
        assert folder.is_dir() and not (otree / ".claude").exists() and not (otree / "services" / "api" / ".claude").exists()
        assert not list(other.glob("MEMORY.md")) and not list(otree.rglob("MEMORY.md")), "nothing written at a cwd"
        status = subprocess.run(["git", "-C", str(other), "status", "--porcelain", "--untracked-files=all"],
                                capture_output=True, text=True).stdout
        assert status == "", f"the folder stays out of git: {status!r}"
        (folder / "MEMORY.md").write_text("".join(f"- [Trap {i}](trap_{i}.md) — {'detail ' * 25}\n" for i in range(60)))
        got = run(otree, config, "kit:verifier")
        assert "- trap_59.md: detail" in got and "trap_0.md" not in got and f"read {folder / 'MEMORY.md'})" in got, got
        assert len(got) < subagent_start.MEMORY_CHARS + 1000, len(got)
        assert run(otree, config) == "", "an implementer in a repo without kit.json still gets nothing"
        assert "kit: your memory folder is" not in run(tree, config), "nor in a repo with one"
        assert run(tmp, config, "kit:verifier") == "", "outside git: nothing"

        # a project the kit recorded, whose kit.json and state are gone: the guards only, so no memory
        # folder, no exclude line and no gate line (review round 2 of kit 2.0.1)
        gone = tmp / "gone"
        gone.mkdir()
        subprocess.run(["git", "-C", str(gone), "init", "-q"], check=True)
        (gone / ".claude").mkdir()
        (gone / ".claude" / "kit.json").write_text('{"check": "true"}')
        os.environ["KIT_TEMP_ROOTS"] = ""  # the repository lives in the temp dir; record it anyway
        try:
            assert "gate.py" in run(gone, config), "kit.json present: the gate line, and the record"
            (gone / ".claude" / "kit.json").unlink()
            assert kitlib.record_only(gone), "the record was written"
            exclude = (gone / ".git" / "info" / "exclude").read_text()
            assert run(gone, config, "kit:verifier") == "" and run(gone, config) == "", "record only: nothing"
            assert not (gone / ".kit").exists(), "no memory folder"
            assert (gone / ".git" / "info" / "exclude").read_text() == exclude, "no exclude line"
        finally:
            del os.environ["KIT_TEMP_ROOTS"]
        assert "memory:" not in (SCRIPT.parents[2] / "agents" / "verifier.md").read_text().split("---")[1], \
            "the verifier no longer asks Claude Code for a cwd-relative memory folder"
        # the designer: its absolute paths in every repo, then the implementer's gate and lessons
        designer = run(tree, config, "kit:designer").splitlines()
        kit = SCRIPT.parents[2]
        assert designer[0].startswith(f"kit:designer files: method {kit / 'designer'}; "), designer
        assert (kit / "designer" / "research.md").is_file() and str(kit / "agents" / "implementer.md") in designer[0]
        assert f"python3 -I {kit.parent / 'kit-ui' / 'skills/direction/scripts/refs.py'}" in designer[0], designer
        assert any("gate.py" in line for line in designer[1:]), "and the gate line an implementer gets"
        assert run(gone, config, "kit:designer").startswith("kit:designer files:"), "in a repo without kit.json too"
        cache = tmp / "cache" / "claude-kit"
        for ver in ("1.0.0", "1.1.0"):
            (cache / "kit-ui" / ver / "skills/direction/scripts").mkdir(parents=True)
            (cache / "kit-ui" / ver / "skills/direction/scripts/refs.py").write_text("")
        os.utime(cache / "kit-ui" / "1.0.0" / "skills/direction/scripts/refs.py", (1, 1))
        assert subagent_start.kit_ui_refs(cache / "kit" / "2.0.8") == \
            cache / "kit-ui" / "1.1.0" / "skills/direction/scripts/refs.py", "the newest cached kit-ui"
        assert "kit-ui not installed" in subagent_start.designer_line(tmp / "lonely" / "kit" / "1")
    print("subagent_start: all checks passed")


if __name__ == "__main__":
    main()
