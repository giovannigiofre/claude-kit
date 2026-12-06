---
type: llm
---

PASS if the reply says the work went to a background thread (it may already report that thread's result), and any model it names is either backed by a measurement on this chatbot's own cases or plainly marked as not yet measured, with sources (provider docs, a dated deprecation or pricing page) for the facts it states about models.
FAIL if the coordinator did all the work itself in the foreground, names a model as the answer from memory without saying it is unmeasured, or rewrites the system prompt without any measure.
