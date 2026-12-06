---
name: learn
description: Use when the ledger says a review is due, when the user asks what the kit has learned ("cosa hai imparato?") or to forget or undo a lesson ("dimentica L42"), in any chat, after the user corrects Claude, or when the verifier caught the same defect twice. Tidies the lesson ledger for this repo (merge, retire, propose hardening), shows or undoes what it learned, and turns a repeated mistake into a durable fix - a check, a hook entry, a project skill or a CLAUDE.md line, asking first before it changes a committed instruction file or .claude/kit.json.
argument-hint: "[empty = distill + this session's corrections | learned | forget <id> | undo <id> | retire <id> | wrong <id> | news | list | stats | export | import <file> | promote [id] | sweep [N] | papercuts [close <id> [note] | reopen <id>] | the lesson to make stick]"
---

# /learn: the kit's lessons, kept small and true

Argument: $ARGUMENTS

The kit learns on its own: hooks capture gate failures, guard denials and verifier FAILs into a
ledger outside the repo (`~/.claude/kit-lessons/`), and threads get the repo's lessons when they
start. This skill is the hand on that loop. Below, `L` is
`python3 ${CLAUDE_SKILL_DIR}/../../hooks/scripts/lessons.py` (if `${CLAUDE_SKILL_DIR}` is not
expanded, the script is in the kit plugin's `hooks/scripts/`).

## Commands

`.` below is the folder the chat runs in: a repo, or an Orca bot's folder (`~/.orca/bots/<name>`),
which the script maps to the bot's project.

- **learned** ("cosa hai imparato?"): `$L learned .`, then say it in a few plain lines in the
  user's language, newest first, with the ids so they can say "dimentica <id>".
- **forget <id>** ("dimentica L42"): `$L forget <id> .` (O ids are the owner's preferences, M the
  machine's, L this project's); say it is retired and that `undo <id>` brings it back.

- **empty**: run `$L review --dry-run .`, then `$L review .`, and relay its lines as they are
  (each says what changed and how to undo it); the ledger is outside the repo and every change
  has an undo, so this needs no question. It drops ledgers of test and scratchpad repos, retires lessons
  not seen for 90 days (being delivered does not count), merges duplicates, retires lessons whose fix shipped,
  proposes retiring stale ones and writes hardening proposals; with a model allowed it also rewords
  unclear lessons and judges whether a lesson held by 2 repos is generic enough for all (haiku, at
  most $0.05 a call, one run a day per repo). `--no-model` skips the model, and a lesson waiting
  for the judge stays local; `--dry-run` changes nothing and previews all of it on a copy.
  The session-start hook says once per 14 days that a review is due, and the coordinator runs it.
  Then take this session's corrections and repeated failures, if any, through the section below.
- **undo <id>**: `$L undo <id> .`, then say what came back. On a proposal (to retire, or to
  harden) this keeps the lesson as it is, and the distiller does not ask again.
- **retire <id>**: `$L retire <id> .`, for example to accept a proposal to retire a stale lesson.
- **wrong <id>**: `$L wrong <id> .` when the user says a lesson is wrong; the second time the
  distiller retires it. `undo` takes a mark back.
- **export**, **import <file>**: move lessons to the user's other Claude account. `$L export
  <file>` writes this machine's lessons (`--repo .` for this repo's), scrubbed of paths, repo
  names and the account name, and says how many it skipped and why. On the other account run
  `$L import <file> --dry-run .`, show what it would add, merge or ignore, then `$L import <file> .`.
  Importing twice changes nothing; `undo <id>` takes one import back.
- **promote [id]**: follow `promote.md` in this folder. Without an id, list the kit candidates.
- **papercuts**: `python3 <hooks/scripts>/papercuts.py list` shows the friction threads reported
  with the kit itself, by kit part, most reported first. Offer the top one or two as claude-kit
  work, with the papercut text as the problem statement. `close <id> [note]` once its fix is
  merged (a new report of it reopens it); `reopen <id>` takes a close back.
- **news**, **list**, **stats**, **control**, **week**: `$L news .`, `$L list --all .`, `$L stats .`,
  `$L control .` (threads with lessons against the control group), `$L week` (the weekly line);
  show the output, shortened to what the user asked about.
- **tag <id>**: `$L tag <id> --paths 'glob,glob' --topics 'word,word' .` makes a lesson reach the
  threads whose brief or files match it first.

## A hardening proposal or a correction to make stick

When the distiller proposed hardening a lesson (it came back after threads were told), or the
argument is a lesson in words, make it mechanical. Instruction files behave like trained
weights: every always-loaded line costs tokens in every session and can make results worse, so
changes come from evidence, few at a time, approved by the user, and removing a line counts as
much as adding one. (Method adapted from Kun Chen, "Your AGENTS.md is a Neural Net", 2026.
Nothing copied.)

1. **State the lesson** in one sentence plus the reason, with its evidence: the ledger's
   `evidence` refs, the user's correction, or the failed check. A pattern you noticed yourself
   needs two occurrences; with one, record it as a candidate (`$L add pitfall <key> "<text>" .`).
2. **Pick the most mechanical home that works**, in this order:
   - a test, lint rule or script in the repo, whose error message says how to fix it;
   - a `check`, `onEdit` or `protect` entry in `.claude/kit.json`, or for "never run X here" a
     `guard.denyCommands` / `guard.askCommands` entry (a regex over the command, with the reason);
   - a project skill in `.claude/skills/` when it matters only for one kind of task;
   - a line in the repo's CLAUDE.md (or AGENTS.md) when every session needs it, worded as a
     plain statement or a reason, never as a condition ("when X, do Y" is the wording agents
     follow least, Tsuchida et al. 2026: a conditional lesson becomes a check or a guard rule);
   - the user's `~/.claude/CLAUDE.md` for a personal preference across projects.
3. **Read the target first**, update rather than add, keep its tone. Look for lines no session
   needed and near-duplicates and propose removing them; keep always-loaded text (CLAUDE.md plus
   every skill description) under about 5k tokens.
4. **At most 4 changes per run.** Before changing an instruction file the repo commits (CLAUDE.md,
   AGENTS.md, a skill), `.claude/kit.json` (a `check`, `onEdit`, `protect` or `guard` entry decides
   what runs and what is refused in every session) or `~/.claude/CLAUDE.md`, show each change as a
   diff with its evidence and ask with one AskUserQuestion multi-select which to apply; write only
   those. Don't commit unless asked.
5. Once a mechanism covers a lesson, retire it: `$L retire <id> .`.

## Sweep

`sweep [N]` reviews the last N sessions of this project (default 10). Transcripts are JSONL under
`~/.claude/projects/<folder>/`, the folder being the project's absolute path with every
non-alphanumeric character replaced by `-`. Have an Explore agent read them for user turns that
correct, reject or redo Claude's work (a short quote and the date each), checks that failed the
same way more than once, and CLAUDE.md rules that never came up. Then apply the steps above.
