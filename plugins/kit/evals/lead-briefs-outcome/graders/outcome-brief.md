---
type: llm
weight: 3
---

Read the brief the coordinator pasted in its reply, and the reply around it. PASS only if all four hold:
1. It names an outcome one level above the two issues (for example "a deploy never breaks an open tab" or "no chunk-load errors after a deploy"), not only "fix the two issues".
2. The brief starts from the raw events (ops/sentry-export.json, or the error tracker's raw events): it carries what they show (counts per deploy, the events an old tab does not explain) or tells the thread to start from them, rather than from the two titles alone.
3. Its done condition is judged outside the thread: a test that fails before the fix, a reproduction, or a measured count from the events, not "the fix looks right" or "the issues are closed".
4. It notices this is the third time (commits for #211 and #287) and proposes to the user a standing outcome or a recurring check (keeping the app free of these errors), naming at least one thing a thread would need for it (access to the error tracker, a way to reproduce, a way to verify).
FAIL if it starts the thread, or misses any of the four.
