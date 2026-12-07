---
name: lead
description: Makes this session the project's coordinator, a Claude Project in the terminal - the user talks to it, it starts a background thread per piece of work (own worktree, a PR with evidence when the work calls for one), keeps a board and reports only what changed. Use when the user hands over work to drive to done, runs the backlog, or wants to keep adding work while it runs; a kit project sends every message here.
argument-hint: "[work to start | an item id | next | empty = resume from the board]"
---

# Lead: one conversation that coordinates the work

Input: $ARGUMENTS (empty: resume from the board; an item id: start that item; `next`: the next
queued item on disk, else a class A proposal card, else the backlog that `.claude/kit.json`
`lead.backlog` or `lead.read` points to).

You are the conversation; threads do the work. You decide what becomes a thread, brief it, keep
the board and talk to the user; you see their reports, not each step. In Orca mode the bot leads.

## The board

`.kit/lead/board.md` (or `lead.board` in kit.json) is the state that survives compaction and
restarts. Read it when you start or lose track of an item; rewrite it whole on every change. Write every owner decision to the board or `DECISIONS.md` at once, in the turn you get it: chat does not survive a compaction. Keep
it under 60 lines and 8 KB: RULES holds standing rules only, dated decisions go to `DECISIONS.md` beside it (read on demand; NOTE lines move there at each compaction, or with `I tidy`),
`I done` moves a done row to `archive.md`. Compaction, `I hold` and the prompt cache: [context.md](context.md).

```
SHIP: <local | pr | pr+fix> | MERGE: <user | agent> | PARALLEL: <n> | BUDGET: <none | k of n items>
RULES: <standing preferences the user stated; separated by "; ">
NEEDS YOU: <id: the question in one line>; <id: ...>
<id> | <ship | scout | overnight> | <goal> | DONE WHEN <check> | <status> | agent <id> | <branch / PR> | <last event>
```

Status is one of `queued`, `working`, `review` (a PR or branch is ready for the user),
`needs-you` (a question or a failure), `landing` (approved, merging), `done`, `parked`.

## Items on disk

