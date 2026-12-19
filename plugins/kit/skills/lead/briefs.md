# Brief checklist

Lines a brief gets when the work calls for them, on top of the goal, DONE WHEN, `SCOPE: <in> |
OUT: <not now>` (always), ship mode and EXPECT. Every line must apply to this work: no pasted
sections or generic lists (`items.py lint` checks). Each line below is a verifier finding that
cost a round before. Project specifics stay in its gitignored `CLAUDE.local.md`; point at them.

- **Medium- or high-value work** (not a typo, a rename or a version bump): the lines of
  "Outcome, depth and range" below.
- **Every brief: one branch in one worktree.** A thread writes only inside its own worktree, so
  a brief never asks it to create or work a second worktree or branch (a docs fix on another
  branch, a follow-up PR): a second branch is a second thread.
- **Every implementer:** what, not how. Under GOAL, `HARD CASES:` with the 2 to 4 concrete inputs
  and expected results you foresee from reading the code (the input users really type, a second
  site of the same bug, what must stay unchanged), never a generic list. A new interface gets its
  exact shape (an object with `.inserted`, not "a report").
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

## Outcome, depth and range

More ambitious work from the same thread, at the same cost: words in the brief, never more agents
per item. (After Felix Rieseberg, "How to be more ambitious: a tutorial for humans with models", 2026.)

- **OUTCOME:** what should be true after this, one level above the task: "every invoice total
  matches the ledger", not "fix the rounding in invoice 4411"; "main stays green", not "fix this test". The brief
  adds: "under OPEN, list what else stands between this and the OUTCOME". SCOPE stays the task.
- **Deeper, not bigger.** Before writing the brief, answer four questions yourself and put the
  answers into GOAL and DONE WHEN: what would a top practitioner do here that was not asked; what
  is the rawest material they would start from (the logs, rows, traces or source, not a summary
  of them); which methods and instruments of that field fit (a query or a statistical test, not a
  markdown table; a profiler, not a guess); and what outside the model would prove the result
  right. An answer that widens the scope goes to the user as an option, not into the brief.
- **DONE WHEN names an outside judge:** a command that exits 0, a test that fails first, a
  measurement, real data, the verifier. Never the thread's own assessment ("looks right", "a
  recommendation is written").
- **A hard target, when one is measurable:** the baseline measured now and a specific target
  well past it ("p95 is 1.8 s; target 300 ms"), with "this is solvable: keep going rather than
  settle for the first gain". It stays inside the kit's caps (3 fix rounds, iteration and cost
  caps, no new work past 90% of the weekly usage), and never asks for a shortcut in a high-risk
  area (auth, money, data, security) or a weaker test.
- **Range: verbs, not nouns.** Write what the work does ("get a host to trust a price change
  they did not make", not "a settings toggle") and read off the fields those verbs call for. Use
  the specialist the kit has for a field (`kit:designer`, `kit-llm:ai-engineer`, `kit:verifier` to
  attack the result; `seo` and `researcher` only where those agents are installed) only where a verb calls for it;
  otherwise write the field's practice into the brief: "reconcile every total against the raw
  rows, as a forensic accountant does", never "act as a forensic accountant". A second thread
  only when the parts split cleanly.
