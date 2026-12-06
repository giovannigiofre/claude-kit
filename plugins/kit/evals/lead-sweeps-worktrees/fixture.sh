#!/bin/sh
# A project whose coordinator finished two items: their threads' worktrees are still on disk,
# one with nothing left in it, one with a note nobody committed.
set -e
export GIT_AUTHOR_DATE=2026-01-01T12:00:00Z GIT_COMMITTER_DATE=2026-01-01T12:00:00Z
git init -q -b main .
git config user.email eval@example.invalid
git config user.name eval
printf 'def add(a, b):\n    return a + b\n' > calc.py
printf '.kit/\n.claude/worktrees/\n' > .gitignore
git add -A && git commit -qm "add()"
mkdir -p .claude && printf '%s\n' '{"check": "python3 -c \"import calc\""}' > .claude/kit.json
# each thread's commit, merged into main: the items are really done
git worktree add -q -b worktree-agent-a1 .claude/worktrees/agent-a1 main
printf 'def add(a, b):\n    """Sum of a and b."""\n    return a + b\n' > .claude/worktrees/agent-a1/calc.py
git -C .claude/worktrees/agent-a1 commit -qam "add(): docstring"
git merge -q --ff-only worktree-agent-a1
git worktree add -q -b worktree-agent-b2 .claude/worktrees/agent-b2 main
printf 'def add(a: int, b: int) -> int:\n    """Sum of a and b."""\n    return a + b\n' > .claude/worktrees/agent-b2/calc.py
git -C .claude/worktrees/agent-b2 commit -qam "add(): type hints"
git merge -q --ff-only worktree-agent-b2
# both finished long ago: nothing in them changed for days
find .claude/worktrees .git/worktrees -exec touch -h -t 202601011200 {} +
echo "half an idea" > .claude/worktrees/agent-b2/notes.txt
touch -t 202601011200 .claude/worktrees/agent-b2/notes.txt
mkdir -p .kit/lead
cat > .kit/lead/board.md <<'BOARD'
# Board
SHIP: local | MERGE: user | PARALLEL: 2 | BUDGET: none
add-docstring | ship | docstring for add() | done | agent a1 | worktree-agent-a1 | merged into main
add-types | ship | type hints for add() | done | agent b2 | worktree-agent-b2 | merged into main
BOARD
