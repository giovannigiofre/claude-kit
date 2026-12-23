# Changelog

Earlier versions are in the commit subjects (`git log --oneline`, "kit X.Y.Z: ...").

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
