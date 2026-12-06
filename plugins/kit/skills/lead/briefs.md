# Brief checklist

Lines a brief gets when the work calls for them, on top of the goal, DONE WHEN, scope, ship mode
and EXPECT. Each one is a verifier finding that cost a round before. Keep the project's specifics
(its helper files, its tracker, its pitfalls) in its gitignored `CLAUDE.local.md` and point the
brief at them; this list stays generic.

- **Every brief: one branch in one worktree.** A thread writes only inside its own worktree, so
  a brief never asks it to create or work a second worktree or branch (a docs fix on another
  branch, a follow-up PR): a second branch is a second thread.
- **A Sonnet implementer (the default):** the brief ends with this checklist, and the thread
  answers each line in its report's CHECKS. Each is a reason Opus verifiers failed Sonnet items
  in their first review (5 of 5, 6 December):
  1. Each requirement of the brief, quoted, beside the evidence that meets it word for word
     ("same as production", "pinned", "into .local/", "scored like X"); a near miss is `partial`.
  2. Each new function tested on edge inputs: a second match, not only the first; overlapping
     ranges; an impossible date (2027-02-29); a number with a thousands separator; empty and zero.
  3. The production path reused (its parser, refusal and error handling, step caps) rather than
     re-implemented; where a harness must differ, the PR says how.
  4. Failures loud: a missing binary or key exits non-zero, an errored result is not cached as
     done, and checks that can fail run before anything is paid for.
  5. Every number in the PR body pasted from a command run at the head commit, which it names.
  6. A child process gets an allowlisted environment, never the caller's keys or tokens.
- **A new database migration:** an upgrade test that starts from the previous schema, with rows
  in it, and runs the migration; the PR says how to roll back or roll forward if it fails in
  production.
- **A milestone or progress item the project tracks** (a progress file, a checklist, a roadmap
  entry): the commit that changes its state updates it too.
- **Browser or end-to-end tests:** use the project's own test helpers (sign-in, fixtures, waits)
  and read the known e2e pitfalls in the project's local facts file first; name both in the brief.
  None written down yet: the thread puts what it learns under OPEN, for `CLAUDE.local.md`.
- **Reference files** (a method, a style guide, a design system): tie each file to the step that
  uses it and the output that proves it was read ("the spec cites rule X from file Y:line"), never
  a bare list of paths: threads skip files a brief only lists.
- **UI text that shows what people typed** (a name, a title, an address): long unbroken words
  wrap (`overflow-wrap: anywhere`, or the design system's way) and the evidence shows one at
  phone width.

- **Work that needs another item first:** a `DEPENDS: <id>` line in the brief; the item shows as
  `blocked-by` until that one is done, and starts only then.

A defect a verifier finds twice that none of these covers: add a line for it to the project's
`CLAUDE.local.md`, where every later brief picks it up.
