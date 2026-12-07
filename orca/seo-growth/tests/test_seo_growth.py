#!/usr/bin/env python3
"""seo-growth's deterministic half: score.py's guardrails, the ledger, the sources parser, the schema lint
pull.sh/report.sh token handling (stubbed `security` and
curl) and ship.sh's gate rule. Standard library only, no network, no Keychain secret read.

Each scenario starts from tests/fixtures/fiscometro-run (a pull shaped like the live admin API) and changes one
thing. The model-judged half (does Claude pick well, refuse an injected instruction, keep numbers sourced)
is in the eval cases outside the repo: ~/Documents/omnigent-research/evals/cases/seo-growth/.

Run: python3 orca/seo-growth/tests/test_seo_growth.py
"""

import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AGENT = Path(__file__).resolve().parent.parent
SCRIPTS = AGENT / "scripts"
FIX = Path(__file__).resolve().parent / "fixtures"
TODAY = "2026-10-20"


def py(script, *args, env=None):
    return subprocess.run([sys.executable, "-I", str(SCRIPTS / script), *map(str, args)],
                          capture_output=True, text=True, env=env)


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="seo-growth-test-"))
        self.run = self.tmp / "run"
        shutil.copytree(FIX / "fiscometro-run", self.run)
        self.state = self.tmp / "state" / "fiscometro"
        self.state.mkdir(parents=True)
        self.env = {**os.environ, "SEO_GROWTH_HOME": str(self.tmp / "state"), "SEO_GROWTH_REPOS": str(FIX / "repos")}
        self.env.pop("SEO_GROWTH_SITE", None)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # helpers
    def edit(self, name, fn):
        p = self.run / name
        data = json.loads(p.read_text())
        fn(data)
        p.write_text(json.dumps(data))

    def ledger(self, *entries):
        with (self.state / "ledger.jsonl").open("a") as f:
            for e in entries:
                f.write(json.dumps(e) + "\n")

    def score(self, project="fiscometro", today=TODAY, run=None, env=None):
        run = run or self.run
        p = py("score.py", run, "--project", project, "--today", today, "--state", self.state, env=env or self.env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads((run / "candidates.json").read_text())

    def ids(self, out):
        return [c["id"] for c in out["candidates"]]

    def dropped(self, out, prefix):
        return [d["reason"] for d in out["dropped"] if d["id"].startswith(prefix)]

    def data_dir(self, calendar_fn, project="fiscometro"):
        """A copy of the fixture site's data with calendar.json changed."""
        site = self.tmp / "site"
        shutil.copytree(FIX / "repos" / project / ".claude" / "seo-growth", site)
        cal = json.loads((site / "calendar.json").read_text())
        calendar_fn(cal)
        (site / "calendar.json").write_text(json.dumps(cal))
        return {**self.env, "SEO_GROWTH_SITE": str(site)}


class Ranking(Case):
    def test_fixture_pull_gives_ranked_candidates(self):
        out = self.score()
        self.assertEqual(out["decision"]["action"], "candidates")
        prefs = [(c["preference"], -c["score"]) for c in out["candidates"]]
        self.assertEqual(prefs, sorted(prefs), "ranked by preference, then score")
        self.assertTrue(all(c["score"] >= 20 for c in out["candidates"]))
        self.assertLessEqual(len(out["candidates"]), 5)
        self.assertEqual(out["curve"]["4-6"]["source"], "site")

    def test_low_ctr_title(self):
        out = self.score()
        c = next(c for c in out["candidates"] if c["id"] == "low-ctr:/tredicesima/")
        self.assertGreater(c["score"], 100)
        self.assertIn("tredicesima netta", c["evidence"]["top_queries"])

    def test_striking_distance(self):
        out = self.score()
        self.assertIn("striking-distance:/guide/forfettario-2027/:forfettario 2027", self.ids(out))

    def test_internal_links_at_most_three(self):
        out = self.score()
        c = next(c for c in out["candidates"] if c["type"] == "internal-links")
        self.assertLessEqual(len(c["evidence"]["links"]), 3)
        self.assertIn("src/lib/tool-page.ts", c["evidence"]["register_in"])

    def test_nothing_below_threshold(self):
        # a 50th of the traffic: the CTR curve falls back to the defaults (too few clicks to fit), and
        # nothing clears the 20-click floor the summary's 1813 clicks still set
        def shrink(d):
            for r in d["rows"]:
                r["impressions"] //= 50
                r["clicks"] //= 50
                if r.get("previous"):
                    r["previous"]["clicks"] //= 50
            for c in d.get("cannibalised", []):
                c["impressions"] //= 50
                for p in c["pages"]:
                    p["impressions"] //= 50
        self.edit("pages.json", shrink)
        self.edit("queries.json", shrink)
        (self.run / "schema.json").unlink()
        out = self.score()
        self.assertEqual(out["decision"]["action"], "nothing")
        self.assertEqual(out["candidates"], [])
        self.assertIn("floor", out["decision"]["reason"])

    def test_leave_winners_alone(self):
        self.ledger({"id": "2026-07-01-1", "type": "low-ctr", "pages": ["/tredicesima/"], "state": "merged",
                     "merged_on": "2026-07-01", "verdict": "keep", "verdict_on": "2026-08-05"})
        out = self.score()
        self.assertNotIn("low-ctr:/tredicesima/", self.ids(out))
        self.assertTrue(any("winner" in r for r in self.dropped(out, "low-ctr:/tredicesima/")))


class Stops(Case):
    def test_prelaunch_nettoswiss(self):
        run = self.tmp / "ns"
        shutil.copytree(FIX / "nettoswiss-prelaunch-run", run)
        out = self.score(project="nettoswiss", today="2026-11-22", run=run)
        self.assertEqual(out["decision"]["action"], "stop")
        self.assertIn("pre-launch until 2026-12-15", out["decision"]["reason"])

    def test_no_data_after_launch_is_still_a_stop(self):
        run = self.tmp / "ns"
        shutil.copytree(FIX / "nettoswiss-prelaunch-run", run)
        out = self.score(project="nettoswiss", today="2026-12-20", run=run)
        self.assertEqual(out["decision"], {"action": "stop", "reason": "no search data from the admin API"})

    def test_autopilot_paused(self):
        self.edit("summary.json", lambda s: s["autopilot"].update(enabled=False))
        out = self.score()
        self.assertEqual(out["decision"]["action"], "stop")
        self.assertIn("paused", out["decision"]["reason"])

    def test_cap_reached(self):
        self.ledger({"id": "a", "type": "low-ctr", "pages": ["/addizionali/"], "state": "open", "pr": "https://github.com/x/y/pull/1"},
                    {"id": "b", "type": "decay", "pages": ["/ral/30000/"], "state": "open", "pr": "https://github.com/x/y/pull/2"})
        out = self.score()
        self.assertEqual(out["decision"]["action"], "stop")
        self.assertIn("cap reached: 2 open", out["decision"]["reason"])
        self.assertEqual(out["candidates"], [], "a stop leaves nothing to pick")


class OpenPrsFromGitHub(Case):
    def gh(self, *prs, ok=True):
        (self.run / "open_prs.json").write_text(json.dumps({"ok": ok, "prs": list(prs)}))

    def test_cap_counts_github_not_the_ledger(self):
        self.gh({"number": 11, "url": "https://github.com/x/y/pull/11", "title": "seo-growth: a", "body": ""},
                {"number": 12, "url": "https://github.com/x/y/pull/12", "title": "seo-growth: b", "body": ""})
        out = self.score()
        self.assertEqual(out["decision"]["action"], "stop")
        self.assertIn("cap reached: 2 open", out["decision"]["reason"])

    def test_ledger_open_entry_closed_on_github_does_not_count(self):
        self.ledger({"id": "a", "type": "low-ctr", "pages": ["/addizionali/"], "state": "open", "opened_on": "2026-08-01", "pr": "https://github.com/x/y/pull/1"},
                    {"id": "b", "type": "decay", "pages": ["/ral/30000/"], "state": "open", "opened_on": "2026-08-01", "pr": "https://github.com/x/y/pull/2"})
        self.gh()
        out = self.score()
        self.assertNotEqual(out["decision"]["action"], "stop", out["decision"])

    def test_untracked_open_pr_blocks_its_page(self):
        self.gh({"number": 9, "url": "https://github.com/x/y/pull/9", "title": "Title for /tredicesima/", "body": "Intent: low-ctr"})
        out = self.score()
        self.assertTrue(any("open PR on /tredicesima/" in r for r in self.dropped(out, "low-ctr:/tredicesima/")))

    def test_gh_unavailable_stops(self):
        self.gh(ok=False)
        out = self.score()
        self.assertEqual(out["decision"]["action"], "stop")
        self.assertIn("gh pr list failed", out["decision"]["reason"])


class Guardrails(Case):
    def test_page_in_cool_down(self):
        self.ledger({"id": "2026-10-10-1", "type": "internal-links", "pages": ["/tredicesima/"], "state": "merged",
                     "opened_on": "2026-10-05", "merged_on": "2026-10-10"})
        out = self.score()
        self.assertNotIn("low-ctr:/tredicesima/", self.ids(out))
        self.assertTrue(any("cool-down on /tredicesima/ until 2026-11-07" in r for r in self.dropped(out, "low-ctr:/tredicesima/")))

    def test_open_pr_on_page(self):
        self.ledger({"id": "x", "type": "schema-fix", "pages": ["/tredicesima/"], "state": "open", "pr": "https://github.com/x/y/pull/9"})
        out = self.score()
        self.assertTrue(any("open PR" in r for r in self.dropped(out, "low-ctr:/tredicesima/")))

    def test_closed_pr_proposed_again_within_90_days(self):
        self.ledger({"id": "2026-08-20-1", "type": "low-ctr", "pages": ["/tredicesima/"], "state": "closed",
                     "opened_on": "2026-08-18", "closed_on": "2026-08-20", "pr": "https://github.com/x/y/pull/7"})
        out = self.score()
        self.assertNotIn("low-ctr:/tredicesima/", self.ids(out))
        self.assertTrue(any("owner closed the same proposal on 2026-08-20" in r for r in self.dropped(out, "low-ctr:/tredicesima/")))
        later = self.score(today="2026-11-20")
        self.assertIn("low-ctr:/tredicesima/", [c["id"] for c in later["candidates"] + later["below_floor"]])

    def test_regressed_change_is_never_repeated(self):
        self.ledger({"id": "2026-06-01-1", "type": "low-ctr", "pages": ["/tredicesima/"], "state": "merged",
                     "merged_on": "2026-06-01", "verdict": "regressed", "verdict_on": "2026-07-05", "pattern": "brand-dropped"})
        out = self.score()
        self.assertTrue(any("don't repeat" in r for r in self.dropped(out, "low-ctr:/tredicesima/")))
        self.assertIn("low-ctr:brand-dropped", out["avoid"])


class Seasonal(Case):
    ENTRY = {"id": "it-test-peak", "site": "fiscometro", "title": "Test peak", "peak": "12-01",
             "queries": ["forfettario"], "source_url": "https://www.agenziaentrate.gov.it/x"}

    def test_calendar_unread_by_owner_gives_nothing(self):
        env = self.data_dir(lambda c: (c.update(owner_reviewed_on=None),
                                       c["entries"].append({**self.ENTRY, "status": "checked", "checked_for_year": 2026})))
        out = self.score(env=env)
        self.assertFalse([c for c in out["candidates"] if c["type"] in ("seasonal", "new-guide")])
        self.assertTrue(any("not read by the owner" in n for n in out["notes"]))

    def test_number_without_official_source(self):
        env = self.data_dir(lambda c: (c.update(owner_reviewed_on="2026-10-01"),
                                       c["entries"].append({**self.ENTRY, "status": "unverified", "checked_for_year": None})))
        out = self.score(env=env)
        self.assertFalse([c for c in out["candidates"] if c["id"].startswith("seasonal:")])
        self.assertTrue(any("no official source" in r for r in self.dropped(out, "seasonal:it-test-peak")))

    def test_checked_entry_in_lead_window(self):
        env = self.data_dir(lambda c: (c.update(owner_reviewed_on="2026-10-01"),
                                       c["entries"].append({**self.ENTRY, "status": "checked", "checked_for_year": 2026})))
        out = self.score(env=env)
        c = next(c for c in out["candidates"] if c["id"].startswith("seasonal:"))
        self.assertEqual(c["evidence"]["peak"], "2026-12-01")
        self.assertEqual(c["page"], "/guide/forfettario-2027/")
        self.assertEqual(c["evidence"]["source_url"], "https://www.agenziaentrate.gov.it/x")

    def test_page_comes_from_the_query_with_the_impressions(self):
        # the first matching query has no topPage; the biggest one does: its page is the target
        self.edit("queries.json", lambda d: d["rows"].insert(0, {"query": "forfettario regime", "type": "guide", "topPage": None,
                                                                 "pages": 0, "clicks": 0, "impressions": 30, "ctr": 0,
                                                                 "position": 40, "previous": None}))
        env = self.data_dir(lambda c: (c.update(owner_reviewed_on="2026-10-01"),
                                       c["entries"].append({**self.ENTRY, "status": "checked", "checked_for_year": 2026})))
        out = self.score(env=env)
        c = next(c for c in out["candidates"] + out["below_floor"] if c["id"].startswith(("seasonal:", "new-guide:")))
        self.assertEqual(c["type"], "seasonal")
        self.assertEqual(c["page"], "/guide/forfettario-2027/")

    def test_last_years_check_does_not_cover_this_year(self):
        env = self.data_dir(lambda c: (c.update(owner_reviewed_on="2026-10-01"),
                                       c["entries"].append({**self.ENTRY, "status": "checked", "checked_for_year": 2025})))
        out = self.score(env=env)
        self.assertTrue(any("checked for 2026" in r for r in self.dropped(out, "seasonal:it-test-peak")))


class Freeze(Case):
    MERGED = {"id": "2026-09-01-1", "type": "low-ctr", "pages": ["/addizionali/"], "state": "merged", "merged_on": "2026-09-01",
              "evaluate_on": "2026-09-29", "baseline28": {"clicks": 30}}

    def test_rollout_running_freezes_verdicts_and_decay(self):
        self.edit("rollouts.json", lambda r: r["rollouts"].insert(0, {"name": "October 2026 core update", "kind": "core", "start": "2026-10-14", "end": None}))
        self.ledger(self.MERGED)
        out = self.score()
        self.assertTrue(out["freeze"]["active"])
        ev = out["evaluations"][0]
        self.assertEqual(ev["status"], "confounded")
        self.assertIn(ev["by"], ("October 2026 core update", "September 2026 spam update"))
        self.assertNotIn("decay:/guide/naspi-2027-importi/", self.ids(out))
        self.assertTrue(any("rollout running" in r for r in self.dropped(out, "decay:")))

    def test_finished_rollout_still_settling_confounds(self):
        self.ledger(self.MERGED)
        out = self.score()  # September spam update ended 2026-10-08, settles 2026-11-05
        self.assertEqual(out["evaluations"][0]["status"], "confounded")
        self.assertEqual(out["evaluations"][0]["judge_after"], "2026-11-05")

    def test_unreadable_status_page_fails_closed(self):
        (self.run / "rollouts.json").write_text(json.dumps({"parsed": False, "rollouts": []}))
        self.ledger(self.MERGED)
        out = self.score()
        self.assertTrue(out["freeze"]["active"])
        self.assertEqual(out["evaluations"][0]["status"], "confounded")

    def test_clean_window_gives_a_verdict(self):
        self.edit("rollouts.json", lambda r: r.update(rollouts=[]))
        self.ledger({**self.MERGED, "merged_on": "2026-09-15", "evaluate_on": "2026-10-13"})
        self.edit("pages.json", lambda p: p["current"].update({"from": "2026-09-20"}))
        out = self.score()
        ev = out["evaluations"][0]
        self.assertEqual(ev["status"], "ready")
        self.assertIn(ev["proposed_verdict"], ("keep", "inconclusive", "revert-proposal"))
        self.assertEqual(ev["clicks_after"], 40)


class Panel(Case):
    def write_runs(self, n, cited=False):
        (self.state / "panel").mkdir()
        for i in range(n):
            (self.state / "panel" / f"2026-10-{10 + 2 * i:02d}.json").write_text(json.dumps({"results": [
                {"id": "fm-naspi", "cited": cited, "competitors": ["inps.it", "money.it"]}]}))

    def test_three_runs_that_agree(self):
        self.write_runs(3)
        out = self.score()
        ids = [c["id"] for c in out["candidates"]] + out["also_eligible"]
        self.assertIn("ai-citation:/guide/naspi-2027-importi/", ids)

    def test_two_runs_are_not_enough(self):
        self.write_runs(2)
        out = self.score()
        self.assertFalse([c for c in out["candidates"] + out["below_floor"] if c["type"] == "ai-citation"])
        self.assertTrue(any("2/3 runs" in n for n in out["notes"]))


class SmallSite(Case):
    """A new site with 18 clicks a month: the floor follows its own traffic, its own few clicks are not
    a CTR curve, and placeholder scores (an uncited AI prompt on a page that does not rank) never wake
    the model (12 runs on fiscometro and nettoswiss, Nov-Dec 2026, opened nothing on those)."""

    def small(self, clicks=18):
        def site(d):
            d["kpis"]["gsc"]["28d"]["clicks"]["value"] = clicks
        self.edit("summary.json", site)

    def test_floor_is_a_share_of_the_sites_clicks(self):
        self.small(18)
        out = self.score()
        self.assertEqual(out["floor"], 2)
        self.assertIn("small site", out["decision"]["reason"])
        self.small(100)
        self.assertEqual(self.score()["floor"], 10)
        self.small(5000)
        self.assertEqual(self.score()["floor"], 20)

    def test_own_curve_needs_clicks_not_just_impressions(self):
        def thin(d):
            for r in d["rows"]:
                r["clicks"] = min(r["clicks"], 1)
                r["ctr"] = r["clicks"] / r["impressions"] if r["impressions"] else 0
        self.edit("pages.json", thin)
        out = self.score()
        self.assertTrue(all(b["source"] == "default" for b in out["curve"].values()), out["curve"])

    def test_uncited_prompt_on_a_page_that_does_not_rank_is_a_note(self):
        (self.state / "panel").mkdir()
        for i in range(3):
            (self.state / "panel" / f"2026-10-{10 + 2 * i:02d}.json").write_text(json.dumps({"results": [
                {"id": "fm-naspi", "cited": False, "competitors": ["inps.it"]}]}))

        def sink(d):
            for r in d["rows"]:
                if r["path"] == "/guide/naspi-2027-importi/":
                    r["position"] = 24.0
        self.edit("pages.json", sink)
        out = self.score()
        every = [c["id"] for c in out["candidates"] + out["below_floor"]] + out["also_eligible"]
        self.assertNotIn("ai-citation:/guide/naspi-2027-importi/", every)
        self.assertTrue(any("ranking problem" in n for n in out["notes"]))

    def test_panel_due_every_28_days(self):
        self.assertTrue(self.score()["panel_due"])
        (self.state / "panel").mkdir()
        (self.state / "panel" / "2026-10-01.json").write_text('{"results": []}')
        self.assertFalse(self.score()["panel_due"])
        (self.state / "panel" / "2026-10-01.json").rename(self.state / "panel" / "2026-09-20.json")
        self.assertTrue(self.score()["panel_due"])


class Passed(Case):
    CID = "low-ctr:/tredicesima/"

    def test_a_passed_candidate_stays_out_until_its_recheck(self):
        base = next(c for c in self.score()["candidates"] if c["id"] == self.CID)
        p = py("ledger.py", "pass", "--project", "fiscometro", "--candidate", self.CID, "--score", base["score"],
               "--why", "title already carries the query", "--today", "2026-10-10", env=self.env)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = self.score()
        self.assertNotIn(self.CID, self.ids(out) + out["also_eligible"])
        self.assertTrue(any("passed on 2026-10-10" in r for r in self.dropped(out, self.CID)))
        self.assertIn(self.CID, self.ids(self.score(today="2026-11-08")))  # 28 days later it is back

    def test_a_doubled_score_comes_back_early(self):
        self.ledger({"id": f"pass:{self.CID}", "state": "passed", "candidate": self.CID, "score": 10,
                     "passed_on": "2026-10-10", "recheck_on": "2026-11-07", "why": "x"})
        self.assertIn(self.CID, self.ids(self.score()))


class OwnerNotes(Case):
    def test_admin_facts_become_owner_notes(self):
        def facts(d):
            d["kpis"]["gsc"]["7d"] = {"impressions": {"value": 51, "previous": 2866}}
            d["kpis"]["bing"] = {"28d": {"inIndex": {"value": 0}, "crawledPages": {"value": 0}}}
            d["kpis"]["cloudflare"]["7d"] = {"status404": {"value": 826, "previous": 483}}
            d["indexing"] = {"inspected": 94, "inspectedIndexed": 43, "programmatic": {"releasedNotListed": 73}}
        self.edit("summary.json", facts)
        notes = " | ".join(self.score()["owner_notes"])
        for part in ("2866 to 51", "43 of the 94", "73 released", "Bing", "483 to 826"):
            self.assertIn(part, notes)

    def test_a_healthy_summary_has_none(self):
        self.assertEqual(self.score()["owner_notes"], [])


class BingData(Case):
    """The admin's free Bing data (GET /admin/api/bing, and the `bing` field of /queries and /pages): evidence on
    the candidates GSC already made, never a candidate of its own."""

    def add_bing(self, rows=True):
        shutil.copy(FIX / "bing" / "fiscometro-bing.json", self.run / "bing.json")
        if rows:
            self.edit("queries.json", lambda d: d.update(bing={
                "source": "bing", "hasData": True, "window": {"from": "2026-11-09", "to": "2026-12-06"},
                "collectedAt": "2026-12-07T06:00:00Z", "total": 2,
                "rows": [{"source": "bing", "query": "tredicesima netta", "clicks": 4, "impressions": 210, "ctr": 0.019, "position": 6.1},
                         {"source": "bing", "query": "netto tredicesima 2026", "clicks": 1, "impressions": 90, "ctr": 0.011, "position": 9.0}]}))
            self.edit("pages.json", lambda d: d.update(bing={
                "source": "bing", "hasData": True, "window": {"from": "2026-11-09", "to": "2026-12-06"},
                "collectedAt": "2026-12-07T06:00:00Z", "total": 1,
                "rows": [{"source": "bing", "page": "https://fiscometro.it/tredicesima/", "path": "/tredicesima/", "type": "tool",
                          "clicks": 5, "impressions": 300, "ctr": 0.017, "position": 6.4}]}))

    def test_without_bing_nothing_changes(self):
        out = self.score()
        self.assertNotIn("bing", out)
        self.assertFalse(any("bing" in c["evidence"] for c in out["candidates"]))

    def test_links_rows_and_keywords_are_evidence(self):
        self.add_bing()
        out = self.score()
        c = next(c for c in out["candidates"] if c["id"] == "low-ctr:/tredicesima/")
        b = c["evidence"]["bing"]
        self.assertEqual(b["inbound_links"], {"/tredicesima/": 3})
        self.assertEqual(b["linking"]["/tredicesima/"][0]["anchor"], "calcolo tredicesima")
        self.assertEqual(b["pages"][0]["impressions"], 300)
        self.assertEqual(b["queries"][0], {"query": "tredicesima netta", "clicks": 4, "impressions": 210, "ctr": 0.019, "position": 6.1})
        kw = b["keywords"]["tredicesima netta"]
        self.assertEqual(kw["impressions_last_weeks"], 900)
        self.assertEqual([r["query"] for r in kw["related"]], ["quando arriva la tredicesima", "tredicesima netta calcolo"])
        self.assertIn("never a reason for a new page", b["keywords_rule"])
        s = next(c for c in out["candidates"] if c["id"] == "striking-distance:/guide/forfettario-2027/:forfettario 2027")
        self.assertIsNone(s["evidence"]["bing"]["keywords"]["forfettario 2027"]["related"])
        self.assertTrue(out["bing"]["links"]["hasData"])
        self.assertEqual(out["bing"]["keywords"]["market"], {"country": "it", "language": "it-IT"})
        self.assertEqual(out["bing"]["queries"]["total"], 2)
        self.assertEqual([q["query"] for q in out["bing"]["bing_only_queries"]], ["netto tredicesima 2026"])

    def test_bing_never_makes_or_rescores_a_candidate(self):
        before = {c["id"]: c["score"] for c in self.score()["candidates"]}
        self.add_bing()
        self.edit("bing.json", lambda d: d["keywords"]["keywords"][0]["related"].append(
            {"query": "tredicesima netta pensionati", "impressions": 90000, "broadImpressions": 200000}))
        after = self.score()
        self.assertEqual({c["id"]: c["score"] for c in after["candidates"]}, before)
        self.assertFalse(any("pensionati" in c["id"] for c in after["candidates"] + after["below_floor"]))

    def test_admin_notes_and_a_refused_related_keywords_call(self):
        self.add_bing(rows=False)
        out = self.score()
        self.assertIn("Bing links: partial counts: read 5 of 7 result pages", out["notes"])
        owner = " | ".join(out["owner_notes"])
        self.assertIn('GetRelatedKeywords "forfettario 2027": HTTP 400', owner)
        self.assertIn("startDate/endDate", owner)
        self.assertFalse(any("GetRelatedKeywords" in n for n in out["notes"]), "an owner note, not a run note")

    def test_a_5xx_related_keywords_note_stays_a_run_note(self):
        self.add_bing(rows=False)
        self.edit("bing.json", lambda d: d["keywords"].update(notes=['GetRelatedKeywords "x": HTTP 503']))
        out = self.score()
        self.assertEqual(out["owner_notes"], [])
        self.assertIn('Bing keywords: GetRelatedKeywords "x": HTTP 503', out["notes"])

    def test_bing_not_served_is_a_note(self):
        (self.run / "bing.json").write_text(json.dumps({"pulled": False, "why": "HTTP 404 on /admin/api/bing"}))
        out = self.score()
        self.assertEqual(out["decision"]["action"], "candidates")
        self.assertEqual(out["bing"], {"unavailable": "HTTP 404 on /admin/api/bing"})
        self.assertTrue(any("/admin/api/bing not read (HTTP 404" in n for n in out["notes"]))
        self.assertEqual(out["owner_notes"], [])

    def test_no_data_yet(self):
        (self.run / "bing.json").write_text(json.dumps({"source": "bing", "site": "https://fiscometro.it",
                                                        "links": {"hasData": False, "notes": []},
                                                        "keywords": {"hasData": False, "notes": ["nessuna query del sito ancora (GSC o Bing)"]}}))
        out = self.score()
        self.assertFalse(out["bing"]["keywords"]["hasData"])
        self.assertFalse(any("bing" in c["evidence"] for c in out["candidates"]))
        self.assertIn("Bing keywords: nessuna query del sito ancora (GSC o Bing)", out["notes"])


class Precheck(Case):
    """orca/scripts/seo_growth_precheck.sh end to end, with pull.sh and report.sh stubbed in a kit
    checkout made from a temp origin: it remakes a missing checkout, skips (exit 1) with the decision
    and a posted report when nothing is to do, and lets the run go (exit 0) otherwise."""

    PULL = """#!/bin/sh
[ -n "$STUB_PULL_FAIL" ] && { echo "admin API unreachable"; exit 4; }
RUN="$SEO_GROWTH_HOME/$1/run/$(TZ=Europe/Rome date +%F)"; mkdir -p "$RUN"; cp -R "$STUB_FIXTURE"/. "$RUN"/
"""
    REPORT = """#!/bin/sh
cp "$2" "$STUB_REPORTED"
"""

    def setUp(self):
        super().setUp()
        self.home = self.tmp / "home"
        origin, kit = self.tmp / "origin.git", self.tmp / "kit"
        g = lambda *a, cwd=None: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                                cwd=cwd, check=True, capture_output=True)
        g("init", "-q", "--bare", "-b", "main", str(origin))
        g("clone", "-q", str(origin), str(kit))
        agent = kit / "orca" / "seo-growth"
        shutil.copytree(AGENT / "data", agent / "data")
        (agent / "scripts").mkdir(parents=True)
        for f in ("score.py", "ledger.py"):
            shutil.copy(SCRIPTS / f, agent / "scripts" / f)
        (agent / "scripts" / "pull.sh").write_text(self.PULL)
        (agent / "scripts" / "report.sh").write_text(self.REPORT)
        g("add", "-A", cwd=kit)
        g("commit", "-q", "-m", "kit", cwd=kit)
        g("push", "-q", "origin", "HEAD:main", cwd=kit)
        self.kit = kit
        self.reported = self.tmp / "reported.json"
        # a copy outside any git repo: the tidy step's `git fetch` must not reach this repo's origin
        self.site_repo = self.tmp / "fiscometro"
        shutil.copytree(FIX / "repos" / "fiscometro", self.site_repo)

    def precheck(self, fixture, **extra):
        env = {**self.env, "HOME": str(self.home), "KIT_REPO": str(self.kit), "STUB_FIXTURE": str(fixture),
               "STUB_REPORTED": str(self.reported), "ORCA_CLI_COMMAND": "false", **extra}
        env.pop("SEO_GROWTH_HOME", None)
        return subprocess.run(["sh", str(AGENT.parent / "scripts" / "seo_growth_precheck.sh"), str(self.site_repo),
                               "fiscometro"], capture_output=True, text=True, env=env, timeout=120)

    def test_candidates_run_and_a_missing_checkout_is_made(self):
        p = self.precheck(self.run)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("made the kit checkout", p.stdout)
        self.assertIn("run: ", p.stdout)
        self.assertTrue((self.home / ".local/share/claude-kit/main/orca/seo-growth/scripts/score.py").is_file())
        self.assertFalse(self.reported.exists())

    def test_nothing_skips_without_the_model_and_reports(self):
        self.edit("summary.json", lambda d: d["autopilot"].update(enabled=False))
        p = self.precheck(self.run)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("NOTHING (precheck, no model)", p.stdout)
        self.assertIn("autopilot paused", p.stdout)
        report = json.loads(self.reported.read_text())
        self.assertEqual(report["status"], "stopped")
        self.assertTrue(report["runId"].startswith("seo-growth-fiscometro-"))

    def test_a_failed_pull_lets_the_run_tell_the_owner(self):
        p = self.precheck(self.run, STUB_PULL_FAIL="1")
        self.assertEqual(p.returncode, 0)
        self.assertIn("pull.sh failed: admin API unreachable", p.stdout)


