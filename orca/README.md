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
skips it when five cards wait or nothing was committed that week), a living-doc drift audit
(`routines/drift-audit.md`, gated at 0 tokens by `scripts/drift_precheck.py`), and a lesson review
on the 1st and 15th (`routines/learn.md`, ledger only).

## Spec-first workflow scripts and role profiles

`install.sh` copies `orca/profiles.json` to `~/.local/share/claude-kit/profiles.json` and every
`orca/scripts/*.py` to `~/.local/share/claude-kit/bin/`:

- `profiles.py` + `profiles.json`: resolves `--agent`, `--model`, `--effort` for the 5 role slots
  (`coder_default`, `coder_heavy`, `goldfish_critic`, `goldfish_lead`, `verifier`) across 3 presets
  (`claude-default`, `neon-verifier`, `all-gemini`) plus per-repo overrides in `kit.json` (`orca.profile`,
  `orca.models`). Antigravity slots always use Gemini 4 Neon (`gemini-4-neon-medium`); configuring
  third-party `claude-*` or `gpt-*` models on `antigravity`/`agy` is rejected loudly.
- `spec_gate.py`: zero-token pre-code spec gate (reuses `items.py brief_problems()`, grounds repo
  paths and `origin/<branch>` refs, classifies Traffic-Light tier `GREEN`/`YELLOW`/`RED`).
- `pitfalls.py`: zero-token progressive-disclosure matcher (`match`, searching both `MEMORY.md` and
  `MEMORY-archive.md`), bucketed auditor (`audit`), and lossless `compact` to archive older
  `kit-verifier/MEMORY.md` entries into `MEMORY-archive.md`.
- `worker_settings.py`: `apply` writes lean `.claude/settings.local.json` (disabling unused
  `claude.ai` connectors and non-core plugins while keeping `kit@claude-kit`, honoring `kit.json`
  `keep_connectors`/`keep_plugins`, and adding `.claude/settings.local.json` to `info/exclude`) for
  worker worktrees only; `bot-settings` (alias `bot-autocompact`) sets `promptCacheTtl: "1h"`
  on Orca bots and removes the kit's old `autoCompactWindow: 150000` (Claude Code's own window
  applies), without touching their connectors or plugins.
- `worker_launch.py`: single-command worker launcher that resolves `profiles.py`, applies
  `worker_settings.py apply` before Turn 1, always passes explicit `--model`, normalizes `agy` ->
  `antigravity`, and omits `--effort` for Antigravity.
- `claude_under_90_precheck.sh`: zero-token automation precheck using `night.py usage` (exits `0`
  iff numeric usage is `< 90`, `1` when `>= 90` or empty/unreadable).
- `goldfish.py`: stateless read-only spec reviewer (`0/1/2` lenses by tier) with allowlisted child
  environment, fallback handling, and `--dry-run`.
- `pre_verify_gate.py`: zero-token pre-verifier rail (clean tree, PR head/state/mergeable, recorded
  `gate.py status verify`, `SCOPE`/`OUT` diff boundaries, test reward-hacking markers).
- `handoff.py`: advisory-only cost `telemetry` (always exits `0`; never stops workers over virtual
  dollar or tool-count budgets) and `pack` for real stuck loops (`--repeats 2`) or 90% weekly limits.
- `drift_precheck.py`: zero-token precheck for `routines/drift-audit.md` (dead spec->code paths,
  broken links, code without spec updates, stale specs).
- `outside_verifier.py` + `roles/readonly-verifier.md`: a verifier outside Claude Code, per
  project. `on`/`off`/`status` write or remove a kit-verifier block in the project's untracked
  CLAUDE.local.md (like `kit-coder` for the DeepSeek coder); profiles.py then takes the verifier from
  that block's preset (`neon-verifier`: Gemini 4 Neon on Antigravity, `gemini-4-neon-high` for medium
  or high risk via `by_risk`, `gemini-4-neon-medium` otherwise, Claude Opus as `fallback`). `brief`
  writes the verifier's spec; `check` is the 0-token readiness (`agy usage`: exit 10 quota spent, 14
  missing or signed out); `run` is one headless review with Antigravity permission rules that deny
  every file write, git and gh writes, installs and full test commands, recording time, tokens and
  quota in `verifier-ledger.jsonl`. The role is read-only and runs no full gate and no e2e.
  `worker_launch.py --risk` picks the model and falls back to the Claude verifier on its own when
  the check fails or the Antigravity worker does not start; `--fallback <reason>` forces it.
- `record_outcome.py`: appends worker verdicts (`pass`, `fail`, `cannot_verify`) to
  `~/.local/share/claude-kit/orca-outcomes.jsonl` and optionally logs repeated defects via `lessons.py`.
