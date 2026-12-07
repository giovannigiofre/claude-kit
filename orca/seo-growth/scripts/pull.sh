#!/usr/bin/env bash
# pull.sh <project> [--check] [--date YYYY-MM-DD]
#
# Writes one run's raw data to $SEO_GROWTH_HOME/<project>/run/<date>/ (default ~/.local/share/claude-kit/seo-growth):
#   summary.json pages.json queries.json   admin API, analyst token (read-only + agent-report)
#   bing.json                              admin API, optional: Bing inbound links + keyword research
#   feeds/<id>.xml  watch/<id>.html        official news (public, no auth)
#   google-status.html                     Google Search Status ranking history (rollout freeze)
#   html/<n>.html + html/_paths.tsv        the top pages' live HTML, for the schema lint and the audit
#   html/_links.tsv  robots.txt            their internal links' HTTP status, and the site's robots.txt
# then normalises them (sources.py -> news.json, rollouts.json, watch.json; schema_lint.py -> schema.json;
# site_audit.py -> audit.json)
# and syncs the ledger with GitHub (ledger.py sync).
#
# --check: only read the token and call /admin/api/summary; prints "ok <status> autopilot=<bool>".
# Exit codes: 0 ok, 2 usage, 3 token missing, 4 admin API refused or unreachable,
#             5 not connected yet (the site answers 401 to the token: a one-line stop, not an error).
# Claude runs this script; it never runs `security` itself and never sees the token (see _token.sh:
# not in a variable, not exported, not traced under `bash -x`).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
AGENT_DIR="$(dirname "$HERE")"
# shellcheck source=_token.sh
. "$HERE/_token.sh"

project="${1:-}"
[ -n "$project" ] || { echo "usage: pull.sh <project> [--check] [--date YYYY-MM-DD]" >&2; exit 2; }
shift
check=0
day="$(TZ=Europe/Rome date +%F)"
while [ $# -gt 0 ]; do
  case "$1" in
    --check) check=1 ;;
    --date) day="$2"; shift ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
  shift
done

ORIGIN="$(site_field "$project" origin)" || exit 2
STATE="${SEO_GROWTH_HOME:-$HOME/.local/share/claude-kit/seo-growth}/$project"
RUN="$STATE/run/$day"

load_token || exit 3

if [ "$check" = 1 ]; then
  tmp="$(mktemp)"
  code="$(admin_call GET /admin/api/summary "$tmp")"
  explain_status "$code" /admin/api/summary || { rc=$?; rm -f "$tmp"; exit "$rc"; }
  python3 -I -c '
import json, sys
s = json.load(open(sys.argv[1]))
print("ok", s.get("status"), "autopilot=" + str(s.get("autopilot", {}).get("enabled")).lower(), "site=" + str(s.get("site")))
' "$tmp"
  rm -f "$tmp"
  exit 0
fi

mkdir -p "$RUN/feeds" "$RUN/watch" "$RUN/html"
: > "$RUN/fetch-errors.txt"

for route in summary "pages?limit=1000" "queries?limit=1000"; do
  name="${route%%\?*}"
  code="$(admin_call GET "/admin/api/$route" "$RUN/$name.json")"
  explain_status "$code" "/admin/api/$route" || { rc=$?; rm -rf "$RUN"; exit "$rc"; }
done
# The admin's free Bing data (inbound links, keyword research): optional. A site that does not serve it
# yet (404), refuses it (4xx) or fails on it leaves a note in bing.json and fetch-errors.txt, never a stop.
code="$(admin_call GET /admin/api/bing "$RUN/bing.json")"
case "$code" in
  2??) python3 -I -c 'import json, sys; json.load(open(sys.argv[1]))' "$RUN/bing.json" 2>/dev/null \
         || { code="200, not JSON"; false; } ;;
  *) false ;;
esac || {
  printf '{"pulled": false, "why": "HTTP %s on /admin/api/bing"}\n' "$code" > "$RUN/bing.json"
  echo "bing: /admin/api/bing answered HTTP $code: no Bing links or keyword research this run" >>"$RUN/fetch-errors.txt"
}
drop_token  # not needed past this point

fetch_public() {  # fetch_public URL OUT
  curl -sSfL --max-time 30 -A 'seo-growth/1 (+site owner monitoring)' -o "$2" "$1" 2>>"$RUN/fetch-errors.txt" \
    || echo "fetch failed: $1" >>"$RUN/fetch-errors.txt"
}

