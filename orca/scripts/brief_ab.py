#!/usr/bin/env python3
"""Which brief style a coder gets, and how the styles compare on this project's real items.

    python3 brief_ab.py arm --repo <checkout> --item <id> [--json]
    python3 brief_ab.py report [--repo <checkout>] [--min-items 10] [--json]

Off unless the project's kit.json turns it on (`{"orca": {"briefAb": true}}`, or
`{"orca": {"briefAb": {"arms": ["full", "lean"]}}}`); off, `arm` always prints `full`, the brief the
kit writes today. On, an item gets one arm for good: a hash of the project and the item id, so a
rerun, a fix round or a second worker on the same item gets the same brief. What each arm means is
in the project-lead skill ("Brief A/B").

`report` reads the outcomes ledger (record_outcome.py `--brief`, KIT_ORCA_OUTCOMES overrides the
path) and compares the arms per item: passed the first verifier, fix rounds before a pass, cost
per item where recorded. It names a difference only when there are --min-items items per arm and
the first-pass rates' 95% intervals do not overlap, or the quality is level and one arm costs at
least 20% less; otherwise it says there is no answer yet.

Standard library only; no network, no tokens.
"""

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import profiles  # noqa: E402
import record_outcome  # noqa: E402

DEFAULT_ARMS = ["full", "lean"]


def ab_config(repo):
    """(on, arms) from the project's kit.json `orca.briefAb`."""
    cfg, _ = profiles.kit_config(repo) if repo else ({}, None)
    val = ((cfg or {}).get("orca") or {}).get("briefAb")
    if not val:
        return False, ["full"]
    arms = DEFAULT_ARMS
    if isinstance(val, dict) and isinstance(val.get("arms"), list):
        arms = [str(a).strip().lower() for a in val["arms"] if str(a).strip()] or DEFAULT_ARMS
    return True, arms


def project_key(repo):
    """The main checkout's folder name, so every worktree of a project hashes alike."""
    try:
        main = profiles.main_checkout(repo)
    except Exception:
        main = None
    return Path(main or repo).resolve().name


def pick_arm(repo, item):
    on, arms = ab_config(repo)
    if not on:
        return {"arm": "full", "on": False, "arms": arms, "why": "brief A/B is off in kit.json"}
    digest = hashlib.sha256(f"{project_key(repo)}:{item}".encode("utf-8")).hexdigest()
    arm = arms[int(digest[:8], 16) % len(arms)]
    return {"arm": arm, "on": True, "arms": arms, "why": f"item {item} hashes to {arm}"}


def wilson(k, n, z=1.96):
    """95% interval of a pass rate k/n."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, mid - half), min(1.0, mid + half))


def read_rows(path, repo=None):
    rows = []
    if not path.is_file():
        return rows
    want = str(Path(repo).resolve()) if repo else None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or not row.get("brief") or not row.get("item"):
            continue
        if want and row.get("repo") != want:
            continue
        rows.append(row)
    return rows


def summarize(rows):
    """{arm: {items, first_pass, passed, fix_rounds, cost_items, cost_total, cannot_verify}}, one
    item counted once: its verdicts in ledger order."""
    by_item = {}
    for row in rows:
        key = (row.get("repo", ""), str(row["item"]))
        by_item.setdefault(key, {"arm": row["brief"], "verdicts": [], "cost": 0.0, "costed": False})
        it = by_item[key]
        it["verdicts"].append(row.get("verdict"))
        if row.get("cost_usd") is not None:
            it["cost"] += float(row["cost_usd"])
            it["costed"] = True
    arms = {}
    for it in by_item.values():
        a = arms.setdefault(it["arm"], {"items": 0, "first_pass": 0, "passed": 0, "fix_rounds": 0,
                                        "cost_items": 0, "cost_total": 0.0, "cannot_verify": 0})
        v = [x for x in it["verdicts"] if x in ("pass", "fail")]
        a["cannot_verify"] += it["verdicts"].count("cannot_verify")
        if not v:
            continue
        a["items"] += 1
        a["first_pass"] += v[0] == "pass"
        a["passed"] += "pass" in v
        a["fix_rounds"] += v.index("pass") if "pass" in v else len(v)
        if it["costed"]:
            a["cost_items"] += 1
            a["cost_total"] += it["cost"]
    for a in arms.values():
        a["first_pass_rate"] = a["first_pass"] / a["items"] if a["items"] else None
        a["first_pass_ci"] = wilson(a["first_pass"], a["items"])
        a["fix_rounds_per_item"] = a["fix_rounds"] / a["items"] if a["items"] else None
        a["cost_per_item"] = a["cost_total"] / a["cost_items"] if a["cost_items"] else None
    return arms


def verdict(arms, min_items=10):
    names = sorted(arms)
    if len(names) < 2:
        return "no answer yet: fewer than two arms have outcomes"
    short = [n for n in names if arms[n]["items"] < min_items]
    if short:
        return ("no answer yet: " + ", ".join(f"{n} has {arms[n]['items']} item(s)" for n in short)
                + f", {min_items} per arm needed")
    a, b = names[0], names[1]
    (alo, ahi), (blo, bhi) = arms[a]["first_pass_ci"], arms[b]["first_pass_ci"]
    if alo > bhi or blo > ahi:
        best = a if alo > bhi else b
        return f"{best} passes the first verifier more often (95% intervals do not overlap)"
    ca, cb = arms[a]["cost_per_item"], arms[b]["cost_per_item"]
    if ca and cb:
        cheap, dear = (a, b) if ca < cb else (b, a)
        saving = 1 - min(ca, cb) / max(ca, cb)
        if saving >= 0.2:
            return f"{cheap} costs {saving:.0%} less per item than {dear}, with no measurable quality difference"
    return "no measurable difference yet in first-pass rate or cost"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Brief A/B: pick an item's brief style, compare the styles.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("arm")
    a.add_argument("--repo", required=True)
    a.add_argument("--item", required=True)
    a.add_argument("--json", action="store_true")
    r = sub.add_parser("report")
    r.add_argument("--repo", default=None, help="only this project's outcomes")
    r.add_argument("--min-items", type=int, default=10)
    r.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "arm":
        res = pick_arm(args.repo, args.item)
        print(json.dumps(res) if args.json else res["arm"])
        return 0

    rows = read_rows(record_outcome.outcomes_file(), args.repo)
    arms = summarize(rows)
    res = {"arms": arms, "verdict": verdict(arms, args.min_items), "rows": len(rows)}
    if args.json:
        print(json.dumps(res, indent=2))
        return 0
    print(f"brief A/B: {res['verdict']}")
    for name in sorted(arms):
        s = arms[name]
        if not s["items"]:
            continue
        lo, hi = s["first_pass_ci"]
        cost = f"${s['cost_per_item']:.2f}/item" if s["cost_per_item"] is not None else "cost not recorded"
        print(f"  {name:<6} {s['items']:>3} items  first pass {s['first_pass']}/{s['items']} "
              f"({lo:.0%}-{hi:.0%})  fix rounds {s['fix_rounds_per_item']:.2f}/item  {cost}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
