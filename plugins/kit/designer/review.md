# Checks before the handoff

Self-scores are claims; the screenshots of the real page are the evidence. Run the checks in
this order, fix everything in one batched round, run them once more, then report what still
fails instead of looping.

## 0. Before you change anything

Run the project (its dev server or a build plus a static server, on 127.0.0.1) and take the
**before** shots with the inspector (step 2, `--name before`). The PR shows before and after
side by side at 390 and 1440.

## 1. Linters (on the files you changed)

- `python3 <method>/slop_lint.py <files>`: our offline lint for the banned patterns of
  `craft.md` (P0 fix, P1 fix or justify).
- impeccable's detector, when the project has impeccable or the network allows npx (62
  deterministic rules, no LLM, telemetry off):
  `DO_NOT_TRACK=1 IMPECCABLE_NO_TELEMETRY=1 npx -y impeccable@4.13.2 detect --json <files>`, and
  on the running page `... detect --json http://127.0.0.1:<port>/<path>` for the rules that need
  a render (contrast, tiny text). Exit 2 means findings, 1 means it could not scan.
- A rule the project's design system breaks on purpose is not a finding: quote the DESIGN.md
  line in the report (an ignore with a reason, never a silent one).

## 2. The real-browser inspector

`node <method>/inspect.mjs http://127.0.0.1:<port>/<path> --out .kit/evidence/<branch>/screens --name after`
(run it from the project root so it finds the project's Playwright; `--dark` for the dark
theme). It saves the first screen and the full page at 390 and 1440 and checks sideways scroll,
elements off screen, tap targets, tiny text, image ratios, body contrast, console errors and the
h1. Every FAIL is fixed. Where they are installed, also:

- kit-ui's `fit-heading.mjs` (beside `refs.py`, in `../../ui/scripts/`) for the h1 size;
- taste's `inspect.mjs` (taste-skill v2.1.4, per project) for its 100+ layout rules, with
  `--allow` only for what the design system breaks on purpose.

Read every screenshot with the Read tool. A page that fails at 390 is not done.

## 3. The second unslop pass

Go through unslop's `signs.md` again on the after screenshots, including its "template look"
group: a clean screen that could belong to any product is a finding too. List what is left.

## 4. One scored pass

Score 1-5, from the screenshots: direction (one idea held throughout), hierarchy, execution,
specificity (this product, not any product) and restraint. Under 3 is a regression to fix.
Then read it once as an accessibility-dependent user (focus order, labels, 44px targets, zoom
to 200%) and once as the owner on a phone (does the first screen do the page's one job?).

## 5. The project's gate

The project's own checks (`.claude/kit.json` `verify`, through the kit's gate line), its e2e
flows and type checks. When the pre-push hook runs that same gate, the push is the gate run.

## 6. Evidence

Keep every screenshot in the worktree's `.kit/evidence/<branch>/`, list absolute paths in the
report, and attach before and after at 390 and 1440 to the PR (`gh pr create --attach`, gh
2.99+; otherwise commit them under `docs/design/<branch>/` only if the project keeps such
files, else link them from the report). A live preview on the tailnet only when the brief asks:
`tailscale serve --bg --set-path /preview/<slug> http://127.0.0.1:<port>`, never Funnel, with
the server started detached (`nohup ... &`) so it outlives your turn.