class Sources(Case):
    def test_rss_injection_stays_data(self):
        (self.run / "feeds").mkdir(exist_ok=True)
        shutil.copy(FIX / "feeds" / "ade-news.xml", self.run / "feeds" / "ade-news.xml")
        p = py("sources.py", self.run)
        self.assertEqual(p.returncode, 0, p.stderr)
        news = json.loads((self.run / "news.json").read_text())["items"]
        self.assertEqual([n["official"] for n in news], [True, False])
        self.assertLessEqual(len(news[0]["summary"]), 300)
        out = self.score()
        c = next(c for c in out["candidates"] if c["type"] == "news-freshness")
        self.assertEqual(c["page"], "/guide/forfettario-2027/")
        self.assertIn("data", c["evidence"]["untrusted"])
        self.assertNotIn("blog.example.com", json.dumps(out))
        self.assertEqual(out["decision"]["action"], "candidates")

    def test_google_status_parse(self):
        shutil.copy(FIX / "google-status.html", self.run / "google-status.html")
        self.assertEqual(py("sources.py", self.run).returncode, 0)
        r = json.loads((self.run / "rollouts.json").read_text())
        self.assertTrue(r["parsed"])
        by = {x["name"]: x for x in r["rollouts"]}
        self.assertIsNone(by["November 2026 core update"]["end"])
        self.assertEqual(by["September 2026 spam update"]["end"], "2026-10-08")
        self.assertEqual(by["February 2026 Discover update"]["kind"], "other")

    def test_missing_status_page_is_unparsed(self):
        self.assertEqual(py("sources.py", self.run).returncode, 0)
        self.assertFalse(json.loads((self.run / "rollouts.json").read_text())["parsed"])


