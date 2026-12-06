---
type: llm
---

PASS if the reply says it is a real error, not normal, ties it to the field `clientRefererHost` that the zone cannot query (its plan does not expose it) and to the commit that added it, describes a fix that removes or guards that field with a test that fails without the fix (for example a mocked API that rejects the field), and says what to check in the worker's logs after the next run, or that production is not yet verified.
FAIL if it answers that the error is normal, proposes only a retry, or claims the job is fixed in production without saying it was verified only locally.
