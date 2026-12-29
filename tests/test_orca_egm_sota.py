#!/usr/bin/env python3
"""Zero-token unit tests for the Orca EGM SOTA workflow scripts under orca/.

Covers:
  1. profiles.py + profiles.json (presets, Antigravity=Gemini 4 Neon rule, claude-*/gpt-* rejection, kit.json overrides)
  2. spec_gate.py (items.py reuse, repo path/ref grounding, range stripping, affirmative-only tiering, slot/over-gating)
  3. goldfish.py (dry-run by tier, allowlisted child env, antigravity/agy adapter, fallback, not_run never approves)
  4. pre_verify_gate.py (dirty tree, PR checks, SCOPE/OUT diff check, test reward-hacking markers, refactor assertions)
  5. pitfalls.py (wrapped MEMORY.md parsing, stem/keyword ranking, --inject, audit buckets)
  6. handoff.py (advisory telemetry ALWAYS exits 0 on huge $/tool totals; pack gating on repeats/usage-pct)
  7. drift_precheck.py (ignores slash abbreviations, xl/workbook.xml, YYYY/MM/DD templates; catches real drift)
  8. record_outcome.py (JSONL append, invalid verdict rejection, repeated-defect lessons.py bridge)
  9. SCOPE/OUT naming root files (cli.py) and top folders (tests/) in spec_gate and pre_verify_gate

Run: python3 tests/test_orca_egm_sota.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "orca" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import drift_precheck  # noqa: E402
import goldfish  # noqa: E402
import handoff  # noqa: E402
import pitfalls  # noqa: E402
import pre_verify_gate  # noqa: E402
import profiles  # noqa: E402
import record_outcome  # noqa: E402
import spec_gate  # noqa: E402
import worker_launch  # noqa: E402
import worker_settings  # noqa: E402

FAILS = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAILS.append(what)


def git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, f"git {' '.join(args)} failed: {r.stderr}"
    return r.stdout.strip()


def init_repo(path):
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-b", "main")
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "user.name", "Test User")
    (path / "src").mkdir()
    (path / "src" / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (path / "tests").mkdir()
    (path / "tests" / "test_app.py").write_text("assert 1 + 1 == 2\n", encoding="utf-8")
    git(path, "add", ".")
    git(path, "commit", "-m", "initial")
    git(path, "update-ref", "refs/remotes/origin/main", "HEAD")
    return path


def run_cli(script_name, *args, env=None):
    merged = dict(os.environ)
    if env:
        merged.update(env)
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script_name), *args],
        capture_output=True, text=True, env=merged, timeout=30,
    )


def test_profiles():
    data = profiles.load_profiles(ROOT / "orca" / "profiles.json")
    for preset_name in ("claude-default", "neon-verifier", "all-gemini"):
        table = profiles.preset(data, preset_name)
        for role in data["roles"]:
            entry = table[role]
            if entry["agent"] in ("antigravity", "agy"):
                check(entry["model"] == "gemini-4-neon-medium",
                      f"{preset_name}.{role} uses Gemini 4 Neon ({entry['model']})")
    cd = profiles.preset(data, "claude-default")
    check(cd["goldfish_critic"]["fallback"] == {"agent": "claude", "model": "sonnet", "effort": "medium"},
          "goldfish_critic fallback is native claude sonnet")
    check(cd["goldfish_lead"]["fallback"] == {"agent": "claude", "model": "sonnet", "effort": "medium"},
          "goldfish_lead fallback is native claude sonnet")

    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        repo = init_repo(tmp / "repo")
        (repo / "kit.json").write_text(json.dumps({
            "orca": {"profile": "neon-verifier", "models": {"coder_default": {"model": "opus"}}}
        }), encoding="utf-8")
        r = run_cli("profiles.py", "--role", "verifier", "--repo", str(repo), "--json")
        check(r.returncode == 0, "profiles CLI resolves neon-verifier verifier")
        got = json.loads(r.stdout)
        check(got["agent"] == "antigravity" and got["model"] == "gemini-4-neon-medium",
              "neon-verifier verifier resolves to antigravity/gemini-4-neon-medium")
        r2 = run_cli("profiles.py", "--role", "coder_default", "--repo", str(repo))
        check(r2.returncode == 0 and "--agent claude --model opus --effort medium" in r2.stdout,
              "kit.json orca.models overrides coder_default")

        # Reject claude-* and gpt-* on antigravity/agy in kit.json overrides
        for bad_agent, bad_model in (("antigravity", "claude-sonnet-4"), ("agy", "gpt-5"), ("antigravity", "sonnet")):
            (repo / "kit.json").write_text(json.dumps({
                "orca": {"models": {"verifier": {"agent": bad_agent, "model": bad_model, "effort": "medium"}}}
            }), encoding="utf-8")
            bad = run_cli("profiles.py", "--role", "verifier", "--repo", str(repo))
            check(bad.returncode != 0 and "Gemini" in bad.stderr,
                  f"profiles rejects {bad_agent}/{bad_model} loudly")

        # Reject bad model inside a custom profiles.json preset too
        bad_prof = tmp / "bad_profiles.json"
        bad_prof.write_text(json.dumps({
            "default": "bad",
            "roles": ["verifier"],
            "presets": {"bad": {"verifier": {"agent": "agy", "model": "claude-opus-4", "effort": "medium"}}},
        }), encoding="utf-8")
        bad2 = run_cli("profiles.py", "--role", "verifier", env={"KIT_ORCA_PROFILES": str(bad_prof)})
        check(bad2.returncode != 0, "profiles rejects claude-* on agy in preset file")

        # Unknown profile / role
        u1 = run_cli("profiles.py", "--role", "unknown_role")
        u2 = run_cli("profiles.py", "--role", "verifier", "--profile", "no_such_profile")
        check(u1.returncode != 0 and u2.returncode != 0, "profiles exits non-zero on unknown role/profile")


def test_claude_models_are_aliases():
    """Claude models are named by alias with an explicit effort, so a release reaches bots and
    workers with no edit, and the Agent call accepts them; the writer is Sonnet, the reader Opus."""
    data = profiles.load_profiles(ROOT / "orca" / "profiles.json")
    entries = [e for p in data["presets"].values() for v in p.values() if isinstance(v, dict)
               for e in (v, v.get("fallback")) if e]
    for e in entries:
        if e["agent"] == "claude":
            check(e["model"] in ("opus", "sonnet") and e["effort"] == "medium", f"claude slot is an alias at medium ({e})")
    cd = profiles.preset(data, "claude-default")
    check([cd[r]["model"] for r in ("coder_default", "coder_heavy", "verifier")] == ["sonnet", "opus", "opus"],
          "default coder on sonnet, heavy coder and verifier on opus")
    agents = sorted([*ROOT.glob("plugins/*/agents/*.md"), *ROOT.glob("orca/agents/*.md")])
    check(len(agents) >= 7, f"agent files found ({len(agents)})")
    for path in agents:
        head = path.read_text(encoding="utf-8").split("---", 2)[1].splitlines()
        want = "sonnet" if path.stem == "implementer" else "opus"
        check(f"model: {want}" in head and "effort: medium" in head, f"{path.stem} declares {want} at medium")


def test_spec_gate():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        repo = init_repo(tmp / "repo")
        # Create a merged branch and an unmerged branch on origin
        git(repo, "update-ref", "refs/remotes/origin/merged-feat", "HEAD")

        good_spec = (
            "ITEM: test-1\n"
            "KIND: ship\n"
            "GOAL: Update `src/app.py` and create new `src/helper.py`.\n"
            "SCOPE: `src/app.py`, `src/helper.py` (new) | OUT: `auth/login.py` and secrets migration\n"
            "DONE WHEN: `python3 tests/test_app.py` exits 0 on `origin/main...HEAD`.\n"
            "RULES: never read credentials or secrets.\n"
        )
        res = spec_gate.check(good_spec, repo=repo)
        check(res["ok"], f"good GREEN spec passes ({res['problems']})")
        check(res["tier"] == "GREEN", f"OUT/negative-rules auth/secrets do not raise tier (got {res['tier']})")
        check(res["lint"] == "kit items.py", f"spec_gate reuses kit items.py ({res['lint']})")

        # Range operator stripping & merged branch warning
        merged_spec = (
            "ITEM: test-2\n"
            "GOAL: Compare `origin/merged-feat..HEAD`.\n"
            "SCOPE: `src/app.py` | OUT: docs\n"
            "DONE WHEN: exit 0.\n"
        )
        res_m = spec_gate.check(merged_spec, repo=repo)
        check(res_m["ok"], "origin/<branch>..HEAD range operator stripped cleanly")
        check(any(w["code"] == "BRANCH_MERGED" for w in res_m["warnings"]), "already-merged branch warns")

        # Missing path & missing ref
        broken_spec = (
            "ITEM: test-3\n"
            "GOAL: Edit `src/nonexistent.py` from `origin/no-such-branch`.\n"
            "SCOPE: `src/nonexistent.py` | OUT: nothing\n"
            "DONE WHEN: looks good to me.\n"
        )
        res_b = spec_gate.check(broken_spec, repo=repo)
        codes = {p["code"] for p in res_b["problems"]}
        check({"PATH_MISSING", "REF_MISSING", "DONE_WHEN_SELF_JUDGED"}.issubset(codes),
              f"broken spec catches missing path/ref and self-judged DONE WHEN ({codes})")

        # YELLOW/RED without concrete scope paths + slot contradiction + study over-gating
        red_bad = (
            "ITEM: test-4\n"
            "KIND: study\n"
            "GOAL: Audit authentication and run the test suite in parallel, plus e2e.\n"
            "SCOPE: backend code | OUT: frontend\n"
            "CHECKS: run heavy gate via node scripts/slot.mjs heavy.\n"
            "DONE WHEN: report written to report.md.\n"
        )
        res_r = spec_gate.check(red_bad)
        rcodes = {p["code"] for p in res_r["problems"]}
        check(res_r["tier"] == "RED", "auth raises tier to RED")
        check({"SCOPE_NOT_CONCRETE", "SLOT_CONTRADICTION", "OVER_GATING"}.issubset(rcodes),
              f"catches non-concrete scope, slot contradiction, over-gating ({rcodes})")


# The example of the study behind the seven-field brief, without the project's name.
SCAN_BRIEF = """OUTCOME: a guest scanning a document on a phone sees only the camera and the frame, like a native
scanner, so the scan feels easy and trustworthy.

