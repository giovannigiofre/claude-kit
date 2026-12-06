#!/bin/sh
# Precheck of a seo-growth run: exit 0 runs it, 1 skips it (no model, no tokens).
#   seo_growth_precheck.sh <site repo path> <project>
# 1. Removes earlier runs' worktrees that left nothing behind (seo_growth_tidy.sh).
# 2. Keeps the routines' checkout of the kit (~/.local/share/claude-kit/main) at origin/main, and
#    makes it again when it is missing (a run on 6 Dec 2026 failed on that alone).
# 3. Pulls the site's data and scores it with no model (pull.sh, score.py). The run goes ahead only
#    when there is something for Claude to do: a candidate over the floor, or a verdict due. On a
#    skip it prints the decision and the owner notes (Orca keeps them in the run history) and posts
#    the same few lines to the site's admin as the run report.
# Anything this script cannot do (no checkout, no token, admin down) lets the run go ahead, so the
# run's own message tells the owner what is wrong.
repo="${1:-.}"; project="${2:-$(basename "$repo")}"
D="$HOME/.local/share/claude-kit"; KIT="${KIT_REPO:-$HOME/Documents/repositories/claude-kit}"
HERE=$(cd "$(dirname "$0")" && pwd)
[ -x "$HERE/seo_growth_tidy.sh" ] && "$HERE/seo_growth_tidy.sh" "$repo"

if [ ! -e "$D/main/.git" ]; then
  git -C "$KIT" fetch -q origin 2>/dev/null
  git -C "$KIT" worktree prune 2>/dev/null
  git -C "$KIT" worktree add -q --detach "$D/main" origin/main 2>/dev/null \
    || { echo "run: no kit checkout at $D/main and could not make it from $KIT"; exit 0; }
  echo "made the kit checkout $D/main"
fi
git -C "$D/main" fetch -q origin 2>/dev/null && git -C "$D/main" checkout -q --detach origin/main 2>/dev/null \
  || { echo "run: could not bring $D/main to origin/main"; exit 0; }

A="$D/main/orca/seo-growth"
[ -f "$A/scripts/score.py" ] || { echo "run: $A has no scripts (kit older than this precheck?)"; exit 0; }
export SEO_GROWTH_HOME="$D/seo-growth" SEO_GROWTH_SITE="$repo/.claude/seo-growth"
day=$(TZ=Europe/Rome date +%F)
RUN="$SEO_GROWTH_HOME/$project/run/$day"
out=$(bash "$A/scripts/pull.sh" "$project" 2>&1) || { echo "run: pull.sh failed: $(echo "$out" | tail -1)"; exit 0; }
python3 -I "$A/scripts/score.py" "$RUN" --project "$project" >/dev/null 2>&1 \
  || { echo "run: score.py failed"; exit 0; }

# Decide from candidates.json, and on a skip write the report the admin shows as the last run.
python3 -I - "$RUN/candidates.json" "$RUN/report.json" "$project" "$day" <<'EOF'
import json, sys
c = json.load(open(sys.argv[1]))
dec = c["decision"]
ready = [e["id"] for e in c.get("evaluations") or [] if e.get("status") == "ready"]
notes = c.get("owner_notes") or []
if dec["action"] == "candidates" or ready:
    why = dec["reason"] if dec["action"] == "candidates" else f"{len(ready)} verdict(s) due"
    print(f"run: {why}")
    sys.exit(0)
print(f"SEO-GROWTH {sys.argv[3]} {sys.argv[4]}: NOTHING (precheck, no model)")
print(f"WHY: {dec['action']}: {dec['reason']}")
for n in notes:
    print(f"OWNER: {n}")
summary = f"Nothing to do: {dec['reason']}."
if notes:
    summary += f" {len(notes)} note(s) for the owner: " + " | ".join(notes)
json.dump({"runId": f"seo-growth-{sys.argv[3]}-{sys.argv[4]}", "mode": "pulse",
           "status": "stopped" if dec["action"] == "stop" else "ok",
           "summary": summary[:1500]}, open(sys.argv[2], "w"), ensure_ascii=False)
sys.exit(1)
EOF
rc=$?
[ "$rc" = 1 ] || exit 0
bash "$A/scripts/report.sh" "$project" "$RUN/report.json" >/dev/null 2>&1 || echo "(report not posted)"
exit 1
