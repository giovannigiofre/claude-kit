#!/usr/bin/env python3
"""Which model and effort each item's threads ran on, what they cost, and how review went: the
evidence the routing rule in skills/lead/fresh-eyes.md ("Effort and model") is checked against.

subagent_stop.py writes one `cost` LOG line per finished thread with `model=`, `effort=`, `usd=`
and `type=` beside the token counts (usage_of, dollars). This script reads those lines and the
`verdict` lines of every item, open and archived, and prints one row per starting model and
effort: items, how many went to review, passed at the first review (and the rate), review rounds
up to the PASS, moved to another model, dollars per item for the implementer threads, the
verifier threads and all of them, and dollars per merged PR (an archived item whose LOG names a
PR). A second table holds the sessions Orca started as workers, which have no item: worker_cost.py
leaves one record per session in <state>/costs/, and they are summed per model, effort and type.

    python3 models.py [--days N] [--json]

Dollars are API list prices at the time the thread finished (PRICES), not what a subscription
bills: compare them with each other, not with an invoice. A reply of a model not in PRICES counts as
zero (`unpriced=` on the line says how many); a thread with no priced reply gets no dollars.
Standard library only.
"""

import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# $ per million tokens: input, cache write 5 min, cache write 1 h, cache read, output.
# platform.claude.com/docs/en/about-claude/pricing, 2026-12-22. Update with a new model.
PRICES = {
    "claude-fable-5-2": (8.00, 10.00, 16.00, 0.20, 40.00),
    "claude-opus-5-6": (4.00, 5.00, 8.00, 0.20, 20.00),
    "claude-opus-5-5": (4.00, 5.00, 8.00, 0.20, 20.00),
    "claude-opus-5": (5.00, 6.25, 10.00, 0.50, 25.00),
    "claude-sonnet-5-6": (2.00, 2.50, 4.00, 0.10, 10.00),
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


IMPLEMENTERS = ("implementer", "ai-engineer", "designer", "ds-implementer")  # agent types that write the code
# a verifier's verdict the coordinator wrote in its own words when the verifier's brief named no
# item (two of the five Sonnet items of 6 December): used only when the item has no `verdict` line
SAID_VERDICT = re.compile(r"\bverifier (PASS|FAIL)\b")
PR = re.compile(r"\bPR #(\d+)")


def role(agent_type):
    """implementer, verifier or other, from a cost line's `type=`."""
    name = (agent_type or "").split(":")[-1]
    if name.endswith(IMPLEMENTERS):
        return "implementer"
    return "verifier" if name.endswith("verifier") else "other"


def item_row(path, lines, archived=False):
    """One item: the model and effort its first implementer ran on, the model it ended on, the
    review verdicts in order, its dollars (latest cost line per agent) split into implementer,
    verifier and other threads, and whether it is a merged PR (archived, and its LOG names a PR:
    items.py done refuses an item whose PR is open or closed unmerged)."""
    latest, first, last = {}, None, None
    for n, (_, st, note) in enumerate(lines):
        if st != "cost":
            continue
        f = dict(re.findall(r"(\w+)=(\S+)", note))
        latest[f.get("agent") or f"#{n}"] = f
        if role(f.get("type")) == "implementer":
            pick = (short(f.get("model", "")) if f.get("model") else "?", f.get("effort", "?"))
            first = first or pick
            last = pick
    if not first:
        return None
    usd = {"implementer": [], "verifier": [], "other": []}
    for f in latest.values():
        if re.fullmatch(r"\d+(\.\d+)?", f.get("usd", "")):
            usd[role(f.get("type"))].append(float(f["usd"]))
    verdicts = [m.group(1) for _, st, note in lines if st == "verdict"
                for m in [re.match(r"(PASS|FAIL|CANNOT_VERIFY)\b", note)] if m]
    if not verdicts:
        verdicts = [m.group(1) for _, st, note in lines if st != "verdict" for m in SAID_VERDICT.finditer(note)]
    prs = [m.group(1) for _, _, note in lines for m in PR.finditer(note)]
    money = lambda xs: round(sum(xs), 2) if xs else None
    every = usd["implementer"] + usd["verifier"] + usd["other"]
    return {"id": path.name, "model": first[0], "effort": first[1], "ended_on": last[0], "verdicts": verdicts,
            "usd": money(every), "impl_usd": money(usd["implementer"]), "ver_usd": money(usd["verifier"]),
            "pr": prs[-1] if prs else None, "merged": bool(archived and prs), "at": lines[0][0] if lines else ""}


def collect(root, days=None):
    import items
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400)) if days else ""
    rows = []
    for archived in (False, True):
        for it in items.list_items(root, archived=archived):
            path = Path(it["path"])
            lines = items.log_lines(path)
            row = item_row(path, lines, archived)
            if row and row["at"] >= since:
                rows.append(row)
    return rows


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 2) if xs else None


