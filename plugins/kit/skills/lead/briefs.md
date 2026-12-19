# The brief

One template, for `kit:lead` and for an Orca project bot. Say what the work is, never how to do it.
Ask of each line: **"without it, would the worker get this wrong?"** If not, cut it.

```
OUTCOME: one sentence. What will be true after this, for whom, and why it matters.
GOAL: what must change. Where to start (file, issue, pattern to follow). Decisions already made.
HARD CASES: 2 to 4 from reading the code, each with its input and the expected result.
SCOPE: where it may write, as paths | OUT: what not to do now
RULES: only what is particular to this work, with the reason. Nothing particular: no line.
DONE WHEN: the command, test or measurement that proves it, never the worker's own opinion.
SHIP: local, pr or pr+fix
```

- `SCOPE: ... | OUT: ...` stays on one line: scripts check the diff against its paths.
- A good hard case: an input users really type, a second site of the same bug, what must stay
  unchanged. A new interface gets its exact shape in GOAL (an object with `.inserted`, not "a report").
- A typo or a version bump needs no OUTCOME; work that changes no code has no HARD CASES.

## Example

```
OUTCOME: the growth team trusts the daily sign-up chart around midnight, so nobody recounts by hand.
Under OPEN, list what else stands between this and the OUTCOME.
GOAL: `src/reports/daily.py` groups sign-ups by UTC day, so a late evening lands on the wrong date
(issue #88). Group by the account's time zone, as `src/reports/weekly.py` does. Decided: an account
with no time zone stays on UTC.
HARD CASES:
- Sign-up at 22:30 UTC in July, account in Rome: counted on the next day.
- The night the clocks go back: each sign-up is counted once.
- An account with no time zone: the same numbers as today.
SCOPE: `src/reports/daily.py`, `tests/reports/` | OUT: the weekly report, the chart's design
RULES: never store the day on the row: accounts change time zone and past days must follow.
DONE WHEN: the hard cases are tests that fail on main and pass here, and last month's daily counts
add up to the raw sign-up rows.
SHIP: pr+fix
```

## Rules that always hold

They go once in the project's gitignored `CLAUDE.local.md`, each with its reason, so a worker can
apply it to a case nobody listed; the brief carries only this work's exceptions. Moving a rule never
softens it, and it stays in the brief for a worker the file does not reach: one on Gemini (nobody has
checked that it reads it), or a worktree without it (not in `.worktreeinclude`, or made with a plain
`git worktree add`, as for another repo).

## Lines for special cases

Only when the work has that case; each is a verifier finding that cost a round before.

- **A new database migration:** an upgrade test that starts from the previous schema, with rows
  in it, and runs the migration; the PR says how to roll back or roll forward if it fails in
  production.
- **Browser or end-to-end tests:** name the project's own helpers (sign-in, fixtures, waits) and the
  known pitfalls in its `CLAUDE.local.md`; none written yet: the worker reports them under OPEN.
- **Text people typed, on screen** (a name, an address): long unbroken words wrap (`overflow-wrap:
  anywhere`, or the design system's way), and the evidence shows one at phone width.
- **Reference files** (a method, a style guide): tie each to the step that uses it and the output
  that proves it was read ("cites rule X from file Y:line"); a bare list gets skipped.
- **A progress file or roadmap the project tracks:** the commit that changes the state updates it.
- **Work that needs another item first:** `DEPENDS: <id>`.
- **A second branch:** a second brief, since a worker writes only in its own worktree.

A defect a verifier finds twice becomes a line in the project's `CLAUDE.local.md`.

## Outcome, depth and range

For medium- or high-value work: more ambition in the words, never more agents per item.

- **OUTCOME** is one level above the task: "every invoice total matches the ledger", not "fix the
  rounding in invoice 4411". Add the example's "Under OPEN" line; SCOPE stays the task.
- **Deeper, not bigger.** Before writing, answer four questions yourself and put the answers into
  GOAL and DONE WHEN: what would a top practitioner do here that was not asked; what is the rawest
  material they would start from (the logs, rows, traces or source, not a summary of them); which
  methods and instruments of that field fit (a query or a statistical test, not a markdown table; a
  profiler, not a guess); and what outside the model would prove the result right. An answer that
  widens the scope goes to the user as an option, not into the brief.
- **A hard target, when one is measurable:** today's baseline and a target well past it ("p95 is
  1.8 s; target 300 ms"), with "this is solvable: keep going rather than settle for the first gain".
  It stays inside the kit's caps (3 fix rounds, iteration and cost caps, no new work past 90% of the
  weekly usage), and never asks for a shortcut in a high-risk area (auth, money, data, security) or
  a weaker test.
- **Range: verbs, not nouns.** "Get a host to trust a price change", not "a settings toggle": the
  verbs name the fields the work needs. A specialist (`kit:designer`, `kit-llm:ai-engineer`;
  `kit:verifier` to attack the result; `seo`, `researcher` where installed) only where a verb calls
  for one; otherwise ask for the field's practice ("reconcile every total against the raw rows"),
  never a role to play. A second thread only when the parts split cleanly.
