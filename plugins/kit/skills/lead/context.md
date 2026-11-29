# The coordinator's context: compaction and the prompt cache

A coordinator session runs for days with many threads reporting into it. Two things keep it
cheap and correct: it compacts at a known size, keeping what the owner decided, and its prompt
cache stays warm between notifications.

## Compaction

- **The window.** At the first interactive start in a kit project, the kit writes
  `"autoCompactWindow": 300000` to the main checkout's `.claude/settings.local.json` (personal,
  kept out of git). It skips this when a settings file or `CLAUDE_CODE_AUTO_COMPACT_WINDOW`
  already sets one, and never overwrites a value. `lead.compactWindow` in kit.json takes another
  count (100000 or more), or `false` to leave it alone. It applies from the next session. In a
  running one, `/autocompact 300k` sets it (Claude Code saves that per model in user settings).
  The kit's threads and the verifier keep their own 200000, from their frontmatter.
- **Owner decisions never wait in chat.** Write each one to the board or `DECISIONS.md` in the
  turn you get it. A compaction summarises the chat, and the board and the item folders are what
  come back whole.
- **A safe point.** Before a step that must not be cut in half (a merge with its follow-up, a
  deploy, a rebase across threads), run `I hold "<what>"`, and `I hold off` once it has landed. A
  board row in `landing` counts as a hold too. While held, the kit's PreCompact hook postpones
  *automatic* compactions: the conversation goes on uncompacted and the next one tries again. It
  does this at most 3 times per hold. A hold older than 30 minutes no longer counts. A `/compact`
  you or the owner type always runs. The cap exists because Claude Code fails a request whose
  compaction was a recovery from a full context. At 300k on a 1M-token model that is far off, so
  a short hold is safe.
- **What the summary keeps.** Every compaction, the hook moves the board's `NOTE` lines into
  `DECISIONS.md` and gives the summary its instructions: owner decisions not yet written down,
  word for word; NEEDS YOU; each open item with its agent id and what you were waiting for; the
  next step. After it, SessionStart puts the board back with the coordinator line. Load
  `kit:lead` again and write down anything the summary says is still only in chat.
- **When to compact by hand.** Run `/compact` at a task boundary (nothing landing, threads
  reported, board rewritten) rather than waiting for the window to fill mid-step.

## The prompt cache

Each request reuses the cached prefix (system prompt, tools, the conversation so far) while it is
warm. The kit sets two things:

- `"promptCacheTtl": "1h"` for the main session, in the same `settings.local.json` and under the
  same rule (never over a value already set). A coordinator often waits more than five minutes
  between notifications. With the five-minute TTL (API key, cloud, usage credits) every
  notification then rewrites the whole prefix. A subscription already gives the main session one
  hour.
- `experimental: {cacheTtl: 1h}` in the kit's implementer and verifier frontmatter. A thread waits
  10 to 25 minutes on a gate run, and the default subagent TTL is five minutes. A one-hour write
  costs 2x and a read 0.1x, so it pays off from the second read. Compare the `cost` lines
  (`cache_read`, `cache_write`) of items before and after.

What empties the cache, so what to avoid in a long session:

- Switching model or effort, and toggling fast mode. Pin them when the session starts; pass a
  thread's model and effort on its Agent call instead.
- Connecting or removing an MCP server or a plugin that brings one, and adding a bare deny rule
  such as `Bash` mid-session. Install plugins between sessions.
- Compaction, a Claude Code upgrade, and a pause longer than the TTL.

What does not empty it: editing files, CLAUDE.md included (Claude Code reads it again only on
`/clear`, `/compact` or a restart), invoking skills, hooks and permission-mode changes. A fork
reads its parent's cache, and a fresh subagent starts its own. `/usage` shows "Prompt cache
(main)". The status line has `cache_read` and `cache_creation`.
