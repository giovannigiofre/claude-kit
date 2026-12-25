#!/usr/bin/env python3
"""orca/install.sh puts the kit's bot skills into each project bot, and only there.

A project bot is a folder in ~/.orca/bots with a bot.json whose name is an Orca project's folder
name; Studio and Growth never are, but Growth gets the show-owner skill. The install replaces only the kit's skill folder and leaves
SOUL.md, MEMORY.md, bot.json and the bot's other skills alone. Runs install.sh in a temp HOME with
a fake `orca` on PATH; no network, no tokens.

Run: python3 tests/test_orca_install.py
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "orca" / "install.sh"
BOT_SKILLS = ROOT / "orca" / "bot-skills"
SKILL = BOT_SKILLS / "project-lead" / "SKILL.md"
COLAB_SKILL = BOT_SKILLS / "colab-operator" / "SKILL.md"
SHOW_SKILL = BOT_SKILLS / "show-owner" / "SKILL.md"
EXPECTED_BOT_SKILLS = ("colab-operator", "project-lead", "show-owner")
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
    for name in EXPECTED_BOT_SKILLS:
        old = bots / "ciaohost" / "skills" / name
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
        check("profiles.json ->" in r.stdout, "dry-run lists profiles.json")
        for sc in sorted((ROOT / "orca" / "scripts").glob("*.sh")) + sorted((ROOT / "orca" / "scripts").glob("*.py")):
            check(f"script {sc.name} ->" in r.stdout, f"dry-run lists {sc.name}")
        ac_targets = re.findall(r"bot settings -> (\S+)", r.stdout)
        check(sorted(Path(x).parts[-3] for x in ac_targets) == ["antiriciclaggio", "ciaohost", "growth", "randombot", "studio"],
              f"dry-run lists bot settings for all bots with bot.json: {ac_targets}")
        for skill_name in EXPECTED_BOT_SKILLS:
            targets = re.findall(rf"bot skill {re.escape(skill_name)} -> (\S+)", r.stdout)
            want = ["antiriciclaggio", "ciaohost"] + (["growth"] if skill_name == "show-owner" else [])
            check(sorted(Path(x).parts[-3] for x in targets) == want,
                  f"dry-run names only the right bots for {skill_name}: {targets}")
        check(snapshot(tmp) == before, "dry-run writes nothing")


def test_install():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        home, bots, env = setup(tmp)
        untouched = {n: snapshot(bots / n) for n in ("studio", "growth", "randombot", "fiscometro")}
        r = run([], env)
        check(r.returncode == 0, f"install exits 0 ({r.stderr.strip()[-300:]})")
        state_dir = home / ".local" / "share" / "claude-kit"
        check((state_dir / "profiles.json").read_bytes() == (ROOT / "orca" / "profiles.json").read_bytes(),
              "install copies profiles.json to state dir")
        for sc in sorted((ROOT / "orca" / "scripts").glob("*.sh")) + sorted((ROOT / "orca" / "scripts").glob("*.py")):
            dst_sc = state_dir / "bin" / sc.name
            check(dst_sc.is_file() and dst_sc.read_bytes() == sc.read_bytes() and os.access(dst_sc, os.X_OK),
                  f"install copies executable {sc.name} to bin/")
        for n in ("ciaohost", "antiriciclaggio", "studio", "growth", "randombot"):
            st_file = bots / n / ".claude" / "settings.local.json"
            st = json.loads(st_file.read_text(encoding="utf-8")) if st_file.is_file() else {}
            check("autoCompactWindow" not in st and st.get("promptCacheTtl") == "1h"
                  and "disableClaudeAiConnectors" not in st and "enabledPlugins" not in st,
                  f"{n} gets bot-settings (cache TTL, no window) without connector/plugin restrictions")
            check((bots / n / "SOUL.md").read_text() == f"soul of {n}\n", f"{n} SOUL.md untouched")
            check((bots / n / "MEMORY.md").read_text() == f"memory of {n}\n", f"{n} MEMORY.md untouched")
            check((bots / n / "bot.json").read_text() == '{"name": "%s"}\n' % n, f"{n} bot.json untouched")
        for n in ("ciaohost", "antiriciclaggio"):
            for skill_name in EXPECTED_BOT_SKILLS:
                src = BOT_SKILLS / skill_name
                dst = bots / n / "skills" / skill_name
                check((dst / "SKILL.md").read_bytes() == (src / "SKILL.md").read_bytes(),
                      f"{n} gets the kit's {skill_name}")
                want_files = sorted(p.name for p in src.iterdir())
                check(sorted(p.name for p in dst.iterdir()) == want_files,
                      f"{n}'s {skill_name} folder holds only the kit's files")
        check((bots / "ciaohost" / "skills" / "own-skill" / "SKILL.md").read_text() == "the bot's own\n",
              "the bot's other skills untouched")
        for n in ("studio", "growth", "randombot"):
            cur = {k: v for k, v in snapshot(bots / n).items() if not k.startswith(".claude")}
            if n == "growth":
                for f in ("SKILL.md", "decision.html"):
                    check(cur.pop(f"skills/show-owner/{f}", None) == (SHOW_SKILL.parent / f).read_bytes(),
                          f"growth gets the kit's show-owner {f}")
                cur = {k: v for k, v in cur.items() if k not in ("skills", "skills/show-owner")}
            check(cur == untouched[n], f"{n} other skills and files untouched (not a project bot)")
        check(snapshot(bots / "fiscometro") == untouched["fiscometro"], "fiscometro untouched (no bot.json)")
        check("ciaohost" in r.stdout and "antiriciclaggio" in r.stdout, "the summary names the bots")
        again = snapshot(bots)
        r2 = run([], env)
        check(r2.returncode == 0 and snapshot(bots) == again, "a second install changes nothing")


def test_profiles_survive_update():
    """The owner's edited profiles.json stays; an untouched earlier copy is updated."""
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        home, _, env = setup(tmp)
        kit = tmp / "kit"  # a kit checkout of its own, so the shipped profiles can change
        shutil.copytree(ROOT / "orca", kit / "orca")
        git = ["git", "-C", str(kit), "-c", "user.name=t", "-c", "user.email=t", "-c", "commit.gpgsign=false",
               "-c", "core.hooksPath=/dev/null"]
        subprocess.run(["git", "init", "-q", str(kit)], env=env, check=True, timeout=60)

        def ship(text):
            (kit / "orca" / "profiles.json").write_text(text)
            subprocess.run([*git, "add", "-A"], env=env, check=True, timeout=60)
            subprocess.run([*git, "commit", "-qm", "profiles"], env=env, check=True, timeout=60)

        def install():
            r = subprocess.run(["sh", str(kit / "orca" / "install.sh")], env=env, capture_output=True,
                               text=True, timeout=60)
            check(r.returncode == 0, f"install exits 0 ({r.stderr.strip()[-300:]})")
            return r.stdout

        v1, v2, v3 = '{"v": 1}\n', '{"v": 2}\n', '{"v": 3}\n'
        mine = '{"v": "mine"}\n'
        state = home / ".local" / "share" / "claude-kit"
        dst, shipped = state / "profiles.json", state / "profiles.json.shipped"

        ship(v1)
        install()
        ship(v2)
        out = install()
        check(dst.read_text() == v2 and "kept your" not in out, "an untouched previous copy is updated")
        dst.write_text(mine)
        ship(v3)
        for n in ("first", "second"):
            out = install()
            check(dst.read_text() == mine and "kept your" in out, f"an edited copy stays, {n} run, and says so")

        shipped.unlink()  # an install made before .shipped existed
        dst.write_text(v1)
        out = install()
        check(dst.read_text() == v3 and "kept your" not in out, "no .shipped: an older kit copy is updated")
        shipped.unlink()
        dst.write_text(mine)
        for n in ("first", "second"):
            out = install()
            check(dst.read_text() == mine and "kept your" in out, f"no .shipped: an edited copy stays, {n} run")


