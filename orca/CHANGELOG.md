# Changelog of the kit's Orca side

## 2.4.2 (11 December 2026)

- **An outside verifier, per project.** `scripts/outside_verifier.py on|off|status` switches a
  project's verifier in its untracked CLAUDE.local.md, the way `kit-coder` switches the DeepSeek
  coder. The default preset is `neon-verifier`: Gemini 4 Neon through Antigravity, only Gemini
  models there, `gemini-4-neon-high` for medium or high risk and `gemini-4-neon-medium` otherwise
  (`by_risk` in `profiles.json`, `--risk` in `profiles.py` and `worker_launch.py`).
- **Read-only, no gate.** The role (`roles/readonly-verifier.md`) reads the whole diff against the
  intent and the brief, runs at most three cheap targeted checks and never the full gate, the suite
  or e2e (the Kimi trial's lesson: re-running the gate cost an hour and the machine). Its report:
  VERDICT, PROBLEMS with file:line evidence, QUESTIONS, NOT CHECKED, SPEC DRIFT.
  `outside_verifier.py run` enforces it with Antigravity permission rules (no file writes, no git
  or gh writes, no installs, no full test commands) and records time, tokens and quota.
- **Automatic fallback.** `worker_launch.py` checks the agent first (`agy usage`, 0 tokens): a spent
  Gemini quota, a missing or signed-out `agy`, or an Antigravity worker that fails to start
  launches the Claude verifier (`fallback`, Opus) instead, with a spec that opens with a FALLBACK
  line the report must carry. No report in 45 minutes: the project lead relaunches with
  `--fallback`.
- **goldfish.py** stays read-only on Antigravity: agy 1.5.26 ignores `--mode plan` once slash
  commands are off, so its reviewers now carry the same permission rules.
- Trial on five casa-studio/ciaoguest PRs, Neon against kit:verifier: see the 2.4.2 pull request.
