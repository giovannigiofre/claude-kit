#!/usr/bin/env python3
"""Self-check for `items.py lint`: a brief carries only lines that apply to its work (kit 2.4.1).

The briefs that prompted it (a project lead, 8 December 2026, kit 2.4.0) pasted the Sonnet
checklist from a line range of briefs.md, so each ended with a cut-off piece of the next section,
kept edge inputs that did not fit the work, and had no SCOPE/OUT line.

Run: python3 plugins/kit/hooks/tests/test_brief_lint.py   (exit 0 = all good)
"""

import atexit
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# the hooks' opt-in records go to a temp folder, never the user's config dir (as test_items.py)
if not os.environ.get("KIT_OPT_IN_DIR"):
    os.environ["KIT_OPT_IN_DIR"] = tempfile.mkdtemp(prefix="kit-opt-in-")
    atexit.register(shutil.rmtree, os.environ["KIT_OPT_IN_DIR"], True)

for name in ("OMNIGENT_RUNNER_ID", "CLAUDE_CODE_REMOTE", "CLAUDE_CODE_BRIDGE_SESSION_ID", "KIT_HEADLESS"):
    os.environ.pop(name, None)

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
KIT = SCRIPTS.parent.parent
REPO = KIT.parent.parent
sys.path.insert(0, str(SCRIPTS))
import items  # noqa: E402

POINTER = ("Answer the Sonnet checklist at ~/.local/share/claude-kit/main/plugins/kit/skills/lead/"
           "sonnet-checklist.md in CHECKS; mark lines that do not apply n/a with a word why.")

CLEAN = f"""GOAL: make the test gate run the e2e suite on every PR.
OUTCOME: main stays green. Under OPEN, list what else stands between this and the OUTCOME.
DONE WHEN: `npm run gate` exits 0 at the head and fails first on a broken e2e test.
SCOPE: scripts/gate.sh and its test | OUT: the e2e tests themselves
SHIP: pr+fix
EXPECT: 40
{POINTER}
"""

# The tail of a real 8-December brief: the checklist pasted by line range, cut off mid-sentence.
PASTED = """GOAL: make the test gate run the e2e suite on every PR.
DONE WHEN: `npm run gate` exits 0.
SHIP: pr+fix

Sonnet checklist:
  1. Each requirement of the brief, quoted, beside the evidence that meets it word for word
     ("same as production", "pinned", "into .local/", "scored like X"); a near miss is `partial`.
  2. Each new function tested on edge inputs: a second match, not only the first; overlapping
     ranges; an impossible date (2027-02-29); a number with a thousands separator; empty and zero.
- **A new database migration:** an upgrade test that starts from the previous schema, with rows
  in it, and runs the migration; the PR says how to roll back or roll forward if it fails in
"""


