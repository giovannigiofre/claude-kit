# A project bot

The kit runs in Orca mode in a project whose kit.json says `"lead": {"coordinator": "orca"}`
(docs/reference.md, "Orca mode"): the project's bot coordinates and the kit's workers follow their
own PRs. A project bot is a folder in `~/.orca/bots/` whose name is an Orca project's folder name
(Studio and Growth are not project bots).

## SOUL.md stays short; procedures live in the kit's skill

Orca owns `~/.orca/bots/<name>/SOUL.md` and the kit never writes it. Keep it in Orca's shape: what
the bot is for in a few lines, `## How I work`, `## Never`, and the project's high-risk areas. How
it runs work (workers, models and effort, PRs and `pr_wait.py`, the Sonnet checklist, verifiers,
after a merge, workspace cleanup, overnight, lessons) lives in the skill `bot-skills/project-lead/SKILL.md`, which
`sh orca/install.sh` copies into `~/.orca/bots/<name>/skills/project-lead/` of every project bot
(Orca links a bot folder's skills for every agent). Edit the skill here and re-run the install,
never the copies; `--dry-run` lists the bots it would write. The install replaces only that skill
folder: SOUL.md, MEMORY.md, bot.json and the bot's other skills stay as they are.

## A new bot

Write a new bot's SOUL.md only after its first-run setup is done, that is when its `bot.json` no
longer has `firstRun`: until then Orca's setup rewrites SOUL.md and what you wrote is lost. Then
run `sh orca/install.sh` to give it the skill.
