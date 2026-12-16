#!/usr/bin/env python3
"""Record Orca worker verdict outcomes to a JSONL ledger and optionally log repeated defects via lessons.py.

    python3 record_outcome.py --verdict pass|fail|cannot_verify [--repo <path>] [--item <id>]
                              [--role <role>] [--agent <agent>] [--model <model>] [--effort <effort>]
                              [--cost-usd <amount>] [--defect "<note>"] [--defect-key <key>]
                              [--log-lesson] [--min-repeats 2] [--brief <arm>] [--json]

Outcomes are appended to `~/.local/share/claude-kit/orca-outcomes.jsonl` (override with
`KIT_ORCA_OUTCOMES`). When `--log-lesson` is set with `--defect`, if the same defect key has been
recorded at least `--min-repeats` times (default 2) for the repo, this script calls the kit's
`lessons.py add` CLI (never editing `plugins/kit/`).

Standard library only; no network, no tokens.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import spec_gate  # noqa: E402

VERDICTS = ("pass", "fail", "cannot_verify")
DEFAULT_OUTCOMES = Path.home() / ".local" / "share" / "claude-kit" / "orca-outcomes.jsonl"


def outcomes_file():
    env = os.environ.get("KIT_ORCA_OUTCOMES")
    return Path(env) if env else DEFAULT_OUTCOMES


def normalize_key(text):
    clean = re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()
    digest = hashlib.sha1(clean.encode("utf-8")).hexdigest()[:10]
    slug = "-".join(clean.split()[:5])[:40] or "defect"
    return f"orca-{slug}-{digest}"


def count_defect_repeats(path, repo_key, defect_key):
    if not path.is_file():
        return 0
    count = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        if row.get("repo") == repo_key and row.get("defect_key") == defect_key:
            count += 1
    return count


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
           out_path=None, brief=None):
    verdict = str(verdict or "").strip().lower()
    if verdict not in VERDICTS:
        raise ValueError(f"unknown verdict `{verdict}` (expected: {', '.join(VERDICTS)})")
    path = Path(out_path) if out_path else outcomes_file()
    repo_resolved = str(Path(repo).resolve()) if repo else ""
    defect_clean = (defect or "").strip()
    dkey = (defect_key or "").strip() or (normalize_key(defect_clean) if defect_clean else None)
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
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
    }
    if brief:
        entry["brief"] = str(brief).strip().lower()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, separators=(",", ":")) + "\n")

    lesson_result = None
    repeats = 0
    if defect_clean and dkey:
        repeats = count_defect_repeats(path, repo_resolved, dkey)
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
    ap.add_argument("--cost-usd", type=float)
    ap.add_argument("--defect", help="optional defect note (for fail / cannot_verify)")
    ap.add_argument("--defect-key", help="optional stable key to group repeated defects")
    ap.add_argument("--log-lesson", action="store_true", help="log repeated defects to kit lessons.py")
    ap.add_argument("--min-repeats", type=int, default=2, help="repeat threshold for --log-lesson (default 2)")
    ap.add_argument("--brief", help="the brief style the worker got (brief_ab.py arm), for the A/B report")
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
            brief=args.brief,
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
