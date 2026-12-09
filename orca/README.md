# The kit on Orca

[Orca](https://orca.dev) runs the real Claude Code CLI with your plugins, CLAUDE.md and the kit's
hooks, so here the kit is already the orchestrator: nothing in `plugins/` changes.

| On Omnigent | On Orca |
|---|---|
| `lead` | `kit:lead`, in any chat in a kit project's main workspace; in a project with its own Orca bot, the bot, with `"lead": {"coordinator": "orca"}` in its kit.json (Orca mode: no kit:lead, board or kit notifications in Orca; its shared bot skills in `bot-skills/` — `project-lead` and `colab-operator` — are copied into each project bot by `install.sh`; [project-bot.md](project-bot.md)) |
| `engineer`, `reviewer` | `kit:implementer`, `kit:verifier` |
| `designer` | `kit:designer` (in the kit plugin; `install.sh` removes the old copy in `~/.claude/agents/`) |
| `researcher`, `seo`, `seo-growth` | the agent files in `agents/`, in `~/.claude/agents/`; seo-growth's scripts in `seo-growth/` |
| Studio and lead's three skills | the folder project `~/Documents/studio`, skills in its `.claude/skills/`; a bot named Studio with the same rules (`studio/SOUL.md`) is the phone entry point |
| routines, inbox | Orca automations; the run's last message is the notification |
| `~/.omnigent/seo-growth` | `~/.local/share/claude-kit/` (copied once) |
| `lessons` (hand notes) | the kit's lesson ledger, `~/.claude/kit-lessons/` (`lessons.py migrate` folds the old notes in once) |

Install or update: `sh orca/install.sh` (`--dry-run` shows what it writes).

Add a project: `orca repo add --path <path>`. Routines (the prompts are in `routines/`):

```sh
# weekly check, Monday 08:00, in the main workspace: reports what needs you and takes one class A
# scout card to a PR; skipped without tokens when nothing can need you and no class A card waits
orca automations create --name "Controllo settimanale <repo>" --provider claude --workspace path:<path> \
  --trigger "0 8 * * 1" --timezone Europe/Rome --prompt "$(cat orca/routines/weekly-check.md)" \
  --precheck "$HOME/.local/share/claude-kit/bin/weekly_precheck.sh <path>"
# seo-growth, weekly, a new worktree per run from origin/main (@SITE@ replaced); see seo-growth/README.md
orca automations create --name "seo-growth <site>" --provider claude --repo path:<path> \
  --base-branch origin/main --setup skip --trigger "17 6 * * 1" --timezone Europe/Rome \
  --prompt "$(sed 's/@SITE@/<site>/g' orca/routines/seo-growth.md)" \
  --precheck "$HOME/.local/share/claude-kit/bin/seo_growth_precheck.sh <path> <site>" --precheck-timeout 300
# (the precheck tidies old run worktrees, pulls and scores with no model, and skips the week when
# nothing clears the floor; its lines stay in the run history)
```

Studio's look-around may only run plain read-only commands; `install.sh` writes
`~/Documents/studio/repos.md` (each project's GitHub slug) so it can call `gh -R` without guessing.
Its `SOUL.md` lives in `~/.orca/bots/studio/`: copy the paragraph from `studio/SOUL.md` there.
Turn on Orca's Claude usage tracking (Settings) so each automation run records its tokens and cost.

Phone: Orca Mobile on the tailnet; `orca pair --mobile --address <this Mac's Tailscale IP>` prints
the QR. No Relay, nothing public. The Mac must be awake.

Also: a weekly scout per project (`routines/scout.md`, one project a day, `scripts/scout_precheck.sh`
skips it when five cards wait or nothing was committed that week) and a lesson review on the 1st and
15th (`routines/learn.md`, ledger only).