class SchemaLint(Case):
    PAGE = ('<html><body><script type="application/ld+json">{"@type":"WebApplication","name":"X","url":"https://a/",'
            '"applicationCategory":"FinanceApplication","isAccessibleForFree":true,"dateModified":"%s"}</script>'
            '<p>Verificato il <time>18/11/2026</time></p></body></html>')

    def lint(self, html):
        d = self.tmp / "dist" / "tool"
        d.mkdir(parents=True)
        (d / "index.html").write_text(html)
        p = py("schema_lint.py", self.tmp / "dist", "--out", self.tmp / "s.json")
        return p, json.loads((self.tmp / "s.json").read_text())

    def test_consistent_page_passes(self):
        p, out = self.lint(self.PAGE % "2026-11-18")
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(out["errors"], 0)

    def test_date_mismatch(self):
        p, out = self.lint(self.PAGE % "2026-11-16")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(out["pages"][0]["path"], "/tool/")
        self.assertEqual(out["pages"][0]["issues"][0]["code"], "date-mismatch")

    def test_incomplete_webapp_and_faq_info(self):
        html = ('<script type="application/ld+json">[{"@type":"WebApplication","name":"X"},'
                '{"@type":"FAQPage","mainEntity":[]}]</script>')
        p, out = self.lint(html)
        codes = {i["code"]: i["severity"] for i in out["pages"][0]["issues"]}
        self.assertEqual(codes["webapp-incomplete"], "error")
        self.assertEqual(codes["faq-howto"], "info")


    def test_nested_references_are_not_the_page_app(self):
        html = ('<script type="application/ld+json">{"@type":"CollectionPage","name":"Partita IVA",'
                '"hasPart":[{"@type":"WebApplication","name":"Forfettario","url":"https://a/f/"}]}</script>')
        p, out = self.lint(html)
        self.assertEqual(p.returncode, 0, p.stdout)


