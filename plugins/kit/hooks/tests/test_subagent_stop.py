#!/usr/bin/env python3
"""Self-check for subagent_stop.py's missing-report nudge (the verdict parsing is in test_lessons.py).

Run: python3 plugins/kit/hooks/tests/test_subagent_stop.py   (exit 0 = all good)
"""

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

# run alone or through tests/run_all.py, the hooks' opt-in records (kitlib.latch_opt_in) go to a
# temp folder, never the user's config dir: running the test files alone once left 84 records there
if not os.environ.get("KIT_OPT_IN_DIR"):
    os.environ["KIT_OPT_IN_DIR"] = tempfile.mkdtemp(prefix="kit-opt-in-")
    atexit.register(shutil.rmtree, os.environ["KIT_OPT_IN_DIR"], True)

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "subagent_stop.py"
REMINDER = "<system-reminder>\nYour final report is delivered through SubagentHandback: when your work is complete...</system-reminder>"


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def call(tid, name, args):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": name, "input": args}]}}


def result(tid, text, is_error=False):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "is_error": is_error,
                                                     "content": [{"type": "text", "text": text}]}]}}


DELIVERED = '{"success":true,"message":"Report delivered to your caller."}'
REFUSED = '{"success":false,"message":"Nothing was sent: your report was already delivered."}'


