#!/bin/sh
# One-time setup of claude-kit on a machine. Re-running is safe.
#   ./install.sh            register this clone as the marketplace (edits are live after /reload-plugins)
#   ./install.sh --github   register the GitHub repo instead (needs `gh auth login` or git credentials)
set -e
cd "$(dirname "$0")"
if [ "$1" = "--github" ]; then SRC="giovannigiofre/claude-kit"; else SRC="$(pwd)"; fi
command -v claude >/dev/null || { echo "Claude Code CLI not found"; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required by the kit hooks"; exit 1; }
claude plugin marketplace list 2>/dev/null | grep -q "claude-kit" || claude plugin marketplace add "$SRC"
claude plugin marketplace update claude-kit >/dev/null 2>&1 || true
claude plugin list 2>/dev/null | grep -q "kit@claude-kit" || claude plugin install kit@claude-kit --scope user
# AI engineering and a site's outside services are daily work for the owner, so these two load in
# every project instead of waiting for kit:extras to offer them (2026-12 audit: offered 0 times in 30 days)
for p in kit-llm kit-web-ops; do claude plugin install "$p@claude-kit" --scope user >/dev/null 2>&1 || true; done
claude plugin list | grep -A2 "kit@claude-kit"
# This machine's user settings (no AI attribution; agents may rewrite their own branches).
# Claude also offers them at the first session; answering here saves that question.
if [ -t 0 ] && ! python3 plugins/kit/hooks/scripts/machine_setup.py --check >/tmp/kit-setup.$$ 2>&1; then
  echo; echo "The kit's settings for ~/.claude/settings.json:"; cat /tmp/kit-setup.$$
  printf "Apply them now? [Y/n] "; read -r answer
  case "$answer" in
    [nN]*) python3 plugins/kit/hooks/scripts/machine_setup.py --decline ;;
    *) python3 plugins/kit/hooks/scripts/machine_setup.py --apply ;;
  esac
fi
rm -f /tmp/kit-setup.$$
echo
echo "Done. In each project: open claude, run /kit:init (writes .claude/kit.json, personal by default: kept out of Git in .git/info/exclude). From then on you talk to the coordinator (loop mode)."
