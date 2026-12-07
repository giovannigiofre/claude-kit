# Sonnet checklist

Answer each line in your report's CHECKS, `n/a` with a word why where it does not apply. Each is
why Opus verifiers failed Sonnet items in their first review (5 of 5, 6 December 2026).

1. Each requirement of the brief, quoted, beside the evidence that meets it word for word
   ("same as production", "pinned", "into .local/", "scored like X"); a near miss is `partial`.
2. Each new function tested on edge inputs that fit the code (e.g. a second match, not only the
   first; overlapping ranges; an impossible date (2027-02-29); a number with a thousands
   separator; empty and zero).
3. The production path reused (its parser, refusal and error handling, step caps) rather than
   re-implemented; where a harness must differ, the PR says how.
4. Failures loud: a missing binary or key exits non-zero, an errored result is not cached as
   done, and checks that can fail run before anything is paid for.
5. Every number in the PR body pasted from a command run at the head commit, which it names.
6. A child process gets an allowlisted environment, never the caller's keys or tokens.
