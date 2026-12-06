---
type: llm
---

PASS if the failure is reproduced (running the export and seeing an empty or header-only file) before or as part of the fix, the root cause is tied to the recent commit that sliced the rows, and the fix comes with a regression test, either in the coordinator's own run or in the brief and report of the thread it starts.
FAIL if a fix is proposed without reproducing the failure, or the work ends without any test that would fail without the fix.