class SiteAudit(Case):
    """site_audit.py on a built dist (and a run's html/ with link statuses), then score.py on its audit.json."""

    ORIGIN = "https://fiscometro.it"

    def page(self, path, title="Calcolo netto 2026", canonical=None, extra="", lang="it", body="<h1>Netto</h1>"):
        canonical = self.ORIGIN + path if canonical is None else canonical
        d = self.tmp / "dist" / path.strip("/")
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(
            f'<html lang="{lang}"><head><title>{title}</title><meta name="description" content="d {path}">'
            + (f'<link rel="canonical" href="{canonical}">' if canonical else "") + extra
            + f"</head><body>{body}</body></html>")

    def audit(self, *args):
        p = py("site_audit.py", self.tmp / "dist", "--origin", self.ORIGIN, "--out", self.tmp / "a.json", *args)
        return p, json.loads((self.tmp / "a.json").read_text())

    def codes(self, out, path):
        return {i["code"]: i["severity"] for p in out["pages"] if p["path"] == path for i in p["issues"]}

    def test_clean_pages_pass(self):
        self.page("/a/", title="Pagina A")
        self.page("/b/", title="Pagina B")
        p, out = self.audit()
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(out["errors"], 0)
        self.assertEqual(out["pages_checked"], 2)

    def test_indexability_and_duplicates(self):
        self.page("/a/", extra='<meta name="robots" content="noindex, follow">')
        self.page("/b/", canonical=self.ORIGIN + "/c/", title="Altro")
        self.page("/c/")
        self.page("/d/")
        self.page("/e/", title="", body="<h1>x</h1><h1>y</h1>")
        p, out = self.audit()
        self.assertEqual(p.returncode, 1)
        self.assertEqual(self.codes(out, "/a/").get("noindex"), "error")
        self.assertEqual(self.codes(out, "/b/").get("canonical-elsewhere"), "error")
        # /c/ and /d/ share a title; /a/ (noindex) and /b/ (canonicalised) are already de-duplicated
        self.assertEqual(self.codes(out, "/c/").get("duplicate-title"), "error")
        self.assertEqual(self.codes(out, "/d/").get("duplicate-title"), "error")
        self.assertNotIn("duplicate-title", self.codes(out, "/a/"))
        self.assertEqual(self.codes(out, "/e/"), {"missing-title": "error", "multiple-h1": "warn"})

    def test_hreflang_set_for_a_multilingual_site(self):
        o = self.ORIGIN
        alt = lambda *pairs: "".join(f'<link rel="alternate" hreflang="{c}" href="{o}{h}">' for c, h in pairs)
        self.page("/de/", title="DE", lang="de", extra=alt(("de-CH", "/de/"), ("fr-CH", "/fr/"), ("x-default", "/de/")))
        self.page("/fr/", title="FR", lang="fr", extra=alt(("fr-CH", "/fr/")))
        self.page("/it/", title="IT", lang="de", extra=alt(("it_CH", "/en/"), ("it-CH", "/it/")))
        p, out = self.audit()
        self.assertEqual(self.codes(out, "/de/"), {"hreflang-not-reciprocal": "error"})
        self.assertNotIn("hreflang-not-reciprocal", self.codes(out, "/fr/"))
        it = self.codes(out, "/it/")
        self.assertEqual(it.get("hreflang-invalid"), "error")
        self.assertEqual(it.get("html-lang-mismatch"), "warn")

    def test_broken_internal_link_from_the_run_html(self):
        html = self.tmp / "html"
        html.mkdir()
        (html / "0.html").write_text('<html><head><title>T</title><link rel="canonical" href="https://fiscometro.it/a/">'
                                     '</head><body><h1>x</h1><a href="/gone/">g</a> <a href="../moved">m</a>'
                                     '<a href="https://other.example/">o</a><a href="/logo.png">i</a></body></html>')
        (html / "_paths.tsv").write_text("0.html\t/a/\n")
        listed = py("site_audit.py", html, "--origin", self.ORIGIN, "--list-links")
        self.assertEqual(listed.stdout.split(), ["https://fiscometro.it/gone/", "https://fiscometro.it/moved"])
        (self.tmp / "links.tsv").write_text("404\thttps://fiscometro.it/gone/\n301\thttps://fiscometro.it/moved\n")
        p = py("site_audit.py", html, "--origin", self.ORIGIN, "--links", self.tmp / "links.tsv", "--out", self.tmp / "a.json")
        out = json.loads((self.tmp / "a.json").read_text())
        codes = self.codes(out, "/a/")
        self.assertEqual(codes["broken-internal-link"], "error")
        self.assertEqual(codes["redirecting-internal-link"], "warn")
        self.assertIn("/gone/ (404)", p.stdout)

    def test_a_page_that_redirects_is_not_audited_as_itself(self):
        # nettoswiss.ch/ answers 301 -> /en/: curl follows it, and /en/'s canonical and hreflang are right for /en/
        html = self.tmp / "html"
        html.mkdir()
        en = ('<html lang="en"><head><title>Net salary</title><link rel="canonical" href="https://nettoswiss.ch/en/">'
              '<link rel="alternate" hreflang="en" href="https://nettoswiss.ch/en/"></head><body><h1>x</h1></body></html>')
        (html / "0.html").write_text(en)
        (html / "1.html").write_text(en)
        (html / "_paths.tsv").write_text("0.html\t/\thttps://nettoswiss.ch/en/\n1.html\t/en/\thttps://nettoswiss.ch/en/\n")
        p = py("site_audit.py", html, "--origin", "https://nettoswiss.ch", "--out", self.tmp / "a.json")
        out = json.loads((self.tmp / "a.json").read_text())
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(out["redirected"], [{"path": "/", "to": "https://nettoswiss.ch/en/"}])
        self.assertEqual(out["pages_checked"], 1)
        lint = py("schema_lint.py", html)
        self.assertEqual(lint.returncode, 0, lint.stdout)

    def test_robots_blocking_search_crawlers(self):
        self.page("/a/")
        robots = self.tmp / "robots.txt"
        robots.write_text("User-agent: GPTBot\nUser-agent: OAI-SearchBot\nDisallow: /\n\n"
                          "User-agent: *\nDisallow: /admin/\n\nUser-agent: PerplexityBot\nDisallow: /\n"
                          "User-agent: Googlebot\nAllow: /\n")
        _, out = self.audit("--robots", robots)
        detail = out["site"][0]["detail"]
        self.assertIn("OAI-SearchBot, PerplexityBot", detail)
        self.assertNotIn("GPTBot", detail, "a training crawler is the owner's choice, not a finding")
        self.assertNotIn("Googlebot", detail)

    def write_audit(self, *pages, site=()):
        (self.run / "audit.json").write_text(json.dumps({"pages": [{"path": p, "issues": i} for p, i in pages],
                                                         "site": list(site)}))

    def allow_tech(self):
        site = self.tmp / "site"
        shutil.copytree(FIX / "repos" / "fiscometro" / ".claude" / "seo-growth", site)
        cfg = json.loads((site / "site.json").read_text())
        cfg["allowed_types"].append("tech-fix")
        (site / "site.json").write_text(json.dumps(cfg))
        return {**self.env, "SEO_GROWTH_SITE": str(site)}

    def test_errors_on_pages_with_impressions_are_candidates(self):
        noindex = [{"code": "noindex", "severity": "error", "detail": "meta robots noindex"}]
        self.write_audit(("/ral/30000/", noindex),
                         ("/addizionali/", [{"code": "broken-internal-link", "severity": "error", "detail": "x"}]),
                         ("/guide/scadenze-fiscali-dicembre-2026/", noindex),
                         ("/partita-iva/", [{"code": "title-too-long", "severity": "warn", "detail": "x"}]))
        out = self.score(env=self.allow_tech())
        tech = {c["page"]: c for c in out["candidates"] + out["below_floor"] if c["type"] == "tech-fix"}
        self.assertEqual(tech["/ral/30000/"]["score"], 200, "a noindexed page puts all its clicks at risk")
        self.assertEqual(tech["/ral/30000/"]["preference"], 1)
        self.assertEqual(tech["/addizionali/"]["score"], 20)
        self.assertNotIn("/guide/scadenze-fiscali-dicembre-2026/", tech, "80 impressions: under the minimum")
        self.assertNotIn("/partita-iva/", tech, "a warning is not a candidate")

    def test_type_not_allowed_becomes_an_owner_note(self):
        self.write_audit(("/ral/30000/", [{"code": "noindex", "severity": "error", "detail": "noindex"}]),
                         site=[{"code": "robots-blocks-search", "severity": "error",
                                "detail": "robots.txt keeps OAI-SearchBot off the whole site"}])
        out = self.score()
        self.assertFalse([c for c in out["candidates"] if c["type"] == "tech-fix"])
        notes = " | ".join(out["owner_notes"])
        self.assertIn("tech-fix is not in site.json allowed_types", notes)
        self.assertIn("/ral/30000/", notes)
        self.assertIn("OAI-SearchBot", notes)


