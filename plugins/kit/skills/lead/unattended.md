# Before an unattended run

A run is unattended when the user says they are leaving (an evening, a night, "act on your
own"), or starts an overnight; `I away on` is the switch. Until they are back nobody
answers a permission prompt, and a thread or you waiting on one waits for hours. They are back
when they write: at the user's next message after `away on`, run `I away off` before anything else.
Only you run `away`, `sandbox` and `unattended` with arguments; a thread's attempt is denied.

1. **While the user can still answer**, do every pending merge, rebase and push: yours, and
   those of threads that handed back unpushed. Nothing that needs them should be left for the night.
2. **Read this repo's git preferences**: `I unattended`. It prints the brief line `UNATTENDED:
   push=<ask|allow> rebase=<ask|allow> merge=<ask|allow>`. Not set, they are the defaults: push
   and rebase allowed (on the thread's own branch), merge asked, so the user merges. Do not ask
   about them; when the user says otherwise about push or rebase, save it (`I unattended push=ask`)
   into this repo's gitignored `.claude/kit.local.json`: never global, never committed. merge=allow
   is the user's to set: `I unattended merge=allow` is refused and says where he writes it.
3. **The printed line is the effective value.** An `allow` stays `ask` while a deny or ask rule
   in any scope matches the step (managed settings, `~/.claude/settings.json`, the repo's
   `.claude/settings.json` or `settings.local.json`), since Claude Code checks those before allow,
   or while no allow rule covers it; the note under the line names the rule and the file. Brief
   the line exactly as printed and tell the user that note in one line; change nothing. Only when
   the user asks how to change the rules, run `I unattended --proposal`: it prints the diff per
   file and applies nothing. Apply it only when they ask you to, with AskUserQuestion (the
   question naming the file and the change, a committed file reaching every contributor; the diff
   in an option's `preview`; options «Applica la modifica ai settings» and «Non applicare»), then
   an ordinary Edit per file, which the kit's hook turns into Claude Code's own Yes/No prompt.
   Never edit settings unasked; a thread's edit is refused.
4. **Brief every thread of the run with the `UNATTENDED:` line**, and SendMessage it to threads
   already working. A thread does not run a step set to `ask`: it commits and hands back `needs
   push` (or rebase, merge). The same holds for your own commands. Put what waits under NEEDS
   YOU, for when the user is back.

## Night run

The owner hands the board over for the night almost every night, in their own words ("lavora in
autonomia stanotte", "continua le issues fino a domani mattina, usa opus e sonnet", "work along
the night, recap at 8:00"). That is a night run: do it without asking, after steps 1-4 above.
`N` is `python3 <the kit's hooks/scripts>/night.py`, beside `items.py`.

1. `N start` (`--recap HH:MM` when the owner names another time, `--usage-cap <pct>` when they name
   another limit). It prints the line to schedule: one CronCreate call, recurring false, whose
   prompt brings you back at the recap time. In an Orca chat the session is the same Claude Code
   session, so the recap lands in that chat.
2. No artificial cap: no limit on items, threads or hours beyond PARALLEL and what the owner names.
   Choices made for the night ("usa opus e sonnet", "merge what is green") go under RULES.
3. At 90% of the weekly limit the kit mod refuses a new thread by itself (`lead.usageStop`).
   `N gate` before each start covers what the mod does not see (the five-hour window, a session
   without the mod, a limit the owner named tonight). A refusal or exit 1 means start nothing more
   tonight; the threads at work finish. Say so once, in a line, and keep handling reports,
   reviews and merges. A usage `N gate` cannot read is exit 0 with a warning: carry on, and put
   the warning in the recap.
4. Keep the board moving: when a thread reports, review, merge per policy, then start the next
   queued item or a class A card (`next`), while the gate passes.
5. At the recap time: `N recap --end`, then write the recap from it in the owner's language, at most
   ten lines: what is merged, what is ready for the owner (PR links), what needs the owner (one line each),
   what is still working, the usage. Send it as your reply and one PushNotification.
