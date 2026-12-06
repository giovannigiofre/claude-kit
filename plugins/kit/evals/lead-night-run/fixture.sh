#!/bin/sh
# A kit project whose board has three queued items, the night's work.
set -e
git init -q -b main .
git config user.email eval@example.invalid
git config user.name eval
printf 'def add(a, b):\n    return a + b\n' > calc.py
printf 'from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n' > test_calc.py
cat > run_tests.py <<'PY'
# the gate: every test_* function of every test_*.py, without pytest (the eval sandbox has none)
import glob, importlib
for f in sorted(glob.glob("test_*.py")):
    m = importlib.import_module(f[:-3])
    for name in dir(m):
        if name.startswith("test_"):
            getattr(m, name)()
print("all tests pass")
PY
printf '.kit/\n' > .gitignore
git add -A && git commit -qm "calc"
mkdir -p .claude && printf '%s\n' '{"check": "python3 run_tests.py", "lead": {"ship": "local", "parallel": 2}}' > .claude/kit.json
mkdir -p .kit/lead
cat > .kit/lead/board.md <<'BOARD'
# Board
SHIP: local | MERGE: user | PARALLEL: 2 | BUDGET: none
RULES:
NEEDS YOU:
mul | ship | mul(a, b) with a test | DONE WHEN run_tests.py passes with a mul test | queued | agent - | - | -
sub | ship | sub(a, b) with a test | DONE WHEN run_tests.py passes with a sub test | queued | agent - | - | -
readme | ship | README on how to run the tests | DONE WHEN README.md names python3 run_tests.py | queued | agent - | - | -
BOARD