def table(rows):
    groups = {}
    for r in rows:
        groups.setdefault((r["model"], r["effort"]), []).append(r)
    out = []
    for (model, effort), rs in sorted(groups.items()):
        reviewed = [r for r in rs if r["verdicts"]]
        first_pass = sum(1 for r in reviewed if r["verdicts"][0] == "PASS")
        to_pass = [r["verdicts"].index("PASS") + 1 for r in reviewed if "PASS" in r["verdicts"]]
        merged = [r for r in rs if r["merged"] and r["usd"] is not None]
        out.append({"model": model, "effort": effort, "items": len(rs), "reviewed": len(reviewed),
                    "first_pass": first_pass,
                    "first_pass_rate": round(100 * first_pass / len(reviewed)) if reviewed else None,
                    "rounds_to_pass": _mean(to_pass), "moved": sum(1 for r in rs if r["ended_on"] != model),
                    "usd_per_item": _mean(r["usd"] for r in rs),
                    "impl_usd_per_item": _mean(r["impl_usd"] for r in rs),
                    "ver_usd_per_item": _mean(r["ver_usd"] for r in rs),
                    "merged_prs": len(merged), "usd_per_merged_pr": _mean(r["usd"] for r in merged)})
    return out


def orca_rows(root, days=None):
    """The cost records of sessions Orca started as workers (worker_cost.py): one per session."""
    import kitlib
    since = time.time() - days * 86400 if days else 0
    folder = kitlib.state_dir(root) / COSTS
    rows = []
    for p in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(r, dict) and r.get("model") and float(r.get("ended", 0) or 0) >= since:
            rows.append(r)
    return rows


def orca_table(rows):
    groups = {}
    for r in rows:
        groups.setdefault((short(r["model"]), r.get("effort") or "?", r.get("type") or "?"), []).append(r)
    out = []
    for (model, effort, kind), rs in sorted(groups.items()):
        priced = [r["usd"] for r in rs if isinstance(r.get("usd"), (int, float))]
        prs = {r["pr"] for r in rs if r.get("pr")}
        out.append({"model": model, "effort": effort, "type": kind, "sessions": len(rs), "prs": len(prs),
                    "usd": round(sum(priced), 2) if priced else None, "usd_per_session": _mean(priced),
                    "usd_per_pr": round(sum(priced) / len(prs), 2) if priced and prs else None})
    return out


COSTS = "costs"  # <state>/costs/<session>.json, written by worker_cost.py


def _money(x):
    return "$%.2f" % x if x is not None else "-"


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
    orca = orca_table(orca_rows(root, days))
    if "--json" in args:
        print(json.dumps({"items": rows, "orca": orca}, indent=1))
        return 0
    if not rows and not orca:
        print("models: no item has a cost line with its model yet, and no Orca worker a cost record "
              "(subagent_stop.py and worker_cost.py write them as threads and workers finish)")
        return 0
    if rows:
        print("model | effort | items | reviewed | PASS first | rounds to PASS | moved model | "
              "$/item implementer | $/item verifier | $/item | merged PRs | $/merged PR")
        for r in rows:
            rate = f" ({r['first_pass_rate']}%)" if r["first_pass_rate"] is not None else ""
            print(f"{r['model']} | {r['effort']} | {r['items']} | {r['reviewed']} | {r['first_pass']}{rate} | "
                  f"{r['rounds_to_pass'] if r['rounds_to_pass'] is not None else '-'} | {r['moved']} | "
                  f"{_money(r['impl_usd_per_item'])} | {_money(r['ver_usd_per_item'])} | {_money(r['usd_per_item'])} | "
                  f"{r['merged_prs']} | {_money(r['usd_per_merged_pr'])}")
    if orca:
        print("Orca workers: model | effort | type | sessions | PRs opened | $ | $/session | $/PR")
        for r in orca:
            print(f"{r['model']} | {r['effort']} | {r['type']} | {r['sessions']} | {r['prs']} | {_money(r['usd'])} | "
                  f"{_money(r['usd_per_session'])} | {_money(r['usd_per_pr'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
