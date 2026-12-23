---
name: show-owner
description: How to show the owner something visual from Orca as a page they can open. Use whenever there is a UI change, screenshot, chart, table, report, comparison or mockup to show the owner, when a worker reports one, and when the owner asks for screenshots ("fammi vedere", "dammi gli screenshot").
---

# Showing the owner something visual

Installed by the kit's `orca/install.sh` (source: `orca/bot-skills/show-owner/`); edit it there.

Make one HTML page and show it where the owner reads. A local path is not a way to show something:
the owner often reads on a phone, and a worktree's files go when it is removed.

**Private by default.** `orca artifacts share` makes a public link: anyone who has it opens the page
without signing in. Use it only when the owner explicitly asks for a public link; "show me" or
"send it" is not that.

## The page

- Read Orca's `orca-native-chat:orca-chat-visuals` skill and follow it: the page goes directly in
  `$ORCA_CHAT_SCRATCH_DIR`, which is kept as long as the chat.
- Charts, tables, reports and mockups are HTML. When the real screen is the evidence, put the
  screenshots inside the page, each with a caption, before beside after. Copy them into that folder
  first; the page names them by relative path.
- Test data only: no guest's or customer's personal data, no keys.

## Where it goes

| You are answering | Do this | Who can open it |
|---|---|---|
| in your Orca chat | `::orca-visual{file="<page>.html" title="..."}` on its own line of the final message | the owner, in Orca |
| on an item | with Claude's `Artifact` tool: publish the page and put its link in the comment. Without it: `orca bot item comment <n> --text '...' --file <shot.png>` (Orca keeps its own copy) | the link: the owner, signed in to claude.ai. The files: the owner, in Orca |
| in a Slack thread | the `Artifact` link when only the owner needs it. Otherwise `orca bot reply --text '...' --file <shot.png>`; if that is refused, say so and give the content in words | files: everyone in the thread |

An HTML file attached with `--file` loses the local images it names: attach the images, or a page
that has none.

**Changed it?** An `Artifact` page: publish again to the same link. A public link:
`orca artifacts update <same file>`. The chat: a new file name, as Orca asks.

## Workers

The owner does not read a worker's chat, so the worker makes the page and the bot shows it. The
spec of any work with something to see says: "For anything visual, read
`~/.local/share/claude-kit/main/orca/bot-skills/show-owner/SKILL.md` and follow its Workers section."

- **Worker**: write the page and its images in your own `$ORCA_CHAT_SCRATCH_DIR`, not only in
  `.kit/evidence/`, which goes with the worktree. Give the page's absolute path in the `worker_done`
  body and as `--report-path`. If the variable is unset, give the evidence folder's absolute path
  and say the files must be copied before the worktree is removed.
- **Bot**: when the report arrives, copy the page and its images into your own
  `$ORCA_CHAT_SCRATCH_DIR`, open the copied images to check they show what the report says, then
  show the page as above. A report with only screenshots: make the page yourself.
