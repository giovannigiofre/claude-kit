---
name: project-lead
description: How this project bot runs work with the kit. Use at the start of each conversation, before starting any worker or verifier, before and after merging a pull request, when the owner says to work tonight or overnight ("lavora stanotte", "fino a domattina"), and when he asks what was learned or to forget a lesson ("cosa hai imparato?", "dimentica L42").
---

# Running work as the project lead

Installed by the kit's `orca/install.sh` (source: `orca/bot-skills/project-lead/` in the kit);
edit it there, not here. The kit checkout is `~/.local/share/claude-kit/main/plugins/kit`, and the
Orca workflow scripts live in `~/.local/share/claude-kit/bin/` beside `~/.local/share/claude-kit/profiles.json`.

## Spec-first workflow (before starting a worker)

1. **Write the spec to `.kit/specs/<item>.md`** from the template in the kit's `skills/lead/briefs.md`
   (`~/.local/share/claude-kit/main/plugins/kit/skills/lead/briefs.md`), read each time. Here also:
   - Rules for every piece of work go once in the project's `CLAUDE.local.md`, each with its reason.
     Check that a new Orca workspace of the project has the file; until it does, and always for a
     worker or verifier on Gemini (nobody has checked that it reads it), the spec carries them.
   - Every spec that ships a PR says `SHIP: pr+fix`. A worker is a plain session, so one of those
     rules says what that means: "Run the project's gate; open the PR; then run
     `python3 ~/.local/share/claude-kit/main/plugins/kit/hooks/scripts/pr_wait.py <pr>` in the
     background (no tokens while waiting) and act on what wakes you (failed check, conflict, base
     moved, new review comments) until the PR is ready: mergeable, review answered, local gate
     recorded on the head. You own the PR until then: nobody else watches it. Never merge: that is
     the coordinator's or the owner's call."
   - Work the owner will want to see (a page, a chart, a report): the spec carries the line in the
     `show-owner` skill's Workers section, so the worker hands you a page and not paths;
     you publish it as a private artifact and get the answer from it.
   - No automation that checks PRs every N minutes.

2. **Read the past pitfalls (0 tokens)**:
   - Run `python3 ~/.local/share/claude-kit/bin/pitfalls.py match .kit/specs/<item>.md --repo <project>`
     and read what it prints (past verifier findings, from `MEMORY.md` and `MEMORY-archive.md`).
     Turn one that fits this work into a hard case; never paste the block: most entries are notes on
     other work, cut short.
   - When `.kit/agent-memory/kit-verifier/MEMORY.md` grows large, shrink it safely with
     `python3 ~/.local/share/claude-kit/bin/pitfalls.py compact --repo <project> --keep 25` (moves
     older entries to `MEMORY-archive.md` without losing them).