def test_colab_operator_skill():
    text = COLAB_SKILL.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    check(m is not None, "colab-operator has YAML frontmatter")
    fields = {}
    if m:
        for line in m.group(1).splitlines():
            if re.match(r"^[A-Za-z][\w-]*:", line):
                k, _, v = line.partition(":")
                fields[k.strip()] = v.strip()
    desc = fields.get("description", "")
    check(fields.get("name") == "colab-operator", "colab-operator frontmatter name matches folder")
    check(0 < len(desc) <= 1024, f"colab-operator description fits listing ({len(desc)} chars)")
    check(desc[:1] in "\"'" or (": " not in desc and " #" not in desc),
          "colab-operator description parses as a plain YAML scalar")
    check(text.count("\n") <= 150, f"colab-operator SKILL.md stays short ({text.count(chr(10))} lines)")
    body_no_code = re.sub(r"```.*?```", "", text, flags=re.S)
    check(not re.search(r"\b(MUST|NEVER|CRITICAL|IMPORTANT|ALWAYS)\b", body_no_code),
          "colab-operator uses calm language (no shouted rules)")
    check(not re.search(r"/(?:Users|home)/([A-Za-z0-9._-]+)/", text),
          "colab-operator has no personal absolute paths")
    check("@" not in text, "colab-operator has no hardcoded email addresses")
    check(not re.search(r"[\u200b\u200c\u200d\u2060\ufeff\u202a-\u202e\u2066-\u2069]", text),
          "colab-operator has no hidden Unicode characters")
    for token in (
        "uv tool install google-colab-cli",
        "--auth=adc",
        "--disable-quota-project",
        "openid",
        "https://www.googleapis.com/auth/cloud-platform",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/colaboratory",
        "colab --auth=adc whoami",
        "colab --auth=adc usage",
        "colab --auth=adc run",
        "--config",
        "colab --auth=adc stop",
        "colab --auth=adc restart-kernel",
        "summary.ipynb",
        "colab auth",
        "colab drivemount",
        "colab repl",
    ):
        check(token in text, f"colab-operator documents {token}")
    check(not list((ROOT / "plugins").rglob("colab-operator")),
          "colab-operator lives only under orca/, not plugins/")


