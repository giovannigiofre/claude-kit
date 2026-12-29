# Changelog

Earlier versions are in the commit subjects (`git log --oneline`, "kit X.Y.Z: ...").

## kit 2.4.8 (2026-12-29): every Orca worker's cost and outcome is recorded, by itself

- The outcome ledger no longer depends on the bot. Recording a verdict was a step in the project-lead
  skill; when a long bot chat was compacted, the summary dropped it, and on 23 December no verdict was
  recorded. Now the worker's own Stop hook writes one row per `worker_done` (`outcomes.py`).
- One `<synthetic>` reply (a notice Claude Code writes itself) emptied the cost of the whole session. A
  reply without a price now counts as zero; `unpriced` says how many were from a real model.
- Rows also carry fix round, commit, spec path and cost. Older rows stay as they are and are still read.
- `record_outcome.py` refuses a `fail` without `--defect`, fills in cost, round, commit and spec when a
  worker's record matches, and resolves `--repo <name>` to the project (it stored a folder that does not
  exist). It is now only for verdicts no Claude worker sent.
- Measurement only: nothing here stops, blocks or fails an agent.

## kit 2.4.7 (2026-12-25): on Orca, the owner answers inside a private artifact

- `show-owner`: anything the owner sees or decides on goes in one private Claude artifact, with the
  choices in it (`decision.html`, a tested template). Every page that asks also has a question on its
  Orca item, because that is what wakes the bot.
- Tried live: in a Claude session outside an Orca chat, a tap was saved and read back, but nothing woke
  the session, and "Send to Claude" opened an unrelated conversation. So a page sends only when its
  wake is armed.
- It needs the owner's switch, **Claude Artifacts** in Orca's settings (off by default). The kit never
  turns it on; without it the bot shows the page in the chat and asks on the item.
- Workers hand their page to the bot, which publishes it. `orca artifacts share` stays for a public link
  the owner asks for.
- Eval (docs/evals/orca-show-owner-artifact-2026-12-25.json): with the artifact tools, pages the owner can
  answer in went from 0/3 to 3/3. Without them the bots do as before, and name the switch.

## kit 2.4.6 (2026-12-23): on Orca, the owner gets a page, not a path

- New Orca skill `show-owner`, for the project bots and Growth: anything visual becomes one HTML page,
  shown inline in the chat or as a private Claude Artifact link. `orca artifacts share` is public, so
  it stays for when the owner asks for a public link.
- Workers write the page in their chat's own folder, which outlives the worktree; the bot copies and
  shows it. The project-lead skill asks for it in the spec and before a workspace is removed.
- Eval (docs/evals/orca-show-owner-2026-12-23.json): workers that hand over a page which survives the
  worktree went from 0/3 to 3/3. Bots already told about inline visuals did as well without the skill.

## kit 2.4.5, kit-llm 1.1.2 (2026-12-22): Claude Opus 5.6 and Sonnet 5.6

- `models.py` has prices for `claude-opus-5-6` and `claude-sonnet-5-6`; their threads had no dollars.
- The effort text cites the 5.6 guidance. "No thread runs at `low`" contradicted "scouts at `low`": the
  rule now covers threads that write code.
- `opus` and `sonnet` stay aliases (5.6 from Claude Code 2.1.354). docs/reference.md says what holds a
  session on an older version, and a test keeps the aliases and `medium`.
- kit-llm: the checklist names `schema_enforcement_failed`; ai-engineer points to the current docs site.
- Tried and not added: the Sonnet 5.6 guide's sentence on complete reports (docs/reference.md, Evals).
