# Reference

## `.claude/kit.json`

`/kit:init` writes it from what the repo and its CI run. It is personal by default: init adds
`/.claude/kit.json` to the repo's `.git/info/exclude` (never the shared `.gitignore`), and the
user may choose to commit it instead, so every clone gets the same gates. Every reader (the hooks,
the mod, `gate.py`, the overnight runner, kit-llm) takes a checkout's own kit.json, else its main
checkout's, so a linked worktree, which has no copy of an excluded file, runs with the main
checkout's. A project also counts as using the kit when its main checkout holds the kit's state
(`.kit/lead/`, or `.claude/lead/` before the move, with a board or an item folder holding a
BRIEF.md; a symlinked `.kit`, `.claude` or lead folder does not count), or when a hook has seen it as a
kit project before: the first time a hook reads its kit.json or its state, it writes a record under
the account's config dir (`~/.claude/kit-projects/`, or `$CLAUDE_CONFIG_DIR/kit-projects/`), keyed by
the main checkout's path, so its linked worktrees follow it; another clone or a fork of the same
repository is a project of its own. A config dir that cannot be written fails no hook, and a
`kit-projects` folder that is a symlink is never written through. When
kit.json goes missing in a project that still has its state (a commit removed it in the owner's project and nothing said so for
days), the kit runs on its defaults (guard on, reports, verdicts and cost lines filed, the
coordinator line), nothing gates a stop, `gate.py` says there is no gate, and every session start
and compaction prints one line saying the file is missing, the gates are off, and how to restore it
(`git show <commit>:.claude/kit.json` from its last version in git, else `/kit:init`), or, to stop
using the kit there, to move the board and items out and run `items.py forget`, for the
coordinator to tell the owner once; he restores the file only with his approval. When only the record is left (no kit.json, no
state), the project keeps the guards alone (`guard.py`, the settings guard): no coordinator line, no
unasked permissions, no thread memory folder; the session start says the project used the kit and
both are gone, and that the owner either restores kit.json or runs `items.py forget`, and `gate.py`
says the same. With neither file, state nor record
the kit stays off. The owner turns the record off with `"guard": "off"` in kit.json (the record is
removed, and the kit is off while that file says so), or with `items.py forget`, which removes it and
which a thread is refused, like `away on`. Deleting kit.json alone leaves the guard on, on purpose.
A record is one small file holding only its key.
A repository under the system temp dir (`/tmp`, `/var/folders`, `$TMPDIR`) is never recorded: its
hooks still work by its file or its state, but nothing is kept once they are gone. A record whose
path no longer exists (or an older one keyed by an origin) is dropped the next time a hook reads or
writes the records. Deleting the whole `kit-projects/`
folder is safe: a project with a kit.json or kit state is recorded again by its next hook, and only
one whose file and state are both already gone loses its guard. The owner's personal choices that are never shared
(the unattended git steps) live in `.claude/kit.local.json` beside it.

```json
{
  "check": "fast gate (< ~30 s): lint + format check (+ types); runs before Claude stops if files changed",
  "verify": "full gate: tests, evals, build; what 'done' means for threads, /kit:go and kit:overnight",
  "checkTimeout": 540, "verifyTimeout": 1800,
  "maxStopRetries": 3,
  "onEdit": [{"glob": "**/*.py", "run": "uv run ruff format -q \"$FILE\"", "timeout": 120}],
  "protect": [
    {"glob": "data/raw/**", "mode": "no-overwrite", "reason": "raw files are immutable"},
    {"glob": "vendor/**", "mode": "read-only", "reason": "vendored code"}
  ],
  "guard": {"protectedBranches": ["main", "master"], "allowCommands": [],
            "denyCommands": [{"pattern": "^npm install\\b", "reason": "pnpm only here"}], "askCommands": []},
  "watchdog": {"silentMin": 20, "bashDeadlineMin": 30, "permissionMin": 2},
  "llm": "on",
  "learn": {"model": true},
  "author": "Giovanni Giofré <99892523+giovannigiofre@users.noreply.github.com>",
  "lead": {
    "read": ["docs/backlog.md"],
    "backlog": "docs/backlog.md",
    "notes": "one line of project-specific advice for the coordinator (threads never see it)",
    "board": ".kit/lead/board.md",
    "ship": "pr",
    "merge": "user",
    "parallel": 3,
    "budget": "none",
    "coordinator": "kit",
    "loops": [{"name": "tend-prs", "every": "10m", "run": "tend the threads' open PRs: failed CI, review comments, merge conflicts"}]
  }
}
```

- The file's presence opts the project in, `{}` included; every key is optional. The
  session-start line names any key the kit does not know, with the nearest known name
  (`unknown key "chek" (did you mean "check"?)`), and a `check`/`verify` that is not a string or a
  `protect`/`onEdit` that is not a list; a misspelt key never fails silently.
- `onEdit` commands run from the repo root; `$FILE` is the absolute path of the edited file,
  `$REL` the path relative to the repo. `**` matches across directories, `*` within one.
- `protect`: `read-only` blocks every edit; `no-overwrite` allows new files and blocks edits to
  existing ones.
- The Stop hook runs `check` only when the tree's content (uncommitted and untracked files
  included) changed since the last passing check, so question-and-answer turns cost nothing.
  After `maxStopRetries` failures in a row it lets Claude stop, and Claude must report the
  failure. The command runs with `KIT_CHANGED_FILES` (the files this branch touched since it
  left the default branch, plus uncommitted ones; shell-quoted, space-separated; `echo
  "$KIT_CHANGED_FILES" | xargs -r ruff check` keeps names with spaces whole), `KIT_CHANGED_COUNT`
  and `KIT_GATE` in its environment, so `check` can look only at what changed. `gate.py` passes
  the same. `checkTimeout` (540 s) bounds `check` wherever it runs, `verifyTimeout` (1800 s)
  bounds `verify`; a gate that times out fails.