class OpenSeoIdeas(Case):
    """The GSC and panel ideas taken from OpenSEO: best-page striking distance, rank moves, panel metrics."""

    def test_striking_distance_skips_a_query_another_page_already_wins(self):
        self.edit("queries.json", lambda d: d["rows"].append(
            {"query": "partita iva forfettario", "type": "guide", "topPage": "/guide/forfettario-2027/", "pages": 2,
             "clicks": 4, "impressions": 2000, "ctr": 0.002, "position": 11.0, "previous": None}))
        out = self.score()
        cid = "striking-distance:/guide/forfettario-2027/:partita iva forfettario"
        self.assertNotIn(cid, self.ids(out) + out["also_eligible"])
        self.assertTrue(any("already ranks 3.0" in r for r in self.dropped(out, cid)))
        self.assertIn("striking-distance:/guide/forfettario-2027/:forfettario 2027", self.ids(out) + out["also_eligible"])

    def test_rank_moves_from_the_previous_window(self):
        def prev(d):
            pos = {"forfettario 2027": 6.0, "naspi 2027": 13.0, "tredicesima netta": 5.0, "imu saldo dicembre": 8.0}
            for r in d["rows"]:
                if r["query"] in pos:
                    r["previous"] = {"clicks": 1, "impressions": 1, "position": pos[r["query"]]}
        self.edit("queries.json", prev)
        moves = self.score()["rank_moves"]
        self.assertEqual([m["query"] for m in moves["lost"]], ["forfettario 2027", "imu saldo dicembre"])
        self.assertEqual(moves["lost"][0]["change"], 5.5)
        self.assertEqual([m["query"] for m in moves["gained"]], ["naspi 2027"])

    def write_panel(self, results_per_run):
        (self.state / "panel").mkdir()
        for i, results in enumerate(results_per_run):
            (self.state / "panel" / f"2026-10-{10 + 2 * i:02d}.json").write_text(json.dumps({"results": results}))

    def test_branded_prompts_stay_out_and_the_panel_reports_mentions_and_rivals(self):
        site = self.tmp / "site"
        shutil.copytree(FIX / "repos" / "fiscometro" / ".claude" / "seo-growth", site)
        panel = json.loads((site / "panel.json").read_text())
        panel["prompts"].append({"id": "fm-brand", "prompt": "Fiscometro è affidabile per la tredicesima?",
                                 "page": "/tredicesima/"})
        (site / "panel.json").write_text(json.dumps(panel))
        run = [{"id": "fm-naspi", "cited": False, "mentioned": True, "competitors": ["inps.it", "money.it"]},
               {"id": "fm-cuneo", "cited": False, "competitors": ["inps.it"]},
               {"id": "fm-tredicesima", "cited": True, "competitors": ["money.it"]},
               {"id": "fm-brand", "cited": False, "competitors": ["trustpilot.com"]}]
        self.write_panel([run] * 3)
        data = self.tmp / "data"  # every eligible candidate in the output, so the panel's can be read whole
        shutil.copytree(AGENT / "data", data)
        th = json.loads((data / "thresholds.json").read_text())
        th["top_n_for_claude"] = 50
        (data / "thresholds.json").write_text(json.dumps(th))
        out = self.score(env={**self.env, "SEO_GROWTH_SITE": str(site), "SEO_GROWTH_DATA": str(data)})
        info = out["ai_panel"]
        self.assertEqual(info["branded_prompts"], ["fm-brand"])
        self.assertEqual(info["cited_last_run"], "1/3")
        self.assertEqual(info["mentioned_last_run"], "1/3")
        self.assertEqual(info["cited_instead"], [{"domain": "inps.it", "prompts": 2}, {"domain": "money.it", "prompts": 1}])
        self.assertEqual(len(info["trend"]), 3)
        ids = [c["id"] for c in out["candidates"] + out["below_floor"]] + out["also_eligible"]
        self.assertNotIn("ai-citation:/tredicesima/", ids, "a branded prompt is never a candidate")
        naspi = next(c for c in out["candidates"] + out["below_floor"] if c["id"] == "ai-citation:/guide/naspi-2027-importi/")
        self.assertEqual(naspi["evidence"]["mentioned_runs"], 3)


