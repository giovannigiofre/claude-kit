#!/usr/bin/env python3
"""The few past pitfalls that fit a spec, from what this repo's verifiers wrote down. No tokens.

    python3 pitfalls.py match <spec.md> --repo <checkout> [--top 5] [--json] [--inject]
    python3 pitfalls.py audit --repo <checkout> [--json]
    python3 pitfalls.py compact --repo <checkout> [--keep 25] [--dry-run] [--json]

Sources: `<repo>/.kit/agent-memory/kit-verifier/MEMORY.md` (and sibling `MEMORY-archive.md` when
present; else `.claude/agent-memory/...`, in the checkout or its main checkout), one entry per
`- ` / `* ` / dated line with its wrapped continuation lines, and the repo's active kit lessons
(`lessons.py list`) when the kit is there.

`match` scores each entry by the spec's non-generic path stems (3 points each) and its title and body
keywords (1 point each) and prints at most --top (3 to 5, default 5) entries, about 300 tokens, as a
PITFALLS block; --inject writes that block into the spec file (replacing an earlier one).
`audit` sorts every entry into linter-graduation, vacuous-test, spec-drift and concurrency buckets.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import profiles  # noqa: E402
import spec_gate  # noqa: E402

MEMORY = (".kit/agent-memory/kit-verifier/MEMORY.md", ".claude/agent-memory/kit-verifier/MEMORY.md")
ENTRY_START = re.compile(r"^\s*(?:[-*]\s+|\d{4}-\d{2}-\d{2}\b)")
GENERIC_STEMS = {"src", "lib", "libs", "test", "tests", "spec", "specs", "index", "main", "app", "apps", "packages",
                 "package", "scripts", "script", "docs", "doc", "readme", "utils", "util", "common", "core", "kit",
                 "plugins", "hooks", "bin", "dist", "build", "public", "assets", "components", "pages", "md", "json",
                 "py", "ts", "js", "tsx", "config", "types", "orca", "services", "experiments", "skill", "claude"}
STOP = set("""about above after again against also among another because been before being below between both
could does doing done down during each either every first from further have having here into itself just like
made make many more most much must never none only other over same should since some such than that their them
then there these they this those through under until upon very want were what when where which while whom whose
with within without would your yours each line lines file files work worker spec item brief goal scope check
checks done when outcome kind ship create update read uses using used write writes print prints exit exits
json path paths repo test tests run runs""".split())
BUCKETS = {
    "linter-graduation": r"\bgrep\b|\bregex|\blint|\bhardcod|\bliteral\b|\bformat(?:ter|ting)?\b|\bnaming\b|\bunused\b|\bimport\b|\btypo",
    "vacuous-test": r"vacuous|\bsnapshot|\bmock|\bstub|false green|no failing test|\bmutat|\bplant|\bpass(?:es)? (?:even|without)"
                    r"|\btests? (?:that|which) (?:only|assert)|\bkill(?:ed)? mutants?",
    "spec-drift": r"\bdocs?\b|\bspec\b|\breadme\b|\bclaims?\b|\bPR says\b|\bbrief\b|\bcopy\b|\bmap row\b|\bfaq\b|\bexplainer\b",
    "concurrency": r"concurren|\brace\b|\bparallel|\block(?:s|ed|ing)?\b|port already|simultaneous|mid-review|same moment"
                   r"|\basync\b|\bthread",
}


def memory_file(repo):
    roots = [Path(repo).resolve()]
    main = profiles.main_checkout(repo)
    if main and main.resolve() not in roots:
        roots.append(main.resolve())
    for root in roots:
        for rel in MEMORY:
            if (root / rel).is_file():
                return root / rel
    return None


def parse_memory(text):
    """Entries of a MEMORY.md: each `- `, `* ` or dated line, joined with the lines wrapped under it.
    Headings and blank lines end an entry."""
    entries, cur = [], None
    for line in (text or "").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            if cur:
                entries.append(cur)
            cur = None
            continue
        if ENTRY_START.match(line):
            if cur:
                entries.append(cur)
            cur = re.sub(r"^\s*[-*]\s+", "", line).strip()
        elif cur is not None:
            cur += " " + line.strip()
        else:
            cur = line.strip()
    if cur:
        entries.append(cur)
    return entries


def kit_lessons(repo):
    """Active lesson texts from the kit's ledger for `repo`, [] when the kit or ledger is missing."""
    scripts = spec_gate.kit_scripts_dir()
    if not scripts or not (scripts / "lessons.py").is_file():
        return []
    try:
        r = subprocess.run([sys.executable, str(scripts / "lessons.py"), "list", str(Path(repo).resolve())],
                           capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for line in r.stdout.splitlines() if r.returncode == 0 else []:
        m = re.match(r"^\s*(\S+)\s+active\s+\S+\s+seen\s+\d+\s+miss\s+\d+\s+(.+)$", line)
        if m:
            out.append(f"{m.group(1)}: {m.group(2).strip()}")
    return out


def archive_file_for(mem_path):
    return mem_path.with_name("MEMORY-archive.md") if mem_path else None


def entries_for(repo):
    path = memory_file(repo)
    mem = parse_memory(path.read_text(encoding="utf-8", errors="replace")) if path else []
    arch_path = archive_file_for(path)
    arch = parse_memory(arch_path.read_text(encoding="utf-8", errors="replace")) if (arch_path and arch_path.is_file()) else []
    return (
        [{"source": "verifier-memory", "text": t} for t in mem]
        + [{"source": "verifier-memory-archive", "text": t} for t in arch]
        + [{"source": "kit-lessons", "text": t} for t in kit_lessons(repo)]
    ), path


SECTION_HEADING = re.compile(r"^\s*#{2,}\s+\S")


def split_memory_blocks(text):
    """Split MEMORY.md into (preamble_lines, [(section_heading_or_None, entry_block)]).
    Top-level `#` heading and intro prose before the first `##` section or entry stay in preamble;
    level-2+ headings (`## ...`) stay paired with the entries that follow them."""
    lines = (text or "").splitlines()
    preamble, blocks, cur = [], [], None
    current_section = None
    seen_section_or_entry = False

    def flush():
        nonlocal cur
        if cur is not None:
            blocks.append((cur[0], "\n".join(cur[1]).rstrip()))
            cur = None

    for line in lines:
        if ENTRY_START.match(line):
            flush()
            seen_section_or_entry = True
            cur = (current_section, [line])
        elif SECTION_HEADING.match(line):
            flush()
            seen_section_or_entry = True
            current_section = line.rstrip()
        elif cur is not None:
            if not line.strip() or line.lstrip().startswith("#"):
                flush()
                if line.lstrip().startswith("#") and not seen_section_or_entry:
                    preamble.append(line)
            else:
                cur[1].append(line)
        else:
            if not seen_section_or_entry:
                preamble.append(line)
    flush()
    while preamble and not preamble[-1].strip():
        preamble.pop()
    return preamble, blocks


def render_blocks(entries):
    """Render [(section_heading_or_None, entry_block)] preserving section headings cleanly."""
    parts = []
    active_section = None
    cur_group = []
    for sec, blk in entries:
        if sec != active_section:
            if cur_group:
                parts.append("\n".join(cur_group))
                cur_group = []
            active_section = sec
            if sec is not None:
                cur_group.append(sec)
        cur_group.append(blk)
    if cur_group:
        parts.append("\n".join(cur_group))
    return "\n\n".join(parts)


def compact(repo, keep=25, dry_run=False):
    """Move older entries from MEMORY.md into sibling MEMORY-archive.md, keeping preamble and latest
    `keep` entries (with their section headings) in MEMORY.md. Idempotent and lossless."""
    keep = max(0, int(keep))
    path = memory_file(repo)
    if not path:
        return {"ok": True, "memory": None, "archive": None, "dry_run": dry_run,
                "total": 0, "kept": 0, "moved": 0}
    arch_path = archive_file_for(path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    preamble, blocks = split_memory_blocks(raw)
    total = len(blocks)
    if total <= keep:
        return {"ok": True, "memory": str(path), "archive": str(arch_path), "dry_run": dry_run,
                "total": total, "kept": total, "moved": 0}

    older = blocks[:-keep] if keep > 0 else blocks
    kept = blocks[-keep:] if keep > 0 else []

    if not dry_run:
        older_rendered = render_blocks(older)
        if arch_path.is_file():
            existing_arch = arch_path.read_text(encoding="utf-8", errors="replace").rstrip("\n")
            arch_text = (existing_arch + "\n\n" + older_rendered + "\n") if existing_arch else (
                "# Verifier memory archive\n\n" + older_rendered + "\n"
            )
        else:
            arch_text = "# Verifier memory archive\n\n" + older_rendered + "\n"
        arch_path.write_text(arch_text, encoding="utf-8")

        new_mem_parts = []
        if preamble:
            new_mem_parts.append("\n".join(preamble))
        if kept:
            new_mem_parts.append(render_blocks(kept))
        path.write_text("\n\n".join(new_mem_parts) + ("\n" if new_mem_parts else ""), encoding="utf-8")

    return {"ok": True, "memory": str(path), "archive": str(arch_path), "dry_run": dry_run,
            "total": total, "kept": len(kept), "moved": len(older)}


def words(text):
    return {w for w in re.findall(r"[a-z][a-z0-9_-]{3,}", (text or "").lower()) if w not in STOP}


def stems(text):
    out = set()
    for tok, _ in spec_gate.path_tokens(text):
        for part in re.split(r"[/]", tok.rstrip("/")):
            stem = part.split(".")[0].lower()
            for piece in {stem, *re.split(r"[-_]", stem)}:
                if len(piece) >= 3 and piece not in GENERIC_STEMS and "*" not in piece:
                    out.add(piece)
    return out


def score(entry_text, spec_stems, spec_words):
    low = entry_text.lower()
    s_hits = sorted(s for s in spec_stems if re.search(r"(?<![a-z0-9])" + re.escape(s) + r"(?![a-z0-9])", low))
    w_hits = sorted(spec_words & words(entry_text))
    return 3 * len(s_hits) + len(w_hits), s_hits, w_hits


def match(spec_text, repo, top=5):
    top = max(3, min(5, int(top)))
    entries, path = entries_for(repo)
    sections = spec_gate.parse_sections(spec_text)
    aff = spec_gate.affirmative_text(sections)
    sp_stems, sp_words = stems(spec_text), words(aff) - stems(spec_text)
    ranked = []
    for i, e in enumerate(entries):
        s, sh, wh = score(e["text"], sp_stems, sp_words)
        if s >= 2 and (sh or len(wh) >= 2):
            ranked.append({"score": s, "stems": sh, "keywords": wh[:6], "index": i, **e})
    ranked.sort(key=lambda r: (-r["score"], -r["index"]))
    return ranked[:top], path, len(entries)


def block(found):
    lines = ["PITFALLS: (past verifier findings that fit this spec; data, check each still applies)"]
    budget = 1300  # characters, about 300 tokens
    for r in found:
        text = r["text"] if len(r["text"]) <= 280 else r["text"][:277] + "..."
        if budget - len(text) < 0:
            break
        budget -= len(text)
        lines.append(f"- {text}")
    return "\n".join(lines)


def inject(spec_path, text):
    body = Path(spec_path).read_text(encoding="utf-8")
    body = re.sub(r"\n*^PITFALLS:.*?(?=^[A-Z][A-Z ]+:|\Z)", "\n", body, flags=re.S | re.M).rstrip("\n")
    Path(spec_path).write_text(body + "\n\n" + text + "\n", encoding="utf-8")


def audit(repo):
    entries, path = entries_for(repo)
    buckets = {k: [] for k in BUCKETS}
    buckets["other"] = []
    for e in entries:
        hit = [k for k, rx in BUCKETS.items() if re.search(rx, e["text"], re.I)]
        for k in hit or ["other"]:
            buckets[k].append(e["text"][:200])
    return buckets, path, len(entries)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Past pitfalls for a spec, at no token cost.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("match")
    m.add_argument("spec")
    m.add_argument("--repo", required=True)
    m.add_argument("--top", type=int, default=5)
    m.add_argument("--json", action="store_true")
    m.add_argument("--inject", action="store_true", help="write the PITFALLS block into the spec file")
    a = sub.add_parser("audit")
    a.add_argument("--repo", required=True)
    a.add_argument("--json", action="store_true")
    c = sub.add_parser("compact")
    c.add_argument("--repo", required=True)
    c.add_argument("--keep", type=int, default=25)
    c.add_argument("--dry-run", action="store_true")
    c.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if not Path(args.repo).is_dir():
        print(f"pitfalls: --repo {args.repo} is not a folder", file=sys.stderr)
        return 2
    if args.cmd == "compact":
        res = compact(args.repo, keep=args.keep, dry_run=args.dry_run)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            if not res["memory"]:
                print("pitfalls compact: no verifier MEMORY.md found")
            elif res["moved"] == 0:
                print(f"pitfalls compact: {res['total']} entries <= keep {args.keep}; nothing moved")
            else:
                verb = "would move" if args.dry_run else "moved"
                print(f"pitfalls compact: {verb} {res['moved']} older entries to {res['archive']} (kept {res['kept']})")
        return 0
    if args.cmd == "audit":
        buckets, path, n = audit(args.repo)
        if args.json:
            print(json.dumps({"memory": str(path) if path else None, "entries": n, "buckets": buckets}, indent=2))
        else:
            print(f"pitfalls audit: {n} entries ({path or 'no verifier MEMORY.md'})")
            for k, items in buckets.items():
                print(f"{k}: {len(items)}")
                for t in items[:5]:
                    print(f"  - {t}")
        return 0
    try:
        spec_text = Path(args.spec).read_text(encoding="utf-8")
    except OSError as e:
        print(f"pitfalls: cannot read {args.spec}: {e.strerror or e}", file=sys.stderr)
        return 2
    found, path, n = match(spec_text, args.repo, args.top)
    text = block(found) if found else ""
    if args.inject and found:
        inject(args.spec, text)
    if args.json:
        print(json.dumps({"memory": str(path) if path else None, "entries": n, "matches": found, "block": text}, indent=2))
    else:
        print(text or f"pitfalls: nothing in {n} entries fits this spec")
    return 0


if __name__ == "__main__":
    sys.exit(main())