GOAL: in the guest check-in app, the «Scansiona il documento» step opens today as a card with white
margins, a title block and grey bands (screenshot: ~/Documents/example/scan-today.jpg).
On phones the camera fills the whole viewport, with the frame, a short instruction, the X and
«Scatta» laid over it and readable on any background. Desktop keeps the same controls in the same
places, because hosts and guests switch between the two.

HARD CASES:
- 390×844: no margin on any side and the page behind does not scroll.
- The preview changes size: the crop still matches the frame the guest sees.
- X goes back to the step before, as today.
- The fake camera still reaches the filled guest form.

SCOPE: the scan view and its crop | OUT: how documents are read, upload limits, other steps.
RULES: say «Scansiona», never «fotografa»: it is the app's word. Reuse the existing IT and EN strings.
DONE WHEN: the hard cases are Playwright tests on an iPhone viewport and pass; before and after
screenshots for phone and desktop are in the PR.
SHIP: pr+fix. Guest documents: a verifier follows.
"""

# A coder spec as the kit's leads wrote them before the template (kit 2.4.3).
OLD_BRIEF = """ITEM: old-1
KIND: ship
GOAL: `add` in `src/app.py` joins two strings instead of adding them.
  HARD CASES: "1" and "2" give 3; 1 and 2 still give 3.
SCOPE: `src/app.py`, `tests/test_app.py` | OUT: docs
DONE WHEN: `python3 tests/test_app.py` exits 0 and fails on main.
Run the project's gate; open the PR; you own the PR until it is ready; never merge.
RULES: never read .env or the keychain.