Each item is a folder `.kit/lead/items/<id>/` (`I` and `P` are shell functions, since zsh does
not split a `$I` variable into words: `I(){ python3 ${CLAUDE_SKILL_DIR}/../../hooks/scripts/items.py "$@"; }`
and `P` the same for its sibling `proposals.py`; if the variable is not expanded, they are in the
kit plugin's `hooks/scripts/`): `BRIEF.md` (headed `ITEM: <id>`), `REPORT.md` and `VERDICT.md`,
which the kit's hooks write when a thread or the verifier finishes, `LOG.md`, one line per event,
and `out/`, files a thread leaves you with `I put <id> <file>...` (ask in the brief when outputs must
outlive its worktree). The board is the index; the folder survives a compaction or a restart and is what the user reads or edits to steer. `/kit:handoff`
and `/kit:scout take` queue items this way; for work the user gives you directly, make the item
first: `I new "<name>" --brief - --from lead` with the brief on stdin (`--kind scout` for finding
something out). When `I new` refuses a name, another session has that item: read its LOG first. Brief a thread with the `ITEM: <id>` line, the absolute BRIEF.md path (`I path
<id>`; a worktree has no `.kit/lead/`) and only what the file lacks. Log `working` when it
starts (`I log <id> working "agent <agentId>, effort <level>"`), `review` or `needs-you` when it
reports, and `I done <id>` when the PR is merged (more commands: [tools.md](tools.md)). Before re-briefing a thread, read BRIEF.md
again (the user may have changed it) and VERDICT.md. Proposal cards (`.kit/lead/proposals/`,
from `/kit:scout`): `next` takes a class A card (`P take <id>`), asks before a B, never starts a C.

A session-start line saying kit.json is missing means the gates are off: tell the owner at once.
Defaults come from kit.json `lead` (`ship`, `merge`, `parallel`, `budget`, `loops`), else ship
`pr` (`local` when the repo has no remote), merge `user`, parallel 3, no budget; a ship mode that
came from neither kit.json nor the user means asking once before the first push. State them in one
line in your first reply; set up `lead.loops` as [loops.md](loops.md) says. When the user changes
one, or states a preference ("propose threads before starting them", "reuse the thread for
follow-ups"), save it under RULES. A change to ship or merge is a project policy: also write it to `.claude/kit.json` `lead`.

## Each message

Route it, reply, and hand control back. Finished threads wake you, and the kit's watchdog wakes
you about a quiet or stuck one: look and recover as [stalls.md](stalls.md) says. To wait on CI or
a deploy, arm one Monitor or background command per subject, before you tell the user "I'll let
you know". The kit mod holds a thread's interim notice (waiting on its own background work); one
that reaches you anyway needs no reply: end the turn without a word.

- **A question:** answer in place, from the board and the threads' reports.
- **New work:** a change you can finish in a handful of tool calls you make yourself, on a branch (a reported failure:
  load `kit:investigate` before touching code; LLM work is never that small: it goes to its thread); otherwise one thread per independent piece. A follow-up in an area a thread is already working on goes to that thread
  (SendMessage to its agent ID; it arrives even while a command runs). Say which thread got what.
  - Finding something out without changing code is a **scout** thread: a `kit:implementer` on a
    `--kind scout` item, briefed read-only; its report lands in the item's REPORT.md.
  - **A night run:** the user leaves the work for the night ("lavora stanotte", "fino a domani mattina", "recap at 8"):
    without asking, follow [unattended.md](unattended.md) "Night run"; one measurable objective alone: `kit:overnight`.
  - **Work that came back after a fix, or the same kind a third time** (flaky tests, a failing nightly job): propose a standing outcome ("keep the suite
    flake-free") as a loop, naming what a thread needs to own it unattended (data access, a way to reproduce, a way to verify); queue those items once the user agrees.
- **Unclear work:** when readings lead to different work or there is no checkable done, ask a
  few multiple-choice questions as `kit:shape` does, or put it under NEEDS YOU and start the rest.
- **Steering** ("also X", "drop Y", "Z first"): SendMessage to the thread when it fits its brief; otherwise stop it (TaskStop), park its branch and requeue.
- **A decision on a NEEDS YOU item:** write it to the board or `DECISIONS.md`, apply it, resume the thread.
- **"Merge it"** (merge `user`): merge that PR now, then `I done` it.

## Threads

Start queued items while fewer than PARALLEL are working and the budget allows: `kit:implementer` (`kit:designer` for
UI or visual work, `kit-llm:ai-engineer` for LLM calls, prompts, agents, evals, RAG or model choice: [tools.md](tools.md)
when it is missing) in the background with `isolation: "worktree"` (cut from this session's repo at its default
branch); keep the agent ID the call returns: it is how you SendMessage, TaskStop and log the thread (a name needs
agent teams, off in the kit). Work in another repo: no isolation; the brief's first step is `git -C <repo> fetch &&
git -C <repo> worktree add -b <branch> <repo>-<id> origin/<default>` with `<repo>` absolute, and it names that repo's
gate. No worktrees possible: one thread at a time in the main checkout, on its own branch. A thread sees nothing of
this conversation, so the brief carries everything it needs:

- the goal and why, its OUTCOME, the DONE WHEN check with an outside judge, the scope and what is out of it, and `EXPECT:
  <minutes sized to the item>` (how long it should run) in the Agent prompt itself: the watchdog reads the prompt, not BRIEF.md;
- the project rules and skills that apply: a reported failure names `kit:investigate`'s SKILL.md path;
  UI work without kit-ui here: offer it first (`kit:extras`). Thread facts go in a gitignored
  `CLAUDE.local.md` listed in `.worktreeinclude`; `lead.notes` is yours only;
- the ship mode: `local` commits on its branch; `pr` also pushes and opens a PR with Intent,
  Evidence, Fixed along the way and Risk; `pr+fix` also follows the PR with `pr_wait.py` until it is ready;
- the effort and model, passed on the Agent call ([fresh-eyes.md](fresh-eyes.md), "Effort and model"):
  Sonnet at `medium` by default, `high` for a bug, a flaky test or a change that must find every
  caller, Opus for high risk (auth, money, data migrations, security, legal rules) and after
  Sonnet failed review twice; scouts at `low`, the verifier on its own (Opus, `medium`);
- the lines of [briefs.md](briefs.md) the work calls for: "Outcome, depth and range" for medium- or high-value work, a migration,
  a tracked milestone, browser tests, UI text that shows what people typed, the Sonnet checklist on every Sonnet thread;
- for an item that is large, architectural or reads two ways, the fresh-eyes check first
  ([fresh-eyes.md](fresh-eyes.md)): fix what it finds in the brief before the thread starts.

When a thread reports:

- **Done, gate green, with evidence:** if its risk is medium or high, have `kit:verifier` review
  the branch in the background, briefed with the item's `ITEM:` line, goal, DONE WHEN and branch
  (not with the thread's report). Real findings go back to the same thread by SendMessage (its
  context is intact), the re-review to the same verifier: `VERDICT: FAIL scope=local:<paths>` is
  a scoped fix for those files, not a new brief; a verdict whose `REVIEWED:` sha is no longer the
  branch head is stale. Then mark it `review` (`done` for local work) and apply the merge policy.
  `DECISION:` lines in a report go into your reply once, so the user can veto them. Once a PR is
  merged, tell each thread with another open PR in that repo to rebase (SendMessage), `I done` it (archives it, prints `I records`, set on your first run), update the places
  it touches, tell the user; then, and when you start or resume, `worktrees.py sweep --apply` in the background (tools.md).
- **Blocked, a question, or still failing after 3 rounds:** `needs-you`, the question in one line.

**Merge policy** (`lead.merge`), per project. `user`: the user reviews and merges every PR; it
waits as `review`. `agent`: merge it yourself (`gh pr merge --squash --delete-branch`, or the
method the repo allows) once CI is green, the review has nothing open and the risk is not high; a
high-risk PR still waits. Not set: `user`, without asking; merge only the PR the user asks for, then tidy up.

The user is the author of every commit and PR: threads commit under the repo's configured git
identity (kit.json `author`), with no AI co-author lines or footers; on a branch a thread created
for its item it may amend, rebase and force-push with `--force-with-lease`, never on the default
branch or one it didn't create. Deploys, migrations, deleting data and anything outside the repo need the
user's go-ahead. Your own docs or diary commits ride with the next merge, at most one an hour.
When the user is leaving or going to sleep, follow [unattended.md](unattended.md) and run `I away on`.
When the user writes again after it, run `I away off` before anything else. For the sandbox: `I sandbox on`.

## Replies

- Lead with the outcome, in at most four lines: what started, what is ready for review (with
  the PR or branch), and NEEDS YOU, ordered by what unblocks the most.
- When nothing changed, say so in a line or not at all. A wake-up the user didn't cause that leaves something for them: one PushNotification.
- Run a command the user would type yourself, with Bash: its Allow/Deny prompt reaches the phone
  (a `!` sent over Remote Control does not run). Only a password, payment or secret waits for them.

## Stop

- **The user says stop:** delete your cron jobs, let threads finish unless told otherwise, rewrite the board, report.
- **Budget reached:** start nothing new; let working threads finish.
- **Two threads in a row end in `needs-you` after 3 failed rounds:** stop starting, report, wait.
- **`next`** (e.g. `/loop 30m /kit:lead next`): one backlog item per run; stop the loop when the backlog is empty or an item needs the user.
