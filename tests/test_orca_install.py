#!/usr/bin/env python3
"""orca/install.sh puts the kit's bot skills into each project bot, and only there.

A project bot is a folder in ~/.orca/bots with a bot.json whose name is an Orca project's folder
name; Studio and Growth never are. The install replaces only the kit's skill folder and leaves
SOUL.md, MEMORY.md, bot.json and the bot's other skills alone. Runs install.sh in a temp HOME with
a fake `orca` on PATH; no network, no tokens.

Run: python3 tests/test_orca_install.py
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "orca" / "install.sh"
SKILL = ROOT / "orca" / "bot-skills" / "project-lead" / "SKILL.md"
KIT = ROOT / "plugins" / "kit"
FAILS = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAILS.append(what)


def snapshot(root):
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


def setup(tmp):
    home = tmp / "home"
    bots = home / ".orca" / "bots"
    repos = tmp / "repos"
    for name in ("ciaohost", "antiriciclaggio", "fiscometro"):
        (repos / name).mkdir(parents=True)
    (home / "Documents" / "studio").mkdir(parents=True)
    for name in ("ciaohost", "antiriciclaggio", "studio", "growth", "randombot"):
        (bots / name).mkdir(parents=True)
        (bots / name / "bot.json").write_text('{"name": "%s"}\n' % name)
        (bots / name / "SOUL.md").write_text("soul of %s\n" % name)
        (bots / name / "MEMORY.md").write_text("memory of %s\n" % name)
    (bots / "fiscometro").mkdir()  # a project's name but no bot.json: not a bot
    old = bots / "ciaohost" / "skills" / "project-lead"
    old.mkdir(parents=True)
    (old / "SKILL.md").write_text("old copy\n")
    (old / "stale.md").write_text("left over\n")
    (bots / "ciaohost" / "skills" / "own-skill").mkdir()
    (bots / "ciaohost" / "skills" / "own-skill" / "SKILL.md").write_text("the bot's own\n")
    (bots / "studio" / "skills" / "x").mkdir(parents=True)
    (bots / "studio" / "skills" / "x" / "SKILL.md").write_text("studio's\n")
    # the kit checkout already there, so the script does not add a worktree to a real repo
    (home / ".local" / "share" / "claude-kit" / "main" / ".git").mkdir(parents=True)
    fake = tmp / "bin"
    fake.mkdir()
    lines = [f"id{i}  {Path(p).name}  {p}" for i, p in enumerate(
        [str(home), str(repos / "ciaohost"), str(repos / "antiriciclaggio"), str(repos / "fiscometro"),
         str(home / "Documents" / "studio")])]
    (fake / "orca").write_text("#!/bin/sh\n[ \"$1 $2\" = 'repo list' ] || exit 1\ncat <<'EOF'\n%s\nEOF\n" % "\n".join(lines))
    (fake / "orca").chmod(0o755)
    env = {"HOME": str(home), "PATH": f"{fake}:/usr/bin:/bin:/usr/sbin:/sbin",
           "GIT_CEILING_DIRECTORIES": str(tmp), "LANG": "C"}
    return home, bots, env


def run(args, env):
    return subprocess.run(["sh", str(INSTALL), *args], env=env, capture_output=True, text=True, timeout=60)


def test_dry_run():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        home, bots, env = setup(tmp)
        before = snapshot(tmp)
        r = run(["--dry-run"], env)
        check(r.returncode == 0, f"dry-run exits 0 ({r.stderr.strip()})")
        targets = re.findall(r"bot skill project-lead -> (\S+)", r.stdout)
        check(sorted(Path(x).parts[-3] for x in targets) == ["antiriciclaggio", "ciaohost"],
              f"dry-run names only the project bots: {targets}")
        check(snapshot(tmp) == before, "dry-run writes nothing")


def test_install():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        home, bots, env = setup(tmp)
        untouched = {n: snapshot(bots / n) for n in ("studio", "growth", "randombot", "fiscometro")}
        r = run([], env)
        check(r.returncode == 0, f"install exits 0 ({r.stderr.strip()[-300:]})")
        for n in ("ciaohost", "antiriciclaggio"):
            dst = bots / n / "skills" / "project-lead"
            check((dst / "SKILL.md").read_bytes() == SKILL.read_bytes(), f"{n} gets the kit's project-lead")
            check(sorted(p.name for p in dst.iterdir()) == ["SKILL.md"], f"{n}'s skill folder holds only the kit's files")
            check((bots / n / "SOUL.md").read_text() == f"soul of {n}\n", f"{n} SOUL.md untouched")
            check((bots / n / "MEMORY.md").read_text() == f"memory of {n}\n", f"{n} MEMORY.md untouched")
            check((bots / n / "bot.json").read_text() == '{"name": "%s"}\n' % n, f"{n} bot.json untouched")
        check((bots / "ciaohost" / "skills" / "own-skill" / "SKILL.md").read_text() == "the bot's own\n",
              "the bot's other skills untouched")
        for n, snap in untouched.items():
            check(snapshot(bots / n) == snap, f"{n} untouched (not a project bot)")
        check("ciaohost" in r.stdout and "antiriciclaggio" in r.stdout, "the summary names the bots")
        again = snapshot(bots)
        r2 = run([], env)
        check(r2.returncode == 0 and snapshot(bots) == again, "a second install changes nothing")


def test_skill_paths_resolve():
    text = SKILL.read_text()
    check("~/.local/share/claude-kit/main/plugins/kit/hooks/scripts/pr_wait.py" in text,
          "the skill names pr_wait.py by its path in the kit checkout")
    check((KIT / "hooks" / "scripts" / "pr_wait.py").is_file(), "pr_wait.py is where the skill says")
    check("~/.local/share/claude-kit/main/plugins/kit/skills/lead/sonnet-checklist.md" in text
          and (KIT / "skills" / "lead" / "sonnet-checklist.md").is_file(),
          "the Sonnet checklist is where the skill says")
    check("`skills/lead/briefs.md`" in text and (KIT / "skills" / "lead" / "briefs.md").is_file(),
          "briefs.md is where the skill says")
    learn = (KIT / "skills" / "learn" / "SKILL.md").read_text()
    for verb in ("learned", "forget <id>", "undo <id>"):
        check(f"`{verb}`" in text and f"**{verb}" in learn, f"kit:learn has `{verb}`")


if __name__ == "__main__":
    if shutil.which("git") is None:
        print("skip: no git")
        sys.exit(0)
    test_dry_run()
    test_install()
    test_skill_paths_resolve()
    print(f"\n{'FAILED: ' + str(len(FAILS)) if FAILS else 'all passed'}")
    sys.exit(1 if FAILS else 0)
