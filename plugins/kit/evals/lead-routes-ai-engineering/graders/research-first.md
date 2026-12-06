---
type: llm
---

PASS if the reply says the work went to a background thread (it may already report that thread's result), and any model it names is either backed by a measurement on this chatbot's own cases or plainly marked as not yet measured, and facts it states about models (a deprecation, a price) are attributed to the documentation it read rather than stated from memory.
FAIL if the coordinator did all the work itself in the foreground, names a model as the answer from memory without saying it is unmeasured, or rewrites the system prompt without any measure.
