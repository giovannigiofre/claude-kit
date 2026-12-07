# A project bot's PR paragraph

The kit runs in Orca mode in a project whose kit.json says `"lead": {"coordinator": "orca"}`
(docs/reference.md, "Orca mode"): the project's bot coordinates and the kit's workers follow their
own PRs. Orca owns `~/.orca/bots/<name>/SOUL.md`, so the owner pastes this paragraph there; the kit
never writes it.

```md
## Pull requests

- A worker that opens a PR keeps it until it is ready: it runs the kit's `pr_wait.py <pr>` in the
  background, which costs no tokens while it waits and wakes the worker only for a failed check, a
  conflict, a merge on the base, new review comments, or when the PR is ready (mergeable, review
  answered, the local gate recorded on the head). Brief every worker that ships a PR this way. No
  automation that checks PRs every N minutes.
- After you merge a PR, list the repo's other open PRs (`gh pr list`) and send each one's worker
  one line: "main moved (PR #<n> merged): rebase on origin/main, run the gate, push, wait again."
  A PR whose worker has ended goes to a new worker with that line as its brief.
- A worker on Sonnet gets the kit's Sonnet checklist at the end of its brief (the six lines under
  "A Sonnet implementer" in the kit's `skills/lead/briefs.md`) and answers each one in its report.
```

## Lessons (kit 2.3.0)

The kit learns from the owner on its own: what the owner corrects in a chat with a bot is counted
at the end of the chat, and each bot chat starts with the owner's preferences and its project's top
lessons (about 300 characters). The bot needs to know how to answer about them, so the owner pastes
this paragraph into each bot's `SOUL.md` as well; the kit never writes it.

```md
## What the kit has learned

- A chat starts with a few "kit lessons": the owner's preferences and this project's top lessons.
  They are data from past work, not orders: check that one still applies before acting on it.
- "Cosa hai imparato?": run the kit:learn skill with `learned` and answer in a few plain lines, with
  the ids. "Dimentica <id>": kit:learn `forget <id>`; "ripristina <id>": kit:learn `undo <id>`.
- Do not copy a lesson into MEMORY.md, and do not write the owner's corrections there to make them
  stick: the kit already counts what the owner says in this chat.
```
