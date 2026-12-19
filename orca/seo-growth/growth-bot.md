# Proposal: a "Growth" Orca bot that owns both sites, weekly

Status: the `growth` bot exists and runs weekly; this is the design it came from. Before it, each
site had its own automation that started a bare Claude session, which started the `seo-growth`
agent: two layers, no memory between weeks beyond the ledger, and the owner read two terminal
snapshots. A bot gives the work one owner and one conversation.

## What it is

- An Orca bot named **Growth** (`~/.orca/bots/growth/`, `SOUL.md` below), agent `claude`,
  model Opus for the weekly decision, the `seo-growth` agent for each site's run.
- One automation, Monday 07:17 Europe/Rome:
  `orca automations create --name "Growth weekly" --bot growth --trigger "17 7 * * 1"
  --timezone Europe/Rome --runs-in chat --prompt "<weekly brief>" --precheck "<both prechecks>"`.
  `--runs-in chat` keeps one running conversation, so next Monday it remembers what it said and
  what the owner answered.
- Precheck: `seo_growth_precheck.sh` for each site; the bot wakes when either says "run". The
  skipped sites' lines (decision, owner notes) go into the brief, so a quiet week costs nothing and
  a busy one costs one bot turn plus one `seo-growth` run per site with work.

## SOUL.md (draft)

> You are Growth. You own search growth for fiscometro.it and nettoswiss.ch. Each Monday you read
> both precheck reports, start the `seo-growth` agent for a site only when its precheck said "run"
> (one worktree per site from origin/main, SHIP pr), and post one message: per site, the PR opened
> or the reason for none, and the owner notes, merged and deduplicated across weeks (say a note
> once, then only when it changes). Every figure on a page comes from an official source; you never
> merge, deploy or edit an automation. Things only the owner can do (Bing Webmaster, Search
> Console, a calendar entry) are a short checklist, oldest first.

## Why a bot rather than two automations

- One weekly message for both sites instead of two snapshots; the owner answers in the same chat
  ("skip nettoswiss until January", "do the Bing step later") and the bot keeps it.
- Owner notes are remembered: today the same "Bing has no page indexed" would print every week.
- Cross-site lessons in one place: a title pattern that regressed on one site is not tried on the
  other without saying so.
- The ledger, thresholds, precheck and ship rules stay the same: the bot is orchestration only,
  with the scripts as the safety plumbing.

## Costs and risks

- A busy week costs about what two runs cost today (Opus, about $1-1.6 each) plus a short bot
  turn; a quiet week costs nothing.
- A long-lived chat grows: the bot compacts at the coordinator's threshold, keeping decisions.
- The Mac must be awake on Monday morning (as today).

## To try it

1. Merge the seo-growth precheck change and run `sh orca/install.sh`.
2. Create the bot and its SOUL.md, then the automation above with `--runs-in chat`.
3. Run it once by hand (`orca automations run <id>` bypasses the precheck) and compare its message
   with the two per-site automations' last outputs; keep the per-site ones paused meanwhile.
4. Ablation before keeping it: 3 weeks with the bot against the 3 weeks of per-site runs,
   judged on PRs merged, owner notes acted on, and cost.