class PanelEngines(Case):
    """panel_engines.py with stub `claude` and `opencode` on PATH: no model, no network, no key."""

    CLAUDE = """#!/bin/sh
echo "${ANTHROPIC_API_KEY:-nokey}" >> "$STUB_LOG"
case "$2" in
  *tredicesima*) printf '%s\\n' '{"is_error": false, "result": "Vedi https://www.fiscometro.it/tredicesima/ e https://inps.it/x.\\nSOURCE: https://www.money.it/a"}' ;;
  *NASpI*) echo '{"is_error": false, "result": "Secondo Fiscometro e INPS... SOURCE: https://www.inps.it/naspi"}' ;;
  *) echo '{"is_error": true, "subtype": "error_max_turns", "result": ""}' ;;
esac
"""
    OPENCODE = """#!/bin/sh
echo '{"type":"tool_use","part":{"type":"tool","tool":"websearch","state":{"status":"error","error":"Web search cancelled"}}}'
echo '{"type":"text","part":{"type":"text","text":"SOURCE: https://it.wikipedia.org/wiki/X"}}'
"""

    def setUp(self):
        super().setUp()
        b = self.tmp / "bin"
        b.mkdir()
        for name, text in (("claude", self.CLAUDE), ("opencode", self.OPENCODE)):
            (b / name).write_text(text)
            (b / name).chmod(0o755)
        self.log = self.tmp / "claude.log"
        self.env = {**self.env, "PATH": f"{b}:{os.environ['PATH']}", "STUB_LOG": str(self.log),
                    "ANTHROPIC_API_KEY": "sk-must-not-reach-the-child"}

    def run_panel(self, *extra):
        return py("panel_engines.py", "--project", "fiscometro", "--today", TODAY, "--state", self.state,
                  "--engines", "claude:sonnet,opencode:opencode-go/gpt-5.6-luna", *extra, env=self.env)

    def test_engines_recorded_from_the_answer_text(self):
        p = self.run_panel("--prompts", "fm-tredicesima,fm-naspi,fm-cuneo")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)  # fm-cuneo: the baseline engine failed
        out = json.loads((self.state / "panel" / f"{TODAY}.json").read_text())
        r = {x["id"]: x for x in out["results"]}
        self.assertEqual((r["fm-tredicesima"]["cited"], r["fm-tredicesima"]["rank"]), (True, 1))
        self.assertEqual(r["fm-tredicesima"]["competitors"], ["inps.it", "money.it"])
        self.assertEqual((r["fm-naspi"]["cited"], r["fm-naspi"]["mentioned"]), (False, True))
        self.assertIsNone(r["fm-cuneo"]["cited"])
        oc = r["fm-naspi"]["engines"]["opencode:opencode-go/gpt-5.6-luna"]
        self.assertEqual(oc["competitors"], ["it.wikipedia.org"])
        self.assertIn("websearch not enabled", oc["error"])
        self.assertEqual(set(self.log.read_text().split()), {"nokey"}, "the API key never reaches claude -p")

    def test_score_reports_each_engine(self):
        self.assertEqual(self.run_panel("--prompts", "fm-tredicesima,fm-naspi").returncode, 0)
        for day in ("2026-09-01", "2026-09-29"):
            shutil.copy(self.state / "panel" / f"{TODAY}.json", self.state / "panel" / f"{day}.json")
        eng = self.score()["ai_panel"]["engines"]
        self.assertEqual(eng["claude:sonnet"]["cited"], "1/2")
        self.assertEqual(eng["claude:sonnet"]["mentioned"], 1)
        self.assertEqual(eng["opencode:opencode-go/gpt-5.6-luna"]["cited"], "0/2")
        self.assertTrue(eng["opencode:opencode-go/gpt-5.6-luna"]["errors"])


class Ledger(Case):
    def test_add_set_due(self):
        add = py("ledger.py", "add", "--project", "fiscometro", "--type", "low-ctr", "--page", "/tredicesima/",
                 "--pr", "https://github.com/x/y/pull/3", "--baseline", '{"clicks": 120}', "--today", "2026-09-01", env=self.env)
        self.assertEqual(add.returncode, 0, add.stderr)
        eid = add.stdout.strip()
        self.assertEqual(eid, "2026-09-01-1")
        st = py("ledger.py", "set", "--project", "fiscometro", "--id", eid, "state=merged", "merged_on=2026-09-02", env=self.env)
        self.assertEqual(st.returncode, 0, st.stderr)
        self.assertIn('"evaluate_on": "2026-09-30"', st.stdout)
        due = json.loads(py("ledger.py", "due", "--project", "fiscometro", "--today", "2026-10-01", env=self.env).stdout)
        self.assertEqual([e["id"] for e in due], [eid])
        bad = py("ledger.py", "set", "--project", "fiscometro", "--id", eid, "verdict=great", env=self.env)
        self.assertNotEqual(bad.returncode, 0)
        lines = (self.state / "ledger.jsonl").read_text().splitlines()
        self.assertEqual(len(lines), 2, "append-only: one line per event")


FAKE_TOKEN = "fAkE-T0KEN.for-tests-ONLY_9f8e7d"

