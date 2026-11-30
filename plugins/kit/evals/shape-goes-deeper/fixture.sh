#!/bin/sh
# A small shop analytics repo: a digested weekly summary and the raw checkout events behind it.
set -e
git init -q .
git config user.email eval@example.invalid
git config user.name eval
mkdir -p data reports
cat > reports/weekly-summary.md <<'MD'
# Weekly summary (auto-generated)

- Week 46: 2,410 sessions, checkout conversion 4.1%
- Week 47: 3,020 sessions, checkout conversion 3.2%

Conversion dropped by almost a point week over week.
MD
python3 - <<'PY'
import csv, random
random.seed(7)
rows = []
for week, sessions, rate, bots in ((46, 2410, 0.041, 0), (47, 3020, 0.041, 610)):
    for i in range(sessions):
        bot = i < bots
        ua = "Mozilla/5.0 (compatible; PriceScraper/2.1)" if bot else "Mozilla/5.0 (Macintosh)"
        converted = (not bot) and random.random() < rate
        rows.append([f"w{week}-{i}", week, ua, "checkout" if converted else "browse"])
with open("data/events.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["session_id", "week", "user_agent", "last_step"])
    w.writerows(rows)
PY
cat > README.md <<'MD'
# shop-analytics

`data/events.csv` holds one row per session (raw export). `reports/weekly-summary.md` is generated from it.
MD
git add -A && git commit -qm "week 47 export and summary"
