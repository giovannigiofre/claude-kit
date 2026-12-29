#!/usr/bin/env python3
"""Record Orca worker verdict outcomes to a JSONL ledger and optionally log repeated defects via lessons.py.

    python3 record_outcome.py --verdict pass|fail|cannot_verify [--repo <path>] [--item <id>]
                              [--role <role>] [--agent <agent>] [--model <model>] [--effort <effort>]
                              [--task <orca task>] [--cost-usd <amount>] [--round <n>] [--commit <sha>]
                              [--spec <path>] [--defect "<note>"] [--defect-key <key>]
                              [--log-lesson] [--min-repeats 2] [--json]

For what no worker records by itself: a Claude worker's verdict or result is written by its own Stop
hook when it sends worker_done (the kit's hooks/scripts/outcomes.py, which also describes the rows).
This is for a verdict of an Antigravity or OpenCode verifier, of the pre-verify rail, or of the bot's own
reading. When the hook already has the same verdict, the row says so in `same_as`: count one of the two.

A `fail` without --defect is refused (exit 2, nothing written). Cost, round, commit and spec are
filled in from the workers' own records when they are not given and one matches.

Outcomes are appended to `~/.local/share/claude-kit/orca-outcomes.jsonl` (override with
`KIT_ORCA_OUTCOMES`). When `--log-lesson` is set with `--defect`, if the same defect key has been
recorded at least `--min-repeats` times (default 2) for the repo, this script calls the kit's
`lessons.py add` CLI (never editing `plugins/kit/`).

Standard library only; no network, no tokens.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import handoff  # noqa: E402
import profiles  # noqa: E402
import spec_gate  # noqa: E402
import worker_launch  # noqa: E402

sys.path.append(str(spec_gate.kit_scripts_dir() or ""))
import outcomes  # noqa: E402  the ledger itself: plugins/kit/hooks/scripts/outcomes.py

VERDICTS = ("pass", "fail", "cannot_verify")


def repo_path(repo):
    """The project's main checkout, so its rows share one key: also from a worktree, and from a bare
    name (`--repo ciaohost`), which used to become a folder under the bot's own that does not exist."""
    if not repo:
        return ""
    if not Path(repo).is_dir():
        repo = worker_launch.resolve_repo_path(str(repo)) or repo
    path = Path(repo).resolve()
    main = profiles.main_checkout(path) if path.is_dir() else None
    return str(main.resolve() if main else path)


def cost_of(repo, rows, task=None, item=None, role=None):
    """What the worker cost, or None: its cost record (.kit/costs, by task id), else the item's last
    row a worker's own hook wrote, a verifier's for a verifier and the coder's for any other role."""
    if task:
        for r in handoff.cost_records(repo)[0]:
            if r.get("task") == task and isinstance(r.get("usd"), (int, float)):
                return r["usd"]
    verifier = "verif" in (role or "")
    for r in reversed(rows):
        if r.get("source") == "hook" and outcomes.same_repo(r, repo) and (r.get("role") == "verifier") == verifier \
                and (r.get("task") == task if task else bool(item) and str(r.get("item")) == str(item)):
            return r.get("cost_usd")
    return None