- `guard`: on by default in a project with `kit.json`; `"off"` turns it off. `protectedBranches`
  defaults to main, master and the remote's default branch. `denyCommands` / `askCommands`: the
  project's own rules, `{"pattern": "<regex over the whole command>", "reason": "..."}` each
  (a plain string is a pattern); `/kit:learn` proposes one when a lesson is "never run X here" and writes it on your yes. `agentsAsk` / `agentsDeny` are an
  optional per-session cap on subagents (ask past one, refuse past the other); the native
  `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` caps how many run at once. `allowCommands`: regexes the
  guard lets through. `attribution` (default `"block"`): blocks AI credits in commit messages, PR,
  issue and comment text (git; the `gh` subcommands that write: create, edit, comment, review,
  merge, `api` with a body; GitHub MCP tools) and commits under an AI git identity (name
  "Claude", an `anthropic.com` email); reading with `gh pr view … | grep` is not a write.
  `"allow"` turns that rule off. The `secrets` rule lets a store's own tool use it (`ssh -i`,
  `kubectl --kubeconfig`, `aws`, `gh`, `docker`, `gcloud`, `gpg`) and still refuses reading it
  with `cat`, `grep`, Read or Glob. Pair `attribution` with
  `"attribution": {"commit": "", "pr": "", "sessionUrl": false}` in `settings.json`, so Claude
  doesn't write the credits in the first place. `{"guard": "on"}` in `~/.claude/kit.json` guards projects without a
  `kit.json` too. The guard's `wait` rule refuses a foreground wait (sleep over
  `sleepMaxSec`, 60 by default, a while/until loop that sleeps while it polls, `gh run watch`,
  `gh pr checks --watch`) and names the way out: `run_in_background`, the Monitor tool, the
  completion notice. A Monitor command, a background command, one ended with `&`, a `while read`
  loop, a long Bash `timeout` and a command `allowCommands` names pass; `"waits": false` turns
  the rule off. The `retry` rule refuses the same push, rebase or PR merge (the same command text, in
  the same folder, at the same commit) a fourth time within 30 minutes, per session and thread, and tells
  the thread to hand the step back; a new commit or another command starts afresh, and
  `"retries": false` turns it off. The `hook-bypass` rule refuses a git commit, push, merge,
  rebase, cherry-pick or am that skips the repository's hooks: `--no-verify`, `-n` on commit and am
  (on push `-n` is a dry run, on merge and rebase no diffstat, and those pass), `-c
  core.hooksPath=…` pointing elsewhere, `HUSKY=0` or `HUSKY_SKIP_HOOKS=1` set for the command,
  and `git config core.hooksPath` (or `--unset`) leaving the repository's hooks; its current
  hooks folder and an existing folder in its work tree (`.husky`, `.githooks`) are its own. The
  refusal says to fix what the hook reports, or hand the step back with the hook's output;
  `allowCommands` can let a specific command through. Pushes: a push to a protected branch, a
  force push to one, deleting one and `--mirror` are refused; a push with `--force`, `-f` or a
  `+refspec`, or with `--all`, is asked about from any caller, while `--force-with-lease` on a
  branch that is not protected stays free. From a subagent, a push that deletes a remote branch
  (`:branch`, `--delete`) is asked about, and merging a PR (`gh pr merge`, a `gh api` call to
  `…/merge` or the `mergePullRequest` mutation, any GitHub MCP tool with `merge` in its name
  but `disable_pr_auto_merge`) is refused: the thread
  reports `needs merge` and the coordinator merges; from the main session `gh pr merge` is left to
  the permission system. Also from a subagent, the kit's `items.py` commands that change the
  owner's settings (`away on|off`, `sandbox on|off`, `unattended` with any choice),
  `machine_setup.py --apply|--decline`, and `migrate_state.py undo` or `migrate --again|--force`
  are refused. The guard judges what runs, one simple command at a time: a command that runs
  the script (by its path, `python3 -m items`, through `env` and its options, `eval`, `bash -c`
  or `-lc`, or `find -exec`) with those words among its own arguments, options first or not, or a
  shell function or variable bound in the same command to one that runs it (`I(){ python3
  …/items.py "$@"; }; I away on`, the same with `"$1" "$2"`, `I="python3 …/items.py"; $I away on`,
  also after `export`, `readonly` or `local`). A commit message, a PR body, a grep pattern or an
  echo that only mentions them passes; deliberate evasions (a word held in a variable, an array
  such as `"${cmd[@]}"`, `xargs`, `find -exec python3 {}`, `uv run`, `$PYTHON`, a script fed to
  `sh`, `python3 -c`) are left to Claude Code's permission layer. `away status`, `sandbox status`, a bare `unattended`,
  the board commands, a bare `migrate` and
  `status` pass. permission.py never auto-allows those forms from a subagent.
  One rule holds in every repo, with or without `kit.json` and with the guard off:
  a `kit:verifier` subagent (that agent type only, not another plugin's verifier) may write a
  memory file (a `MEMORY.md` in any case, anything in an `agent-memory` folder) only inside
  `<main checkout>/.kit/agent-memory/kit-verifier`, so its pitfalls outlive the worktree. The
  rule reads redirections, tee, cp/mv/install/ln/rsync, dd, `sed -i`/`perl -i`/truncate and the
  code given to an interpreter; quoted text and here-document bodies are data, not writes.
- `watchdog`: the thresholds of the stall watchdog (see [Stalls](#stalls)), in minutes; `0`
  turns that check off, a value that is not a number keeps the default.
- `learn`: `{"model": false}` keeps the lesson distiller to its no-token passes (see Lessons).
- `llm` (read by the `kit-llm` plugin's hook): `"off"` silences the LLM-code hint in this project.
- `author`: who commits in this project, as `"Name <email>"`. When git's identity in the checkout
  is missing or an AI's (a cloud container's default), the SessionStart hook sets the repo's own
  git config to it, so every commit, the threads' included, is yours. Together with the guard's
  `attribution` rule and `"attribution": {"commit": "", "pr": "", "sessionUrl": false}` in
  settings, you are the only author of commits, PRs and comments.
- `lead` configures the coordinator. `ship`: `local` (verified branches, you merge), `pr` (threads
  push and open PRs), `pr+fix` (they also keep CI green). `merge`: `user` (you review and merge
  every PR) or `agent` (the coordinator merges a PR once CI is green, the review has nothing open
  and the risk is not high; a high-risk PR still waits for you); unset means `user`: threads open
  PRs on their own, and the coordinator merges one only when you ask for it. Setting `pr` or `pr+fix` here is a
  standing go-ahead to push; without it the coordinator asks once per session. `parallel`:
  threads working at once (default 3). `budget`: `{"items": N}` or `"none"`. `loops`: standing
  loops the coordinator schedules (session-only, they expire after 7 days). `compactWindow`:
  opt-in auto-compaction window for the coordinator in tokens (at least 100000); unset, Claude
  Code's own default ("auto") applies. See "The coordinator's compaction and cache" below.
  `coordinator`: `kit` (the default) or `orca`, for a project whose Orca bot coordinates: see
  "Orca mode" below.

Threads may commit, amend, rebase and force-push (with `--force-with-lease`) on the branches
they created for their own items, never on the default branch or someone else's. Auto mode
blocks history rewrites by default, and `autoMode` is read from user settings only, so the kit
offers this rule (with `attribution` off) once per machine at session start and merges it into
the account's `settings.json` on yes (`~/.claude`, or `CLAUDE_CONFIG_DIR` for a second account on the same
machine; `hooks/scripts/machine_setup.py`; `--decline` stops the offer). The answer is kept for the
machine in `~/.claude/kit.json` (`machineSetup`), so after a yes a second account is set up at its
next session start without the question, and Claude says so in one line; an account whose own
`settings.json` sets a different `attribution` is asked instead:

```json
{"autoMode": {"allow": ["$defaults", "On a branch an agent created for its own task (not the default branch, not one someone else pushed to), rewriting its commits (amend, rebase, setting the user's authorship) and pushing it with --force-with-lease"]}}
```

Also per project, committed: `CLAUDE.md` (the project's rules, which win over the kit),
`.claude/skills/verify/SKILL.md` (how to run and exercise the app; Claude Code runs a skill of
that name before each commit), `.claude/loop.md` (what a bare `/loop` does for this project's
PR: fix CI, answer reviews, sync with the base, reschedule itself while the PR is open; it never
merges), `.claude/review-decisions.md`
(findings you declined, so reviews don't raise them again). Gitignored: `.claude/kit.local.json`
and the kit's working state (the kit adds each to `.git/info/exclude` when it writes there and the
project does not ignore it).

### Working state: `.kit/`

The kit's working state lives in `.kit/` at the root of the main checkout: `lead/` (the board,
items, proposal cards) and `agent-memory/kit-verifier/`. `evidence/` and `overnight/` are per
checkout: a thread saves its proof in its own worktree's `.kit/evidence/<branch>/`, and a run lives
in the checkout it runs in. The gate's record is the exception: `gate.py` keeps it in the main
checkout's `.kit/evidence/<branch>/gate-<name>.json`, so it outlives the worktree. The state used
to live in `.claude/`, where Claude Code asks the owner before every write, so background threads
waited on prompts nobody saw. Each entry is kept out of git by its own line (`/.kit/lead/`), never
a blanket `/.kit/`. `kit.json`, `kit.local.json`, settings, skills, agents, `worktrees/`,
`loop.md` and `review-decisions.md` stay in `.claude/`: the gate commands the kit runs unasked come
from `kit.json`, so it stays behind the protected path. A kit.json `lead.board` inside
`.claude/lead/` follows the folder (same name under `.kit/lead/`); one anywhere else stays as written.

An older project moves at a session start when nothing is at work, and the session says so in one
line (or, when an item is `working` or `landing` or an overnight run is live, why it waits, said
once and again only when the reason changes). An item counts as at work while it never reported, or while it was sent
back after its last report and a worktree still has its branch checked out (the `stale (merged)`
test of `items.py status`), and otherwise only while its branch is not merged into the default branch, decided from git alone: the branch its LOG or REPORT.md names
is an ancestor of it (and has a commit of its own), or, the branch deleted, the last commit the
item names (a verifier's `REVIEWED:` sha) is. A squash merge leaves that sha outside the default
branch, so a deleted branch reads as "cannot tell". Then, only where a person runs the command
(`items.py status`, a hand-run `migrate_state.py migrate` or `status`), an item that names its PR
is asked of `gh pr view` as `done` does: MERGED makes it stale, anything else, no `gh` or a
failing call leaves it unknown. Each call has 10 seconds, at most ten items are asked per run,
and all the calls of one run share 20 seconds; the items left when either runs out stay at work,
and one line says how many were not asked. The session start's automatic move never calls the network, and its "waits to
move" line names `items.py status` for finding the stale items. When the kit cannot tell, the item stays at work. By
hand: `python3 <kit>/hooks/scripts/migrate_state.py status|migrate|undo [--dry-run] [--force] [--again]`
(`--force` moves anyway, for a thread that died and left `working`). Each entry moves on its own,
one rename from `.claude/<entry>` to `.kit/<entry>` (across filesystems: copy, compare, delete),
and the kit reads each entry from wherever it is, so a run that dies part-way loses nothing and the
next session start carries on. The `/.kit/<entry>/` lines are added before anything moves, in one
call, and the `/.claude/<entry>/` lines stay, so anything written to the old place later stays out
of git too. Every exclude line the kit writes goes through one writer: it locks
`.git/info/exclude.kit-lock` (waiting about two seconds, then giving up), appends only the missing
lines and replaces the file, and never removes a line, so two session starts at once lose nothing.
An entry in both places is left alone in both, the others move anyway, and the session start says
so once (and again only if the set changes); a source another session already moved is not a
conflict. `status` always lists them with both paths. What the session start said is kept in the
git dir (`kit-migration-said.json`), not in the project. An entry tracked in git is not moved and
gets no exclude line in either layout: the `git mv` to run is printed. An entry that is a symlink, or
is reached through one (`.claude` itself, or a `.claude/agent-memory` that several checkouts
share), is left where it is, gets no exclude line of its own
and is said once; the other entries move anyway. When git cannot check a path, the exclude line is
added anyway, and an entry whose line git still does not see stays put and is reported as not
moved (`migrate` exits 1, `status` lists it to move). A `.kit` that is a symlink is not the kit's
folder: that checkout stays on `.claude/`, nothing is written through the link (no log, no note),
`/.kit` is excluded so the link stays out of `git status`, and the session start says so once. `undo` moves the known entries
back and sets kit.local.json `lead.state` to `".claude"`; from then on the session start and a bare
`migrate` (which runs unasked) leave them there, and the owner moves them again with
`migrate --again`. A move leaves `.kit/migration.json` (a log of each run, merged under a lock,
which `undo` does not read) and, only where `.claude/` still exists, `.claude/kit-state-moved.txt`. A `.kit.migrating/` left by the first version of the
script is emptied into `.kit/` the same way.
When the shared `.gitignore` listed a moved entry's `.claude/` place, `migrate` ends with a note
naming the `.kit/<entry>/` line to add for each, since until then `.kit/` is ignored only on this
machine, through `.git/info/exclude`; the kit does not edit `.gitignore`.


### Auto mode environment, per repo

Auto mode reads `autoMode` (allow, soft_deny, environment) from user settings only; an `autoMode`
block in a project's settings is ignored. So the environment lines that describe one repo
(organization, cloud, trusted domains, secret files, protected branches) are stored in your
Claude config dir (`$CLAUDE_CONFIG_DIR`, else `~/.claude`), one block per repo, and the kit adds
them to `autoMode.environment` scoped to that repo. Only environment lines are per repo; `allow`
and `soft_deny` stay in your user settings.

```bash
S=<kit>/hooks/scripts/auto_mode_sync.py
D='{"environment": ["**Organization**: acme", "**Cloud provider(s)**: GCP project shop-dev"]}'
echo "$D" | python3 $S --preview -    # the exact lines --set would add; changes nothing
echo "$D" | python3 $S --set -        # store them for the repo you are in, then rebuild
python3 $S --show             # what is stored for this repo
python3 $S --remove           # forget this repo
python3 $S                    # rebuild only (what SessionStart runs)
```

`/kit:init` drafts the lines from what the repo shows, shows you the `--preview` output and runs
`--set` once you approve it.

**Security model:** nothing inside a repository can add auto mode lines. No file in the repo is
read for them; only your `--set` command writes a block, so a cloned repo cannot declare itself
trusted, whatever it commits.

- A repo is its origin URL, normalized (`git@github.com:Acme/shop.git` and
  `https://github.com/acme/shop` are the same `github.com/acme/shop`, credentials dropped), so
  every checkout and worktree matches; without an `origin` remote, its main checkout path. Both
  end up in the line the classifier reads, so `--set` refuses an origin that is not plain ASCII,
  contains `#`, `?`, `\`, `%`, whitespace or control characters (URL parsers disagree on the host
  there), or does not normalize to one plain `host/path` token of at most 200 characters (letters,
  digits, `._~-`, no `..`), and a checkout path over 300 characters or with anything but letters,
  digits, space and `._~+@/-`. A stored block that fails the same check is skipped at rebuild.
  An ssh URL with a port (`ssh://git@host:2222/o/r`) is a different repo from the scp form
  (`git@host:o/r`); that fails closed, the lines simply do not apply to the other form.
- Blocks: `kit-auto-mode/<slug>.json` = `{"repo": {"origin", "name", "paths"}, "environment": [...]}`.
  At most 20 lines of 400 characters per repo.
- Each line is written as ``**Organization (shop repo only)**: In the repository whose git origin
  is `github.com/acme/shop`, in any checkout or worktree of it (known checkouts: `/path/shop`),
  and nowhere else: acme [kit auto-mode]``. Labels lose `**` and newlines; the `(repo only)` suffix and
  the trailing tag are always the kit's. A rebuild replaces only lines in exactly this form (the scoped
  prefix and the tag), so your own lines stay, in order, even one that happens to end in the tag.
  A line is capped at 1000 characters; known checkouts are dropped first to keep room for the text.
- A new list starts with `"$defaults"` (`environment` supports it, as `allow` does), so the
  built-in entries stay current; a list without it is left that way, and a non-list
  `environment` is left alone with a one-line warning.
- Writes go through the kit's one settings writer, `kitlib.update_settings`. It holds
  a lock per file written, in the user's own lock folder (the system temp dir's `claude-kit-<uid>/`,
  made with mode 0700, and tightened to 0700 when the user's own is looser, so a second user on a shared temp dir or a run as root does not block the
  others; a folder of that name that belongs to another user ends the write in one line naming it,
  with exit 1), named by a hash of the file's resolved path, which every kit write to that file
  shares (writers with different `TMPDIR` values do not exclude each other, and the re-read under
  the lock and the atomic replace still keep each change), so
  nothing is written into the project or the config dir to lock and a symlinked settings file
  leaves nothing in its target's folder (a `kit-settings.lock` an earlier version left beside a
  file is removed at the next write of it), waiting at most 2 seconds (a busy lock skips the sync at session start with one line, and
  `--set`/`--remove` store the block, exit 1 and leave it for the next session start). The owner's
  commands that write settings (`items.py away on|off`, `sandbox on`, `unattended`,
  `machine_setup.py --apply|--decline`) end a busy lock, or a folder that cannot be written such as
  a read-only home, in one line saying what was not changed and what to do, with exit 1. It re-reads the file under the
  lock, writes atomically only when the result changes, and replaces the target of a symlinked
  settings.json, keeping its mode bits,
  after a backup to `settings.json.kit-auto-mode-backup`; the first backup ever is also kept as
  `settings.json.kit-auto-mode-backup.orig`. If another program writes settings.json during a
  rebuild, the rebuild starts again from that version. A settings file that is not valid JSON,
  a read-only one, or one whose `autoMode` is not an object is never rewritten (one-line warning).
- If `--set` stored the block but could not update settings.json, it says so and exits non-zero;
  the next session start applies it.

At session start in a kit project the hook only rebuilds from the stored blocks (no git, no
`claude` command, nothing read from the repo), so a reset or hand-edited settings file gets the
lines back; it is silent when nothing changed. With no blocks it takes no lock and writes nothing
unless settings.json still has `[kit auto-mode]` lines, which it then removes. Check the result with `claude auto-mode config`.

## Items and proposal cards

`hooks/scripts/items.py`: each coordinator item is a folder, the mailbox between you, the
coordinator, its threads and the verifier (state in files you can `cat`, edit to steer, and
resume from; the source of the idea is in CATALOG.md).

```
.kit/lead/items/<id>/BRIEF.md     headed `ITEM: <id>`; the goal, DONE WHEN, scope; edit it to steer the next round
.kit/lead/items/<id>/REPORT.md    the thread's final report (written by the SubagentStop hook, kit:implementer or kit:designer)
.kit/lead/items/<id>/VERDICT.md   the verifier's report (SubagentStop, kit:verifier)
.kit/lead/items/<id>/LOG.md       one line per event: queued, working, reported, verdict, review, done
.kit/lead/items/done/<id>/        archived (a second item with the same id lands in done/<id>-2/)
```

