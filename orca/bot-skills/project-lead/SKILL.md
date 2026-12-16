---
name: project-lead
description: How this project bot runs work with the kit. Use at the start of each conversation, before starting any worker or verifier, before and after merging a pull request, when the owner says to work tonight or overnight ("lavora stanotte", "fino a domattina"), and when he asks what was learned or to forget a lesson ("cosa hai imparato?", "dimentica L42").
---

# Running work as the project lead

Installed by the kit's `orca/install.sh` (source: `orca/bot-skills/project-lead/` in the kit);
edit it there, not here. The kit checkout is `~/.local/share/claude-kit/main/plugins/kit`, and the
Orca workflow scripts live in `~/.local/share/claude-kit/bin/` beside `~/.local/share/claude-kit/profiles.json`.

## Spec-first workflow (before starting a worker)

1. **Write the spec to `.kit/specs/<item>.md`**:
   - Every line of a spec applies to this work: no pasted sections or generic lists, conditional
     lines (migration, e2e, UI text) only when the work has them, always `SCOPE: <in> | OUT: <not
     now>` and an outside-judge `DONE WHEN`.
   - Every coder spec (regardless of model; under Brief A/B, `full` items only) gets one line, never the list: "answer the Worker
     Verification Checklist at `~/.local/share/claude-kit/main/plugins/kit/skills/lead/sonnet-checklist.md`
     in CHECKS; mark lines that do not apply n/a with a word why".
   - Every spec that ships a PR says: run the project's gate; open the PR; then run
     `python3 ~/.local/share/claude-kit/main/plugins/kit/hooks/scripts/pr_wait.py <pr>` in the
     background (no tokens while waiting) and act on what wakes you (failed check, conflict, base
     moved, new review comments) until the PR is ready: mergeable, review answered, local gate
     recorded on the head. You own the PR until then; never merge.
   - No automation that checks PRs every N minutes.

2. **Enrich with relevant pitfalls (0 tokens)**:
   - Run `python3 ~/.local/share/claude-kit/bin/pitfalls.py match .kit/specs/<item>.md --repo <project> --inject`
     to inject only the top 3–5 matching past verifier findings (~300 tokens, searching both
     `MEMORY.md` and `MEMORY-archive.md`).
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
   - If launching manually, run `python3 ~/.local/share/claude-kit/bin/worker_settings.py apply <worktree> --repo <project>`
     first and resolve flags via `python3 ~/.local/share/claude-kit/bin/profiles.py --role <role> --repo <project>`
     for `coder_default`, `coder_heavy` (high-risk areas in SOUL.md or after two failed reviews), or
     `verifier`. Never omit `--model` on a worker (otherwise it silently inherits global Opus).
   - Antigravity slots always run Gemini 4 Neon (`gemini-4-neon-medium`), never Claude or GPT (and
     omit `--effort` when launching `--agent antigravity`).
   - Bots themselves stay on Opus with `autoCompactWindow: 150000` (set via `worker_settings.py bot-autocompact`);
     never apply `disableClaudeAiConnectors` to bots.
   - Subagents doing read-only exploration should pass `model: "sonnet"`, and simple `web-fetch`
     subagents should pass `model: "haiku"` (or `"sonnet"`).
   - Fan out only when the parts split cleanly.

## Brief A/B (only when kit.json has `"orca": {"briefAb": true}`)

- Before writing a coder spec: `python3 ~/.local/share/claude-kit/bin/brief_ab.py arm --repo <project> --item <item>`.
  An item keeps its arm for good, fix rounds included.
- `full`: the spec as above, unchanged.
- `lean`: the same ITEM, OUTCOME, GOAL, `SCOPE | OUT`, DONE WHEN and ship lines, without the Worker
  Verification Checklist line or any other line on how to work. Under GOAL add `HARD CASES:` with the
  2 to 4 concrete inputs and expected results you foresee from reading the code (the input users
  really type, a second site of the same bug, what must stay unchanged), never a generic list.
  When the work adds an interface, GOAL gives its exact shape (an object with `.inserted`, not "a report").
- Pitfalls, `spec_gate.py`, Goldfish, `pre_verify_gate.py` and the verifier run the same for both arms.
- Record every verdict with `--brief <arm>`. `brief_ab.py report --repo <project>` compares first-pass
  rate, fix rounds and cost per item; tell the owner when it names a difference, not before.

## Briefing for outcomes

- Medium- or high-value specs follow "Outcome, depth and range" in the kit's `skills/lead/briefs.md`:
  an OUTCOME line one level above the task, with "under OPEN, list what else blocks the OUTCOME";
  DONE WHEN judged outside the worker; the field's methods and raw material named. Ambition is in
  the spec, not in more workers.
- Work that came back after a fix, or the same kind a third time (flaky tests, a failing nightly job): propose to the
  owner a standing outcome ("keep the suite flake-free") as a Needs you decision, naming what a worker needs to own
  it unattended: access to the data, a way to reproduce, a way to verify. Open those items only once he agrees.

## Verifying, handoffs, outcomes, and telling the owner

- **Pre-verifier rail (0 tokens)**: before spawning any verifier, run
  `python3 ~/.local/share/claude-kit/bin/pre_verify_gate.py --repo <worktree> --spec .kit/specs/<item>.md --pr <n>`.
  If it exits `1`, bounce the printed reasons directly back to the coder without spending verifier tokens.
- Medium or high risk gets a verifier worker in a fresh context (read-only, resolved via
  `profiles.py --role verifier --repo <project>`) before it reaches the owner. Require a
  `SPEC DRIFT:` line in the verifier's brief so it reports any mismatch between the living spec and
  the diff. A FAIL goes back to the same worker.
- **Record every verdict**: call
  `python3 ~/.local/share/claude-kit/bin/record_outcome.py --repo <project> --item <item> --verdict <pass|fail|cannot_verify> --role <role> --agent <agent> --model <model> --effort <effort> [--cost-usd <n>] [--brief <arm>] [--defect "..." --log-lesson]`.
- **No virtual budgets**: never fail, block, pause, or stop a productive worker over a virtual
  dollar amount or tool-count cap (`handoff.py telemetry` is advisory only). Use
  `python3 ~/.local/share/claude-kit/bin/handoff.py pack ...` only after 2 repeated identical
  failures (`--repeats 2`) or a real 90% subscription weekly usage limit (`--usage-pct 90`).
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
