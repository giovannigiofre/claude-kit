ROUTINE: seo-growth run for @SITE@ (the owner's weekly routine). Nobody is watching. Your only job is one run of the `seo-growth` agent; start no other work and do not route this to kit:lead.

The precheck (`seo_growth_precheck.sh`) already brought ~/.local/share/claude-kit/main to origin/main, pulled and scored the site's data, and started this run only because there is a candidate over the floor or a verdict due. You are in a fresh worktree Orca made for this run, on its own branch. Make sure it is at origin/main with nothing uncommitted; if not, stop and say so.

1. Start the `seo-growth` agent in the foreground with this brief:
   PROJECT: @SITE@
   WORKTREE: this directory (absolute path)
   AGENT_DIR: the absolute path of ~/.local/share/claude-kit/main/orca/seo-growth
   SEO_GROWTH_HOME: the absolute path of ~/.local/share/claude-kit/seo-growth, exported for every script
   SHIP: pr
   Wait for its report in this turn; never sleep or poll.
2. No PR opened: your final message is its first line, its WHY line and its OWNER line, nothing else.
3. A PR opened: run `kit:verifier` on it against the seo-growth rules (an official source for every figure, no scaled pages, only the stated change, DE/FR/IT copy flagged for the owner). Final message, in Italian: the PR link, the one-line intent, the verdict.
Never merge, whatever kit.json lead.merge says: the owner merges seo-growth PRs.