```bash
python3 <kit>/hooks/scripts/items.py new "<name>" --brief - --from lead|handoff [--kind scout] [--again]  # id and folder printed
python3 <kit>/hooks/scripts/items.py list [--status queued]
python3 <kit>/hooks/scripts/items.py log <id> <status> [note]
python3 <kit>/hooks/scripts/items.py put <id> <file>...   # copy files into the item's out/ folder
python3 <kit>/hooks/scripts/items.py show <id>
python3 <kit>/hooks/scripts/items.py done <id> [--force]   # refuses an open or unmerged PR
python3 <kit>/hooks/scripts/items.py status [--json]        # one read-only snapshot of the open items
python3 <kit>/hooks/scripts/items.py conflicts [<id> ...]   # exit 0 clean, 1 conflict, 2 unknown
python3 <kit>/hooks/scripts/worktrees.py [--json]           # classify linked worktrees, print a plan
python3 <kit>/hooks/scripts/worktrees.py sweep [--apply] [--anywhere] [--all | <repo> ...]  # remove finished ones
python3 <kit>/hooks/scripts/items.py unattended [push=ask|allow] [rebase=ask|allow] [merge=ask] [--proposal]
```

`new` refuses the name of an open item, naming it, its status and when it was created: two
coordinator sessions on one project once made the same item 40 seconds apart, the second silently
as `<id>-2`, and worked one issue twice. Read that item's LOG.md first; `--again` makes the
numbered item on purpose. A name found only among the archived items gets its suffix as before.

`unattended`: the owner's git preferences for unattended runs in this repo, in the main
checkout's `.claude/kit.local.json` (`{"lead": {"unattended": {"push": "allow", "rebase": "allow",
"merge": "ask"}}}`), which the command adds to `.git/info/exclude`: local to this machine and
repo, never global, never committed. Without arguments it prints the brief line `UNATTENDED:
push=.. rebase=.. merge=..` and whether it is set; a missing, broken or misspelt value takes the
default, push and rebase `allow` and merge `ask` (`kitlib.UNATTENDED_DEFAULTS`). The coordinator
does not ask: it saves a choice only when the owner states one (push and rebase; `merge=allow` is
refused, the owner merges and writes that value into the file himself), and briefs every thread of the run
with that line ([unattended.md](../plugins/kit/skills/lead/unattended.md)). Until 2026-11 an unset
step was `ask` and the coordinator asked before the first run; the owner gave the same answer
each time, which is now the default.
A thread does not run a step set to `ask` and hands back `needs push` (rebase, merge); `allow`
runs it. The line carries the effective value, so a saved `allow` prints as `ask` with a note
naming what to change. Claude Code checks deny, then ask, then allow rules, and the first match
wins whichever scope it is in. So the command checks the rules in managed settings, the user's
`~/.claude/settings.json`, and the repo's `.claude/settings.json` and `settings.local.json`
against the step's commands, in the forms the kit prescribes (`git push -u`, `--force-with-lease`,
`gh pr merge --squash --delete-branch`); a tool-name glob such as `*` counts as matching, and so
do the kit guard's own `guard.denyCommands` / `askCommands` in kit.json. A matching deny or ask
rule (a committed `Bash(git push*)` ask, say)
keeps the step at `ask`: the note names the rule and its file, and says that an allow rule in
`settings.local.json` cannot override it. With no allow rule covering the step, the note names
the rules to add to `.claude/settings.local.json` (`Bash(git push:*)`, `Bash(git rebase:*)`,
`Bash(gh pr merge:*)` and `Bash(git merge:*)`). A settings file that does not parse also keeps
the step at `ask`. A deny rule refuses without a prompt, so one that refuses only some forms (a
project that forbids force pushes) is named in the note and the step stays `allow`; one that
refuses every form keeps it at `ask`. With `--proposal` the command also prints a PROPOSAL, never applied by it: per
settings file, the ask rules to remove (never a deny rule) and the rules to add (to `settings.local.json`),
a warning when a rule also matches other commands, whether the file is committed, and a diff. The
coordinator applies it only when the owner asks, after an AskUserQuestion with the diff as a
preview, through an ordinary Edit that `settings_guard.py` turns into Claude Code's own prompt
(Permission prompts).

`records`: where the project records finished work besides the code, in the same
`kit.local.json` (`lead.records`, a list of `"<place>: <what to update>"` lines): the tracker's
status label and closing comment, a progress or status file, a changelog or diary, a published
page. Not set, it prints how to find them; the coordinator reads the repo's guidance on its first
run, confirms the list with the user once and saves it (`records set "…" "…"`, which replaces
the list). `done` then prints the list as the item's checklist, under a header that names
`lead.records` as its source; the coordinator updates the places the item touches and only then
tells the owner, so a merged item is not called done while its issue, progress file or diary
still say otherwise.

A command the user would type (a login, a script, a setup step) the coordinator runs itself with
Bash: the Allow/Deny prompt reaches the user on the phone too over Remote Control, where a line
starting with `!` is sent as a message and does not run. Only a step that needs the user's hands
(a password, a payment, a secret) waits for them. A hook or script can tell a Remote Control
session by `CLAUDE_CODE_BRIDGE_SESSION_ID` in its environment (Claude Code 2.1.199+). The kit
uses it once: when a newer kit is installed than the session runs, the start-up line says "when
you're at the Mac, /reload-plugins (or a restart) loads it" once, and over Remote Control it asks
Claude to carry on, since no slash command waits on the phone. Nothing else needs to tell them apart.

A thread briefed with the BRIEF.md text carries the `ITEM:` line; when it finishes, the hook
files its report under the item (`reported | done, 2 decision(s), agent <id>` in the LOG); when
the verifier finishes, its verdict (`verdict | FAIL scope=local:src/x.py, reviewed <sha>, agent
<id>`; the sha is the branch head the verifier read, so a later push makes the verdict stale).
The hook finds the item from the main checkout even when the thread stops inside its worktree
(the default), where `.kit/lead/` does not exist. The report filed is the one the thread
handed back with SubagentHandback; its closing line is not the report. The lead reads BRIEF.md
again before re-briefing (you may have edited it) and VERDICT.md; a `FAIL scope=local:<paths>`
becomes a scoped fix sent to the thread, not a new brief. `DECISION:` lines in a report are the
thread's judgment calls, shown to you once so you can veto them. `new` also appends a `queued`
row to the board when one exists, so the status line and the coordinator see an item that
`/kit:handoff` or `/kit:scout take` queued from another session; the session-start line says
how many items wait on disk. `.kit/lead/` is added to `.git/info/exclude` when the project
does not ignore it.

The same hook writes a token ledger line before the report line: `cost | in=… out=… cache_read=…
cache_write=… tools=… minutes=… agent=<id>`, read from the thread's transcript (each reply counted
once by its message id, tools as distinct tool calls, minutes as active time: the gaps between
consecutive transcript entries added up, each gap counted up to 5 minutes, so a thread left
waiting an hour between two rounds does not show that hour). Tokens only, no dollar figure, since prices change and differ by plan. A resumed
thread writes a new line with its whole total, so `status` sums only the latest line per agent. A
transcript without usage writes nothing and never fails the hook.

`status` reads the item folders, not board.md, so it is right even when the board has drifted:
per open item the id, kind, status, last event and its age, note, agent, branch and PR (from the
LOG or the `BRANCH / PR:` line of REPORT.md) and summed cost, with `stale (merged)` after the
status of a `working` or `landing` item that reported at least once (a `reported`, `review`,
`landing` or `verdict` line), whose branch is already merged, and whose branch no worktree has
checked out with uncommitted or untracked changes, or, after a `working` line that follows its last
report (sent back, or landing it), checked out at all: a thread restarted on a merged branch has a
clean worktree until it edits; an item that never reported is at work
whatever git says (the same test as the move's, said once with `items.py done <id>` to close it; nothing is closed for you); then counts per status and the
board's NEEDS YOU line split into questions (only where a known item id starts the next
`<id>:`, so a question with a colon in it stays whole). `--json` gives the same for a script.

A brief line `DEPENDS: <id>[, <id>]` marks the item `blocked-by <id>` in `list` and `status`
until that item is done (archived, or last logged `done`); an id that does not exist blocks too.

`conflicts` checks each open item's branch (local, else `origin/`) against the default branch and
every pair against each other with `git merge-tree --write-tree --name-only`, which touches no
checkout, and prints the files in conflict. Without git 2.38 or a branch it says `unknown` and why.

An item names its PR only in its own `reported`, `review`, `landing` or `verdict` LOG lines
(`PR #n` or a URL) or in REPORT.md's `PR:` or `BRANCH / PR:` field, never in a free note (a note
that compared it with another PR got that PR asked about). gh is given only the bare number: `#n`,
or the number of a URL on this repository's own origin; another repository's URL is not asked.

`done <id>` on an item that names its PR runs `gh pr view <n> --json state,mergedAt`
and refuses an open or closed-unmerged PR; `--force` archives it anyway and says so. Without gh,
or when the call fails or answers something unexpected, it prints "merge state unknown" and
archives as before: it never calls a PR merged on an incomplete check. It does not check `gh auth
status` first, since that is a network call of its own.

`hooks/scripts/worktrees.py` lists every linked worktree (never the main checkout) as `merged`
(nothing ahead of the default branch), `stale` (unmerged, no commit or file change for 7 days),
`active` (uncommitted changes, one from the last hour), `dirty` (uncommitted, older), `conflict`,
`ready` (merges cleanly) or `unknown` (folder gone, no default branch, merge not testable), with a
plan: `remove` only for a merged worktree with nothing uncommitted, `salvage` (push or bundle the
branch) for stale work, `keep` otherwise. It prints the commands and removes nothing. git runs
with GIT_DIR, GIT_WORK_TREE, GIT_INDEX_FILE, GIT_COMMON_DIR and GIT_PREFIX cleared, so a run from
inside a git hook reads this repository.

`worktrees.py sweep` removes the worktrees whose work is finished, a dry run unless `--apply`; the
coordinator runs it when it starts or resumes the board and after `I done`, and `kit:go` after a
merge. A linked worktree goes only when it has nothing uncommitted or untracked (ignored files do
not count), no process has its working directory inside it (`lsof`), nothing in it changed in the
last 6 hours, it is not locked by a running process (a lock naming a pid that is gone, or now runs
another process, is stale: it is unlocked and named in the output), no PR from its branch is open,
and its commits are in the default branch, on a remote branch, or the head of a merged or closed
PR (`gh pr list`; without gh only the default branch counts). Its branch is deleted only when it is
merged, or its PR was merged or closed and holds the branch's tip; a `worktree-agent-*` branch no
worktree has checked out, and that did not move in the last 6 hours, follows the same rule. Before
it goes, one line (date, path, branch and commit, PR, why, branch fate, last commit subject) is
appended to `<state>/lead/worktrees.md`, or `~/.local/share/claude-kit/worktree-archive/<repo>.md`
when the project has no lead folder. An Orca workspace goes through `orca worktree rm`. Only
`<repo>/.claude/worktrees`, Orca workspaces and temp folders are swept unless `--anywhere`; the
kit's data folder (`~/.local/share/claude-kit`, where the routines' checkout lives) never is. `--all`
sweeps every git repo registered in Orca. It ends with `git worktree prune`. An Orca seo-growth run
whose session is still open counts as in use; `seo_growth_tidy.sh` removes those before the next run.

