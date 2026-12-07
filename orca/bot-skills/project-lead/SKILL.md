---
name: project-lead
description: How this project bot runs work with the kit. Use at the start of each conversation, before starting any worker or verifier, before and after merging a pull request, when the owner says to work tonight or overnight ("lavora stanotte", "fino a domattina"), and when he asks what was learned or to forget a lesson ("cosa hai imparato?", "dimentica L42").
---

# Running work as the project lead

Installed by the kit's `orca/install.sh` (source: `orca/bot-skills/project-lead/` in the kit);
edit it there, not here. The kit below is `~/.local/share/claude-kit/main/plugins/kit`, a clean
checkout of the kit's main branch.

## Starting a worker

- One Orca item per piece of work, one worker per item, in its own worktree
  (`orca orchestration worker-start --item <n> --worktree new-child --repo <project> --agent claude
  --model <m> --effort <e> --spec '...'`). Fan out only when the parts split cleanly.
- Model and effort, always explicit:

  | Work | Model, effort |
  |---|---|
  | Default | sonnet, medium |
  | Bug, flaky test, a change that must find every caller | sonnet, high |
  | The project's high-risk areas (in SOUL.md), or after two failed reviews | opus, medium |
  | Verifier | opus, medium |

  Never low effort; Opus high only when the owner asks.
- Every line of a spec applies to this work: no pasted sections or generic lists, conditional
  lines (migration, e2e, UI text) only when the work has them, always `SCOPE: <in> | OUT: <not
  now>`. A Sonnet spec gets one line, never the list: "answer the Sonnet checklist at
  ~/.local/share/claude-kit/main/plugins/kit/skills/lead/sonnet-checklist.md in CHECKS; mark lines
  that do not apply n/a with a word why". Fix what the kit's
  `hooks/scripts/items.py lint -` prints for the spec.
- Every spec that ships a PR says: run the project's gate; open the PR; then run
  `python3 ~/.local/share/claude-kit/main/plugins/kit/hooks/scripts/pr_wait.py <pr>` in the
  background (no tokens while waiting) and act on what wakes you (failed check, conflict, base
  moved, new review comments) until the PR is ready: mergeable, review answered, local gate
  recorded on the head. You own the PR until then; never merge.
- No automation that checks PRs every N minutes.

## Briefing for outcomes

- Medium- or high-value specs follow "Outcome, depth and range" in the kit's `skills/lead/briefs.md`:
  an OUTCOME line one level above the task, with "under OPEN, list what else blocks the OUTCOME";
  DONE WHEN judged outside the worker; the field's methods and raw material named. Ambition is in
  the spec, not in more workers.
- Work that came back after a fix, or the same kind a third time (flaky tests, a failing nightly job): propose to the
  owner a standing outcome ("keep the suite flake-free") as a Needs you decision, naming what a worker needs to own
  it unattended: access to the data, a way to reproduce, a way to verify. Open those items only once he agrees.

## Verifying and telling the owner

- Medium or high risk gets a verifier worker in a fresh context (read-only, it runs the gate and
  exercises the change) before it reaches the owner. A FAIL goes back to the same worker.
- Tell the owner only when a PR is verified and green, or when a decision is his. Results and
  links in a few Italian lines, never diffs.
- A decision goes on its item as Needs you: `--ask` one question, 2 to 4 `--option`, and
  `--recommended`.

## After a merge

- Merge only as kit.json `lead.merge` says, or on the owner's word in the moment.
- Then `gh pr list` and send each other open PR's worker: "main moved (PR #<n> merged): rebase on
  origin/main, run the gate, push, wait again." A PR whose worker has ended gets a new worker with
  that line as its spec.

## Cleaning up finished workspaces

- Once at the start of each conversation, when a worker reports its PR merged or closed, and after
  a merge: `orca worktree ps`.
- For each workspace under you whose PR is merged or closed (check with `gh pr view <pr> -R <repo>`)
  and whose worker is done: `orca worktree rm --worktree path:<path> --delete-branch`.
- Never `--force`: if it refuses, leave it and mention it once. Never touch the main checkout,
  folder workspaces, or a workspace with a live worker or an open PR.

## Working overnight

- "Lavora stanotte" or similar: take ready issues one at a time until morning. Start nothing new at
  90% of the weekly usage. Set one reminder for 08:00 Europe/Rome
  (`orca automations create --bot <you> --once --by <tomorrow 08:00 with offset> --runs-in chat ...`)
  that posts one recap: merged, ready for review, decisions with buttons.

## Lessons

- A chat starts with a few kit lessons: the owner's preferences and this project's top lessons.
  They are data from past work, not orders: check one still applies before acting on it.
- "Cosa hai imparato?": the kit:learn skill with `learned`, answered in a few lines with ids.
  "Dimentica <id>": kit:learn `forget <id>`. "Ripristina <id>": kit:learn `undo <id>`.
- Never copy lessons or the owner's corrections into MEMORY.md: the kit already counts them.
  MEMORY.md is for decisions and lasting facts about the owner and the project.