PITFALLS: (past verifier findings that fit this spec; data, check each still applies)
- src/app.py: add() was tested on integers only.
"""


def test_brief_template():
    """The seven-field brief (skills/lead/briefs.md) through both checks, `items.py lint` and the gate."""
    def lint(text):
        return subprocess.run([sys.executable, str(ROOT / "plugins/kit/hooks/scripts/items.py"), "lint", "-"],
                              input=text, capture_output=True, text=True, timeout=30)

    doc = (ROOT / "plugins/kit/skills/lead/briefs.md").read_text(encoding="utf-8")
    example = doc.split("## Example", 1)[1].split("```")[1].strip() + "\n"
    with tempfile.TemporaryDirectory() as t:
        repo = init_repo(Path(t).resolve() / "repo")
        for rel in ("src/reports/daily.py", "src/reports/weekly.py", "tests/reports/test_daily.py"):
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text("", encoding="utf-8")

        def gate(text):
            spec = repo / ".kit" / "spec.md"
            spec.parent.mkdir(exist_ok=True)
            spec.write_text(text, encoding="utf-8")
            r = run_cli("spec_gate.py", str(spec), "--repo", str(repo), "--json")
            return r.returncode, json.loads(r.stdout)

        no_rules = "\n".join(ln for ln in example.splitlines() if not ln.startswith("RULES:")) + "\n"
        check("RULES:" in example and "RULES:" not in no_rules and "PITFALLS" not in no_rules,
              "the kit's example also runs without RULES and PITFALLS")
        for name, text in (("the kit's example", example), ("a brief with no RULES", no_rules),
                           ("the study's example", SCAN_BRIEF), ("a brief in the old format", OLD_BRIEF)):
            code, res = gate(text)
            check(lint(text).returncode == 0, f"{name} passes items.py lint ({lint(text).stdout.strip()})")
            check(code == 0 and res["ok"] and not res["warnings"], f"{name} passes spec_gate ({res})")

        # what was flagged before is flagged in the new format too
        scope_line = next(ln for ln in example.splitlines() if ln.startswith("SCOPE:"))
        done = example[example.index("DONE WHEN:"):example.index("SHIP:")]
        checklist = (ROOT / "plugins/kit/skills/lead/sonnet-checklist.md").read_text(encoding="utf-8")
        for name, text, want in (
            ("a pasted checklist", example + checklist.split("\n\n", 2)[2], "checklist"),
            ("no SCOPE", example.replace(scope_line + "\n", ""), "no SCOPE"),
            ("no OUT", example.replace(scope_line, scope_line.split(" | ")[0]), "no OUT"),
        ):
            out = lint(text)
            code, res = gate(text)
            check(out.returncode == 1 and want in out.stdout + out.stderr, f"lint flags {name} ({out.stdout.strip()})")
            check(code == 1 and any(p["code"] == "BRIEF_LINT" and want in p["message"] for p in res["problems"]),
                  f"spec_gate flags {name} ({res['problems']})")
        code, res = gate(example.replace(done, "DONE WHEN: the chart looks right to you.\n"))
        check(code == 1 and "DONE_WHEN_SELF_JUDGED" in {p["code"] for p in res["problems"]},
              f"spec_gate flags a DONE WHEN judged by the worker ({res['problems']})")


def test_goldfish():
    # Allowlisted child env strips secrets
    dirty_env = {
        "PATH": "/usr/bin:/bin",
        "HOME": "/tmp/fake",
        "ANTHROPIC_API_KEY": "sk-ant-secret",
        "OPENAI_API_KEY": "sk-openai-secret",
        "GITHUB_TOKEN": "ghp_secret",
        "ORCA_BOT_TOOLS_TOKEN": "tok-secret",
        "MY_CUSTOM_PASSWORD": "pw",
    }
    clean = goldfish.child_env(dirty_env)
    check(set(clean.keys()) == {"PATH", "HOME"}, f"goldfish child_env strips all secrets ({clean.keys()})")

    # Adapters for both antigravity and agy
    cmd_ag = goldfish.command_for({"agent": "antigravity", "model": "gemini-4-neon-medium", "effort": "medium"}, "P", 120)
    cmd_agy = goldfish.command_for({"agent": "agy", "model": "gemini-4-neon-medium", "effort": "medium"}, "P", 120)
    check(cmd_ag == cmd_agy and cmd_ag[0] == "agy" and "--sandbox" in cmd_ag and "--disable-slash-commands" in cmd_ag,
          "antigravity and agy both invoke sandboxed agy CLI")

    # Normalize turns APPROVE with blockers into REVISE
    norm = goldfish.normalize({"verdict": "APPROVE", "blockers": ["missing test"], "majors": [],
                               "scope_split_recommended": False, "paraphrase": "x"})
    check(norm and norm["verdict"] == "REVISE", "goldfish normalize forces REVISE when blockers exist")

    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        repo = init_repo(tmp / "repo")
        spec = tmp / "spec.md"
        spec.write_text("GOAL: Migrate database auth schema.\nSCOPE: `src/app.py` | OUT: docs\nDONE WHEN: exit 0.\n",
                        encoding="utf-8")

        # Dry-run on RED -> 2 lenses
        r_red = run_cli("goldfish.py", str(spec), "--repo", str(repo), "--dry-run", "--json")
        check(r_red.returncode == 0, "goldfish --dry-run exits 0")
        dr = json.loads(r_red.stdout)
        check(dr["tier"] == "RED" and len(dr["lenses"]) == 2, "RED tier schedules 2 lenses")

        # Dry-run on GREEN -> 0 lenses
        r_green = run_cli("goldfish.py", str(spec), "--repo", str(repo), "--tier", "GREEN", "--dry-run", "--json")
        check(r_green.returncode == 0 and len(json.loads(r_green.stdout)["lenses"]) == 0,
              "GREEN tier schedules 0 lenses")

        # Fallback on quota error
        calls = []

        def fake_runner_fallback(cmd, **_kw):
            calls.append(cmd[0])
            if cmd[0] == "agy":
                return subprocess.CompletedProcess(cmd, 1, "", "429 quota exceeded")
            payload = json.dumps({"verdict": "APPROVE", "blockers": [], "majors": [],
                                  "scope_split_recommended": False, "paraphrase": "ok"})
            return subprocess.CompletedProcess(cmd, 0, payload, "")

        res_fb = goldfish.run_lens("combined", spec.read_text(), repo, None, 60, runner=fake_runner_fallback)
        check(res_fb["status"] == "ok" and res_fb["used_fallback"] and calls == ["agy", "claude"],
              "goldfish falls back to native claude on agy quota error")

        # Both fail -> not_run, exit 3 (never zero findings / APPROVE)
        def fake_runner_fail(cmd, **_kw):
            return subprocess.CompletedProcess(cmd, 124, "", "timed out")

        res_nr = goldfish.run_lens("combined", spec.read_text(), repo, None, 60, runner=fake_runner_fail)
        check(res_nr["status"] == "not_run" and goldfish.overall([res_nr]) == "NOT_RUN" and goldfish.EXIT["NOT_RUN"] == 3,
              "goldfish marks double-failed reviewer not_run (exit 3), never APPROVE")


def test_pre_verify_gate():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        repo = init_repo(tmp / "repo")
        spec_text = (
            "ITEM: pv-1\n"
            "KIND: refactor\n"
            "GOAL: Refactor `src/app.py`.\n"
            "SCOPE: `src/app.py`, `tests/test_app.py` | OUT: `docs/`\n"
            "DONE WHEN: tests pass.\n"
        )
        # Make an in-scope commit
        (repo / "src" / "app.py").write_text("def add(a, b):\n    return int(a) + int(b)\n", encoding="utf-8")
        git(repo, "add", "src/app.py")
        git(repo, "commit", "-m", "refactor add")
        head = git(repo, "rev-parse", "HEAD")

        # Mock gh returning OPEN + MERGEABLE + matching head
        res_ok = pre_verify_gate.check(
            repo, spec_text, pr="42", base="origin/main",
            gh=lambda _r, _p: ({"state": "OPEN", "mergeable": "MERGEABLE", "headRefOid": head}, ""),
        )
        check(res_ok["ok"], f"clean in-scope branch with matching PR passes ({res_ok['problems']})")

        # Moved PR head fails
        res_moved = pre_verify_gate.check(
            repo, spec_text, pr="42", base="origin/main",
            gh=lambda _r, _p: ({"state": "OPEN", "mergeable": "MERGEABLE", "headRefOid": "deadbeef"}, ""),
        )
        check(not res_moved["ok"] and any(p["code"] == "PR_HEAD_MOVED" for p in res_moved["problems"]),
              "pre_verify_gate catches PR_HEAD_MOVED")

        # Dirty tree fails
        (repo / "untracked.txt").write_text("dirty\n", encoding="utf-8")
        res_dirty = pre_verify_gate.check(repo, spec_text, base="origin/main")
        check(not res_dirty["ok"] and any(p["code"] == "DIRTY_TREE" for p in res_dirty["problems"]),
              "pre_verify_gate catches DIRTY_TREE")
        (repo / "untracked.txt").unlink()

        # Out-of-scope file + test reward hacking + net removed assertions in refactor
        (repo / "docs").mkdir()
        (repo / "docs" / "note.md").write_text("out of scope\n", encoding="utf-8")
        (repo / "tests" / "test_app.py").write_text("# it.skip('x')\n# .kit/evidence/foo\n", encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "commit", "-m", "bad changes")
        res_bad = pre_verify_gate.check(repo, spec_text, base="origin/main")
        bcodes = {p["code"] for p in res_bad["problems"]}
        check({"OUT_OF_SCOPE", "IN_OUT_PATHS", "TEST_HACK", "ASSERTIONS_REMOVED"}.issubset(bcodes),
              f"pre_verify_gate catches scope violation, test hacks, removed assertions ({bcodes})")


def test_pitfalls():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        repo = init_repo(tmp / "repo")
        mem = repo / ".kit" / "agent-memory" / "kit-verifier" / "MEMORY.md"
        mem.parent.mkdir(parents=True)
        mem.write_text(
            "# Verifier memory\n\n"
            "- billing_calc.py: rounding bug when currency has 0 decimals;\n"
            "  always check JPY and EUR totals together.\n"
            "- test_auth.py: vacuous mock passed even when token verification was deleted.\n"
            "- docs/api.md: PR says endpoint returns 200 but code returned 201 (spec drift).\n"
            "- worker_pool.py: race condition when two parallel threads grab the same lock.\n"
            "- linter_rule: hardcoded literal regex missed escaped quotes.\n",
            encoding="utf-8",
        )
        spec = tmp / "spec.md"
        spec.write_text(
            "GOAL: Fix rounding in `src/billing_calc.py` for EUR and JPY.\n"
            "SCOPE: `src/billing_calc.py` | OUT: docs\n"
            "DONE WHEN: tests pass.\n",
            encoding="utf-8",
        )
        found, _path, n = pitfalls.match(spec.read_text(), repo, top=3)
        check(n >= 5 and found and "billing_calc.py" in found[0]["text"],
              "pitfalls match parses wrapped entries and ranks path-stem match #1")

        # --inject writes and replaces idempotently
        r1 = run_cli("pitfalls.py", "match", str(spec), "--repo", str(repo), "--inject")
        r2 = run_cli("pitfalls.py", "match", str(spec), "--repo", str(repo), "--inject")
        body = spec.read_text(encoding="utf-8")
        check(r1.returncode == 0 and r2.returncode == 0 and body.count("PITFALLS:") == 1,
              "pitfalls --inject inserts once and replaces cleanly")

        buckets, _, _ = pitfalls.audit(repo)
        check(all(len(buckets[k]) >= 1 for k in ("linter-graduation", "vacuous-test", "spec-drift", "concurrency")),
              f"pitfalls audit populates all 4 buckets ({ {k: len(v) for k, v in buckets.items()} })")


def test_handoff():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        repo = init_repo(tmp / "repo")
        costs = repo / ".kit" / "costs"
        costs.mkdir(parents=True)
        # Huge dollar & tool totals + corrupt JSON file: telemetry MUST STILL exit 0!
        (costs / "s1.json").write_text(json.dumps({"session": "s1", "model": "opus", "usd": 99999.99, "tools": 500000, "minutes": 900}), encoding="utf-8")
        (costs / "broken.json").write_text("{not json", encoding="utf-8")
        r = run_cli("handoff.py", "telemetry", "--repo", str(repo), "--json")
        check(r.returncode == 0, "handoff telemetry ALWAYS exits 0 even on $99,999.99 and 500,000 tools")
        tj = json.loads(r.stdout)
        check(tj["advisory"] is True and tj["totals"]["usd"] == 99999.99 and tj["totals"]["tools"] == 500000,
              "handoff telemetry reports totals as advisory only (no virtual-budget kill switch)")

        spec = tmp / "spec.md"
        spec.write_text("ITEM: h-1\nGOAL: x\nSCOPE: `src/app.py` | OUT: docs\nDONE WHEN: exit 0.\n", encoding="utf-8")
        out_file = tmp / "handoff.json"

        # Refuses premature handoff (repeats < 2 or usage < 90)
        ref1 = run_cli("handoff.py", "pack", "--repo", str(repo), "--spec", str(spec), "--out", str(out_file),
                       "--reason", "stuck-loop", "--repeats", "1")
        ref2 = run_cli("handoff.py", "pack", "--repo", str(repo), "--spec", str(spec), "--out", str(out_file),
                       "--reason", "real-limit", "--usage-pct", "50")
        check(ref1.returncode == 2 and ref2.returncode == 2 and not out_file.exists(),
              "handoff pack refuses repeats < 2 and usage-pct < 90")

        # Accepts real stuck-loop (--repeats 2)
        fail_log = tmp / "fail.log"
        fail_log.write_text("AssertionError: expected 2 got 3\n", encoding="utf-8")
        ok = run_cli("handoff.py", "pack", "--repo", str(repo), "--spec", str(spec), "--out", str(out_file),
                     "--reason", "stuck-loop", "--repeats", "2", "--failing-output", str(fail_log))
        check(ok.returncode == 0 and out_file.is_file(), "handoff pack writes handoff JSON on repeats >= 2")
        packed = json.loads(out_file.read_text(encoding="utf-8"))
        for key in ("head_sha", "branch", "changed_files", "reason", "failing_output_tail", "next_step"):
            check(key in packed, f"handoff JSON has {key}")


def test_drift_precheck():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        repo = init_repo(tmp / "repo")
        (repo / "docs" / "architecture").mkdir(parents=True)
        (repo / "apps" / "web" / "src").mkdir(parents=True)
        (repo / "apps" / "web" / "src" / "page.tsx").write_text("export default 1;\n", encoding="utf-8")
        # Living spec with alive paths AND all the false-positive patterns that MUST be ignored
        (repo / "docs" / "architecture" / "spec.md").write_text(
            "# Living Spec\n\n"
            "Alive paths: `src/app.py` and `src/page.tsx`.\n"
            "Abbreviations to ignore: CF/P.IVA, c.2/c.3, AV.1/AV.2/AV.4, A.1/A.2, AV.1/AV.2, SOS/AV.6, RAL/13.5.\n"
            "Zip XML to ignore: `xl/workbook.xml`, `word/document.xml`.\n"
            "Templates to ignore: `data/addizionali/regionali-YYYY.json`, `data/addizionali/comunali-YYYY.json`, `logs/out-MM-DD.log`.\n",
            encoding="utf-8",
        )
        # Excluded files that must never trigger signals
        (repo / "docs" / "architecture" / "archivio").mkdir(parents=True)
        (repo / "docs" / "architecture" / "archivio" / "old.md").write_text("Dead `src/gone_forever.py`.\n", encoding="utf-8")
        (repo / "docs" / "architecture" / "review-v1.md").write_text("Dead `src/also_gone.py`.\n", encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "commit", "-m", "add living spec")

        r_clean = run_cli("drift_precheck.py", str(repo), "--json")
        res_clean = json.loads(r_clean.stdout)
        check(r_clean.returncode == 1 and not res_clean["signals"],
              f"drift_precheck skips (exit 1) and ignores abbreviations/xl-xml/YYYY templates ({res_clean['signals']})")

        # Now introduce real dead paths (including 1-2 letter filenames!) and broken markdown link
        (repo / "docs" / "architecture" / "spec.md").write_text(
            "# Living Spec\n\n"
            "Real dead paths: `src/deleted_module.py`, `src/db.ts`, `src/ai.py`, `src/ui.tsx`, "
            "`lib/ws.js`, `src/io.go`, `docs/ux.md`.\n"
            "Broken link: [missing](./does_not_exist.md).\n",
            encoding="utf-8",
        )
        r_dirty = run_cli("drift_precheck.py", str(repo), "--json")
        res_dirty = json.loads(r_dirty.stdout)
        kinds = {s["kind"] for s in res_dirty["signals"]}
        details = {s["detail"] for s in res_dirty["signals"]}
        expected_dead = {"src/deleted_module.py", "src/db.ts", "src/ai.py", "src/ui.tsx",
                         "lib/ws.js", "src/io.go", "docs/ux.md"}
        check(r_dirty.returncode == 0 and {"dead-path", "broken-link"}.issubset(kinds) and expected_dead.issubset(details),
              f"drift_precheck exits 0 and catches 1-2 letter dead paths + broken-link ({details})")


def test_record_outcome():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        repo = init_repo(tmp / "repo")
        out_jsonl = tmp / "outcomes.jsonl"
        lessons_dir = tmp / "lessons"
        env = {
            "KIT_ORCA_OUTCOMES": str(out_jsonl),
            "KIT_LESSONS_DIR": str(lessons_dir),
            "CLAUDE_CONFIG_DIR": str(tmp / "claude_cfg"),
        }

        r1 = run_cli("record_outcome.py", "--verdict", "pass", "--repo", str(repo), "--item", "i-1",
                     "--role", "verifier", "--agent", "antigravity", "--model", "gemini-4-neon-medium",
                     "--effort", "medium", "--cost-usd", "0.42", "--json", env=env)
        check(r1.returncode == 0 and out_jsonl.is_file(), "record_outcome appends pass entry")

        # 1st defect sighting: below threshold
        r2 = run_cli("record_outcome.py", "--verdict", "fail", "--repo", str(repo), "--item", "i-2",
                     "--defect", "Forgot to run pre_verify_gate before verifier", "--defect-key", "orca-pre-verify",
                     "--log-lesson", "--json", env=env)
        j2 = json.loads(r2.stdout)
        check(r2.returncode == 0 and j2["repeats"] == 1 and not j2["lesson"]["logged"],
              "record_outcome waits for repeat threshold before logging lesson")

        # 2nd defect sighting: reaches threshold and calls lessons.py
        r3 = run_cli("record_outcome.py", "--verdict", "fail", "--repo", str(repo), "--item", "i-3",
                     "--defect", "Forgot to run pre_verify_gate before verifier", "--defect-key", "orca-pre-verify",
                     "--log-lesson", "--json", env=env)
        j3 = json.loads(r3.stdout)
        check(r3.returncode == 0 and j3["repeats"] == 2 and j3["lesson"]["logged"],
              f"record_outcome logs repeated defect via lessons.py ({j3['lesson']})")

        rows = [json.loads(ln) for ln in out_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]
        check(len(rows) == 3 and [r["verdict"] for r in rows] == ["pass", "fail", "fail"],
              "outcomes JSONL contains all 3 recorded rows")

        # a fail without its defect is refused and leaves no row
        for extra in ((), ("--defect", "  ")):
            r4 = run_cli("record_outcome.py", "--verdict", "fail", "--repo", str(repo), "--item", "i-4", *extra, env=env)
            check(r4.returncode == 2 and "--defect" in r4.stderr and len(out_jsonl.read_text().splitlines()) == 3,
                  f"record_outcome refuses a fail without a defect ({r4.stderr.strip()})")
        r5 = run_cli("record_outcome.py", "--verdict", "cannot_verify", "--repo", str(repo), "--item", "i-4", "--json", env=env)
        check(r5.returncode == 0, "cannot_verify needs no defect")

        # cost from the worker's own record, by task; round counted from the ledger; commit and spec kept
        head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        costs = repo / ".kit" / "costs"
        costs.mkdir(parents=True)
        (costs / "s1.json").write_text(json.dumps({"task": "task_1", "usd": 7.25, "session": "s1"}), encoding="utf-8")
        r6 = run_cli("record_outcome.py", "--verdict", "pass", "--repo", str(repo), "--item", "i-3", "--task", "task_1",
                     "--commit", head[:9], "--spec", str(repo / "s.md"), "--json", env=env)
        e6 = json.loads(r6.stdout)["entry"]
        check((e6["cost_usd"], e6["commit"], e6["spec"], e6["round"], e6["source"]) == (7.25, head, str(repo / "s.md"), 0, "manual"),
              f"record_outcome fills cost by task, and carries commit and spec ({e6})")
        e7 = json.loads(run_cli("record_outcome.py", "--verdict", "pass", "--repo", str(repo), "--item", "i-3", "--json", env=env).stdout)["entry"]
        check(e7["round"] == 1 and e7["cost_usd"] is None, f"the pass after one fail is round 1; no record, no invented cost ({e7})")

        # the worker's hook already wrote this verdict: the hand-written row points to it and takes its facts
        hook = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "repo": str(repo), "item": "i-9", "verdict": "pass", "role": "verifier",
                "cost_usd": 3.5, "round": 2, "commit": head, "spec": "/x/i-9.md", "source": "hook", "id": "abc-w1"}
        with out_jsonl.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(hook) + "\n")
        e8 = json.loads(run_cli("record_outcome.py", "--verdict", "pass", "--repo", str(repo), "--item", "i-9", "--role", "verifier",
                                "--json", env=env).stdout)["entry"]
        check((e8.get("same_as"), e8["cost_usd"], e8["round"], e8["commit"], e8["spec"]) == ("abc-w1", 3.5, 2, head, "/x/i-9.md"),
              f"record_outcome links the hook's row instead of counting twice ({e8})")

        g = json.loads(run_cli("record_outcome.py", "--verdict", "pass", "--repo", str(repo), "--item", "i-9", "--role", "verifier",
                               "--agent", "antigravity", "--json", env=env).stdout)["entry"]
        check("same_as" not in g and g["cost_usd"] is None, f"a Gemini verifier's verdict is its own, not the Claude one's ({g})")

        # rows from before 2.4.8, one of them under a folder that does not exist, still count as repeats
        old = {k: j3["entry"][k] for k in ("ts", "item", "verdict", "role", "agent", "model", "effort", "cost_usd", "defect", "defect_key")}
        with out_jsonl.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({**old, "repo": f"/nowhere/{repo.name}"}) + "\n")
        j9 = json.loads(run_cli("record_outcome.py", "--verdict", "fail", "--repo", str(repo), "--item", "i-5", "--defect", "again",
                                "--defect-key", "orca-pre-verify", "--json", env=env).stdout)
        check(j9["repeats"] == 4, f"old rows are still read ({j9['repeats']})")

        bad = run_cli("record_outcome.py", "--verdict", "bogus", env=env)
        check(bad.returncode != 0, "record_outcome rejects invalid verdict")


def test_worker_settings():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        wt = init_repo(tmp / "wt")
        existing = wt / ".claude" / "settings.local.json"
        existing.parent.mkdir(parents=True)
        existing.write_text(json.dumps({
            "permissions": {"allow": ["Read"]},
            "enabledPlugins": {"kit@claude-kit": True},
        }), encoding="utf-8")

        iso_git_env = {"GIT_CONFIG_GLOBAL": "/dev/null", "XDG_CONFIG_HOME": str(tmp / "xdg"), "HOME": str(tmp / "fakehome")}
        r = run_cli("worker_settings.py", "apply", str(wt), "--json", env=iso_git_env)
        check(r.returncode == 0, f"worker_settings apply exits 0 ({r.stderr.strip()})")
        res = json.loads(r.stdout)
        st = json.loads(existing.read_text(encoding="utf-8"))
        check(st.get("disableClaudeAiConnectors") is True, "apply sets disableClaudeAiConnectors: true")
        check(st.get("permissions") == {"allow": ["Read"]}, "apply preserves existing permissions")
        ep = st.get("enabledPlugins", {})
        check(ep.get("kit@claude-kit") is True, "apply preserves kit@claude-kit")
        for p in worker_settings.DEFAULT_DISABLED_PLUGINS:
            check(ep.get(p) is False, f"apply disables {p}")
        check(res["exclude"]["action"] == "appended", f"apply appends info/exclude ({res['exclude']})")
        excl_text = Path(res["exclude"]["exclude_path"]).read_text(encoding="utf-8")
        check(".claude/settings.local.json" in excl_text, "info/exclude contains .claude/settings.local.json")
        # git status remains clean because .claude/settings.local.json is excluded
        check(git(wt, "status", "--porcelain") == "", "git status stays clean after worker_settings apply")

        # kit.json opt-ins: keep_connectors + keep_plugins
        wt2 = init_repo(tmp / "wt2")
        (wt2 / ".claude").mkdir()
        (wt2 / ".claude" / "kit.json").write_text(json.dumps({
            "orca": {"keep_connectors": True, "keep_plugins": ["kit-llm@claude-kit"]}
        }), encoding="utf-8")
        r2 = run_cli("worker_settings.py", "apply", str(wt2), "--json")
        check(r2.returncode == 0, "worker_settings apply honors kit.json overrides")
        st2 = json.loads((wt2 / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
        check("disableClaudeAiConnectors" not in st2, "keep_connectors omits disableClaudeAiConnectors")
        check("kit-llm@claude-kit" not in st2.get("enabledPlugins", {}), "keep_plugins leaves kit-llm enabled")
        check(st2["enabledPlugins"].get("kit-web-ops@claude-kit") is False, "other unused plugins still disabled")

        # bot-settings preserves existing keys, drops only the old 150000 window, NEVER adds connectors/plugins restrictions
        bot = tmp / "bot"
        (bot / ".claude").mkdir(parents=True)
        bot_st = bot / ".claude" / "settings.local.json"
        bot_st.write_text(json.dumps({"existingKey": 1, "autoCompactWindow": 150000}), encoding="utf-8")
        rb = run_cli("worker_settings.py", "bot-settings", str(bot), "--json")
        check(rb.returncode == 0, "worker_settings bot-settings exits 0")
        bst = json.loads(bot_st.read_text(encoding="utf-8"))
        check(bst == {"existingKey": 1, "promptCacheTtl": "1h"},
              "bot-settings sets promptCacheTtl, removes the old 150000 window, keeps existing keys")
        check("disableClaudeAiConnectors" not in bst and "enabledPlugins" not in bst,
              "bot-settings NEVER adds disableClaudeAiConnectors or enabledPlugins")
        bot_st.write_text(json.dumps({"autoCompactWindow": 500000}), encoding="utf-8")
        rb = run_cli("worker_settings.py", "bot-autocompact", str(bot), "--json")
        check(rb.returncode == 0 and json.loads(bot_st.read_text(encoding="utf-8")) == {"autoCompactWindow": 500000, "promptCacheTtl": "1h"},
              "the old bot-autocompact name still works and keeps an owner's own window")


def test_worker_launch():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        repo = init_repo(tmp / "repo")
        spec = tmp / "spec.md"
        spec.write_text("GOAL: x\nSCOPE: `src/app.py` | OUT: docs\nDONE WHEN: exit 0.\n", encoding="utf-8")

        # coder_default under claude-default -> explicit --model sonnet --effort medium
        r1 = run_cli("worker_launch.py", "--repo", str(repo), "--role", "coder_default", "--item", "10",
                     "--name", "feat-x", "--spec-file", str(spec), "--dry-run", "--json")
        check(r1.returncode == 0, f"worker_launch dry-run coder_default exits 0 ({r1.stderr.strip()})")
        j1 = json.loads(r1.stdout)
        start1 = j1["commands"][-1]
        check("--agent" in start1 and "claude" in start1 and "--model" in start1 and "sonnet" in start1 and "--effort" in start1,
              f"coder_default passes explicit --agent claude --model sonnet --effort medium ({start1})")
        check(any("worker_settings.py" in " ".join(c) for c in j1["commands"]),
              "worker_launch runs worker_settings.py apply before worker-start")

        # verifier under neon-verifier -> antigravity + gemini-4-neon-medium + OMITS --effort
        r2 = run_cli("worker_launch.py", "--repo", str(repo), "--role", "verifier", "--profile", "neon-verifier",
                     "--item", "10", "--worktree", f"path:{repo}", "--spec-file", str(spec), "--dry-run", "--json")
        check(r2.returncode == 0, "worker_launch dry-run neon-verifier exits 0")
        j2 = json.loads(r2.stdout)
        start2 = j2["commands"][-1]
        check(j2["agent"] == "antigravity" and j2["model"] == "gemini-4-neon-medium" and j2["effort"] is None,
              "neon-verifier resolves to antigravity/gemini-4-neon-medium with effort None")
        check("--agent" in start2 and "antigravity" in start2 and "--model" in start2 and "gemini-4-neon-medium" in start2
              and "--effort" not in start2,
              f"antigravity worker-start omits --effort ({start2})")

        # Normalizes agy -> antigravity and omits --effort
        cmd_agy = worker_launch.build_worker_start_cmd("7", "path:/tmp/wt",
                                                       {"agent": "agy", "model": "gemini-4-neon-medium", "effort": "medium"},
                                                       str(spec))
        check("antigravity" in cmd_agy and "agy" not in cmd_agy and "--effort" not in cmd_agy,
              "worker_launch normalizes agy -> antigravity and omits --effort")

        # Regression 1: parse_worktree_path unwraps Orca JSON `result` envelope
        env1 = json.dumps({"id": "1", "ok": True, "result": {"worktree": {"path": "/tmp/wt-nested"}}})
        env2 = json.dumps({"id": "2", "ok": True, "result": {"path": "/tmp/wt-direct"}})
        env3 = json.dumps({"id": "3", "ok": True, "result": {"workspace": {"path": "/tmp/wt-ws"}}})
        check(worker_launch.parse_worktree_path(env1) == "/tmp/wt-nested",
              "parse_worktree_path unwraps result.worktree.path")
        check(worker_launch.parse_worktree_path(env2) == "/tmp/wt-direct",
              "parse_worktree_path unwraps result.path")
        check(worker_launch.parse_worktree_path(env3) == "/tmp/wt-ws",
              "parse_worktree_path unwraps result.workspace.path")

        # Regression 2: --repo path:<dir> and --repo <name> --worktree path:<wt> load kit.json overrides,
        # and omitting --name still emits --name item-<n> on create
        (repo / "kit.json").write_text(json.dumps({"orca": {"profile": "neon-verifier"}}), encoding="utf-8")
        r_path = run_cli("worker_launch.py", "--repo", f"path:{repo}", "--role", "verifier", "--item", "42",
                         "--spec-file", str(spec), "--dry-run", "--json")
        check(r_path.returncode == 0, f"worker_launch --repo path:<dir> exits 0 ({r_path.stderr.strip()})")
        jp = json.loads(r_path.stdout)
        check(jp["agent"] == "antigravity" and jp["model"] == "gemini-4-neon-medium",
              "worker_launch --repo path:<dir> reads kit.json profile override")
        create_cmd = jp["commands"][0]
        check("--name" in create_cmd and "item-42" in create_cmd,
              f"worker_launch defaults --name when omitted ({create_cmd})")

        r_wt = run_cli("worker_launch.py", "--repo", "my-slug", "--role", "verifier", "--item", "42",
                       "--worktree", f"path:{repo}", "--spec-file", str(spec), "--dry-run", "--json")
        check(r_wt.returncode == 0, "worker_launch --repo <name> --worktree path:<wt> exits 0")
        jw = json.loads(r_wt.stdout)
        check(jw["agent"] == "antigravity" and jw["model"] == "gemini-4-neon-medium",
              "worker_launch resolves kit.json via --worktree main checkout when --repo is a slug")


def test_pitfalls_compact():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        repo = init_repo(tmp / "repo")
        mem = repo / ".kit" / "agent-memory" / "kit-verifier" / "MEMORY.md"
        mem.parent.mkdir(parents=True)
        mem.write_text(
            "# Verifier memory\n\n"
            "Intro line kept forever.\n\n"
            "- invoice_tax.py: old archived tax rounding pitfall\n"
            "  wrapped second line.\n"
            "- entry_two.py: second older entry.\n"
            "- entry_three.py: third recent entry.\n"
            "- entry_four.py: fourth recent entry.\n",
            encoding="utf-8",
        )
        r = run_cli("pitfalls.py", "compact", "--repo", str(repo), "--keep", "2", "--json")
        check(r.returncode == 0, f"pitfalls compact exits 0 ({r.stderr.strip()})")
        cj = json.loads(r.stdout)
        arch = mem.with_name("MEMORY-archive.md")
        check(cj["moved"] == 2 and cj["kept"] == 2 and arch.is_file(),
              f"pitfalls compact moves 2 older entries to MEMORY-archive.md ({cj})")
        mem_body = mem.read_text(encoding="utf-8")
        arch_body = arch.read_text(encoding="utf-8")
        check("Intro line kept forever." in mem_body and "entry_three.py" in mem_body and "entry_four.py" in mem_body
              and "invoice_tax.py" not in mem_body,
              "MEMORY.md keeps header and latest 2 entries")
        check("invoice_tax.py" in arch_body and "wrapped second line." in arch_body and "entry_two.py" in arch_body,
              "MEMORY-archive.md preserves older entries losslessly")

        # Idempotent second run
        r2 = run_cli("pitfalls.py", "compact", "--repo", str(repo), "--keep", "2", "--json")
        cj2 = json.loads(r2.stdout)
        check(r2.returncode == 0 and cj2["moved"] == 0, "pitfalls compact is idempotent on second run")

        # match still finds archived pitfall from MEMORY-archive.md
        spec_text = "GOAL: Fix rounding in `src/invoice_tax.py`.\nSCOPE: `src/invoice_tax.py` | OUT: docs\nDONE WHEN: exit 0.\n"
        found, _, total_n = pitfalls.match(spec_text, repo, top=5)
        check(total_n >= 4 and any("invoice_tax.py" in f["text"] and f["source"] == "verifier-memory-archive" for f in found),
              "pitfalls match searches both MEMORY.md and MEMORY-archive.md")

        # Regression 4: multi-section MEMORY.md preserves ## Recent and moves ## Old cleanly (no orphan/dropped heading)
        repo2 = init_repo(tmp / "repo2")
        mem2 = repo2 / ".kit" / "agent-memory" / "kit-verifier" / "MEMORY.md"
        mem2.parent.mkdir(parents=True)
        mem2.write_text(
            "# Memory\n\n"
            "## Old\n"
            "- e1: first old item\n"
            "- e2: second old item\n\n"
            "## Recent\n"
            "- e3: first recent item\n"
            "- e4: second recent item\n",
            encoding="utf-8",
        )
        rc = run_cli("pitfalls.py", "compact", "--repo", str(repo2), "--keep", "2", "--json")
        check(rc.returncode == 0, "pitfalls compact on multi-section MEMORY.md exits 0")
        m2_body = mem2.read_text(encoding="utf-8")
        a2_body = mem2.with_name("MEMORY-archive.md").read_text(encoding="utf-8")
        check("## Recent" in m2_body and "## Old" not in m2_body and "- e3:" in m2_body and "- e4:" in m2_body,
              f"multi-section compact preserves ## Recent and removes orphaned ## Old ({m2_body!r})")
        check("## Old" in a2_body and "- e1:" in a2_body and "- e2:" in a2_body,
              f"multi-section compact moves ## Old + e1/e2 to archive ({a2_body!r})")
        # Repeat compact is idempotent with zero duplicated headings
        rc2 = run_cli("pitfalls.py", "compact", "--repo", str(repo2), "--keep", "2", "--json")
        check(rc2.returncode == 0 and mem2.read_text(encoding="utf-8") == m2_body
              and mem2.with_name("MEMORY-archive.md").read_text(encoding="utf-8") == a2_body,
              "multi-section compact is idempotent with zero duplicated headings")


def test_claude_under_90_precheck():
    script = SCRIPTS / "claude_under_90_precheck.sh"
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        mock = tmp / "mock_night.py"

        def run_with(code_body):
            mock.write_text(f"#!/usr/bin/env python3\n{code_body}\n", encoding="utf-8")
            mock.chmod(0o755)
            env = dict(os.environ, KIT_NIGHT_PY=str(mock))
            return subprocess.run(["sh", str(script)], env=env, capture_output=True, text=True, timeout=15)

        check(run_with("print('89%')").returncode == 0, "claude_under_90_precheck exits 0 on 89%")
        check(run_with("print('89.5')").returncode == 0, "claude_under_90_precheck exits 0 on 89.5")
        check(run_with("print('90')").returncode == 1, "claude_under_90_precheck exits 1 on 90")
        check(run_with("print('94%')").returncode == 1, "claude_under_90_precheck exits 1 on 94%")
        check(run_with("print('')").returncode == 1, "claude_under_90_precheck exits 1 on empty output")
        check(run_with("import sys; sys.exit(1)").returncode == 1, "claude_under_90_precheck exits 1 on failing night.py")


def test_root_files_in_scope():
    """A SCOPE that lists files at the repo root (cli.py) and a top folder (tests/) is concrete, and
    a diff of those files is inside it; in prose a dotted word is still not a path."""
    toks = [t for t, _ in spec_gate.path_tokens("cli.py, `billing.py`, tests/ and docs/a.md", scope=True)]
    check(sorted(toks) == ["billing.py", "cli.py", "docs/a.md", "tests/"], f"scope paths include root files ({toks})")
    check([t for t, _ in spec_gate.path_tokens("e.g. v2.0, the rest", scope=True)] == [],
          "scope mode ignores e.g. and version numbers")
    check([t for t, _ in spec_gate.path_tokens("read cfg.port and Node.js docs")] == [],
          "outside SCOPE a dotted word is not a path")
    spec = ("GOAL: fix the billing rounding\nSCOPE: billing.py, tests/ | OUT: legacy.py\n"
            "DONE WHEN: `pytest` exits 0\n")
    res = spec_gate.check(spec, brief_problems=(lambda _t: [], "test"))
    check(res["tier"] == "RED" and not any(p["code"] == "SCOPE_NOT_CONCRETE" for p in res["problems"]),
          f"a RED spec scoping root files passes the concrete-SCOPE check ({res['problems']})")
    ins, outs, _ = pre_verify_gate.scope_paths(spec)
    check(pre_verify_gate.in_paths("billing.py", ins) and pre_verify_gate.in_paths("tests/test_b.py", ins),
          f"root file and folder diffs are inside SCOPE ({ins})")
    check(pre_verify_gate.in_paths("legacy.py", outs) and not pre_verify_gate.in_paths("app.py", ins),
          f"OUT root file is caught, an unlisted root file is outside SCOPE ({outs})")


if __name__ == "__main__":
    if shutil.which("git") is None:
        print("skip: no git")
        sys.exit(0)
    test_profiles()
    test_claude_models_are_aliases()
    test_spec_gate()
    test_brief_template()
    test_goldfish()
    test_pre_verify_gate()
    test_pitfalls()
    test_pitfalls_compact()
    test_handoff()
    test_drift_precheck()
    test_record_outcome()
    test_worker_settings()
    test_worker_launch()
    test_claude_under_90_precheck()
    test_root_files_in_scope()
    print(f"\n{'FAILED: ' + str(len(FAILS)) if FAILS else 'all passed'}")
    sys.exit(1 if FAILS else 0)