def main():
    failed = 0

    def check(ok, msg):
        nonlocal failed
        if not ok:
            failed += 1
            print(f"FAIL: {msg}")

    check(items.brief_problems(CLEAN) == [], f"a clean brief passes: {items.brief_problems(CLEAN)}")

    problems = items.brief_problems(PASTED)
    text = "\n".join(problems)
    check("Sonnet checklist" in text, f"the pasted checklist is named: {problems}")
    check("cut off" in text, f"the cut-off last line is named: {problems}")
    check("SCOPE" in text, f"the missing SCOPE/OUT is named: {problems}")

    # each fault alone fails the brief
    one = CLEAN.replace(POINTER, "2. Each new function tested on edge inputs that fit the code (e.g. a second\n"
                                 "match, not only the first; empty and zero).")
    check(any("Sonnet checklist" in p for p in items.brief_problems(one)), "one pasted checklist line fails")
    cut = CLEAN + "- **A new database migration:** an upgrade test that starts from the previous schema, with rows\n" \
                  "  in it, and runs the migration; the PR says how to roll back or roll forward if it fails in\n"
    check(any("cut off" in p for p in items.brief_problems(cut)), "a line cut off mid-sentence fails")
    wrapped = CLEAN.replace("OUTCOME: main stays green.", "OUTCOME: main stays green for every\n  branch that\n  lands.")
    check(items.brief_problems(wrapped) == [], f"wrapped prose is not cut off: {items.brief_problems(wrapped)}")
    # sentences that end on a preposition or "is", short or long, are not cut off (verifier, rounds 1-2)
    for line in ("- Keep the public API as it is", "note which fixture it lives in",
                 "Also check what the loader depends on",
                 "- Keep the public API, the CLI flags and the config file format of the exporter exactly as it is",
                 "- Read tests/fixtures/README.md first: it says which of the ledger fixtures each test relies on"):
        natural = CLEAN.replace(f"\n{POINTER}", f"\n{line}\n{POINTER}")
        check(items.brief_problems(natural) == [], f"{line!r} is a sentence: {items.brief_problems(natural)}")
        check(items.brief_problems(CLEAN + line + "\n") == [], f"{line!r} at the end is a sentence")
    natural = CLEAN.replace("SCOPE: scripts/gate.sh and its test", "SCOPE: loader.py and every module the loader depends on")
    check(items.brief_problems(natural) == [], f"a SCOPE ending on 'on' passes: {items.brief_problems(natural)}")
    # the 2.4.0 wording of item 2 alone is still a pasted checklist
    old2 = CLEAN + "2. Each new function tested on edge inputs: a second match, not only the first; empty and zero.\n"
    check(any("Sonnet checklist" in p for p in items.brief_problems(old2)), "the old item 2 alone is a paste")
    noscope = CLEAN.replace("SCOPE: scripts/gate.sh and its test | OUT: the e2e tests themselves\n", "")
    check(any("SCOPE" in p for p in items.brief_problems(noscope)), "no SCOPE line fails")
    noout = CLEAN.replace(" | OUT: the e2e tests themselves", "")
    check(any("OUT" in p for p in items.brief_problems(noout)), "a SCOPE without OUT fails")

    # the command: lint exits 1 on a bad brief, 0 on a clean one, outside any repo too
    with tempfile.TemporaryDirectory() as tmp:
        for brief, code in ((PASTED, 1), (CLEAN, 0)):
            out = subprocess.run([sys.executable, str(SCRIPTS / "items.py"), "lint", "-"], cwd=tmp, input=brief,
                                 capture_output=True, text=True, timeout=60)
            check(out.returncode == code, f"lint exits {code}: {out.returncode} {out.stdout} {out.stderr}")

    # `new --from lead` says the same on stderr and still makes the item; a handoff is not the lead's brief
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(os.path.realpath(tmp))
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        for source, warned in (("lead", True), ("handoff", False)):
            out = subprocess.run([sys.executable, str(SCRIPTS / "items.py"), "new", f"gate {source}", "--brief", "-",
                                  "--from", source], cwd=str(repo), input=PASTED, capture_output=True, text=True,
                                 timeout=60)
            check(out.returncode == 0 and ("items: brief:" in out.stderr) == warned,
                  f"new --from {source} warns={warned}: {out.returncode} {out.stderr}")

    with tempfile.TemporaryDirectory() as tmp:
        out = subprocess.run([sys.executable, str(SCRIPTS / "items.py"), "lint", str(Path(tmp) / "none.md")],
                             capture_output=True, text=True, timeout=60)
        check(out.returncode == 2 and "cannot read" in out.stderr and "Traceback" not in out.stderr,
              f"lint on a missing file says so: {out.returncode} {out.stderr}")

    # the instructions: lint reads the old checklist from its own file, and no brief asks for it
    checklist = KIT / "skills" / "lead" / "sonnet-checklist.md"
    check(checklist.is_file(), "skills/lead/sonnet-checklist.md exists")
    body = checklist.read_text(encoding="utf-8") if checklist.is_file() else ""
    check(sum(ln[:3] in {f"{n}. " for n in range(1, 7)} for ln in body.splitlines()) == 6,
          "the checklist file holds its six numbered lines")
    check("edge inputs that fit the code" in body, "edge inputs are the ones that fit the code")
    briefs = (KIT / "skills" / "lead" / "briefs.md").read_text(encoding="utf-8")
    check("sonnet-checklist.md" not in briefs, "briefs.md does not ask for the checklist")
    blocks = re.findall(r"^```\n(.*?)^```", briefs, re.S | re.M)
    check(len(blocks) == 2, f"briefs.md holds the template and one example: {len(blocks)} blocks")
    fields = ["OUTCOME", "GOAL", "HARD CASES", "SCOPE", "RULES", "DONE WHEN", "SHIP"]
    for name, block in zip(("template", "example"), blocks):
        check(re.findall(r"^([A-Z][A-Z ]+):", block, re.M) == fields, f"the {name} has the seven fields in order")
        check(items.brief_problems(block) == [], f"the {name} passes lint: {items.brief_problems(block)}")
    check("without it, would the worker get this wrong?" in briefs, "briefs.md has the question for each line")
    check("Deeper, not bigger" in briefs and "four questions" in briefs, "the lead's four questions stay")
    rules = " ".join(briefs.split("## Rules that always hold", 1)[-1].split("\n## ", 1)[0].split())
    check("`CLAUDE.local.md`" in rules and "Gemini" in rules and "stays in the brief" in rules,
          "standing rules go in CLAUDE.local.md, and stay in the brief where the file does not reach")
    kit_lead = (KIT / "skills" / "lead" / "SKILL.md").read_text(encoding="utf-8")
    check("[briefs.md](briefs.md)" in kit_lead and "`EXPECT:" in kit_lead and "HARD CASES" not in kit_lead,
          "kit:lead points to the template, keeps EXPECT and does not describe the fields again")
    lead = (REPO / "orca" / "bot-skills" / "project-lead" / "SKILL.md").read_text(encoding="utf-8")
    check("sonnet-checklist.md" not in lead and "six lines under" not in lead and "HARD CASES" not in lead
          and "`skills/lead/briefs.md`" in lead, "the Orca project lead points to the same template")
    check("pitfalls.py match" in lead and "--inject" not in lead, "the lead reads the pitfalls, never pastes them")
    check("Gemini" in lead and "Never merge" in lead and "You own the PR" in lead,
          "the Orca rules that moved keep their meaning")
    check("items.py lint" in lead, "project-lead checks its specs with items.py lint")

    print("brief lint: all checks passed" if not failed else f"brief lint: {failed} failures")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