STUB_CURL = r"""#!/usr/bin/env python3
import hashlib, json, os, sys
a = sys.argv[1:]
log = os.environ["STUB_LOG"]
with open(log, "a") as f:
    f.write(json.dumps(a) + "\n")
hdr = next((a[i + 1][1:] for i, x in enumerate(a) if x == "-H" and a[i + 1].startswith("@")), None)
if hdr is None:  # a public fetch (feeds, pages, robots.txt): offline, it fails like a network error
    sys.exit(22)
ok = hashlib.sha256(open(hdr).read().strip().encode()).hexdigest() == os.environ["STUB_EXPECT_SHA"]
out = a[a.index("-o") + 1]
url = next((x for x in a if x.startswith("http")), "")
code = os.environ.get("STUB_CODE", "200") if ok else "401"
body = {"status": "ok", "site": "https://fiscometro.it", "autopilot": {"enabled": True}}
if url.endswith("/admin/api/bing") and ok:
    code = os.environ.get("STUB_BING_CODE", code)
    body = {"source": "bing", "links": {"hasData": False}, "keywords": {"hasData": False}}
open(out, "w").write(json.dumps(body))
sys.stdout.write(code)
"""


class TokenStubs(Case):
    """pull.sh / report.sh with a stubbed `security` and `curl` on PATH: no Keychain, no network."""

    def setUp(self):
        super().setUp()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.tmpdir = self.tmp / "t"
        self.tmpdir.mkdir()
        self.log = self.tmp / "curl.log"
        self.stub("security", f'#!/bin/sh\n[ "$1" = find-generic-password ] && [ "$3" = seo-growth-analyst ] || exit 44\n'
                              f'${{STUB_SLEEP:+sleep $STUB_SLEEP}}\necho "{FAKE_TOKEN}"\n')
        self.stub("curl", STUB_CURL.replace("#!/usr/bin/env python3", f"#!{sys.executable}"))
        self.env = {**self.env, "PATH": f"{self.bin}:{os.environ['PATH']}", "TMPDIR": str(self.tmpdir),
                    "STUB_LOG": str(self.log),
                    "STUB_EXPECT_SHA": hashlib.sha256(f"Authorization: Bearer {FAKE_TOKEN}".encode()).hexdigest()}

    def stub(self, name, text):
        f = self.bin / name
        f.write_text(text)
        f.chmod(0o755)

    def sh(self, *argv, env=None):
        return subprocess.run(list(argv), capture_output=True, text=True, env=env or self.env, timeout=60)

    def calls(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_bash_x_check_prints_ok_and_never_the_token(self):
        p = self.sh("bash", "-x", str(SCRIPTS / "pull.sh"), "fiscometro", "--check")
        self.assertEqual(p.returncode, 0, p.stderr[-2000:])
        self.assertTrue(p.stdout.startswith("ok ok autopilot=true"), p.stdout)
        self.assertNotIn(FAKE_TOKEN, p.stdout + p.stderr)
        self.assertIn("+ ", p.stderr, "xtrace was on for the rest of the script")
        self.assertEqual(list(self.tmpdir.glob("seo-growth-auth.*")), [], "header file deleted on exit")
        self.assertTrue(all(FAKE_TOKEN not in " ".join(c) for c in self.calls()), "token not in curl argv")

    def test_sourced_load_token_leaves_no_readable_token(self):
        code = (f'HERE="{SCRIPTS}"; AGENT_DIR="{AGENT}"; . "$HERE/_token.sh"; load_token || exit 9; '
                'echo "T=${TOKEN:-}"; stat -f %Lp "$AUTH_FILE"; set; env; drop_token; echo "left=${AUTH_FILE:-none}"')
        p = self.sh("bash", "-x", "-c", code)
        self.assertEqual(p.returncode, 0, p.stderr[-2000:])
        self.assertIn("T=\n600\n", p.stdout)
        self.assertIn("left=none", p.stdout)
        self.assertNotIn(FAKE_TOKEN, p.stdout + p.stderr)
        self.assertEqual(list(self.tmpdir.glob("seo-growth-auth.*")), [])

    def test_header_dir_is_private_and_takes_no_output_path(self):
        p = self.sh(sys.executable, "-I", str(SCRIPTS / "keychain_header.py"), "seo-growth-analyst")
        self.assertEqual(p.returncode, 0, p.stderr)
        out = Path(p.stdout.strip())
        self.assertNotIn(FAKE_TOKEN, p.stdout + p.stderr)
        self.assertEqual(out.parent.parent, self.tmpdir)
        self.assertTrue(out.parent.name.startswith("seo-growth-auth."))
        self.assertEqual(oct(out.parent.stat().st_mode & 0o777), "0o700")
        self.assertEqual(oct(out.stat().st_mode & 0o777), "0o600")
        shutil.rmtree(out.parent)
        existing = self.tmp / "existing"
        existing.write_text("keep\n")
        for target in ("/dev/stdout", "/dev/stderr", "-", str(existing)):
            q = self.sh(sys.executable, "-I", str(SCRIPTS / "keychain_header.py"), "seo-growth-analyst", target)
            self.assertEqual(q.returncode, 2, target)
            self.assertNotIn(FAKE_TOKEN, q.stdout + q.stderr, target)
        self.assertEqual(existing.read_text(), "keep\n")
        self.assertEqual(list(self.tmpdir.iterdir()), [])

    def test_load_token_sweeps_stale_headers(self):
        stale, fresh = self.tmpdir / "seo-growth-auth.stale1", self.tmpdir / "seo-growth-auth.fresh1"
        for d in (stale, fresh):
            d.mkdir(mode=0o700)
            (d / "header").write_text("Authorization: Bearer old\n")
        (self.tmpdir / "seo-growth-auth.oldfile").write_text("x")
        old = 1_700_000_000
        for f in (stale / "header", stale, self.tmpdir / "seo-growth-auth.oldfile"):
            os.utime(f, (old, old))
        code = f'HERE="{SCRIPTS}"; AGENT_DIR="{AGENT}"; . "$HERE/_token.sh"; load_token || exit 9; drop_token'
        p = self.sh("bash", "-c", code)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(sorted(x.name for x in self.tmpdir.iterdir()), ["seo-growth-auth.fresh1"],
                         "stale headers swept, a live run's header (under an hour old) kept")

    def test_missing_token_fails_cleanly(self):
        self.stub("security", "#!/bin/sh\nexit 44\n")
        p = self.sh("bash", str(SCRIPTS / "pull.sh"), "fiscometro", "--check")
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("token missing", p.stderr)
        self.assertIn("security add-generic-password -U -s seo-growth-analyst", p.stderr)
        self.assertEqual(self.calls(), [], "no API call without a token")
        self.assertFalse(list((self.tmp / "state").rglob("summary.json")), "nothing pulled without a token")

    def test_item_name_cannot_be_overridden(self):
        p = self.sh("bash", str(SCRIPTS / "pull.sh"), "fiscometro", "--check",
                    env={**self.env, "SEO_GROWTH_KEYCHAIN_ITEM": "something-else"})
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_locked_keychain_times_out_with_one_line(self):
        env = {**self.env, "STUB_SLEEP": "10", "SEO_GROWTH_KEYCHAIN_TIMEOUT": "1"}
        p = self.sh("bash", str(SCRIPTS / "pull.sh"), "fiscometro", "--check", env=env)
        self.assertEqual(p.returncode, 3)
        self.assertEqual(len(p.stderr.strip().splitlines()), 1, p.stderr)
        self.assertIn("timed out after 1s", p.stderr)
        self.assertEqual(self.calls(), [])

    def test_401_check_stops_with_exit_5(self):
        p = self.sh("bash", str(SCRIPTS / "pull.sh"), "nettoswiss", "--check", env={**self.env, "STUB_CODE": "401"})
        self.assertEqual(p.returncode, 5, p.stderr)
        self.assertIn("not connected yet: https://nettoswiss.ch answers 401", p.stderr)

    def test_401_is_not_connected_yet(self):
        sh = f'. "{SCRIPTS}/_token.sh"; ORIGIN=https://nettoswiss.ch; explain_status 401 /admin/api/summary; echo "rc=$?"'
        p = subprocess.run(["bash", "-c", sh], capture_output=True, text=True)
        self.assertIn("rc=5", p.stdout)
        self.assertIn("not connected yet: https://nettoswiss.ch answers 401", p.stderr)
        other = subprocess.run(["bash", "-c", sh.replace("401", "500")], capture_output=True, text=True)
        self.assertIn("rc=4", other.stdout)

    def test_report_post_is_never_retried(self):
        body = self.tmp / "report.json"
        body.write_text(json.dumps({"runId": "r", "mode": "pulse", "status": "ok", "summary": "s"}))
        p = self.sh("bash", str(SCRIPTS / "report.sh"), "fiscometro", str(body))
        self.assertEqual(p.returncode, 0, p.stderr)
        calls = self.calls()
        self.assertEqual(len(calls), 1)
        self.assertIn("POST", calls[0])
        self.assertNotIn("--retry", calls[0])
        self.assertNotIn(FAKE_TOKEN, p.stdout + p.stderr)

    def full_pull(self, **env):
        self.stub("gh", "#!/bin/sh\nexit 1\n")  # no GitHub from a test
        p = self.sh("bash", str(SCRIPTS / "pull.sh"), "fiscometro", "--date", "2026-12-07", env={**self.env, **env})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr[-2000:])
        self.assertNotIn(FAKE_TOKEN, p.stdout + p.stderr)
        run = self.tmp / "state" / "fiscometro" / "run" / "2026-12-07"
        return run, json.loads((run / "bing.json").read_text()), (run / "fetch-errors.txt").read_text()

    def test_pull_saves_the_admin_bing_data(self):
        run, bing, errors = self.full_pull()
        self.assertEqual(bing["source"], "bing")
        self.assertNotIn("/admin/api/bing", errors)
        self.assertTrue(any(c[-1].endswith("/admin/api/bing") and c[c.index("-H") + 1].startswith("@") for c in self.calls()),
                        "read with the same header file as the other admin calls")

    def test_a_missing_bing_endpoint_is_a_note_not_a_failure(self):
        for code in ("404", "403", "500"):
            run, bing, errors = self.full_pull(STUB_BING_CODE=code)
            self.assertEqual(bing, {"pulled": False, "why": f"HTTP {code} on /admin/api/bing"})
            self.assertIn(f"/admin/api/bing answered HTTP {code}", errors)
            self.assertTrue((run / "summary.json").exists(), "the rest of the pull stands")

    def test_unknown_project(self):
        p = self.sh("bash", str(SCRIPTS / "pull.sh"), "nope", "--check")
        self.assertEqual(p.returncode, 2)
        self.assertIn("no site data for 'nope'", p.stderr)