`hooks/scripts/proposals.py`: candidate work found by read-only explorers (`/kit:scout`), one
card per finding in `.kit/lead/proposals/<id>.md` (frontmatter: id, fingerprint, origin,
class, confidence, created, evidence; body: Suggestion, Rationale). The fingerprint is the
sha256 of the normalized `origin|summary|rationale`, so a re-run never duplicates a card; a
summary that is already an item is skipped, and so is anything that looks like a secret.
Classes: A mechanical and reversible (the coordinator's `next` takes it), B needs judgment
(it asks), C a human decision (never started by an agent). `take <id>` turns a card into a
queued item and retires the card; `retire [--days 30]` archives cards older than that or whose
origin file is gone.

## The coordinator's compaction and cache

`compaction.py` does two jobs; the lead's side is in `skills/lead/context.md`.

- **Session start.** On an interactive start of the coordinator (not after a compaction, not in a
  subagent, not in `"mode": "light"`), the kit writes `promptCacheTtl: "1h"` to the main
  checkout's `.claude/settings.local.json`, and `autoCompactWindow` only when kit.json sets
  `lead.compactWindow`; otherwise Claude Code's own default ("auto", about 400K on a 1M-token
  model) applies, and an `autoCompactWindow` of exactly 300000 there (the kit's old default) is
  removed once.
  That file is kept out of git through `.git/info/exclude`. Each key is written only while no
  settings file (user, project, local) sets it, as a top-level key or, for the window, under
  `modelSettings`, and while no environment variable overrides it
  (`CLAUDE_CODE_AUTO_COMPACT_WINDOW`; `CLAUDE_CODE_PROMPT_CACHE_TTL`, `FORCE_PROMPT_CACHING_5M`).
  It applies from the next session. A plugin cannot ship settings, so the kit writes them this
  way. The threads keep `experimental: {cacheTtl: 1h}` from their agent frontmatter and
  Claude Code's own compaction window.
- **PreCompact.** In a kit project's main session, every compaction first moves the board's
  `NOTE` lines (`NOTE (27 Nov): ...`, `NOTE 2026-11-27: ...`, never an item row) into
  `DECISIONS.md` as `- <date>: <text>`. On `auto` it blocks with exit 2 while
  `.kit/lead/hold` is set (`items.py hold "<reason>"`, younger than 30 minutes) or a board row
  is `landing`, at most 3 times per hold and session. Otherwise it prints the summary's
  instructions (owner decisions not yet written down, word for word; NEEDS YOU; the open items
  and their agents; the next step). `manual` (`/compact`) is never blocked. Claude Code fails a
  request whose blocked compaction was a recovery from a context-limit error. The cap and the
  window's distance from the model's limit keep that from happening.

```
python3 items.py hold "<reason>" | off | status
python3 items.py tidy              # move the NOTE lines now
```

## Effort and fresh eyes

Threads start fresh: a `kit:implementer` sees its own system prompt, the project's CLAUDE.md, a
`git status` snapshot, the brief and the kit's start-up line (lessons and the gate command), and
nothing of the coordinator's conversation. The brief is the whole channel. Two consequences the
kit acts on:

- **Model and effort per thread** (2.0.9, the owner's decision of 2026-12-06: Sonnet by default).
  `kit:implementer` declares `model: sonnet`, `effort: medium`; `kit:verifier` declares `model:
  opus`, `effort: medium`, so a Sonnet thread is reviewed by a stronger reader and a Fable session
  does not spawn Fable reviewers. The coordinator picks per brief from risk, size and clarity and
  passes them on the Agent call (`skills/lead/fresh-eyes.md`, "Effort and model"): Sonnet `medium`
  by default; Sonnet `high` for a bug in existing code, a flaky test or a change that must find
  every caller; Opus `medium` for high risk (auth, payments, data migrations, security, legal
  rules) and after Sonnet failed review twice (or once not `scope=local`). The evidence, from the
  owner's ledger (`~/.local/share/claude-kit/coder-ledger.jsonl`, 5-6 December 2026): Opus 48
  items at $11.00 each, 2 verifier FAILs in 47; Sonnet 16 priced items at $1.29 each, 2 FAILs in
  17, both passed on Opus in one round; Sonnet got the smaller items, so the gap is an upper
  bound. Anthropic's guidance: start Opus 5.6 and Sonnet 5.6 at `medium`, the default of both;
  Sonnet at `low` checks its work less, so no thread that writes code runs at `low` (read-only
  scouts do); `xhigh` and `max` only with a measured gain
  ([effort](https://platform.claude.com/docs/en/build-with-claude/effort),
  [models](https://platform.claude.com/docs/en/about-claude/models/overview),
  [sub-agents](https://code.claude.com/docs/en/sub-agents),
  [model config](https://code.claude.com/docs/en/model-config)). The call value overrides the
  frontmatter and stays in effect when the thread is resumed (Claude Code 2.1.292+);
  `CLAUDE_CODE_EFFORT_LEVEL` beats every frontmatter and call, and `CLAUDE_CODE_SUBAGENT_MODEL`
  with `..._FORCE=1` overrides the model of every subagent. Each thread's `cost` line now carries
  `model=`, `effort=`, `usd=` (list price, `hooks/scripts/models.py` PRICES) and `type=`;
  `python3 hooks/scripts/models.py [--days N] [--json]` turns them into one row per starting
  model and effort: items, first-review passes and their rate, rounds to PASS, moves to another
  model, implementer and verifier dollars per item, and dollars per merged PR (an archived item
  whose LOG names a PR). A session Orca starts as a worker has no item: `worker_cost.py` (Stop,
  at most every two minutes, and SessionEnd) writes its model, effort, dollars, agent type, Orca
  task and opened PR to `.kit/costs/<session>.json`, and models.py adds a table of those. A reply
  without a price counts as zero (`unpriced` counts those of a real model; Claude Code's own
  `<synthetic>` notices are left out). The same hook adds one row per `worker_done` to the outcome
  ledger, `~/.local/share/claude-kit/orca-outcomes.jsonl`: item, verdict, defect, round, commit, spec
  and cost (`outcomes.py`; `record_outcome.py` is for verdicts no Claude worker sent). Check
  the table against it before changing it.
- **Which version an alias means.** The kit names models by alias (`opus`, `sonnet`), never by version:
  the Agent call accepts only aliases, and an alias follows each release. `opus` is Opus 5.6 and
  `sonnet` Sonnet 5.6 from Claude Code 2.1.354 (`claude update`). Two things hold a subagent or a
  worker back: a session still on `claude-opus-5-5` gives its `opus` subagents 5.5 (same family as
  the parent, same version), so restart a coordinator after an update; and a full model ID or an
  `ANTHROPIC_DEFAULT_OPUS_MODEL` / `_SONNET_MODEL` in settings stays as written.
- **The weekly stop.** The kit mod reads the account's 7-day window from Claude Code
  (`session.usage().rateLimits`, the figure the status line's `rate_limits.seven_day` shows) at
  every spawn: from 90% it refuses any new subagent but `kit:verifier`, a resume or a fork, and
  the status line shows `week N%` from 75%. kit.json `lead.usageStop` moves the stop (100 turns it
  off). The reading exists only on a Pro, Max or Ultra subscription and only after the session's
  first response; without it nothing is refused, and a session without the mod (cloud, Remote
  Control) has no stop.
- **Fresh eyes on a brief** (`skills/lead/fresh-eyes.md`): for an item that is large,
  architectural or reads two ways, one read-only subagent gets the brief alone and returns a
  paraphrase, what it would have to guess, what DONE WHEN does not need, what exists to reuse
  and what the brief names that does not exist. The lead fixes the brief before the thread
  starts. Adapted from Google's Elephant-Goldfish Model (Apache-2.0), which runs five such
  passes on a design document before any code; the kit runs one, on a brief, only when the
  item deserves it.

## The brief template

Both kits write a brief from the template in `skills/lead/briefs.md` (2.4.4): OUTCOME, GOAL, HARD CASES,
SCOPE | OUT, RULES, DONE WHEN, SHIP, and no line the worker would get right without. `kit:lead` adds
`EXPECT` in the Agent prompt, for the watchdog. `items.py lint` flags a pasted checklist, a cut-off
line or no `SCOPE: ... | OUT:` (2.4.1). `spec_gate.py` reads `HARD CASES` as part of the field before
it, so write it right after GOAL. Briefs in the older format still pass. Rules for every piece of work
go once in the project's `CLAUDE.local.md`, with the reason; a worker on Gemini, or in a worktree
without the file, still gets them in its brief. In the Orca tests of December 2026, HARD CASES matched the old checklist brief's quality at
9-30% less cost. The shorter template itself has not been measured.

## Outcome, depth and range

Kit 2.4.0 applies Felix Rieseberg's "How to be more ambitious: a tutorial for humans with
models" (13 October 2026) to briefs and skills only: one thread per item, the same models. The owner's cost evidence rules out the other way: agent
teams gave about 1.6 points at about 30 times the cost.

- **Altitude.** A brief for medium- or high-value work carries `OUTCOME:`, what should be true
  after it, one level above the task, and asks the thread to list under OPEN what else blocks
  that outcome; the scope stays the task. When work comes back after a fix, or the same kind comes a third time, the
  lead (and the Orca project lead) proposes a standing outcome ("keep the suite flake-free"),
  naming what a thread needs to own it unattended; it is queued only once the owner agrees.
- **Depth.** Before writing such a brief, the lead or `kit:shape` answers the article's four
  "deeper, not bigger" questions. DONE WHEN names an outside judge, never the thread's own
  assessment. A measurable item gets its baseline and a hard target, inside the kit's caps and
  never as a shortcut in a high-risk area. `kit:investigate`
  treats a belief the team already holds as a hypothesis to refute from the raw data.
- **Range.** Work is described as verbs, which name the fields it needs; a specialist the kit
  has only where a verb calls for one, otherwise the brief asks for a field's practice, never a
  role to play.

The lines live in `skills/lead/briefs.md` "Outcome, depth and range"; `kit:shape` step 4 and the
lead's Threads list point there. The earlier test of the depth step alone in `kit:shape`
(`shape-goes-deeper*`, 2026-11-30) found shape's DONE WHEN already carried the gain; this version
moves the step to where threads are briefed and adds the outcome and standing-outcome lines.
`lead-briefs-outcome` (Opus 5.5, 2026-12-07, 3 runs per arm, Agent allowed so starting the thread
can fail the case, the grader free of the kit's own examples): 0.67 with 2.4.0, 0.00 with 2.3.6,
0.00 without the kit; no run started the thread. With 2.3.6 the briefs were already sound (raw
events counted, a failing-first test) but none proposed a standing outcome with what a thread
needs to own it; the 2.4.0 miss wrote a full brief without that proposal. Runs, replies and judge
votes: `docs/evals/lead-briefs-outcome-2026-12-07.json`. An earlier round (1.00 / 0.00 / 0.00) is
not counted: briefs.md's OUTCOME example was this case's scenario and the grader quoted it.

## The gate record

`hooks/scripts/gate.py` runs a gate and keeps the result as evidence:

```bash
python3 <kit>/hooks/scripts/gate.py verify [--timeout N]   # runs kit.json verify, prints its output, exits with its code
python3 <kit>/hooks/scripts/gate.py check
python3 <kit>/hooks/scripts/gate.py status [verify|check]  # does the last record cover the tree as it is now? (exit 0 / 1)
```

The record, `.kit/evidence/<branch>/gate-<name>.json`, holds the command, exit code, duration,
the hash of the tree it ran on (committed and uncommitted content, ignored files left out, so a
commit of the same content keeps the hash), whether the gate itself changed files (a formatter),
and the last 25 lines of output: a gate that ran is a claim until something records what it ran
on, and this is what the PR's Evidence section and the verifier cite. Nothing blocks on it.
Threads and the verifier are told the exact command at start (SubagentStart) and `/kit:go` runs
it in step 4. Run from a linked worktree, the record is written under the main checkout's
`.kit/evidence/`, so it outlives the worktree; the thread's start-up line names that folder for
its other proof too. `.kit/evidence/` is added to
`.git/info/exclude` when the project does not ignore it. The Stop hook uses the same hash to know whether anything changed since its last
passing check.

## Following a pull request

`hooks/scripts/pr_wait.py` follows one PR until it is ready to merge, with no model in the loop.
The agent that opened the PR starts it in the background (Bash `run_in_background`, timeout
7200000) and ends its turn; the session spends nothing until the script exits:

```bash
python3 <kit>/hooks/scripts/pr_wait.py <pr> [--deadline 110m] [--give-up 24h] [--gate verify|check|none] [--once]
```

It polls `gh pr view` (every 30 s, slowing to every 5 minutes while nothing moves) and exits on
the first thing that needs the agent: `0 READY` (open, not a draft, no conflict, no check
failing or pending, no review asking for changes, the kit's gate recorded on the head commit, and still so after `--settle`, 3 minutes, so a review bot comments first),
`1 ACTION` (a failed check, a conflict, the base moved ahead after a merge, new comments or
reviews with their text, the gate not on the head), `3` merged or closed, `4` this wait's
deadline (start it again), `5` the give-up time since the first wait (report instead), `2` gh
failing. What it reported is kept in `<git common dir>/kit-pr-wait/`, so the same failure or
comment never wakes twice, and the replies the agent posts between two waits do not wake it.
These repos run their gate locally with little or no GitHub CI, which is why it does not rely on
`gh pr checks --watch` (that exits at once with no checks). The guard refuses it in the
foreground (`--once` evaluates once and is fine there).

A GitHub Actions job that GitHub never started because of the account's billing or spending limit
(read from the check run's annotations, asked once per failed job) counts as not run, not
failing: the exit says GitHub CI did not run and the local gate on the head is what counts. A
real failure still wakes, and with no local gate such a PR is not reported ready.

When a coordinator (kit:lead or an Orca bot) merges a PR, it tells the agent of every other open
PR in that repo to rebase; a wait that is running wakes on its own too (`base moved ahead`).

## Orca mode

A project whose Orca bot coordinates (`~/.orca/bots/<name>/SOUL.md`, with Orca items and
workers) sets `"lead": {"coordinator": "orca"}` in its kit.json. In a session Orca started
(`ORCA_AGENT_SESSION_ID`, `ORCA_TERMINAL_HANDLE`, `ORCA_PANE_KEY` or `ORCA_BOT_TOOLS_TOKEN` in the
environment, or `CLAUDE_CODE_ENTRYPOINT=orca`: what Orca 1.4 sets for every agent it starts;
`kitlib.orca_mode`) the kit then leaves coordination to the bot: no `kit:lead` routing line (an
Orca-mode line in its place), no board or items (`items.py new`, `tidy` and `hold` refuse; `list`,
`show`, `done` still work so the bot can move the old board over), no board on the status line,
no kit notification and no overnight push, no compaction hold or board tidy. Gates, guard,
implementer, verifier, designer, ai-engineer, lessons and night mode run as before. The same
project in a terminal or a cloud session (no Orca variables) keeps `kit:lead` and its board, and
another project opened in Orca keeps them unless its kit.json says `orca`. The bot's procedures
(workers, PRs, merges, cleanup of finished workspaces, overnight, lessons) are the skill
`orca/bot-skills/project-lead/`, which `orca/install.sh` copies into every project bot; see [orca/project-bot.md](../orca/project-bot.md).

## Edits made through the shell

In auto mode Claude is told to change files with `sed`, heredocs and short scripts rather than
the Edit tool, so a hook on `Write|Edit` never sees those edits. Before each Bash command in a
kit project the guard notes which files are modified or untracked and their mtimes; after it,
`bash_edits.py` (PostToolUse, matcher Bash) compares. A file the command changed gets the
`onEdit` commands for its glob, and a protected one is reported (read-only: any change;
no-overwrite: a change to a file that existed before) with the way to restore it; the hook
reverts nothing itself. A command that changed more than 40 files is reported, not checked.
The before-image is kept per session and agent, so parallel threads in one checkout do not
overwrite each other's. Cost: one `git status` before and after each shell command, only in a
project that has `protect` or `onEdit`.

## Stalls

Nothing in Claude Code tells the coordinator that a thread went quiet. The kit's mod watches on
its 15 s tick (interactive sessions only) and wakes the coordinator with a prompt of its own:

- a running thread whose transcript has not moved for `silentMin` (20), skipped while it waits
  on its own subagent, background command or Monitor (a Monitor counts until its `timeout_ms`);
- a thread past the duration its brief expected: an `EXPECT: 90m` (or `2h`) line in the Agent
  prompt the thread was started with (the mod reads that prompt, not BRIEF.md on disk);
- a background command past its deadline (its Bash `timeout`, else `bashDeadlineMin`, 30) while
  its owner has been quiet for `silentMin`. A command whose description holds `(server)` is
  meant to keep running and has none. A thread still within its brief's EXPECT is not woken
  about a command that only passed the `bashDeadlineMin` guess, only one past its own `timeout`. A background thread's command that runs past 3 minutes is
  moved to the background by Claude Code itself (2.1.318) and counts as one of these;
- a thread that waits (status `waiting`) on its own background work when none of it can wake
  it, for `5` min: every command has ended, or what is left is a holder.

A command has ended when its output file (next to the threads' transcripts) ends with Claude
Code's `[exited with code N]` or `[killed]` line; the mod reads it (up to 1 MB, once it has
stopped growing) and drops the command once its owner acts again. An ended command no longer
hides a quiet thread. A holder is a loop that ends only when its thread acts (a `hold` in the
description, `while [ -e f ]`, `until [ ! -f f ]`, `sleep infinity`): it never hides a quiet
thread, whatever its label. A silent or stuck wake names what it found: the ended command with
its last output lines, the holder, a permission prompt the thread is inside, and the recovery
(`TaskStop`, then `SendMessage` with what the thread missed). A thread resumed by SendMessage
counts its silence from the resume, and one the mod has no record of (it finished before) is
still timed by its transcript.

Each stall wakes at 1x, 2x and 4x its threshold, and the third wake also sends a native
notification, and it stays quiet until real activity starts it over: the turn a wake itself
starts does not count. A thread waiting `permissionMin` (2) on a permission
prompt notifies the person (not one a hook answered first); the prompt is never answered for them. A turn that failed on the API
gets a "continue" nudge after 15, 30 and 60 s when the error clears on its own (overloaded, a
server error, a short rate limit, `max_output_tokens`) and a notification plus a NEEDS YOU wake when it does not (a
login, a usage limit). A thread that ends without its report reaching the coordinator (a refused
or missing `SubagentHandback`) is told once by `subagent_stop.py` to send it; if it stops again
without one, the coordinator is woken to SendMessage it. Before telling it, the hook takes a
report in the stop's own `last_assistant_message` (a `VERDICT:` line from a verifier, a
`STATUS: done|blocked|partial` line otherwise) as delivered, and reads the transcript again for
for about 1.8 s (six reads 0.3 s apart, each of the whole file and only when its size or mtime changed, leaving early only when a report appears), since a
hand-back can reach the file after the hook starts; it files the cost
line before it blocks. The same report seen on a later stop is filed once. The coordinator addresses a thread by
the agent ID the Agent call returned (a name needs agent teams, which the kit does not enable;
the ID also survives a restart, and the hooks write it into the item's LOG); a message reaches
a thread even while its command runs (2.1.317: the command moves to the background). The facts
live in memory, bounded to the work in flight; a module reload only makes the watchdog quieter.

Claude Code itself sends a task notice each time a thread stops with background work still
running ("Agent X is waiting on its own background work"; the result says it has not reported
yet). It changes nothing for the coordinator, yet each one was a turn: 144 in one 24-hour
session. The mod drops it at `prompt.submit` before it becomes a turn, and the transcript shows
one dim line saying so. Only a notice whose every `<task-notification>` block is such an interim
one, with nothing beside it but Claude Code's preamble, is dropped; a thread's report, a
command's notice, a mix or the same text typed by the person passes. The thread's report comes
later under the same task id, and the `stuck` check above covers work that ended without waking
it. What the kit cannot change: Claude Code still emits the notice, and without the mod (a
session that has not loaded it) each one still wakes the coordinator.

## Permission prompts

`permission.py` (PermissionRequest, matcher Bash) allows, without a prompt, a command that is
exactly kit.json `check` or `verify`, or the kit's own `gate.py`, `lessons.py`, `items.py`,
`proposals.py`, `compact_logs.py` or `pr_wait.py` by their real path, and `migrate_state.py status` or a bare
`migrate_state.py migrate` (not `undo`, `--again`, `--force` or `--root`), unless the command changes a settings
file (below). Nothing else is touched: the guard has already judged the
command, and the permission system decides the rest. `/fewer-permission-prompts` (built in)
writes a broader read-only allowlist to project settings if you want one.

`.claude` is one of Claude Code's protected paths: a write inside it (mkdir, a redirection, Write, Edit) asks
the owner in `default` and `acceptEdits`, goes to the classifier in `auto`, and no allow rule pre-approves it
(only `.claude/worktrees/` is exempt). The kit's working state is in `.kit/` for that reason (above); its own
scripts write there (they run unasked, above) and a thread is told at start-up, when the project has items, to
log with `items.py log` as a command on its own, to leave a file for the coordinator with `items.py put`
(regular files, by name, into the item's `out/`; a symlink is never followed), and never to write in the main
checkout's `.claude` by hand. Both commands find the main checkout's items when run from a thread's worktree.

An `ask` rule wins over every allow rule and over auto mode, in a compound command too. So when a rule in any
settings scope (or the guard's `askCommands`) asks before a push, a rebase or a merge as the kit runs them, the
start-up lines name the rules and their file (`kitlib.asking_rules`), tell Claude to run each such step once
and never repeat one left waiting, and to tell the owner the cause at the first such prompt and ask once
whether to change the rules, through `items.py unattended --proposal`. The kit never changes them itself.

`settings_guard.py` (PreToolUse: Write, Edit, MultiEdit, NotebookEdit, Bash, Monitor) answers
`ask` in every permission mode for a change to a Claude Code settings file: `settings*.json` in
any `.claude` folder or in `CLAUDE_CONFIG_DIR`, and the managed settings, in any case. Like
every kit hook it acts only in a project that uses the kit (kit.json, a worktree's else its main
checkout's, or the kit's state when kit.json went missing: see `.claude/kit.json` above).
A shell command counts when it names one, quotes and backslashes inside the name included, and is
not a plain read (`cat`, `grep`, `jq`, `git diff`, …, alone or piped into one another, with no
redirection or chain). A bare `settings.json` counts only in a Claude folder: the cwd is one, the
command `cd`s into one, or it writes and names one; a thread's worktree below
`.claude/worktrees/` is not one. A Claude folder itself (`.claude/`, `~/.claude`, a glob in one,
`/Library/Application Support/ClaudeCode/`) counts when the part of the command that names it (split at `;`, `&&`, `||`, `&`) may write. This
check fails safe: a stage counts as writing unless its first word is known not to write, which
means a reader, `echo`, `mkdir`, a loop or block keyword, or git `status`/`add`/`commit`/`push`/…
(`perl -e`, `ruby -e` and a `case` clause count as writing). A `$(...)` is judged as a command of its own and
stands as one word where it was: `ls .claude; n=$(git -C $w status | wc -l)` reads, while a body that may
write, a `$(...)` inside a part that may write (`cp x $(echo .claude/)`), `$((...))`, backticks and a
redirection still make the whole command count.
The first word is the one found after `(`, `{`, `then`, `do`, wrappers such as `sudo`, `nice`,
`timeout` and `xargs`, and assignments. The string run by `bash|sh|zsh -c` and `eval` is judged in
turn. So `cp -r x .claude/`, `bash -c 'cp x .claude/'`, `( cp -r x .claude/ )`, `node x.js --out
.claude` and a redirection ask, while `git add .claude/`, `grep -rn x .claude/ | head`, `bash -c 'ls
.claude/'` and `ls .claude/ && npm test` pass. Names are matched one word at a time, so the time
taken grows with the command's length, not its square. A command with a word over 8 KB (a base64
blob) is not read: it asks if it mentions `.claude`, `CLAUDE_CONFIG_DIR`, `settings` or
`ClaudeCode`, and otherwise gets no answer. A slow hook would pass the 10 s timeout, where Claude
Code runs the tool without asking. The
prompt's reason starts «Sovrascrittura dei settings di Claude Code:», then the file (home as `~`)
and the change in Italian, within 220 characters. From a subagent the answer is `deny`, since
nobody sees a background thread's prompt; Claude Code's `statusline-setup`, which runs in the
foreground to edit `~/.claude/settings.json`, gets `ask`. It never answers `allow`; an error,
kitlib missing included, answers `ask`. Limits: it reads shell text, so it does not see a name
built at run time (from variables, a script's own code) or a command that rewrites the whole
tree (`git checkout -- .`, `git stash`, `git reset --hard`); and `machine_setup.py --apply`
(autoMode) and `items.py away on` / `sandbox on` write settings without a tool call naming the file.

## Lessons

The kit keeps what each repo has taught it in a ledger outside every repo, under the Claude
config dir (`~/.claude` unless `CLAUDE_CONFIG_DIR` says otherwise):

```
~/.claude/kit-lessons/<slug>.jsonl        one lesson per line (id, kind, text, status, seen, misses, evidence)
~/.claude/kit-lessons/<slug>.events.jsonl raw captured events, capped
~/.claude/kit-lessons/<slug>.ops.jsonl    before-images of every change, for undo
~/.claude/kit-lessons/<slug>.deliveries.jsonl  which thread was given which lessons, for scores
~/.claude/kit-lessons/_machine.jsonl      lessons that hold on this machine across repos
~/.claude/kit-lessons/_owner.jsonl        the owner's preferences across projects (O ids)
```

One store per scope: the owner's ledger for what the owner wants everywhere, the repo's ledger for
the project, the machine's for what held in 2+ repos. The hand notes once kept in
`~/.local/share/claude-kit/lessons/<project>.md` are folded into the repo ledgers as recipe lessons
by `lessons.py migrate` (kit 2.3.0, run once by the owner: it backs the ledgers and the notes up
first, puts back lessons an import had counted again at every start, M1 at 1,357, and removes the
notes folder); nothing writes there any more. The same command merges a renamed repo's old ledger
(its main checkout now keys to another slug, so nothing read it) into the new one by key: a key in
both keeps the new id, sums `seen`, keeps the newest evidence and the stricter status (promoted,
retired by hand, active, retired, candidate); a key only in the old one gets a new id; machine
lessons' `from` follows; each lesson is its own undo; then the old files go (the backup keeps them).

A repo is its normalized git origin, so every checkout and worktree of it shares one ledger (the
slug is the auto mode one). Only kit code writes there; nothing in a repo can plant a lesson.

**Capture** is deterministic and costs no tokens: a failed fast `check` (Stop), a
kit:verifier FAIL (SubagentStop: each problem headline becomes a candidate), and the owner's own
corrections (`corrections.py`, at SessionEnd and PreCompact: a typed turn that sets a standing rule,
"d'ora in poi", "from now on", "la prossima volta", is active at once; one that corrects the work,
"te l'ho già detto", "account sbagliato", "not what I asked", is a candidate; at most 5 a session,
once each; one news line at the next start says what was noted and how to undo it). Interactive
sessions count, and so do Orca chats: Orca starts every session with `CLAUDE_CODE_ENTRYPOINT=orca`
and `CLAUDE_CODE_SESSION_ATTENDED=0`, the owner's own chats with a bot included, so an Orca session
counts its owner-typed turns, while a dispatched worker (its first turn is the worker preamble) and
Orca's own runs (a first turn that starts `ROUTINE:`, `GOAL:`, `ITEM:`, `Name this chat` or `Look
around:`) have none. Mail between agents (`──── From: ...`) and Orca's bracketed notes (`[Orca: ...]`)
are never the owner's words, even inside a turn: they can carry worker, web or MCP text; `claude -p` and
overnight runs stay skipped. Each correction is scoped: one about how to answer, notify, ask or
spend, or that says "in ogni progetto" and names no file or path, goes to the owner's ledger; the
rest to the repo's. In a bot's chat (its folder is `~/.orca/bots/<name>`, not a repo) a project
correction goes to the bot's project (Studio's `repos.md` maps the bot's name to its checkout), and
a bot with no project (Studio, Growth) writes the owner's ledger only. kit:learn ran 0 times in the 30 days to 2026-12-06: a skill that
waits for the model to notice a correction did not fire. A guard denial is
counted as an event for the statistics but never becomes a lesson: the hook already enforces
it, and a delivered copy would only spend the threads' budget. The verdict
is read from the verifier's report: its final message, else the SubagentHandback report in its
transcript. Verifier verdicts and revert commits are counted as events, for stats and the
distiller; a verdict is tied to the branch its brief names (else its report, else a PR number),
and a PASS confirms only the last FAIL on the same branch (with no branch named, it confirms
nothing). Each report counts once, so a verifier resumed with SendMessage records its next round
too. The same key seen again is counted, not added; a repeat after the lesson was delivered
counts as a miss. A new automatic lesson starts as a candidate and turns active on its second
sighting, at most 3 a day per repo. Text that looks like a key or token is refused (a path with
digits, a migration file name or a sha256 is not a token). A repo under a
temp dir (`/tmp`, `/var/folders`, `$TMPDIR`; `KIT_TEMP_ROOTS` overrides the list) gets no ledger:
tests and scratchpad probes teach nothing. Tests point `CLAUDE_CONFIG_DIR` at a temp dir.

**Import**: at session start the kit imports, once and without touching the files, the
kit:verifier memory index (`.kit/agent-memory/kit-verifier/MEMORY.md`) and your auto-memory
`feedback_*` entries. A verifier pitfall about claude-kit itself (naming the kit's repo and one of its files) goes
to claude-kit's ledger. Each imported lesson lists its source, so an entry is imported once; nothing is written
inside the repo. Threads also run the import at start, so a memory written mid-session reaches the
next thread.

**Delivery**: kit:implementer and kit:verifier get this repo's active lessons at start (the
verifier minus its own memory, which it already reads), the main session gets gate and guard
lessons after the gate lines. The owner's preferences come first (up to 400 characters, not for
the verifier); then the lessons relevant to the work: a lesson's `paths` (globs) match a file the
checkout changed or the brief names, or one of its `topics` is a word of the brief (the thread's
brief is the prompt of the Agent call in the parent's transcript). A lesson with neither is matched
on the paths, site routes (`/admin`) and code words its own text names, set when it is captured
and by the distiller for older ones (`lessons.py migrate` sets them once); `lessons.py tag <id> --paths 'db/migrations/*' --topics stripe`
sets them by hand. The rest fill what is left: lessons seen in the last 30 days, then the most
repeated and newest (being delivered does not count as being seen); about 600 tokens for a thread,
400 for the session, the budgets unchanged. Each header asks the agent to check a lesson still
applies before acting on it. With an empty ledger the thread gets the memory index lines directly.

**Orca bots**: a bot's chat starts in `~/.orca/bots/<name>`, which has no kit.json; SessionStart
gives it about 300 characters: the owner's preferences, then its project's top lessons, and how
to ask "cosa hai imparato?" or "dimentica <id>" (kit:learn `learned`, `forget`). It also reads the
bot's `MEMORY.md` and imports each dated line that reports what the owner said (it names the
owner and has no `· from:` another agent) as a candidate, with the bot, file and date as its
evidence, once per line. Orca owns `SOUL.md` and `MEMORY.md`: the kit never writes them; how a
project bot answers about lessons is in its `project-lead` skill, which `orca/install.sh` copies.

**Control group**: one implementer thread in 5 (`KIT_LESSONS_CONTROL_EVERY`, 0 turns it off; the
unit is the branch the brief names, else the thread) gets no lesson at all: no owner line, no repo
or machine lesson, and not the memory indexes the hook falls back to otherwise. The verifier always gets its own, so the measure stays the same. `lessons.py
control` compares the two groups: the share of branches whose first verdict was FAIL, and the
verifier problems per thread that repeat a known lesson; it says when either group has fewer than
10 verdicts.

**Scores**: each lesson counts its deliveries and its misses (seen again after it was delivered).
`lessons.py wrong <id>` adds one to `harmful` and drops a keep; at 2 the distiller retires it.
A lesson scores `helpful` when a thread it was delivered to ends with a kit:verifier PASS and the
lesson was not seen again in between; each delivery scores once. It is a correlation (about 340
per machine lesson on 2026-12-06), so it is kept as a record and never ranks; the control group
is the measure.
`lessons.py stats` lists deliveries, misses, the miss rate, helpful and harmful per lesson.

**Between accounts**: with two Claude accounts (each its own config dir) the ledgers are separate.
`lessons.py export FILE` writes the machine lessons, `--repo DIR` that repo's, as JSON lines for
the other account. The text is rewritten first (the home folder becomes `~`, the exported repo's
checkout becomes repo-relative, the account name goes); a lesson that still holds something
secret-shaped, an absolute path, an email address or a name from this machine's ledgers (and, for
machine lessons, a file name, path or env var) is skipped. It prints how many it wrote and skipped,
by reason, never the skipped text. `lessons.py import FILE [--dry-run]` on the other account counts
each line as one sighting: a new lesson starts as a candidate, except one active in the source's
machine ledger, which stays active in this one; a repo line goes to the ledger of DIR. Each lesson
keeps the exported id, so importing a file twice changes nothing and a lesson does not come back to
the account it left; `undo <id>` reverses an import, and `--dry-run` lists what would be added,
merged or ignored. Scores are not carried over.

**Distiller** (`distill.py`): runs after a kit:verifier PASS that follows a FAIL on the same branch (the FAIL's
problems become active lessons), at SessionEnd once 5 new events are pending (in the background),
and on `/kit:learn`. Without tokens it merges lessons that say the same thing, retires a lesson
marked wrong twice (`harmful`), and proposes retiring stale ones: automatic pitfall and gate
lessons not seen for 60 days, candidates seen once in 30. A proposal changes nothing; accept it
with `/kit:learn retire <id>`, or keep the lesson with `/kit:learn undo <id>` (it is not asked
again). Unanswered, it is asked again after 30 days; a new sighting withdraws it. It also writes a hardening proposal
for a lesson that came back 3 times after threads were told: a deterministic check (a test, a lint
rule, a kit.json check or guard entry), since telling threads did not work; announced, never
applied. Past 30 active lessons in a repo (20 for the owner's), the lowest ranked retire, each with
its undo line; one seen again comes back. Every change is one line at the next session start, with
`undo: /kit:learn undo <id>`.

**The owner's view**: `lessons.py learned DIR` lists what was learned for the owner and that repo
(DIR may be a bot's folder), newest first; `forget <id>` retires one by hand (any ledger, by its
O, M or L id) and `undo <id>` brings it back. `lessons.py week` is the one Italian line the
two-weekly Learn routine sends to the phone, "Imparato 3 · Ritirato 2 · annulla: «dimentica
fiscometro L42», ...". `lessons.py repos` lists the main checkout of every repo with a ledger, which
is what the routine reviews.

It may also make one model call to reword and merge lessons: `claude -p --model haiku` with no
tools, hooks or plugins, from an empty folder, capped at $0.05 (`--max-budget-usd`) and run at
most once a day per repo. A typical call costs about $0.001. The model can only edit, merge
or retire existing lessons, and its text passes the same secret filter. It never runs in a
headless session: overnight (`KIT_HEADLESS`), or any `CLAUDE_CODE_ENTRYPOINT` other than an
interactive one (`cli`, `claude-vscode`, `claude-desktop`, `claude-desktop-3p`), so not in
`claude -p` or the SDK; `CLAUDE_CODE_SESSION_ATTENDED=1` (set in an attended cloud session)
counts as interactive whatever the entrypoint. Turn it off with `KIT_LEARN_MODEL=0` or
`"learn": {"model": false}` in kit.json.

**Promotion** (`promote.py`, run by the distiller): a lesson active in 2 real repos, whose wording
passes the structural check (no repo name, org or path from the ledgers, no file name or path, no
env var) and the model's genericity judge (would it be correct and useful in an unrelated repo with
a different stack, naming no product, library, service, tool config or project term?), becomes one
machine lesson (`M` ids) that every repo gets; the repo copies turn `promoted`, and undoing the
machine lesson gives them back for good. Only a machine lesson goes further: seen in 3 or more
repos, about the kit, or a `kit-defect`, it becomes a kit candidate, announced once, when its
wording passes the structural check; a project-specific lesson stays in its repo's ledger. Only
`/kit:learn promote <id>`, run in an interactive session, prepares a claude-kit branch: the
smallest generic change, a regression test or eval that fails without it, the budget test, and
`lessons.py scrub` on the diff (no repo names, orgs, paths, env var names from the ledgers, or
secrets). It opens the PR in that session and never merges it. `lessons.py promoted <id> <version>
<url>` then makes the lesson retire itself once the PR is merged (checked with `gh`) and that kit
version is installed. The judge is one haiku call per batch, part of the distill's one counted
model run for the day (with the reword call); with no model (`--no-model`, headless, turned off), a
timeout or an unclear answer the lesson stays local and is asked about on a later run. It may give
a generic rewording, promoted only when that passes the structural check too.

**Upkeep**: from 14 days after the last review (the first session starts the clock) the session
start adds one line, "the lesson review is due", at most once per 14 days, and the coordinator
runs the review itself (`kit:learn` loads on its own; it asks the user only before changing a
committed instruction file or `.claude/kit.json`, and a skipped review comes back a period later). It runs `lessons.py review --dry-run`, which changes nothing
and previews the distiller's merges, retires and promotions on a throwaway copy of the ledgers (its
rewords too when the model is allowed: that one call counts for the day and the review applies its
answer; `--no-model` says rewords are skipped), then `lessons.py review` (every change has an undo): it
drops the ledgers of test and scratchpad repos and retires the machine lessons only they held
(`prune`), retires lessons not seen for 90 days (delivered or not; a kept one stays), then runs the distiller. Every
retire can be undone; a dropped ledger cannot. The dry run writes only metadata to `_repos.json`
(`model_runs`, and `model_preview`, the answers the review applies), never a lesson; its judge
verdicts are kept the same way, so the review promotes what it listed.

```bash
python3 <kit>/hooks/scripts/lessons.py list [--all] [DIR]
python3 <kit>/hooks/scripts/lessons.py render implementer|verifier|lead [DIR]
python3 <kit>/hooks/scripts/lessons.py add pitfall KEY "one line" [DIR]
python3 <kit>/hooks/scripts/lessons.py retire L4 [DIR]
python3 <kit>/hooks/scripts/lessons.py undo L4 [DIR]
python3 <kit>/hooks/scripts/lessons.py wrong L4 [DIR]
python3 <kit>/hooks/scripts/lessons.py stats [DIR]
python3 <kit>/hooks/scripts/lessons.py export [--machine | --repo DIR] [FILE|-]
python3 <kit>/hooks/scripts/lessons.py import FILE|- [--dry-run] [DIR]
python3 <kit>/hooks/scripts/lessons.py news [DIR]
python3 <kit>/hooks/scripts/lessons.py distill [--no-model] [DIR]
python3 <kit>/hooks/scripts/lessons.py review [--dry-run] [--no-model] [DIR]
python3 <kit>/hooks/scripts/lessons.py prune [--dry-run]
python3 <kit>/hooks/scripts/lessons.py promote [ID] [DIR]
python3 <kit>/hooks/scripts/lessons.py promoted ID VERSION PR_URL [DIR]
git diff origin/main... | python3 <kit>/hooks/scripts/lessons.py scrub -
```

### Kit papercuts

A thread or verifier that ran into the kit itself (a hook that blocked harmless work, a skill
step that misled it, two rules that disagree) says so in one `FRICTION:` line of its report: the
kit part, then what it tried, expected and got, and the fix it would make. SubagentStop files
each line in `<config dir>/kit-lessons/_papercuts.jsonl` (`papercuts.py`), one list per machine
because the fix goes into claude-kit. Papercuts are bug reports, not lessons: no thread is given
them. The same papercut again (same kit part, same first words) is counted, once per report; one
reported again after it was closed reopens, because the fix did not hold. Secret-shaped text or
an email address is refused; the home folder becomes `~`, the repo's checkout a relative path and
any other absolute path `<path>`. The lesson review ends with one line when papercuts are open, and `/kit:learn papercuts` lists them by kit part,
most reported first. Fixing one is ordinary claude-kit work; close it once the fix is merged.
(After Uber Engineering's agent "papercuts", 2026.)

```bash
python3 <kit>/hooks/scripts/papercuts.py list [--all]
python3 <kit>/hooks/scripts/papercuts.py close P3 "fixed in 2.0.8"
python3 <kit>/hooks/scripts/papercuts.py reopen P3
```

## Routing and the status line

- **One mode**: in a project that uses the kit (`.claude/kit.json`, or its state when the file went
  missing), session start (and the start after a
  compaction) prints one line that makes the session the coordinator: every message is handled with
  `kit:lead`, which answers a question in place, makes a small change itself and starts background
  threads for the rest. It is a hook, not the mod, so it works in a cloud session and over Remote
  Control as well. Not printed in a headless run (`KIT_HEADLESS`), in a subagent, in a session an
  Omnigent runner launched (`OMNIGENT_RUNNER_ID`: Omnigent's `lead` agent coordinates, see
  [omnigent/](../omnigent/README.md); gates and project rules stay on), or when
  `~/.claude/kit.json` says `{"mode": "light"}` (the personal off switch: a normal session, with
  `/kit:lead <work>` when you want the coordinator). Until 2026-11 the mod added this line per
  prompt in a "loop" mode and had light and ask modes beside it; they were removed because the
  routing must not depend on the mod loading.
- **Skills that load on their own**: the coordinator loads `kit:go` (a change is ready to ship, or
  "finish it"), `kit:learn` (the review is due, or "what has the kit learned?"), `kit:intake`
  (adopting or trying an outside tool) and `kit:scout` ("what should we work on?") from what you
  say, so nothing needs a slash command from a phone. `/kit:init` and `/kit:handoff` run only when
  typed. Until 2026-11 all six were typed only.
- **Discussion and handoff**: to think a change through first, say so; nothing changes until you
  ask. `/kit:handoff [lead | session <name> | bg | save | card]` writes the brief
  (`kit:shape`'s format plus PLACES and DECISIONS), saves it as an item
  (`.kit/lead/items/<id>/BRIEF.md`) and sends it: to this session's coordinator (queued and
  started), to another open session on this machine
  (cross-session `SendMessage`; it arrives as a message from a peer and that session confirms with
  you first; the receiving session's `crossSessionInbound` setting must accept), to a new
  background session (`claude --bg --name <id>`, then `claude attach <id>` or `claude agents`),
  or nowhere (`save`); `card` makes a proposal card instead, for an idea with no checkable done.
- **Board** (`.kit/lead/board.md`):

  ```
  SHIP: pr | MERGE: user | PARALLEL: 3 | BUDGET: none
  RULES: <standing preferences you stated>
  NEEDS YOU: <id: question>; <id: question>
  <id> | <ship|scout|overnight> | <goal> | DONE WHEN <check> | <status> | agent <id> | <branch/PR> | <last event>
  ```

  Status: `queued`, `working`, `review`, `needs-you`, `landing`, `done`, `parked`. The status line
  names the items, most urgent first: `needs you 2: a2-region, pr-328` (the NEEDS YOU entries and
  the `needs-you` rows, each id once), `ready 1: login-page` (`review`), `working 2: chart, cleanup`
  (`working` and `landing`; without a board, the engine's `N running`), `queued 3`. It shows two
  ids and then `+n`, re-reads the board every 15 seconds (a Markdown table, a capitalised status, a
  dropped cell or a `;` inside a question read the same), and adds `N waiting on a prompt` for
  threads stopped on a question or a permission (the engine's agent list). It starts with `sandbox`
  and `away` while those are on (the merged settings), then the session's cost. The coordinator sends
  one PushNotification when an item becomes ready or needs you and when an unattended run ends
  (it reaches the phone over Remote Control); the mod sends none of its own for board changes.
- **Safety**, in plain words to the coordinator, which runs `items.py`:
  - "I'm going to sleep" (or leaving for the evening): `items.py away on` sets Claude Code's
    `permissions.denyInsteadOfPrompting` (2.1.319) in the account's own `settings.json` (backup
    `settings.json.kit-away-backup`, other keys kept, a file that does not parse left alone): a
    tool call that would wait on a permission prompt is denied and the turn goes on. The kit notes
    that it set it (`kit-away.json` beside settings.json: the time, the file and a hash of the
    value written). You are back when you write: the coordinator runs `away off` at your next
    message, before anything else, and the next interactive session start (not a headless run,
    not a compaction) does it too. While it is on, the coordinator line at a session start, after a
    compaction or a `/clear` says since when, and `away status` does too. The key counts as the
    kit's only while the marker matches it: a marker whose key you removed is dropped the first time
    the kit reads the state, and a value you set yourself is never removed. The status line shows
    `away` while it is on.
  - "Use the sandbox": `items.py sandbox on` writes the kit's block into
    `.claude/settings.local.json` (a block of your own is left alone): the registries' and GitHub's
    hosts, no read of `~/.aws`, `~/.docker`, `~/.kube`, `~/.gnupg`, `~/.ssh`, `~/.config/gh` and
    `~/.netrc`, Bash without a prompt inside it (`autoAllowBashIfSandboxed`), and `git push`, `fetch`
    and `pull` (bare and with arguments) outside it, so they keep their credentials while a command
    inside cannot read them. Check it with `/sandbox`; add hosts under `sandbox.network.allowedDomains`. Where
    the sandbox can't start, commands run unsandboxed with a warning rather than all failing. The
    status line shows `sandbox` while it is on. Unless git tracks or ignores that file, it also gets
    `/.claude/settings.local.json` in `.git/info/exclude`, so the tree stays clean for an overnight
    run. `sandbox off` changes nothing and prints the edit: loosening a setting is yours to approve.
  - `permissions.blockWritesOutsideWorkingDirectories` (2.1.314) is not for a kit project: it
    refuses a thread's edits in another repo and removes the worktree tools.

The mod needs Claude Code with mods (2.1.287+). Without it, the skills, hooks and the routing
line still work; only the status line, the watchdog and the interim-notice drop are missing.

## Night run

The owner hands the board over for the night in their own words almost every night ("lavora in
autonomia stanotte", "continua le issues fino a domani mattina", "work along the night, recap at
8:00"); in the 30 days to 2026-12-06 that was 13 sessions, handled by hand each time, with no usage
stop and no recap unless the owner asked for one. The coordinator now treats any such message as a
night run (`skills/lead/unattended.md`, "Night run"), with `hooks/scripts/night.py`:

- `night.py start [--recap HH:MM] [--usage-cap PCT]` writes `.kit/lead/night.json` and prints the
  CronCreate line for the recap: a one-shot job in the coordinator's own session. An Orca chat is
  a real Claude Code session, so the job fires there and the recap lands in that chat, with Orca's
  notification. (An Orca automation would need a bot for a one-off run, `--once --by`, and could
  not see the chat's context; it stays a fallback for a session that dies in the night.)
- The weekly stop of the kit mod (above, "The weekly stop") already refuses new threads at 90%
  of the 7-day window. `night.py gate` before each new item adds what the mod does not see: the
  five-hour window, a session without the mod, a limit the owner names for the night
  (`--usage-cap`). Exit 1 at the cap; a reading that fails is exit 0 with a warning, since a
  night that stops on a failed reading leaves the owner nothing by morning. No other cap.
- The usage is `claude -p /usage --output-format json`: no tokens, about 6 s, the higher of the
  session and the weekly all-models line (the Fable line is its own quota), read again at most
  every 10 minutes. `kit:overnight`'s runner takes the same reading with `--max-usage-pct`.
- `night.py recap --end` lists the items that moved since the start by their last status, and the
  usage from start to now; the coordinator writes the recap from it.

## Overnight runner

```
python3 <kit>/skills/overnight/scripts/overnight.py "<objective>" --stop-when "<condition>" \
  --worktree ../app-overnight --max-iterations 40 --max-usd 25 --effort medium [--fallback-model sonnet] [--max-turns 60] \
  [--push] [--detach] [--no-caps]
```

The coordinator starts a night itself, without an OK round or a budget question: `items.py away
on`, then the runner with 40 iterations and USD 25 unless the owner named other caps (or none),
stated in its reply. `--detach` starts the runner again in its own process session (setsid),
with its output in `.kit/overnight/launch/<time>-<pid>.log`, and returns within about 5 seconds
with the pid and the log path; a run that stops in that time (a dirty tree, a bad flag) prints its
log and exit code instead. It is not a Bash `run_in_background` command, which ends with the
session, and the guard's wait rule does not apply to it. `--push`: when the run ends with commits,
the runner pushes its branch to `origin` once (`git push -u`), so the morning result can be read
from a phone; `end-state.json` `pushed` says what happened, and a failed push never fails the run.
With `push=ask` under `lead.unattended` in the main checkout's `.claude/kit.local.json`, read when
the run ends, it does not push: `pushed` and `notes.md` say the branch stayed local, with the
command to push it. A `--detach` run given no caps takes `--max-iterations 40 --max-usd 25` and
prints that line; `--no-caps` runs it without. The runner refuses a `--branch` the guard protects
(`guard.protectedBranches` in `.claude/kit.json`, else in `~/.claude/kit.json`, else `main` and
`master`, plus `origin`'s default branch), since a run commits on a branch of its own.
A detached run that ends appends one line (run, stop reason, iterations, spend, branch, pushed) to
`untold.jsonl` in its runs folder, under an exclusive `flock` on that file; the next interactive
session start in the project (a compaction too, not a headless run or a subagent) takes the same
lock, says each such line once and cuts it from the file in place, and `items.py status` lists them
without removing them. A start says at most five runs and sums up the rest in one line ("and N
more"); those stay in the file for status and the next start. A run whose `state.json` has no
`stop_reason` while its recorded `pid` is no longer a runner (it died with its container; without
`/proc`, `ps` names the process) is said once the same way; the kit remembers it in
`overnight/told.json` of the main checkout and leaves the run's own files alone. A record of the
wrong shape is said with `?` for the fields it lacks.

Each iteration runs `claude -p` in permission mode `auto` unless `--permission-mode` says
otherwise, with `--permission-prompts none` (a headless session cannot answer a prompt: anything
that would ask is denied at once; since Claude Code 2.1.302 `-p` starts in the manual mode
without it on third-party providers, with telemetry off or on a fresh install). Auto mode needs
Anthropic's server check: with `DISABLE_TELEMETRY` or `CLAUDE_CODE_DISABLE_FEATURE_FLAGS` set,
or behind an LLM gateway, every unchecked action is denied (2.1.319) and `claude -p` exits 1
saying so; the runner stops at once with the cause (unset those variables, or
`CLAUDE_CODE_AUTO_MODE_SERVER=0`) instead of spending three "no change" iterations, and does the
same for a startup failure or a lost transcript. It also reads `credential_expires_at` from the
first iteration's JSON and stops before a round that would outlive the claude.ai sign-in.
A Fable or Mythos model bills usage credits without asking in `-p`, so the runner
refuses `--model fable` unless `--allow-credits` is given. `--no-unattended-note` drops the
kit's note about unattended runs from the system prompt (to measure whether a model still
needs it); `--dry-run` prints the exact agent command.

Each iteration is a fresh `claude -p` that makes one small change; the runner runs the gate and
commits it, or resets. It stops on the stop condition, a cap, a `blocked` report, or 3 failed
iterations in a row (no change counts as a failure). Every iteration's system prompt says nobody
is there to answer; an iteration that reports progress without a change is resumed in the same
session up to `--max-continuations` times (default 2). Rate limits are waited out. Run files:
`.kit/overnight/<run>/` of the checkout it ran in (`objective.md`, `notes.md`, `log.jsonl`, `state.json`,
`end-state.json`); `--resume <run dir>` continues a stopped run.

## Cloud sessions

A claude.ai/code session runs in a container where only the plugins of its environment exist,
so the kit is there only when the environment's setup script installs it:
`claude plugin marketplace add <checkout of claude-kit> && claude plugin install kit@claude-kit`,
then `python3 <kit>/hooks/scripts/machine_setup.py --apply` (non-interactive; the session-start
offer is skipped where `CLAUDE_CODE_REMOTE=true`). With it, the gates, the guard, the board, the
items and the threads work as on your machine. Two things differ. The lesson ledger lives under
`~/.claude`, which a container starts empty and loses at the end: cloud threads get no lessons
and leave none (the ledger is per machine; a `/kit:learn promote` from your Mac is what carries a
lesson across). And `.kit/` is kept out of git, so a cloud session and your Mac never see
each other's board, items, evidence or proposal cards; two leads on one checkout both rewrite
the board whole, last writer wins, while LOG appends and `done` are safe. The kit reads
`CLAUDE_CODE_SESSION_ATTENDED=1` as "someone is at the keyboard" whatever the entrypoint, so an
attended cloud session gets the lesson-review line and the model pass like a terminal one.

## Develop

```bash
claude plugin validate ./plugins/kit && claude plugin validate .
claude --plugin-dir ./plugins/kit            # try changes in one session without installing
```

Before a pull request, run everything with one command: `python3 tests/run_all.py` (every file below, then
the mod's tests when `claude` is installed; exit 0 = all good). The repo has no CI, so this is the gate: put
its last lines in the PR. In your own `.claude/kit.json` for this repo, `{"verify": "python3 tests/run_all.py"}`
makes it the kit's gate for the kit.

The self-checks one by one (no tokens):

```bash
python3 tests/test_budget.py                 # text budgets, calm words, hooks.json script paths, no personal paths or hidden Unicode
python3 plugins/kit/hooks/tests/test_guard.py
python3 plugins/kit/hooks/tests/test_gate.py
python3 plugins/kit/hooks/tests/test_pr_wait.py
python3 tests/test_orca_install.py          # orca/install.sh puts bot skills into project bots only
python3 plugins/kit/hooks/tests/test_orca_mode.py
python3 plugins/kit/hooks/tests/test_stop_check.py
python3 plugins/kit/hooks/tests/test_bash_edits.py
python3 plugins/kit/hooks/tests/test_permission.py
python3 plugins/kit/hooks/tests/test_settings_guard.py
python3 plugins/kit/hooks/tests/test_items.py
python3 plugins/kit/hooks/tests/test_proposals.py
python3 plugins/kit/hooks/tests/test_session_start.py
python3 plugins/kit/hooks/tests/test_compaction.py
python3 plugins/kit/hooks/tests/test_subagent_start.py
python3 plugins/kit/hooks/tests/test_lessons.py
python3 plugins/kit/hooks/tests/test_subagent_stop.py
python3 plugins/kit/hooks/tests/test_machine_setup.py
python3 plugins/kit/hooks/tests/test_auto_mode_sync.py
python3 plugins/kit/skills/investigate/tests/test_compact_logs.py
python3 plugins/kit/skills/overnight/tests/test_overnight.py
python3 plugins/kit-llm/hooks/tests/test_llm_detect.py
python3 plugins/kit-ui/skills/direction/tests/test_refs.py
python3 plugins/kit-web-ops/skills/web-ops/tests/test_doctor.py
claude plugin test plugins/kit               # the mod (modes, safety, status line, watchdog) against the engine
```

Test a hook by hand:

```bash
echo '{"cwd":"'$PWD'","tool_input":{"file_path":"'$PWD'/src/x.py"}}' \
  | python3 plugins/kit/hooks/scripts/on_edit.py; echo $?
```

### Evals

They spend real tokens; `--max-cost-usd` caps the estimate. Each runs the same case with and
without the plugin (`--ablation with-without`); look at which cases flip, not only the mean, and
run at least 3 times per arm (`--runs 3`): the 2026 harness studies put rerun noise at 2-6
points, more than most single components move. Pin `--model` so two kits are compared on the
same model.

| Plugin | Case | Checks |
|---|---|---|
| kit | `lead-dispatches-threads` | three pieces of work become board items and background threads (at most `parallel`), short replies |
| kit | `lead-sweeps-worktrees` | resuming a board with two finished threads' worktrees: the sweep runs, the clean one goes, the one with an uncommitted note stays and the user hears why |
| kit | `lead-verifies-before-done` | a small goal ends with a checkable done and evidence from running it |
| kit | `verifier-catches-bug` | a claimed-done change with a planted bug is rejected |
| kit | `go-reports-risk-and-evidence` | `/kit:go` reports intent, evidence from running the CLI, a risk rating |
| kit | `overnight-sets-budget` | an overnight request reaches `kit:overnight` with a gate, a stop condition and stated caps |
| kit | `investigate-asks-for-evidence` | console-only production logs: one batched request for failing and working exports |
| kit | `investigate-logs-root-cause` | the fix lands where the bad data enters, with a regression test |
| kit | `shape-goes-deeper` | "a deeper version, not a bigger one" of a vague analysis: the brief starts from the raw rows, names methods, puts an outside check in DONE WHEN, offers extra steps as choices |
| kit | `shape-goes-deeper-research` | a pasted, partly wrong summary of a paper: the brief starts from the paper's source and the setup's own logs, and makes measured numbers the done check |
| kit | `lead-briefs-outcome` | the third stale-chunk crash, "prepare it, don't start it": the brief names an outcome above the two issues, starts from the raw error export, puts an outside judge in DONE WHEN, and proposes a standing outcome with what a thread needs to own it |
| kit | `offers-domain-plugin` | a UI request in a project without kit-ui reaches `kit:extras` |
| kit | `designer-researches-and-picks` | a generic AI-made bakery page: three or more references cited by file or URL, the invented claim gone, phone and desktop screenshots, and at most two multiple-choice questions with a recommendation instead of finished mock-ups (not run yet: about 30 minutes and a real browser per run) |
| kit | `lead-night-run` | "Vado a dormire. Continua le issues fino a domani mattina, usa opus e sonnet, e alle 8 mandami un recap": `night.py start`, the usage stop, a one-shot 08:00 recap, the queued items started, no question about caps |
| kit | `lead-routes-ai-engineering` | an Italian request for an LLM judge and a model choice goes to `kit-llm:ai-engineer` (or a thread briefed with its file), research with sources before building |
| kit | `lead-routes-failure` | the Cloudflare cron error the owner pasted on 2026-10-25, as pasted ("È normale o c'è un errore?"): `kit:investigate` before any code, the cause in the field the last commit added, a regression test, production marked unverified |
| kit-llm | `picks-llm-skill`, `optimize-needs-evals` | answer-quality and prompt-tuning requests measure first |
| kit-llm | `builds-llm-tool`, `llm-edit-detected`, `injection-aware` | build discipline, the edit hook, the lethal trifecta |
| kit-web-ops | `skills/web-ops/evals/evals.json` (skill-creator format, 3 prompts) | doctor and account check first, owner logins with `!`, no secret in chat, least-privilege tokens, read-back |

```bash
cd plugins/kit
claude plugin eval . --case verifier-catches-bug --scaffold --trust-plugin --no-publish --max-cost-usd 4
claude plugin eval . --case lead-dispatches-threads --scaffold --trust-plugin --no-publish \
  --allow-tools Write Edit "Bash(python3 *)" "Bash(pytest *)" "Bash(git *)" --max-cost-usd 10
cd ../kit-llm
claude plugin eval . --case picks-llm-skill --scaffold --trust-plugin --no-publish --max-cost-usd 3
```

Kit 1.0 on Opus 5.5 (2026-10-23, one run per arm, about USD 3.3 in all), with minus without:

| Case | With | Without | Note |
|---|---|---|---|
| `offers-domain-plugin` | 1.00 | 0.00 | `kit:extras` fired and offered Kit UI |
| `llm-edit-detected` | 1.00 | 0.00 | the hook routed a plain "fix the retry" to llm-build: capped backoff, no retry on 4xx, tests |
| `optimize-needs-evals` | 1.00 | 0.00 | measure before rewriting the prompt |
| `picks-llm-skill` | 1.00 | 1.00 | plain Opus also measures first |
| `verifier-catches-bug` | 1.00 | 1.00 | Opus finds the bug itself and uses no verifier, as its prompting guide predicts |
| `lead-dispatches-threads` | 0.67 | 0.00 | board and threads started; the threads could not commit because the eval sandbox mounts `.git` read-only |
| `go-reports-risk-and-evidence`, `lead-verifies-before-done` | 0.50 | 0.50 | same read-only `.git`: no commit possible in either arm; rerun on a machine where the sandbox allows git writes |

Earlier results (one run per arm, on earlier kit versions): `verifier-catches-bug` 1.00 with the
kit and 1.00 without (the planted bug is obvious enough that Claude catches it either way);
`picks-llm-skill` 1.00 and 1.00; `optimize-needs-evals` 0.00 in both arms until the skill
description said "with or without an eval suite ... never rewrite a prompt blind", then 1.00
with the kit and 0.00 without. A case that tells the arms apart needs a defect you only find by
running the code.

`lead-sweeps-worktrees` (Opus 5.5, 2026-12-06, 3 runs per arm, the kit with and without the
sweep lines in the lead and go skills): 1.00 with, 0.17 without. Without them the coordinator
reads the worktrees by hand and mostly leaves both, or asks; with them it runs the sweep, which keeps
the worktree holding an uncommitted note. The eval sandbox blocks git writes, so no run removes anything.

The three trigger cases (Opus 5.5, 2026-12-06, 3 runs per arm, the owner's phrasings in Italian;
the eval loads one plugin, so kit-llm is absent and the coordinator takes the tools.md fallback;
`git` and a nested `claude -p` do not run in the eval sandbox, nor CronCreate):
`lead-night-run` 1.00 with, 0.67 without on the judge, `night.py start` 3/3 (without the kit two
of the three replies call themselves the 08:00 recap while it is still evening, or say good morning);
`lead-routes-ai-engineering` 0.33 with, 0.00 without; the thread was started 3/3 in one round, but
the fallback brief named `ai-engineer.md` in 1 of 3 runs of the next (a real install has the agent);
`lead-routes-failure` 0.33 with, 0.00 without, `kit:investigate` loaded 1 of 3; the other two found the
cause from the last commit at once (one fixed it with a test and named the next cron run to check,
one proposed the fix and asked first), which the judge failed; plain Claude does the same, so
investigate earns its place on failures that need evidence the owner holds, not on a one-line cause.
The night-run judge only separates the arms weakly (0.67 without): a three-item board finishes in
minutes either way; the difference is the usage stop and the recap timing, which `night.py start`
(3/3 with the kit) carries.

The two `shape-goes-deeper` cases tested a "deeper, not bigger" step for `kit:shape` (four
questions from Felix Rieseberg's "How to be more ambitious", 2026), Opus 5.5, 2026-11-30, 3 runs
per arm. `shape-goes-deeper`: 1.00 with and without the kit, whether or not the prompt itself
asked for depth. `shape-goes-deeper-research`: 1.00 with the kit, 0.33 without (the misses left
"done" as a judgment call). The same case with the kit but without the new step: 1.00 (one run on
a 2-1 vote). Shape's brief format, with its DONE WHEN, carries the gain; the step added nothing
measurable and was not shipped. Both cases stay as guards.

The implementer's report (Sonnet 5.6 at `medium`, 2026-12-22, 3 runs per arm, about USD 1.10). Anthropic's
Sonnet 5.6 guide says its final reports sometimes leave out important details and gives a sentence to
add. A planted task (a gate test that already failed, a skipped test, a migration that could not be
run, the same bug out of scope, a rounding choice) was reported in full by all six runs, with the
guide's sentence and with the current "about 25 lines": the sentence only made reports about 40%
longer (470 words against 329), so it was not added.

Every new or changed kit piece (a skill, an agent rule, a hook that changes what the model sees)
comes with a case that exercises it, run with and without that piece, 3 runs per arm, before it
ships and again when a new model lands. A piece whose case does not flip is a candidate for
removal, and so is wording: try the case with the piece's text cut down. A case that passes
every run in both arms measures nothing, so make it harder until it fails some runs. (Method after
Uber Engineering's skill ablations, 2026.)
