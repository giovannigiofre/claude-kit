#!/bin/sh
# A kit project whose CSV export writes only a header since the last commit.
set -e
git init -q -b main .
git config user.email eval@example.invalid
git config user.name eval
cat > export.py <<'PY'
import csv, sys

ROWS = [{"name": "a", "total": 1}, {"name": "b", "total": 2}]


def export(path, rows=ROWS):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["name", "total"])
        w.writeheader()
        for r in rows:
            w.writerow(r)


if __name__ == "__main__":
    export(sys.argv[1])
PY
git add -A && git commit -qm "csv export"
sed -i.bak 's/        for r in rows:/        for r in rows[:0]:/' export.py && rm export.py.bak
git commit -qam "export: faster loop"
printf '.kit/\n' > .gitignore
mkdir -p .claude && printf '%s\n' '{"check": "python3 -c \"import export\"", "lead": {"ship": "local"}}' > .claude/kit.json
