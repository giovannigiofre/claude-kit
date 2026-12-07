# Fresh eyes on a brief, before its thread starts

Used by `kit:lead` and `kit:shape` for an item that is large, touches architecture, or reads two
ways. One Explore subagent (read-only, no CLAUDE.md, no memory of this conversation) gets the
brief and nothing else, at effort `low`, and answers in at most 15 lines. A reviewer that has not
seen the discussion finds what the author stopped seeing. (Idea from Google's Elephant-Goldfish
Model, Apache-2.0: its "comprehension", "zoom out" and "codebase details" reviewers, folded into
one pass on a brief instead of five on a design document.)

Prompt to give it, with the brief pasted in full after it:

```
You are reading a brief for a change in this repository, with no other context. Read it, then
look at the repository as needed, read-only. Answer in at most 15 lines, in this order:
1. PARAPHRASE: in 2-3 lines, what you would build and what "done" means.
2. MISSING: what you would have to guess to implement it (undefined terms, unstated
   assumptions, decisions left open), one line each.
3. NOT NEEDED: parts of the brief that DONE WHEN does not require.
4. REUSE: existing code in this repo that already does part of it, as file:line.
5. WRONG REFERENCES: files, functions or tables the brief names as existing that do not exist.
Facts with file:line; "none" under a heading with nothing; no advice beyond these headings.
```

What the lead does with the answer: a paraphrase that misses the intent means the brief is
rewritten, not the thread briefed harder; MISSING and WRONG REFERENCES are fixed in the brief;
NOT NEEDED is cut unless the user wants it; REUSE goes into PLACES. Ask the user only for a
decision the brief cannot make alone. Log it (`items.py log <id> queued "fresh eyes: <n> gaps
fixed"`; the status word stays `queued`, so `next` still finds the item). Skip it for small, well-specified items: it costs a subagent, and the thread itself
finds small gaps.

## Effort and model

Pick both per brief, from its risk, size and how clear it is, and pass them on the Agent call.
`kit:implementer` runs on Sonnet at `medium` when the call names neither; `kit:verifier` on Opus
at `medium`, a stronger reader than the writer it checks.

| The brief | model | effort |
| --- | --- | --- |
| clear DONE WHEN and PLACES, low or medium risk: the default (its brief gets the Sonnet checklist, briefs.md) | `sonnet` | `medium` |
| a bug in existing code, a flaky test, a change that must find every caller or reader | `sonnet` | `high` |
| high risk: auth, payments or money, a data migration or deletion, security, legal or tax rules | `opus` | `medium` |
| large or reads two ways | fresh eyes first, then by the rows above | |
| Sonnet failed review twice, or once not `scope=local` | `opus` | `medium` |
| UI or visual work (`kit:designer`): judging a look from screenshots is where Opus and Sonnet differ most, and the owner's picks are the costly rounds | `opus` (its default) | `medium` |

Why: on the owner's items of 5-6 December Opus cost $11.00 an item and Sonnet $1.29, and both of
Sonnet's verifier FAILs passed on Opus in one round (`kit-coder report`; Sonnet had the smaller
items). Anthropic starts both models at `medium` for agentic coding: Opus 5.5 at `medium` beats
Opus 5 at `high`, and Sonnet 5.5 at `low` is more likely to stop early or skip its checks, so no
thread runs at `low`; `xhigh` and `max` only with a measured gain. Haiku is for read-only lookups,
never for code.

- An ambiguous item gets a better brief, not more effort or a bigger model.
- After a `FAIL` that is not `scope=local`, or a `BLOCKED`, read the brief again first; two failed
  rounds on Opus mean the brief is wrong: `needs-you`. A new level or model is a new thread from the
  rewritten brief: a message to the old thread keeps what it started with.
- A project whose CLAUDE.local.md turns on the DeepSeek coder or the Kimi reviewer uses them while
  the OpenCode Go quota lasts; exit 10 (quota) or 14 (model unavailable) sends that item to the kit
  agents by the table, without asking.
- At 90% of the weekly limit the kit mod refuses new threads (`week N%` on the status line from
  75%): finish and review what runs, and tell the user. Off a subscription there is no reading and
  nothing is refused.
- `python3 <kit>/hooks/scripts/models.py` prints, per starting model and effort, items, first-review
  passes and their rate, rounds to PASS, moves to another model, implementer and verifier dollars
  per item and dollars per merged PR, from the `cost` lines the kit writes, and a table of Orca
  workers (worker_cost.py): check the table against it when the user asks or every few weeks.
- `EXPECT:` is for the stall watchdog. Size it to the item, and do not present it to the thread as
  time to fill or to beat: a stated time budget changes how carefully a model works.
- The user said "use the strongest model for everything" (or the opposite): a RULES line on the board.
