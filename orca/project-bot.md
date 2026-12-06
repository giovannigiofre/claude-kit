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
```