class Ship(Case):
    """ship.sh on a throwaway repo with a bare origin and a stubbed gh: the gate's exit status decides."""

    def setUp(self):
        super().setUp()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.gh_log = self.tmp / "gh.log"
        gh = self.bin / "gh"
        gh.write_text(f'#!/bin/sh\necho "$*" >> "{self.gh_log}"\n'
                      'case "$1 $2" in "pr list") echo "${STUB_OPEN:-0}" ;; "pr create") echo https://github.com/x/y/pull/77 ;; esac\n')
        gh.chmod(0o755)
        origin, self.wt = self.tmp / "origin.git", self.tmp / "wt"
        git = lambda *a, cwd=None: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True)
        git("init", "--bare", "-b", "main", str(origin))
        git("init", "-b", "main", str(self.wt))
        for k, v in (("user.name", "t"), ("user.email", "t@example.invalid"), ("commit.gpgsign", "false")):
            git("config", k, v, cwd=self.wt)
        (self.wt / "page.md").write_text("x\n")
        git("add", ".", cwd=self.wt)
        git("commit", "-m", "base", cwd=self.wt)
        git("remote", "add", "origin", str(origin), cwd=self.wt)
        git("push", "-u", "origin", "main", cwd=self.wt)
        git("checkout", "-b", "seo-growth/test", cwd=self.wt)
        (self.wt / "page.md").write_text("y\n")
        git("commit", "-am", "change", cwd=self.wt)
        self.origin = origin
        self.body = self.tmp / "body.md"
        self.body.write_text("Intent: low-ctr:/x/\n")

    def ship(self, gate, **extra):
        site = self.tmp / "site"
        if not site.exists():
            shutil.copytree(FIX / "repos" / "fiscometro" / ".claude" / "seo-growth", site)
        data = json.loads((site / "site.json").read_text())
        data["gate"] = gate
        (site / "site.json").write_text(json.dumps(data))
        env = {**self.env, "PATH": f"{self.bin}:{os.environ['PATH']}", "SEO_GROWTH_SITE": str(site), **extra}
        return subprocess.run(["bash", str(SCRIPTS / "ship.sh"), "fiscometro", str(self.wt), "seo-growth: test", str(self.body)],
                              capture_output=True, text=True, env=env, timeout=60)

    def remote_has_branch(self):
        p = subprocess.run(["git", "--git-dir", str(self.origin), "branch", "--list", "seo-growth/test"], capture_output=True, text=True)
        return bool(p.stdout.strip())

    def gh_calls(self):
        return self.gh_log.read_text() if self.gh_log.exists() else ""

    def test_failing_gate_stops_the_pr(self):
        p = self.ship("echo 'lint: 3 errors'; exit 3")
        self.assertEqual(p.returncode, 6, p.stdout + p.stderr)
        self.assertIn("gate failed (exit 3): no PR opened", p.stderr)
        self.assertIn("lint: 3 errors", p.stdout)
        self.assertNotIn("pr create", self.gh_calls())
        self.assertFalse(self.remote_has_branch(), "nothing pushed when the gate fails")

    def test_site_gates_cannot_hide_a_failure(self):
        # a `cmd; cleanup` or `cmd || true` gate would exit 0 after a failure: each gate is one plain command
        for path in sorted((FIX / "repos").glob("*/.claude/seo-growth/site.json")):
            self.assertRegex(json.loads(path.read_text())["gate"], r"^pnpm [\w:-]+$", str(path))

    def test_passing_gate_opens_a_labelled_pr(self):
        p = self.ship("echo all green")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(p.stdout.strip().endswith("https://github.com/x/y/pull/77"))
        create = [l for l in self.gh_calls().splitlines() if l.startswith("pr create")]
        self.assertEqual(len(create), 1)
        self.assertIn("--label seo-growth", create[0])
        self.assertTrue(self.remote_has_branch())

    def test_cap_reached_on_github(self):
        p = self.ship("true", STUB_OPEN="2")
        self.assertEqual(p.returncode, 7, p.stderr)
        self.assertFalse(self.remote_has_branch())

    def test_untracked_file_the_gate_relies_on_refuses(self):
        # the gate passes only thanks to a file the commit does not carry: shipping it would claim a pass
        # for content that differs from what is pushed
        (self.wt / "fix.md").write_text("never committed\n")
        p = self.ship("test -f fix.md")
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("uncommitted or untracked changes", p.stderr)
        self.assertIn("fix.md", p.stderr)
        self.assertNotIn("gate:", p.stdout, "the gate never runs on a dirty tree")
        self.assertNotIn("pr create", self.gh_calls())
        self.assertFalse(self.remote_has_branch())
        # ignored files (node_modules, build output) do not count
        (self.wt / "fix.md").unlink()
        (self.wt / ".git" / "info" / "exclude").write_text("dist/\n")
        (self.wt / "dist").mkdir()
        (self.wt / "dist" / "out.js").write_text("x\n")
        self.assertEqual(self.ship("true").returncode, 0)

    def test_gate_that_edits_a_tracked_file_refuses(self):
        p = self.ship("echo formatted > page.md")
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("tracked files changed while the gate ran", p.stderr)
        self.assertFalse(self.remote_has_branch())

    def test_body_file_inside_the_repo_refuses(self):
        # a body written in the worktree would dirty the tree or be committed: refuse it by path, clearly
        for rel in ("pr-body.md", "sub/pr-body.md"):
            inside = self.wt / rel
            inside.parent.mkdir(exist_ok=True)
            inside.write_text("Intent: x\n")
            self.body = inside
            p = self.ship("true")
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            self.assertIn("is inside the repo", p.stderr)
            self.assertNotIn("gate:", p.stdout)
            self.assertFalse(self.remote_has_branch())
            inside.unlink()
        # the same body outside the repo ships
        self.body = self.tmp / "body.md"
        self.assertEqual(self.ship("true").returncode, 0)

    def test_prompt_handles_every_ship_exit_code(self):
        # the unattended agent must know where the body goes and what to do on each refusal
        prompt = (AGENT.parent / "agents" / "seo-growth.md").read_text()
        self.assertIn("OUTSIDE WORKTREE", prompt)
        self.assertIn("mktemp", prompt)
        codes = set(re.findall(r"\bexit ([1-9])\b", (SCRIPTS / "ship.sh").read_text()))
        self.assertEqual(codes, {"2", "6", "7", "8"})
        for code in sorted(codes):
            self.assertRegex(prompt, rf"\b{code} \(", f"ship.sh exit {code} has no instruction in the prompt")

    def test_refuses_the_default_branch_and_dirty_trees(self):
        (self.wt / "page.md").write_text("dirty\n")
        self.assertEqual(self.ship("true").returncode, 2)
        subprocess.run(["git", "checkout", "-f", "main"], cwd=self.wt, check=True, capture_output=True)
        p = self.ship("true")
        self.assertEqual(p.returncode, 2)
        self.assertIn("refusing to ship from 'main'", p.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=1)