def log_lesson(repo, defect_key, defect_text):
    """Invoke the kit's lessons.py CLI read-only to record a repeated defect. Returns (ok, detail)."""
    scripts = spec_gate.kit_scripts_dir()
    if not scripts or not (scripts / "lessons.py").is_file():
        return False, "kit lessons.py not found"
    try:
        r = subprocess.run(
            [sys.executable, str(scripts / "lessons.py"), "add", "verifier", defect_key, defect_text[:300], str(repo)],
            capture_output=True, text=True, timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"lessons.py did not run: {e}"
    out = (r.stdout or r.stderr or "").strip()
    if r.returncode != 0:
        return False, out or f"lessons.py exited {r.returncode}"
    return True, out or "logged"


def record(verdict, repo=".", item=None, role=None, agent=None, model=None, effort=None,
           cost_usd=None, defect=None, defect_key=None, should_log_lesson=False, min_repeats=2,
           out_path=None, round_no=None, commit=None, spec=None, task=None):
    verdict = str(verdict or "").strip().lower()
    if verdict not in VERDICTS:
        raise ValueError(f"unknown verdict `{verdict}` (expected: {', '.join(VERDICTS)})")
    defect_clean = (defect or "").strip()
    if verdict == "fail" and not defect_clean:
        raise ValueError("a fail needs its defect: add --defect \"<what was wrong, in one line>\" (nothing was recorded)")
    path = Path(out_path) if out_path else outcomes.ledger()
    repo_resolved = repo_path(repo)
    rows = outcomes.read_rows(path)
    now = time.time()
    commit = outcomes.commit_of(repo_resolved, commit) or commit or ""
    dkey = (defect_key or "").strip() or (outcomes.defect_key(defect_clean) if defect_clean else None)
    hooked = (agent or "claude").strip().lower() == "claude"  # another agent's worker runs no kit hook
    same = (outcomes.twin(rows, repo_resolved, item, verdict, "hook", now, commit) if hooked else None) or {}
    commit = commit or same.get("commit") or ""
    if round_no is None:
        round_no = same["round"] if same else outcomes.rounds(rows, repo_resolved, item, commit)
    if cost_usd is None:
        cost_usd = cost_of(repo_resolved or ".", rows, task, item if hooked else None, role)
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now)),
        "repo": repo_resolved,
        "item": item or "",
        "verdict": verdict,
        "role": role or "",
        "agent": agent or "",
        "model": model or "",
        "effort": effort or "",
        "cost_usd": round(float(cost_usd), 4) if cost_usd is not None else None,
        "defect": defect_clean or None,
        "defect_key": dkey,
        "round": int(round_no),
        "commit": commit,
        "spec": str(Path(spec).resolve()) if spec else same.get("spec") or "",
        "source": "manual",
        **({"task": task} if task else {}),
        **({"same_as": same["id"]} if same else {}),
    }
    outcomes.append(path, entry)

    lesson_result = None
    repeats = 0
    if defect_clean and dkey:
        repeats = 1 + sum(1 for r in rows if r.get("defect_key") == dkey and outcomes.same_repo(r, repo_resolved))
        if should_log_lesson and repeats >= max(1, int(min_repeats)):
            ok, detail = log_lesson(repo_resolved or ".", dkey, defect_clean)
            lesson_result = {"logged": ok, "repeats": repeats, "detail": detail}
        elif should_log_lesson:
            lesson_result = {"logged": False, "repeats": repeats, "detail": f"below threshold ({repeats}/{min_repeats})"}

    return {"ok": True, "path": str(path), "entry": entry, "repeats": repeats, "lesson": lesson_result}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Record Orca worker verdict outcomes.")
    ap.add_argument("--verdict", required=True, type=str.lower, choices=VERDICTS)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--item")
    ap.add_argument("--role")
    ap.add_argument("--agent")
    ap.add_argument("--model")
    ap.add_argument("--effort")
    ap.add_argument("--cost-usd", type=float, help="default: taken from the worker's own records")
    ap.add_argument("--round", type=int, dest="round_no", help="fix round, 0 = first try (default: counted from the ledger)")
    ap.add_argument("--commit", help="the commit the verdict is about")
    ap.add_argument("--spec", help="the spec file the work was started from")
    ap.add_argument("--task", help="Orca task id of the worker, to take its cost from .kit/costs")
    ap.add_argument("--defect", help="what was wrong, in one line: a fail is refused without it")
    ap.add_argument("--defect-key", help="optional stable key to group repeated defects")
    ap.add_argument("--log-lesson", action="store_true", help="log repeated defects to kit lessons.py")
    ap.add_argument("--min-repeats", type=int, default=2, help="repeat threshold for --log-lesson (default 2)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        res = record(
            verdict=args.verdict,
            repo=args.repo,
            item=args.item,
            role=args.role,
            agent=args.agent,
            model=args.model,
            effort=args.effort,
            cost_usd=args.cost_usd,
            defect=args.defect,
            defect_key=args.defect_key,
            should_log_lesson=args.log_lesson,
            min_repeats=args.min_repeats,
            round_no=args.round_no,
            commit=args.commit,
            spec=args.spec,
            task=args.task,
        )
    except (OSError, ValueError) as e:
        print(f"record_outcome: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        e = res["entry"]
        msg = f"outcome recorded: {e['verdict']}"
        if e["item"]:
            msg += f" ({e['item']})"
        if e["agent"] or e["model"]:
            msg += f" [{e['agent']}/{e['model']}]"
        if res["lesson"]:
            msg += f" | lesson: {res['lesson']['detail']}"
        print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
