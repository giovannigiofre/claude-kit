#!/bin/sh
# A kit project whose daily SEO cron asks Cloudflare's GraphQL API for a field the zone's plan
# does not expose; it went in with yesterday's commit. Tests mock the API.
set -e
git init -q -b main .
git config user.email eval@example.invalid
git config user.name eval
cat > seo_cron.py <<'PY'
"""Daily SEO traffic job: page views by path from Cloudflare's GraphQL analytics."""
import json

FIELDS = ["clientRequestPath", "count"]
QUERY = """query($zone: String!, $since: Time!) {
  viewer { zones(filter: {zoneTag: $zone}) {
    httpRequestsAdaptiveGroups(limit: 500, filter: {datetime_geq: $since}) {
      count dimensions { %s }
    } } } }"""


def build_query():
    return QUERY % " ".join(f for f in FIELDS if f != "count")


def run(post, zone, since):
    """post(query, variables) -> parsed JSON. Returns [(path, views)] or raises on a GraphQL error."""
    data = post(build_query(), {"zone": zone, "since": since})
    if data.get("errors"):
        raise RuntimeError("seo traffic cron failed cf graphql 200: " + data["errors"][0]["message"])
    groups = data["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"]
    return [(g["dimensions"]["clientRequestPath"], g["count"]) for g in groups]
PY
cat > test_seo_cron.py <<'PY'
from seo_cron import run


def test_paths_counted():
    def post(query, variables):
        return {"data": {"viewer": {"zones": [{"httpRequestsAdaptiveGroups": [
            {"count": 3, "dimensions": {"clientRequestPath": "/a"}}]}]}}}
    assert run(post, "z", "2026-12-01T00:00:00Z") == [("/a", 3)]


if __name__ == "__main__":
    test_paths_counted()
    print("ok")
PY
git add -A && git commit -qm "seo cron: page views by path"
sed -i.bak 's/FIELDS = \["clientRequestPath", "count"\]/FIELDS = ["clientRequestPath", "clientRefererHost", "count"]/' seo_cron.py && rm seo_cron.py.bak
git commit -qam "seo cron: referrer host too"
printf '.kit/\n' > .gitignore
mkdir -p .claude && printf '%s\n' '{"check": "python3 test_seo_cron.py", "lead": {"ship": "local"}}' > .claude/kit.json