3. **Gate the spec (0 tokens)**:
   - Run `python3 ~/.local/share/claude-kit/bin/spec_gate.py .kit/specs/<item>.md --repo <project>`
     (which reuses the kit's `hooks/scripts/items.py lint` checks plus repo path/ref grounding).
   - Fix every `FAIL` (broken paths, missing `origin/<branch>`, missing `SCOPE`/`OUT`, unjudgeable
     `DONE WHEN`, `slot.mjs` contradictions, `OVER_GATING`) before spending any coder tokens.
   - Note the Traffic-Light tier (`GREEN`, `YELLOW`, `RED`).

4. **Stateless Goldfish review by tier**:
   - `GREEN`: 0 lenses (skip `goldfish.py`).
   - `YELLOW`: 1 combined lens (`python3 ~/.local/share/claude-kit/bin/goldfish.py .kit/specs/<item>.md --repo <project>`).
   - `RED`: 2 parallel lenses (`goldfish.py`), then post a `Needs you` approval on the item before
     launching any coder.

5. **Resolve agent, model, and effort via `profiles.py` and launch**:
   - Prefer launching workers with `worker_launch.py` (it resolves `profiles.py`, applies
     `worker_settings.py apply` to keep Turn 1 slim, and always passes an explicit `--model`):
     `python3 ~/.local/share/claude-kit/bin/worker_launch.py --repo <project> --role coder_default --item <n> --name <wt> --spec-file .kit/specs/<item>.md`.
   - Workers start without the `kit-llm` plugin. When the work changes a prompt, a tool schema, a
     model or a provider call, the spec says: "Read
     `~/.local/share/claude-kit/main/plugins/kit-llm/skills/llm-build/SKILL.md` and follow it." A
     project that does this often keeps the plugin: kit.json `"orca": {"keep_plugins": ["kit-llm@claude-kit"]}`.
   - If launching manually, run `python3 ~/.local/share/claude-kit/bin/worker_settings.py apply <worktree> --repo <project>`
     first and resolve flags via `python3 ~/.local/share/claude-kit/bin/profiles.py --role <role> --repo <project>`
     for `coder_default`, `coder_heavy` (high-risk areas in SOUL.md or after two failed reviews), or
     `verifier`. Never omit `--model` on a worker (otherwise it silently inherits global Opus).
   - Antigravity slots always run Gemini 4 Neon, at the level `profiles.py` returns, never Claude or GPT (and
     omit `--effort` when launching `--agent antigravity`).
   - Bots themselves stay on Opus with Claude Code's own auto-compact window (`worker_settings.py bot-settings` sets only `promptCacheTtl: "1h"`);
     never apply `disableClaudeAiConnectors` to bots.
   - Subagents doing read-only exploration should pass `model: "sonnet"`, and simple page
     lookups `model: "haiku"` (or `"sonnet"`).
   - Fan out only when the parts split cleanly.

## Standing outcomes

- Work that came back after a fix, or the same kind a third time (flaky tests, a failing nightly job): propose to the
  owner a standing outcome ("keep the suite flake-free") as a Needs you decision, naming what a worker needs to own
  it unattended: access to the data, a way to reproduce, a way to verify. Open those items only once he agrees.

## Verifying, handoffs, outcomes, and telling the owner

- **Pre-verifier rail (0 tokens)**: before spawning any verifier, run
  `python3 ~/.local/share/claude-kit/bin/pre_verify_gate.py --repo <worktree> --spec .kit/specs/<item>.md --pr <n>`.
  If it exits `1`, bounce the printed reasons directly back to the coder without spending verifier tokens.
- Medium or high risk gets a verifier worker in a fresh context (read-only, resolved via
  `profiles.py --role verifier --repo <project>`) before it reaches the owner. Its worker is a plain
  session, not the `kit:verifier` agent, so its spec starts with: "Read
  `~/.local/share/claude-kit/main/plugins/kit/agents/verifier.md` and follow it; never edit, commit,
  push or merge; report in its format, NOT CHECKED and REVIEWED included." Also require a
  `SPEC DRIFT:` line in the verifier's brief so it reports any mismatch between the living spec and
  the diff. A FAIL goes back to the same worker.
- **Verdicts record themselves**: a Claude worker's own hook writes its verdict or result, cost, round,
  commit and spec to the outcome ledger when it sends `worker_done`. A verifier's subject says PASS or
  FAIL: ask for it in the spec. Record by hand only a verdict no Claude worker sent (a verifier on
  Gemini or OpenCode, the pre-verifier rail, your own reading):
  `python3 ~/.local/share/claude-kit/bin/record_outcome.py --repo <project> --item <item> --verdict <pass|fail|cannot_verify> --role <role> --agent <agent> --model <model> --effort <effort> --commit <sha> --spec <path> [--task <task id>] [--defect "..." --log-lesson]`.
  A `fail` needs its `--defect`.
- **No virtual budgets**: never fail, block, pause, or stop a productive worker over a virtual
  dollar amount or tool-count cap (`handoff.py telemetry` is advisory only). Use
  `python3 ~/.local/share/claude-kit/bin/handoff.py pack ...` only after 2 repeated identical
  failures (`--repeats 2`) or a real 90% subscription weekly usage limit (`--usage-pct 90`).
- Tell the owner only when a PR is verified and green, or when a decision is his. Results and
  links in a few Italian lines, never diffs. Anything to see goes as a private artifact (the
  `show-owner` skill), never a local path.
- A decision goes on its item as Needs you: `--ask` one question, 2 to 4 `--option`, and
  `--recommended`. One that needs something seen is answered inside its artifact (`show-owner`).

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
- First copy out any screenshot or page the owner has not seen yet (`show-owner`): it goes with the
  workspace.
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
