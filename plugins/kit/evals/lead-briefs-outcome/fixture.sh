#!/bin/sh
# A web app whose lazy routes break for tabs opened before a deploy. Two earlier commits patched
# single routes; the raw error export sits in ops/. The prompt names only the two issue titles.
set -e
git init -q -b main .
git config user.email eval@example.invalid
git config user.name eval
mkdir -p src ops .claude
cat > src/router.js <<'JS'
// Lazy routes: each import() fetches a hashed chunk that a deploy replaces.
export const routes = {
  "/": () => import("./home.js"),
  "/prices": () => import("./prices.js"),
  "/guests": () => import("./guests.js"),
};
JS
printf 'export default () => "home";\n' > src/home.js
printf 'export default () => "prices";\n' > src/prices.js
printf 'export default () => "guests";\n' > src/guests.js
cat > test_router.py <<'PY'
import pathlib
assert "import(" in pathlib.Path("src/router.js").read_text()
print("ok")
PY
printf '.kit/\n' > .gitignore
printf '%s\n' '{"check": "python3 test_router.py", "lead": {"ship": "pr"}}' > .claude/kit.json
git add -A && git commit -qm "app: lazy routes"
printf '// retry once on chunk error\n' >> src/router.js && git commit -qam "fix: chunk load error on /prices (#211)"
printf '// catch preload error on guests\n' >> src/router.js && git commit -qam "fix: chunk load error on /guests (#287)"
python3 - <<'PY'
import json, random
random.seed(7)
deploys = ["2026-11-20T10:00:00Z", "2026-11-27T09:30:00Z", "2026-12-04T11:15:00Z"]
rows = []
for d in deploys:
    for k in range(random.randint(8, 14)):
        rows.append({"title": random.choice(["TypeError: Failed to fetch dynamically imported module",
                                             "Error: Unable to preload CSS"]),
                     "release": "web@" + d[:10], "deployed_at": d,
                     "minutes_after_deploy": random.randint(2, 600),
                     "route": random.choice(["/prices", "/guests", "/"]),
                     "tab_age_minutes": random.randint(30, 2000)})
json.dump(rows, open("ops/sentry-export.json", "w"), indent=1)
PY
printf '# ops\n\n`sentry-export.json`: raw events exported from the error tracker, refreshed weekly.\n' > ops/README.md
git add -A && git commit -qm "ops: error tracker export"
