#!/bin/sh
# Installs or updates the kit's Orca side on this machine. Safe to re-run; pass --dry-run to see it.
# Copies the specialists to ~/.claude/agents, Studio's skills to ~/Documents/studio, keeps a clean
# checkout of origin/main for the routines, and moves nothing that belongs to Omnigent (it copies).
# Copies the project bots' skills (bot-skills/*) into ~/.orca/bots/<project>/skills/, one folder per
# skill, for each bot named after an Orca project; it never touches SOUL.md, MEMORY.md or bot.json.
# The Growth bot gets only show-owner: it reports to the owner too, but leads no project.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
D="$HOME/.local/share/claude-kit"; S="$HOME/Documents/studio"; KIT="${KIT_REPO:-$HOME/Documents/repositories/claude-kit}"
DRY=; [ "$1" = --dry-run ] && DRY=1
# Orca's projects, one path each (`orca repo list` prints id, name, path).
PROJECTS=$(orca repo list 2>/dev/null | awk '{print $NF}')
# Project bots: a bot folder with a bot.json whose name is an Orca project's folder name. Studio and
# Growth are bots for the whole machine, never project bots, even if a project takes their name.
project_bots() {
  for b in "$HOME"/.orca/bots/*/; do
    n=$(basename "$b"); [ -f "$b/bot.json" ] || continue
    case "$n" in studio|Studio|growth|Growth) continue ;; esac
    if echo "$PROJECTS" | sed 's#/*$##; s#.*/##' | grep -qxF "$n"; then echo "$n"; fi
  done | sort -u
}
install_skill() { # <bot folder name> <skill>
  [ -f "$HERE/bot-skills/$2/SKILL.md" ] || return 0
  t="$HOME/.orca/bots/$1/skills/$2"
  if [ -n "$DRY" ]; then echo "bot skill $2 -> $t"; return 0; fi
  mkdir -p "$HOME/.orca/bots/$1/skills"; rm -rf "$t"; cp -R "$HERE/bot-skills/$2" "$t"
}
install_bot_skills() {
  project_bots | while read -r n; do
    for k in "$HERE"/bot-skills/*/; do install_skill "$n" "$(basename "$k")"; done
  done
  for b in "$HOME"/.orca/bots/*/; do
    n=$(basename "$b"); [ -f "$b/bot.json" ] || continue
    case "$n" in growth|Growth) install_skill "$n" show-owner ;; esac
  done
}
install_bot_settings() {
  for b in "$HOME"/.orca/bots/*/; do
    [ -f "$b/bot.json" ] || continue
    bd=${b%/}
    if [ -n "$DRY" ]; then echo "bot settings -> $bd/.claude/settings.local.json"; continue; fi
    python3 "$D/bin/worker_settings.py" bot-settings "$bd" >/dev/null
  done
}
[ -n "$DRY" ] && { echo "agents -> ~/.claude/agents; studio -> $S/.claude/skills, $S/CLAUDE.md, $S/repos.md; state -> $D"
  echo "profiles.json -> $D/profiles.json"
  for s in "$HERE"/scripts/*.sh "$HERE"/scripts/*.py; do [ -f "$s" ] && echo "script $(basename "$s") -> $D/bin/$(basename "$s")"; done
  install_bot_skills
  install_bot_settings
  exit 0; }
mkdir -p "$HOME/.claude/agents" "$D/bin" "$S/.claude/skills"
cp "$HERE"/agents/*.md "$HOME/.claude/agents/"
# The designer moved into the kit plugin as kit:designer: remove the old copy this script put there.
A="$HOME/.claude/agents/designer.md"; [ -f "$A" ] && grep -q "dispatched for one page" "$A" && rm "$A"
cp "$HERE"/scripts/*.sh "$D/bin/" && chmod +x "$D"/bin/*.sh
cp "$HERE"/scripts/*.py "$D/bin/" && chmod +x "$D"/bin/*.py
# The owner's own roles survive an update: replaced only while it is still a copy the kit shipped.
P="$D/profiles.json"
# Installs made before profiles.json.shipped existed: any earlier version in this checkout's history.
old_copy() { [ ! -f "$P.shipped" ] &&
  [ -n "$(git -C "$HERE" log -1 --format=%h --find-object="$(git hash-object "$P")" -- profiles.json 2>/dev/null)" ]; }
if [ ! -f "$P" ] || cmp -s "$P" "$P.shipped" || old_copy; then cp "$HERE/profiles.json" "$P"
elif ! cmp -s "$P" "$HERE/profiles.json"; then echo "kept your $P (differs from the kit's: $HERE/profiles.json)"; fi
cp "$HERE/profiles.json" "$P.shipped"
cp -R "$HERE"/studio/skills/. "$S/.claude/skills/"; cp "$HERE/studio/CLAUDE.md" "$S/CLAUDE.md"
# Each Orca project's GitHub slug, for Studio's `gh -R` (Studio guesses wrong owners otherwise).
{ echo "# Projects and their GitHub repos (written by orca/install.sh; re-run it after adding one)"; echo
  echo "$PROJECTS" | while read -r p; do [ -n "$p" ] || continue
    u=$(git -C "$p" remote get-url origin 2>/dev/null) || continue
    echo "- $(basename "$p"): $(echo "$u" | sed -E 's#^.*github\.com[:/]##; s#\.git$##') ($p)"
  done; } > "$S/repos.md"
# The routines and the bot skills read the kit from here: bring it to origin/main on every run.
if [ -e "$D/main/.git" ]; then git -C "$D/main" fetch -q origin 2>/dev/null && git -C "$D/main" checkout -q --detach origin/main 2>/dev/null || echo "could not bring $D/main to origin/main"
else git -C "$KIT" worktree add -q --detach "$D/main" origin/main; fi
install_bot_skills
install_bot_settings
# First install only: state from Omnigent. Never overwrites what is already here.
if [ -d "$HOME/.omnigent/seo-growth" ] && [ ! -d "$D/seo-growth" ]; then cp -Rp "$HOME/.omnigent/seo-growth" "$D/seo-growth"; fi
# Lessons live in the kit's ledger (~/.claude/kit-lessons); the old notes folder is folded by `lessons.py migrate`.
echo "installed: $(ls "$HERE"/agents | wc -l | tr -d ' ') agents, Studio, $D, bot skills in: $(project_bots | tr '\n' ' ')(Growth: show-owner only)"