def stop(tmp, entries, active=False, agent_type="general-purpose", said=None, late=None, after=0.0):
    """Run the hook on a transcript of `entries`. `late` entries are appended by a thread `after`
    seconds from the hook's start, as Claude Code does when a hand-back lands while the hook reads."""
    path = Path(tmp) / "agent.jsonl"
    path.write_text("".join(json.dumps(e) + "\n" for e in entries))
    payload = {"cwd": tmp, "agent_type": agent_type, "agent_id": "a1", "stop_hook_active": active,
               "agent_transcript_path": str(path)}
    if said is not None:
        payload["last_assistant_message"] = said
    proc = subprocess.Popen([sys.executable, str(SCRIPT)], cwd=tmp, text=True, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    writer = None
    if late:
        def append():
            time.sleep(after)
            with open(path, "a") as f:
                f.write("".join(json.dumps(e) + "\n" for e in late))
        writer = threading.Thread(target=append)
        writer.start()
    out, err = proc.communicate(json.dumps(payload), timeout=30)
    if writer:
        writer.join()
    assert proc.returncode == 0, err
    return json.loads(out) if out.strip() else {}


def stamped(when, entry):
    return dict(entry, timestamp=when)


def used(tid="m1"):
    return {"type": "assistant", "message": {"id": tid, "content": [{"type": "text", "text": "working"}],
                                             "usage": {"input_tokens": 10, "output_tokens": 5}}}


def item_checks(tmp):
    """The filing side of the stop: a hand-back that lands while the hook reads is filed, a report
    only in the payload is filed, no report blocks once with the cost kept, a repeat is filed once."""
    sys.path.insert(0, str(SCRIPT.parent))
    import items
    root = Path(tmp)
    (root / ".claude").mkdir(exist_ok=True)
    (root / ".claude" / "kit.json").write_text("{}")

    def lines(item_id, status):
        log = (items.find(root, item_id) / "LOG.md").read_text()
        return [l for l in log.splitlines() if f"| {status} |" in l]

    # the hook read too early and gave up after about 0.6 s (review of 2.0.1): a hand-back that
    # lands 0.5, 1.0 or 1.4 s after the hook starts is filed, and nothing blocks
    for delay in (0.5, 1.0, 1.4):
        item_id = items.new(root, f"late {int(delay * 10)}")
        brief = [user(f"ITEM: {item_id}\nbrief"), user(REMINDER), used()]
        late = [call("h1", "SubagentHandback", {"message": f"STATUS: done\nITEM: {item_id}"}), result("h1", DELIVERED)]
        got = stop(tmp, brief, agent_type="kit:implementer", late=late, after=delay)
        assert got == {}, (delay, got)
        assert lines(item_id, "reported"), f"a hand-back {delay} s late is filed"

    # a report only in the stop's payload is taken as delivered and filed, for both kinds
    for kind, text, name in (("kit:verifier", "VERDICT: PASS\nREVIEWED: main, abc1234\n", "VERDICT.md"),
                             ("kit:implementer", "STATUS: done\nCHANGED: a.py\n", "REPORT.md")):
        item_id = items.new(root, f"payload {kind[4:]}")
        got = stop(tmp, [user(f"ITEM: {item_id}\nbrief"), user(REMINDER), used()], agent_type=kind, said=text)
        assert got == {}, (kind, got)
        assert (items.find(root, item_id) / name).read_text() == text, kind

    # no report anywhere: one block, and the cost line is kept for a thread that never stops again
    item_id = items.new(root, "silent")
    run = [user(f"ITEM: {item_id}\nbrief"), user(REMINDER), used()]
    assert stop(tmp, run, agent_type="kit:implementer").get("decision") == "block"
    assert lines(item_id, "cost"), "the cost line is written before the block"
    assert stop(tmp, run, agent_type="kit:implementer", active=True) == {}, "blocked once only"

    # the same report seen on two stops leaves one LOG line
    item_id = items.new(root, "twice")
    run = [user(f"ITEM: {item_id}\nbrief"), user(REMINDER), used(),
           call("h2", "SubagentHandback", {"message": "STATUS: done"}), result("h2", DELIVERED)]
    assert stop(tmp, run, agent_type="kit:implementer") == {}
    assert stop(tmp, run, agent_type="kit:implementer") == {}
    assert len(lines(item_id, "reported")) == 1, "one LOG line per report"


def minutes_checks(tmp):
    """Active minutes: each gap between entries counts up to five minutes, whatever their order,
    and a missing or unparsable stamp is skipped instead of zeroing the line."""
    sys.path.insert(0, str(SCRIPT.parent))
    import subagent_stop as ss
    path = Path(tmp) / "minutes.jsonl"

    def minutes(stamps):
        rows = [stamped(t, used(f"m{n}")) if t is not None else used(f"m{n}") for n, t in enumerate(stamps)]
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        return ss.usage_of(path)["minutes"]

    a, b, c = "2026-11-14T10:00:00Z", "2026-11-14T10:01:00Z", "2026-11-14T11:01:00Z"
    assert minutes([a, b, c]) == 6.0, "a one-hour hole counts five minutes"
    assert minutes([c, a, b]) == 6.0, "stamps out of order are sorted"
    assert minutes([a, None, b, c]) == 6.0, "an entry without a stamp is skipped"
    assert minutes([a, "not a time", b, c]) == 6.0, "one unparsable stamp leaves the other gaps counted"
    assert minutes([a, "2026-11-14T10:01:00", c]) == 6.0, "a stamp without a zone is read as UTC"


def model_checks(tmp):
    """The cost line's model, effort and dollars: the model most replies ran on, the last effort a
    request was sent with, and the list price with 1-hour cache writes priced as such; a model
    without a price gives no dollars rather than a wrong figure."""
    sys.path.insert(0, str(SCRIPT.parent))
    import subagent_stop as ss
    path = Path(tmp) / "model.jsonl"

    def reply(tid, model, effort, usage):
        return {"type": "assistant", "effort": effort, "message": {"id": tid, "model": model, "content": [], "usage": usage}}

    big = {"input_tokens": 1_000_000, "output_tokens": 100_000, "cache_read_input_tokens": 1_000_000,
           "cache_creation_input_tokens": 1_000_000, "cache_creation": {"ephemeral_1h_input_tokens": 1_000_000}}
    rows = [reply("a", "claude-sonnet-5-5", "medium", big), reply("b", "claude-sonnet-5-5", "high", big)]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    use = ss.usage_of(path)
    assert use["model"] == "claude-sonnet-5-5" and use["effort"] == "high", use
    # per reply: 1M in $2 + 1M 1h write $4 + 1M read $0.10 + 100k out $1 = $7.10
    assert use["usd"] == 14.2, use
    rows.append(reply("c", "some-other-model", "low", big))
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    use = ss.usage_of(path)
    assert use["usd"] == 14.2 and use["unpriced"] == 1, f"an unpriced reply counts as zero, and shows: {use}"
    none = {"input_tokens": 0, "output_tokens": 0}
    rows[2:] = [reply(f"s{n}", "<synthetic>", "", none) for n in range(3)]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    use = ss.usage_of(path)
    assert use["usd"] == 14.2 and use["model"] == "claude-sonnet-5-5" and "unpriced" not in use, \
        f"Claude Code's own notices cost nothing, are not the session's model and wipe nothing: {use}"
    path.write_text(json.dumps(reply("c", "some-other-model", "low", big)) + "\n")
    assert "usd" not in ss.usage_of(path), "with no priced reply there is no figure, not $0"
    import models
    assert models.base_id("claude-opus-5[1m]") == "claude-opus-5" and models.base_id("claude-opus-5-5") == "claude-opus-5-5"
    # the 5.6 models: same list prices as 5.5 (without a row, their threads had no dollars)
    small = {"input_tokens": 1_000_000, "output_tokens": 100_000, "cache_read_input_tokens": 1_000_000}
    assert round(models.dollars("claude-opus-5-6", small), 2) == 6.2 and round(models.dollars("claude-sonnet-5-6[1m]", small), 2) == 3.1
    assert models.short("claude-sonnet-5-6") == "sonnet-5-6"


def report_checks(tmp):
    """models.py: one row per starting model and effort, the first review verdict, the rounds to a
    PASS, a move to another model, and dollars summed over every thread of the item."""
    sys.path.insert(0, str(SCRIPT.parent))
    import models
    from pathlib import Path as P
    log = [("t1", "cost", "in=1 out=1 model=claude-sonnet-5-5 effort=medium usd=1.00 type=kit:implementer agent=a1"),
           ("t2", "verdict", "FAIL scope=local:x.py, agent v1"),
           ("t3", "cost", "in=1 out=1 model=claude-opus-5-5 effort=medium usd=2.50 type=kit:verifier agent=v1"),
           ("t4", "cost", "in=1 out=1 model=claude-opus-5-5 effort=medium usd=9.00 type=kit:implementer agent=a2"),
           ("t5", "verdict", "PASS, reviewed abc1234, agent v1")]
    row = models.item_row(P("/x/item-1"), log)
    assert row["model"] == "sonnet-5-5" and row["ended_on"] == "opus-5-5" and row["usd"] == 12.5, row
    other = models.item_row(P("/x/item-2"), [("t1", "cost", "model=claude-sonnet-5-5 effort=medium usd=0.50 type=kit:implementer"),
                                             ("t2", "verdict", "PASS, agent v2")])
    assert models.item_row(P("/x/old"), [("t1", "cost", "in=1 out=1 agent=a9")]) is None, "a line from before models is skipped"
    assert (row["impl_usd"], row["ver_usd"], row["merged"]) == (10.0, 2.5, False), row
    [t] = models.table([row, other])
    assert (t["items"], t["reviewed"], t["first_pass"], t["rounds_to_pass"], t["moved"], t["usd_per_item"]) == (2, 2, 1, 1.5, 1, 6.5), t
    assert (t["first_pass_rate"], t["impl_usd_per_item"], t["ver_usd_per_item"], t["merged_prs"]) == (50, 5.25, 2.5, 0), t
    # archived with a PR named: a merged PR; the coordinator's own "verifier FAIL/PASS" words count
    # only when no verdict line exists (a verifier briefed without the item writes none)
    said = [("t1", "cost", "model=claude-sonnet-5-5 effort=medium usd=3.00 type=kit:implementer agent=a3"),
            ("t2", "review", "PR #598 sha 8309ee56; verifier a9 started"),
            ("t3", "working", "verifier FAIL 8309ee56: no step cap"),
            ("t4", "review", "verifier PASS 0fb8ecaa; merge after #596")]
    merged = models.item_row(P("/x/item-3"), said, archived=True)
    assert merged["verdicts"] == ["FAIL", "PASS"] and merged["merged"] and merged["pr"] == "598", merged
    assert not models.item_row(P("/x/item-3"), said)["merged"], "an open item is not a merged PR"
    both = log + [("t6", "working", "verifier FAIL again in words")]
    assert models.item_row(P("/x/item-1"), both)["verdicts"] == ["FAIL", "PASS"], "verdict lines win over words"
    [t] = models.table([merged])
    assert (t["merged_prs"], t["usd_per_merged_pr"], t["first_pass"], t["rounds_to_pass"]) == (1, 3.0, 0, 2.0), t
    assert models.role("kit-llm:ai-engineer") == "implementer" and models.role("kit:verifier") == "verifier"
    assert models.role("Explore") == "other"


def worker_cost_checks(tmp):
    """worker_cost.py: a session Orca started leaves one record per session with its model, effort,
    dollars, type, Orca task and the PR its `gh pr create` printed; a Stop soon after another does
    not rewrite it; models.py sums the records; outside Orca nothing is written."""
    sys.path.insert(0, str(SCRIPT.parent))
    import models
    import worker_cost
    repo = Path(tmp) / "orca-repo"
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude" / "kit.json").write_text("{}")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    usage = {"input_tokens": 1_000_000, "output_tokens": 100_000}
    rows = [user("You are a dispatched worker.\nYour task ID is: task_abc123\n=== TASK ===\nfix it"),
            {"type": "assistant", "effort": "medium", "message": {"id": "r1", "model": "claude-sonnet-5-5", "usage": usage,
             "content": [{"type": "tool_use", "id": "p1", "name": "Bash", "input": {"command": "gh pr create --fill"}}]}},
            result("p1", "https://github.com/o/r/pull/42"),
            call("p2", "Bash", {"command": "gh pr view 7"}), result("p2", "https://github.com/o/r/pull/7")]
    transcript = Path(tmp) / "worker.jsonl"
    transcript.write_text("".join(json.dumps(r) + "\n" for r in rows))
    data = {"session_id": "sess-1", "transcript_path": str(transcript), "hook_event_name": "SessionEnd", "cwd": str(repo)}
    env = {"ORCA_AGENT_SESSION_ID": "orca-1"}
    path = worker_cost.record(repo, data, environ=env, now=1000)
    rec = json.loads(path.read_text())
    assert path.parent.name == "costs" and path.name == "sess-1.json", path
    assert (rec["model"], rec["effort"], rec["usd"], rec["type"], rec["task"], rec["pr"], rec["orca_session"]) == \
        ("claude-sonnet-5-5", "medium", 3.0, "orca-worker", "task_abc123", "42", "orca-1"), rec
    stop = dict(data, hook_event_name="Stop")
    assert worker_cost.record(repo, stop, environ=env, now=path.stat().st_mtime + 5) is None, "a Stop right after is skipped"
    assert worker_cost.record(repo, stop, environ=env, now=path.stat().st_mtime + 600) == path
    assert worker_cost.kind({"agent_type": "kit:implementer"}, True, {}) == "kit:implementer"
    assert worker_cost.kind({}, False, {"ORCA_BOT_TOOLS_TOKEN": "x"}) == "orca-bot"
    [t] = models.orca_table(models.orca_rows(repo))
    assert (t["model"], t["type"], t["sessions"], t["prs"], t["usd"], t["usd_per_pr"]) == \
        ("sonnet-5-5", "orca-worker", 1, 1, 3.0, 3.0), t
    # the hook itself: outside Orca it writes nothing
    other = dict(data, session_id="sess-2")
    clean = {k: v for k, v in os.environ.items() if not k.startswith("ORCA_") and k != "CLAUDE_CODE_ENTRYPOINT"}
    subprocess.run([sys.executable, str(SCRIPT.parent / "worker_cost.py")], input=json.dumps(other), text=True,
                   env=clean, check=True, timeout=30)
    assert not (path.parent / "sess-2.json").exists(), "no record outside Orca"
    subprocess.run([sys.executable, str(SCRIPT.parent / "worker_cost.py")], input=json.dumps(other), text=True,
                   env=dict(clean, ORCA_AGENT_SESSION_ID="orca-2"), check=True, timeout=30)
    assert (path.parent / "sess-2.json").exists(), "a record under Orca"


def outcome_checks(tmp):
    """outcomes.py through worker_cost.py: each worker_done of an Orca worker leaves one ledger row,
    with no bot involved, and nothing is written twice."""
    sys.path.insert(0, str(SCRIPT.parent))
    import outcomes
    import worker_cost
    repo, ledger, old_env = Path(tmp).resolve() / "ledger-repo", Path(tmp) / "share" / "outcomes.jsonl", dict(os.environ)
    (repo / ".kit" / "specs").mkdir(parents=True)
    git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                    check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")

    def commit(text):
        git("commit", "-q", "--allow-empty", "-m", text)
        return git("rev-parse", "HEAD")

    first = commit("first try")
    orca = Path(tmp) / "orca"  # the local Orca: task -> bot item -> its number
    orca.write_text("#!/bin/sh\ncase \"$2\" in\n"
                    "dispatch-show) echo '{\"result\": {\"dispatch\": {\"origin_ref\": \"bot-item:u-1\"}}}';;\n"
                    "item) echo '{\"result\": {\"item\": {\"number\": 341}}}';;\nesac\n")
    orca.chmod(0o755)
    os.environ.update(KIT_ORCA_OUTCOMES=str(ledger), ORCA_CLI_COMMAND=str(orca))
    usage = {"input_tokens": 1_000_000, "output_tokens": 0}

    def said(n, model="claude-sonnet-5-5"):
        return {"type": "assistant", "timestamp": f"2026-12-23T10:{n:02d}:00.000Z", "effort": "high", "cwd": str(repo),
                "message": {"id": f"m{n}", "model": model, "content": [], "usage": usage}}

    def send(n, subject, body="'one. two.'", more="--outcome succeeded"):
        return {"type": "assistant", "timestamp": f"2026-12-23T10:{n:02d}:30.000Z", "cwd": str(repo), "message": {"id": f"d{n}", "content": [
            {"type": "tool_use", "id": f"w{n}", "name": "Bash", "input": {"command":
             f"git status\norca orchestration send --from orca_session_id:x --type worker_done --subject {subject} --body {body} --task-id task_{n} {more}"}}]}}

    def stop(session, brief, rows, event="Stop"):
        path = Path(tmp) / f"{session}.jsonl"
        head = user(f"You are a dispatched worker.\nYour task ID is: task_a\n=== TASK ===\n{brief}")
        path.write_text("".join(json.dumps(r) + "\n" for r in [head, *rows]))
        worker_cost.record(repo, {"session_id": session, "transcript_path": str(path), "hook_event_name": event}, environ={})
        return outcomes.read_rows(ledger)

    try:
        spec = repo / ".kit" / "specs" / "341.md"
        spec.write_text("# Prices\n\nOUTCOME: x\n")
        coder = [said(1), send(2, "'Prices done'"), result("w2", "sent")]
        stop("coder-01", spec.read_text(), coder)
        assert not ledger.exists() and not ledger.parent.exists(), "no Orca part installed: nothing is written"
        ledger.parent.mkdir()
        old = {"ts": "2026-12-19T10:00:00+0100", "repo": "/nowhere/ledger-repo", "item": "341", "verdict": "fail", "role": "verifier",
               "agent": "claude", "model": "opus", "effort": "high", "cost_usd": None, "defect": None, "defect_key": None}
        ledger.write_text(json.dumps(old) + "\nnot json\n")
        # 1: the coder's row, whatever its bot remembers; a synthetic reply does not empty the cost
        [_, row] = stop("coder-01", spec.read_text(), [said(0, "<synthetic>"), *coder], "SessionEnd")
        assert (row["verdict"], row["role"], row["item"], row["cost_usd"], row["round"], row["commit"], row["spec"], row["source"]) == \
            ("done", "worker", "341", 2.0, 0, first, str(spec), "hook"), row
        assert set(outcomes.FIELDS) <= set(row) and row["repo"] == str(repo.resolve()), row
        assert len(stop("coder-01", spec.read_text(), coder, "SessionEnd")) == 2, "the same worker_done is one row"
        # 2: its verifier fails it: the defect is there even when nobody types it
        reader = "Read `x/agents/verifier.md` and follow it."
        fail = [said(3), send(4, f"'FAIL on {first[:9]}: it'\\''s two totals'"), result("w4", "sent")]
        row = stop("reader-1", reader, fail)[-1]
        assert (row["verdict"], row["role"], row["commit"], row["round"]) == ("fail", "verifier", first, 0), row
        assert "it's two totals" in row["defect"] and row["defect_key"], row
        # 3: the fix, a worker_done right after the last record (inside the throttle), is round 1
        second = commit("the fix")
        now = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.999Z", time.gmtime(time.time() + 2))}
        row = stop("coder-01", spec.read_text(), [*coder, said(5), {**send(6, "'Fixed'"), **now}, result("w6", "sent")])[-1]
        assert (row["verdict"], row["round"], row["commit"], row["cost_usd"]) == ("done", 1, second, 4.0), row
        # 4: a refused send, a mention and a failed worker
        body = Path(tmp) / "body.md"
        body.write_text("VERDICT: PASS\nREVIEWED: " + second)
        mention = call("e1", "Bash", {"command": "echo '--type worker_done' > note.md"})
        refused = result("w7", "no such run")
        refused["message"]["content"][0]["is_error"] = True
        rows = stop("reader-2", reader, [said(6), mention, send(7, "'FAIL: x'"), refused,
                                         send(8, "'Read again'", f'"$(cat {body})"'), result("w8", "sent")])
        assert [r["verdict"] for r in rows if r.get("session") == "reader-2"] == ["pass"], rows
        assert rows[-1]["commit"] == second and rows[-1]["round"] == 1, rows[-1]
        row = stop("coder-02", "unknown brief", [said(9), send(10, "'No access'", more="--outcome failed"), result("w10", "sent")])[-1]
        assert row["verdict"] == "not_done" and row["spec"] == "", row
        row = stop("reader-3", "Read the branch.", [said(11), send(12, "'PASS'", f"'I read {first[:9]}..{second[:9]} again.'"),
                                                     result("w12", "sent")])[-1]
        assert (row["role"], row["verdict"], row["commit"]) == ("verifier", "pass", second), row
        for subject, want in (("PASS: both points closed", "pass"), ("Year income PASS, annual file FAIL", "fail"),
                              ("PR #1158 FAIL at a91cbe823", "fail"), ("Legal reading: 3 corrections", "unclear"),
                              ("VERDICT: CANNOT_VERIFY", "cannot_verify")):
            assert outcomes.verdict_of(subject, "") == want, subject
    finally:
        os.environ.clear()
        os.environ.update(old_env)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        server = dict(result("t0", "Command running in background"), toolUseResult={"backgroundTaskId": "bsrv"})
        run1 = [user("ITEM: B2. brief"), user(REMINDER), call("t0", "Bash", {"command": "npm run dev"}), server,
                call("t1", "SubagentHandback", {"message": "r1"}), result("t1", DELIVERED)]
        # the B2 case: resumed by the coordinator, the second hand-back refused, the run ends in plain text
        # while its dev server still runs
        resumed = run1 + [user("The coordinator sent a message while you were working: fix 1-6"), user(REMINDER),
                          call("t2", "SubagentHandback", {"message": "r2"}), result("t2", REFUSED)]
        assert stop(tmp, resumed) == {}, "a project without .claude/kit.json gets no nudge: every hook is a no-op there"
        (Path(tmp) / ".claude").mkdir()
        (Path(tmp) / ".claude" / "kit.json").write_text("{}")  # present, even empty: opted in
        assert stop(tmp, run1) == {}, "a delivered report: the stop goes through"
        nudge = stop(tmp, resumed)
        assert nudge.get("decision") == "block" and "SendMessage" in nudge["reason"], nudge
        assert stop(tmp, resumed, active=True) == {}, "nudged once: the second stop is the hooks module's"
        assert stop(tmp, resumed + [call("t3", "SendMessage", {"to": "main", "message": "r2"}), result("t3", "sent")]) == {}, \
            "a report sent to main after the refusal counts"
        assert stop(tmp, [user("look something up")]) == {}, "a foreground subagent's final text is its report"

        # paused on its own reviewer: its notification resumes it, so no nudge; the person's interrupt is theirs
        waiting = [user("ITEM: B2. brief"), user(REMINDER), call("t4", "Agent", {"prompt": "review"}),
                   dict(result("t4", "launched"), toolUseResult={"status": "async_launched", "agentId": "r1"})]
        assert stop(tmp, waiting) == {}, "a thread waiting on its own subagent has not ended"
        assert stop(tmp, waiting + [user("<task-notification><task-id>r1</task-id></task-notification>")]).get("decision") == "block"
        assert stop(tmp, [user("ITEM: B2. brief"), user(REMINDER), user("[Request interrupted by user]")]) == {}, "an interrupted run is the person's"
    with tempfile.TemporaryDirectory() as tmp:
        item_checks(tmp)
    with tempfile.TemporaryDirectory() as tmp:
        minutes_checks(tmp)
        model_checks(tmp)
        report_checks(tmp)
        worker_cost_checks(tmp)
        outcome_checks(tmp)
    # the verifier's report since 1.16: a QUESTIONS block ends the PROBLEMS block (a question is not a
    # problem), and a preflight stop carries its reason after CANNOT_VERIFY
    sys.path.insert(0, str(SCRIPT.parent))
    import subagent_stop as _ss
    got = _ss.parse("VERDICT: FAIL scope=local:src/a.py\nREVIEWED: main, abc123\nEVIDENCE: pytest: 3 passed\n"
                    "PROBLEMS:\n1. src/a.py:10 - empty list - returns None - no test covers it\n"
                    "QUESTIONS:\n1. is the retry meant to be unbounded?\nNOT CHECKED: none\n")
    assert got == ("FAIL", ["src/a.py:10 - empty list - returns None - no test covers it"]), got
    got = _ss.parse("VERDICT: CANNOT_VERIFY: ci-red\nREVIEWED: main, abc\nEVIDENCE: gh pr view: 2 failing\n"
                    "PROBLEMS:\nQUESTIONS:\nNOT CHECKED: everything\n")
    assert got == ("CANNOT_VERIFY", []), got
    with tempfile.TemporaryDirectory() as tmp:
        reread_checks(tmp, _ss)
    print("subagent_stop: all checks passed")


def reread_checks(tmp, ss):
    """The re-reads read the whole transcript, and only when its size or mtime changed (review round
    3: a read of its last 2 MB gave other answers than the whole file, in the F2 and C cases)."""
    (Path(tmp) / ".claude").mkdir()
    (Path(tmp) / ".claude" / "kit.json").write_text("{}")
    work = [user("y" * 10000)] * 300  # 3 MB of a run's own lines
    # F2: a refused hand-back near the start, 3 MB of work, then a background task; the whole read
    # says no report reached the caller, so the stop is blocked
    started = dict(result("b1", "started"), toolUseResult={"backgroundTaskId": "t9"})
    f2 = [user("ITEM: B2. brief"), user(REMINDER), call("h1", "SubagentHandback", {"message": "STATUS: done"}),
          result("h1", "refused: servers running", is_error=True)] + work + [started]
    assert stop(tmp, f2).get("decision") == "block", "F2: a refused hand-back far back is still no report"
    # C: a 3 MB hand-back lands while the hook re-reads; its call line starts more than 2 MB before the end
    big = call("h1", "SubagentHandback", {"message": "STATUS: done " + "r" * (3 * 1024 * 1024)})
    c = [user("ITEM: B2. brief"), user(REMINDER)] + [user("y" * 10000)] * 100
    assert stop(tmp, c, late=[big, result("h1", DELIVERED)], after=0.8) == {}, "C: a large hand-back that lands late counts"

    path = Path(tmp) / "agent.jsonl"
    path.write_text("".join(json.dumps(e) + "\n" for e in [user("ITEM: B2. brief"), user(REMINDER)] + work))
    calls, whole, sleep = [], ss.missing_report, ss.time.sleep
    ss.missing_report = lambda p: calls.append(p) or whole(p)
    try:
        assert ss.still_missing(path, tries=3, pause=0), "no report over the re-reads"
        assert len(calls) == 1, f"an unchanged file is read once: {len(calls)} reads"
        calls.clear()
        appended = []

        def grow(_):  # the file grows during the first pause only
            if not appended:
                appended.append(1)
                with open(path, "a") as f:
                    f.write(json.dumps(user("more work")) + "\n")
        ss.time.sleep = grow
        assert ss.still_missing(path, tries=3, pause=0)
        assert len(calls) == 2, f"read again once after the file changed: {len(calls)} reads"
    finally:
        ss.missing_report, ss.time.sleep = whole, sleep


if __name__ == "__main__":
    main()