def test_skill_paths_resolve():
    text = SKILL.read_text()
    check("~/.local/share/claude-kit/main/plugins/kit/hooks/scripts/pr_wait.py" in text,
          "the skill names pr_wait.py by its path in the kit checkout")
    check((KIT / "hooks" / "scripts" / "pr_wait.py").is_file(), "pr_wait.py is where the skill says")
    check("~/.local/share/claude-kit/main/plugins/kit/skills/lead/briefs.md" in text and (KIT / "skills" / "lead" / "briefs.md").is_file(),
          "briefs.md is where the skill says")
    learn = (KIT / "skills" / "learn" / "SKILL.md").read_text()
    for verb in ("learned", "forget <id>", "undo <id>"):
        check(f"`{verb}`" in text and f"**{verb}" in learn, f"kit:learn has `{verb}`")


def test_show_owner_skill():
    text = SHOW_SKILL.read_text(encoding="utf-8")
    m = re.match(r"^---\nname: show-owner\ndescription: (.+)\n---\n", text)
    check(m is not None and len(m.group(1)) <= 1024 and ": " not in m.group(1),
          "show-owner frontmatter is a name and a plain one-line description")
    check(text.count("\n") <= 80, f"show-owner stays short ({text.count(chr(10))} lines)")
    check("makes a public link" in text and "only when the owner explicitly asks" in text,
          "show-owner says orca artifacts share is public and needs the owner's explicit ask")
    check("Never turn it on yourself" in text, "the Claude Artifacts switch stays the owner's")
    check("orca bot item set <n> --status needs-you" in text and "`not_armed`" in text,
          "a page that asks always has a question on its item, and says what an unarmed page does")
    page = (SHOW_SKILL.parent / "decision.html").read_text(encoding="utf-8")
    check('data-wakes="no"' in page and 'wakes === "yes" && comments' in page,
          "the template sends to Claude only once the wake is armed")
    option = "Ho risposto nella pagina"
    check(f"--option '{option}'" in text and f"«{option}»" in page, "the page and the item name the same button")
    path = "~/.local/share/claude-kit/main/orca/bot-skills/show-owner/SKILL.md"
    check(path in text, "the spec line for workers names the skill by its path in the kit checkout")
    check("`show-owner`" in SKILL.read_text(encoding="utf-8"), "project-lead points to show-owner")
    check(not list((ROOT / "plugins").rglob("show-owner")), "show-owner lives only under orca/")


if __name__ == "__main__":
    if shutil.which("git") is None:
        print("skip: no git")
        sys.exit(0)
    test_dry_run()
    test_install()
    test_profiles_survive_update()
    test_skill_paths_resolve()
    test_colab_operator_skill()
    test_show_owner_skill()
    print(f"\n{'FAILED: ' + str(len(FAILS)) if FAILS else 'all passed'}")
    sys.exit(1 if FAILS else 0)
