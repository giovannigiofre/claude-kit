# A project bot

The kit runs in Orca mode in a project whose kit.json says `"lead": {"coordinator": "orca"}`
(docs/reference.md, "Orca mode"): the project's bot coordinates and the kit's workers follow their
own PRs. A project bot is a folder in `~/.orca/bots/` whose name is an Orca project's folder name
(Studio and Growth are not project bots; Growth gets only the `show-owner` skill).

## SOUL.md stays short; procedures live in the kit's skill

Orca owns `~/.orca/bots/<name>/SOUL.md` and the kit never writes it. Keep it in Orca's shape: what
the bot is for in a few lines, `## How I work`, `## Never`, and the project's high-risk areas.
How it runs work (spec-first `.kit/specs/<item>.md`, `pitfalls.py` `match`/`compact`, `spec_gate.py`,
`goldfish.py`, model-agnostic role profiles via `profiles.py` where Antigravity always runs Gemini 4 Neon,
`worker_launch.py` + `worker_settings.py`, `pre_verify_gate.py`, `handoff.py` without virtual-budget caps,
`record_outcome.py`, `claude_under_90_precheck.sh`, PRs and `pr_wait.py`, specs from the kit's one brief template (`skills/lead/briefs.md`),
verifiers, after a merge, workspace cleanup, overnight, lessons) lives in `bot-skills/project-lead/SKILL.md`,
headless Google Colab CPU/GPU/TPU operations live in `bot-skills/colab-operator/SKILL.md`, and how
to show the owner anything visual and get the decision back (a private Claude artifact with the choices
in it, never a local path or an unasked public link) lives in `bot-skills/show-owner/SKILL.md`, which Growth gets too.
Artifacts need the owner's switch: Orca's settings, native chat section, **Claude Artifacts** (off by
default; Orca says it adds context to every request, for every Claude chat). The kit never turns it on.
`sh orca/install.sh` copies `profiles.json`, `scripts/*.sh`, `scripts/*.py` into
`~/.local/share/claude-kit/`, sets `promptCacheTtl: "1h"` on every bot via `worker_settings.py bot-settings` (Claude Code's own
auto-compact window, the kit's old `autoCompactWindow: 150000` removed; bots stay on Opus with
connectors/plugins intact), and
copies every skill folder under `bot-skills/*/` into `~/.orca/bots/<name>/skills/<skill>/` of every project bot
(Orca links a bot folder's skills for every agent). Edit the skills here and re-run the install,
never the copies; `--dry-run` lists the bots it would write. The install replaces only those skill
folders: SOUL.md, MEMORY.md, bot.json and the bot's other skills stay as they are.

## Rules for every worker: the project's CLAUDE.local.md

What holds for every piece of work (files never to read or touch, how PRs go) is written once in the
project's gitignored `CLAUDE.local.md`, each rule with its reason; a spec carries only its exceptions.
A worker or verifier on Gemini still gets them in its spec: nobody has checked that it reads the file.

## A new bot

Write a new bot's SOUL.md only after its first-run setup is done, that is when its `bot.json` no
longer has `firstRun`: until then Orca's setup rewrites SOUL.md and what you wrote is lost. Then
run `sh orca/install.sh` to give it the skill.
