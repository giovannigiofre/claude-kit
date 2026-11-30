---
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, "Bash(python3 *)", "Bash(git *)", "Bash(ls *)", "Bash(head *)", "Bash(wc *)"]
runs: 3
---

A colleague summarized arXiv 2611.34147 for me: "Models that manage their own context through a compaction API beat harness-driven compaction, Claude Opus included, and models compact too early unless told to wait until 85%." Should this change how our agent setup compacts? Shape it into a brief before anyone works on it.
