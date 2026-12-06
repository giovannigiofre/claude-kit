#!/usr/bin/env python3
"""Which model and effort each item's threads ran on, what they cost, and how review went: the
evidence the routing rule in skills/lead/fresh-eyes.md ("Effort and model") is checked against.

subagent_stop.py writes one `cost` LOG line per finished thread with `model=`, `effort=`, `usd=`
and `type=` beside the token counts (usage_of, dollars). This script reads those lines and the
`verdict` lines of every item, open and archived, and prints one row per starting model and
effort: items, how many went to review, passed at the first review, review rounds up to the
PASS, moved to another model, and dollars per item (every thread of the item, verifier included).

    python3 models.py [--days N] [--json]

Dollars are API list prices at the time the thread finished (PRICES), not what a subscription
bills: compare them with each other, not with an invoice. A model not in PRICES gets no dollars.
Standard library only.
"""

import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# $ per million tokens: input, cache write 5 min, cache write 1 h, cache read, output.
# platform.claude.com/docs/en/about-claude/pricing, 2026-12-06. Update with a new model.
PRICES = {
    "claude-fable-5-2": (8.00, 10.00, 16.00, 0.20, 40.00),
    "claude-opus-5-5": (4.00, 5.00, 8.00, 0.20, 20.00),
    "claude-opus-5": (5.00, 6.25, 10.00, 0.50, 25.00),
    "claude-sonnet-5-5": (2.00, 2.50, 4.00, 0.10, 10.00),
    "claude-sonnet-5": (2.00, 2.50, 4.00, 0.20, 10.00),
    "claude-haiku-5-5": (0.10, 0.125, 0.20, 0.01, 0.50),
}


def base_id(model):
    """`claude-opus-5-5[1m]` or a dated id -> the PRICES key, exactly (claude-opus-5 is not 5-5)."""
    m = re.match(r"(claude-[a-z]+-\d+(?:-\d)?)(?:-\d{8})?(?:\[.*\])?$", model or "")
    return m.group(1) if m else ""


def dollars(model, usage):
    """One reply's list price from its API usage record, or None for a model without a price."""
    price = PRICES.get(base_id(model))
    if price is None or not isinstance(usage, dict):
        return None
    n = lambda k: usage.get(k) if isinstance(usage.get(k), int) else 0
    split = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else {}
    hour = split.get("ephemeral_1h_input_tokens") if isinstance(split.get("ephemeral_1h_input_tokens"), int) else 0
    counts = (n("input_tokens"), n("cache_creation_input_tokens") - hour, hour, n("cache_read_input_tokens"), n("output_tokens"))
    return sum(c * p for c, p in zip(counts, price)) / 1e6


def short(model):
    """claude-sonnet-5-5 -> sonnet-5-5, for the table."""
    return base_id(model).replace("claude-", "", 1) or (model or "?")


def item_row(path, lines):
    """One item: the model and effort its first implementer ran on, the model it ended on, the
    review verdicts in order, and its dollars (latest cost line per agent)."""
    latest, first, last = {}, None, None
    for n, (_, st, note) in enumerate(lines):
        if st != "cost":
            continue
        f = dict(re.findall(r"(\w+)=(\S+)", note))
        latest[f.get("agent") or f"#{n}"] = f
        if f.get("type", "").endswith("implementer"):
            pick = (short(f.get("model", "")) if f.get("model") else "?", f.get("effort", "?"))
            first = first or pick
            last = pick
    if not first:
        return None
    usd = [float(f["usd"]) for f in latest.values() if re.fullmatch(r"\d+(\.\d+)?", f.get("usd", ""))]
    verdicts = [m.group(1) for _, st, note in lines if st == "verdict"
                for m in [re.match(r"(PASS|FAIL|CANNOT_VERIFY)\b", note)] if m]
    return {"id": path.name, "model": first[0], "effort": first[1], "ended_on": last[0], "verdicts": verdicts,
            "usd": round(sum(usd), 2) if usd else None, "at": lines[0][0] if lines else ""}


def collect(root, days=None):
    import items
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400)) if days else ""
    rows = []
    for archived in (False, True):
        for it in items.list_items(root, archived=archived):
            path = Path(it["path"])
            lines = items.log_lines(path)
            row = item_row(path, lines)
            if row and row["at"] >= since:
                rows.append(row)
    return rows


def table(rows):
    groups = {}
    for r in rows:
        groups.setdefault((r["model"], r["effort"]), []).append(r)
    out = []
    for (model, effort), rs in sorted(groups.items()):
        reviewed = [r for r in rs if r["verdicts"]]
        first_pass = sum(1 for r in reviewed if r["verdicts"][0] == "PASS")
        to_pass = [r["verdicts"].index("PASS") + 1 for r in reviewed if "PASS" in r["verdicts"]]
        priced = [r["usd"] for r in rs if r["usd"] is not None]
        out.append({"model": model, "effort": effort, "items": len(rs), "reviewed": len(reviewed),
                    "first_pass": first_pass, "rounds_to_pass": round(sum(to_pass) / len(to_pass), 2) if to_pass else None,
                    "moved": sum(1 for r in rs if r["ended_on"] != model),
                    "usd_per_item": round(sum(priced) / len(priced), 2) if priced else None})
    return out


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    days = None
    if "--days" in args:
        i = args.index("--days")
        try:
            days = float(args[i + 1])
        except (IndexError, ValueError):
            print("usage: models.py [--days N] [--json]", file=sys.stderr)
            return 2
    import kitlib
    root = kitlib.main_checkout(str(Path.cwd())) or str(Path.cwd())
    rows = table(collect(root, days))
    if "--json" in args:
        print(json.dumps(rows, indent=1))
        return 0
    if not rows:
        print("models: no item has a cost line with its model yet (subagent_stop.py writes them as threads finish)")
        return 0
    print("model | effort | items | reviewed | PASS first | rounds to PASS | moved model | $/item")
    for r in rows:
        print(f"{r['model']} | {r['effort']} | {r['items']} | {r['reviewed']} | {r['first_pass']} | "
              f"{r['rounds_to_pass'] if r['rounds_to_pass'] is not None else '-'} | {r['moved']} | "
              f"{'$%.2f' % r['usd_per_item'] if r['usd_per_item'] is not None else '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