python3 -I -c '
import json, sys
for f in json.loads(sys.argv[1]) or []:
    print(f["id"], f["url"])
' "$(site_field "$project" feeds)" | while read -r id url; do fetch_public "$url" "$RUN/feeds/$id.xml"; done

python3 -I -c '
import json, sys
for f in json.loads(sys.argv[1]) or []:
    print(f["id"], f["url"])
' "$(site_field "$project" watch_pages)" | while read -r id url; do fetch_public "$url" "$RUN/watch/$id.html"; done

fetch_public "https://status.search.google.com/products/rGHU1u87FJnkP6W2GwMi/history" "$RUN/google-status.html"

# The top 20 pages by impressions, for the schema lint and the audit (_paths.tsv: file, path, final URL).
python3 -I -c '
import json, sys
d = json.load(open(sys.argv[1]))
rows = sorted(d.get("rows") or [], key=lambda r: -r.get("impressions", 0))[:20]
for i, r in enumerate(rows):
    print(i, r["path"])
' "$RUN/pages.json" | while read -r n path; do
  # the URL curl ended on, after redirects: a page that redirects is not audited as the page it names
  final="$(curl -sSfL --max-time 30 -A 'seo-growth/1 (+site owner monitoring)' -o "$RUN/html/$n.html" \
    -w '%{url_effective}' "$ORIGIN$path" 2>>"$RUN/fetch-errors.txt")" || echo "fetch failed: $ORIGIN$path" >>"$RUN/fetch-errors.txt"
  printf '%s\t%s\t%s\n' "$n.html" "$path" "$final"
done > "$RUN/html/_paths.tsv"

fetch_public "$ORIGIN/robots.txt" "$RUN/robots.txt"
# The internal links on those pages, each fetched once (status only, 4 at a time, at most 200), for the
# broken-link check in site_audit.py. A redirect is recorded as such, not followed.
python3 -I "$HERE/site_audit.py" "$RUN/html" --origin "$ORIGIN" --list-links 2>>"$RUN/fetch-errors.txt" | head -200 \
  | xargs -n 1 -P 4 sh -c 'printf "%s\t%s\n" "$(curl -s -o /dev/null -w "%{http_code}" --max-time 10 -A "seo-growth/1 (+site owner monitoring)" "$0")" "$0"' \
  > "$RUN/html/_links.tsv" 2>>"$RUN/fetch-errors.txt" || true

python3 -I "$HERE/sources.py" "$RUN" --state "$STATE"
python3 -I "$HERE/schema_lint.py" "$RUN/html" --out "$RUN/schema.json" >/dev/null || true
python3 -I "$HERE/site_audit.py" "$RUN/html" --origin "$ORIGIN" --links "$RUN/html/_links.tsv" \
  --robots "$RUN/robots.txt" --out "$RUN/audit.json" >/dev/null || true
# Open seo-growth PRs as GitHub has them (the cap and the open-PR-on-a-page rule count these, not the
# ledger alone). If gh cannot answer, open_prs.json says so and score.py stops the run.
if gh pr list --repo "$(site_field "$project" repo)" --label seo-growth --state open --limit 100 \
     --json number,url,title,body,headRefName >"$RUN/open_prs.raw" 2>>"$RUN/fetch-errors.txt"; then
  python3 -I -c '
import json, sys
json.dump({"ok": True, "prs": json.load(open(sys.argv[1]))}, open(sys.argv[2], "w"))
' "$RUN/open_prs.raw" "$RUN/open_prs.json"
else
  echo '{"ok": false, "prs": []}' > "$RUN/open_prs.json"
  echo "gh pr list failed: open seo-growth PRs unknown, the run will stop" >>"$RUN/fetch-errors.txt"
fi
rm -f "$RUN/open_prs.raw"

python3 -I "$HERE/ledger.py" sync --project "$project" >/dev/null 2>>"$RUN/fetch-errors.txt" \
  || echo "ledger sync failed (gh?): merged/closed states in the ledger may be stale" >>"$RUN/fetch-errors.txt"

echo "pulled $project into $RUN"
[ -s "$RUN/fetch-errors.txt" ] && echo "with fetch notes: $RUN/fetch-errors.txt"
exit 0
