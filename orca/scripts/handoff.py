#!/usr/bin/env python3
"""Advisory cost telemetry and a fresh-context handoff for a worker that is really stuck.

    python3 handoff.py telemetry --repo <checkout> [--session <id>] [--json]
    python3 handoff.py pack --repo <worktree> --spec <spec.md> --out <handoff.json>
                       --reason stuck-loop|verifier-fail|real-limit|manual
                       [--repeats N] [--usage-pct N] [--failing-output <file|->] [--next-step "..."]
                       [--base origin/main]

No virtual budgets: nothing here fails, blocks, pauses or stops a worker over a dollar amount or a
tool count. `telemetry` reads `.kit/costs/*.json` (the checkout's and its main checkout's) and prints
information only; it always exits 0, whatever the totals or the files hold.

`pack` writes a compact JSON (head_sha, branch, changed_files, reason, failing_output_tail,
next_step) that a fresh session starts from. It is for real limits only: stuck-loop and
verifier-fail need --repeats 2 or more (the same failure twice), real-limit needs --usage-pct 90
or more (the subscription's weekly usage); otherwise it refuses with exit 2 and writes nothing.
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import profiles  # noqa: E402
import spec_gate  # noqa: E402

REASONS = ("stuck-loop", "verifier-fail", "real-limit", "manual")
NEXT = {"stuck-loop": "Read failing_output_tail, find why the same failure repeats, change the approach (not the test).",
        "verifier-fail": "Fix each verifier finding in failing_output_tail on this branch, rerun the gate, push.",
        "real-limit": "Continue from head_sha on this branch when usage resets; rerun the gate first.",
        "manual": "Continue the spec from head_sha; rerun the gate before anything else."}
TAIL_LINES, TAIL_CHARS = 40, 4000


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def cost_records(repo, session=None):
    dirs, seen = [], set()
    roots = [Path(repo).resolve()]
    main = profiles.main_checkout(repo)
    if main:
        roots.append(main.resolve())
    for root in roots:
        d = root / ".kit" / "costs"
        if d.is_dir() and d.resolve() not in seen:
            seen.add(d.resolve())
            dirs.append(d)
    recs, skipped = [], 0
    for d in dirs:
        for f in sorted(d.glob("*.json")):
            try:
                rec = json.loads(f.read_text(encoding="utf-8"))
                if not isinstance(rec, dict):
                    raise ValueError
            except (OSError, ValueError):
                skipped += 1
                continue
            if session and session not in (rec.get("session"), rec.get("orca_session"), f.stem):
                continue
            recs.append(rec)
    return recs, skipped


def telemetry(repo, session=None):
    recs, skipped = cost_records(repo, session)
    tot = {k: 0.0 for k in ("usd", "tools", "minutes", "in", "out", "cache_read", "cache_write")}
    by_model = {}
    for r in recs:
        for k in tot:
            tot[k] += _num(r.get(k))
        m = by_model.setdefault(str(r.get("model") or "?"), {"sessions": 0, "usd": 0.0, "tools": 0.0})
        m["sessions"] += 1
        m["usd"] += _num(r.get("usd"))
        m["tools"] += _num(r.get("tools"))
    return {"advisory": True, "sessions": len(recs), "skipped_files": skipped,
            "totals": {k: round(v, 2) for k, v in tot.items()},
            "by_model": {k: {"sessions": v["sessions"], "usd": round(v["usd"], 2), "tools": int(v["tools"])}
                         for k, v in sorted(by_model.items())}}


def git(repo, *args):
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return r.returncode, r.stdout


def tail(text):
    lines = (text or "").rstrip("\n").splitlines()[-TAIL_LINES:]
    return "\n".join(lines)[-TAIL_CHARS:]


def refusal(reason, repeats, usage_pct):
    if reason in ("stuck-loop", "verifier-fail") and (repeats or 0) < 2:
        return f"{reason} needs --repeats 2 or more: hand off only when the same failure came back"
    if reason == "real-limit" and (usage_pct is None or usage_pct < 90):
        return "real-limit needs --usage-pct 90 or more (the subscription's real weekly usage), never a virtual budget"
    return ""


def pack(repo, spec, reason, failing_output="", next_step=None, base="origin/main"):
    repo = Path(repo).resolve()
    rc, head = git(repo, "rev-parse", "HEAD")
    if rc != 0:
        raise ValueError(f"{repo} is not a git checkout with a commit")
    _, branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    changed = set()
    if git(repo, "rev-parse", "--verify", "--quiet", base)[0] == 0:
        changed.update(n for n in git(repo, "diff", "--name-only", f"{base}...HEAD")[1].splitlines() if n.strip())
    changed.update(ln[3:] for ln in git(repo, "status", "--porcelain", "--untracked-files=all")[1].splitlines() if ln.strip())
    spec_text = Path(spec).read_text(encoding="utf-8")
    sections = spec_gate.parse_sections(spec_text)
    return {"head_sha": head.strip(), "branch": branch.strip(), "changed_files": sorted(changed), "reason": reason,
            "failing_output_tail": tail(failing_output), "next_step": next_step or NEXT[reason],
            "spec": str(Path(spec).resolve()), "item": spec_gate.section(sections, "ITEM").split("\n")[0],
            "done_when": spec_gate.section(sections, "DONE WHEN")[:600], "base": base,
            "created": time.strftime("%Y-%m-%dT%H:%M:%S%z")}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Advisory telemetry and stuck-loop handoff (no virtual budgets).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("telemetry")
    t.add_argument("--repo", default=".")
    t.add_argument("--session")
    t.add_argument("--json", action="store_true")
    p = sub.add_parser("pack")
    p.add_argument("--repo", required=True)
    p.add_argument("--spec", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--reason", required=True, choices=REASONS)
    p.add_argument("--repeats", type=int)
    p.add_argument("--usage-pct", type=float)
    p.add_argument("--failing-output")
    p.add_argument("--next-step")
    p.add_argument("--base", default="origin/main")
    args = ap.parse_args(argv)
    if args.cmd == "telemetry":
        try:
            res = telemetry(args.repo, args.session)
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                tt = res["totals"]
                print(f"telemetry (advisory, never a stop): {res['sessions']} session(s), ${tt['usd']:.2f}, "
                      f"{int(tt['tools'])} tool calls, {tt['minutes']:.0f} min"
                      + (f", {res['skipped_files']} unreadable file(s) skipped" if res["skipped_files"] else ""))
                for m, v in res["by_model"].items():
                    print(f"  {m}: {v['sessions']} session(s), ${v['usd']:.2f}, {v['tools']} tools")
        except Exception as e:  # information only: a broken record never turns into a stop
            print(f"telemetry: could not read costs ({e}); advisory only")
        return 0
    why = refusal(args.reason, args.repeats, args.usage_pct)
    if why:
        print(f"handoff: not packed: {why}", file=sys.stderr)
        return 2
    failing = ""
    if args.failing_output:
        try:
            failing = sys.stdin.read() if args.failing_output == "-" else \
                Path(args.failing_output).read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            print(f"handoff: cannot read {args.failing_output}: {e.strerror or e}", file=sys.stderr)
            return 2
    try:
        data = pack(args.repo, args.spec, args.reason, failing, args.next_step, args.base)
    except (OSError, ValueError) as e:
        print(f"handoff: {e}", file=sys.stderr)
        return 2
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"handoff: wrote {args.out} ({args.reason}, {len(data['changed_files'])} changed file(s), head {data['head_sha'][:12]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
