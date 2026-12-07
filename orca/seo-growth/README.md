# seo-growth: the weekly growth loop

`seo` works on demand; `seo-growth` runs once a week per site, as an Orca automation in that site's
repo (`../routines/seo-growth.md`, agent `../agents/seo-growth.md`). A precheck pulls the site's
admin API, official news and Google's update history and scores them with no model; Claude starts
only when there is a candidate over the floor or a verdict due, and then opens at most **one** PR or
nothing. The owner merges every PR it opens, whatever `lead.merge` says. It never merges, pushes to
main or deploys.

```
orca/seo-growth/
  data/thresholds.json   floors and caps (the floor, 2 open PRs, 28-day cool-down, ...)
  scripts/
    pull.sh              admin API (summary, pages, queries, bing) + feeds + Google status + top pages' HTML,
                         their internal links' status, robots.txt
    score.py             the pull -> ranked candidates.json, with every guardrail applied
    ledger.py            per-page experiment ledger, and the candidates a run passed on
    sources.py           RSS/Atom -> news.json, Google status -> rollouts.json, watched pages -> watch.json
    panel_engines.py     the AI panel on claude -p and OpenCode Go models (agent run only, no API key)
    schema_lint.py       JSON-LD consistency (dateModified = visible date, complete WebApplication)
    site_audit.py        technical audit of the fetched pages (title, noindex, canonical, hreflang, duplicates,
                         broken internal links) and robots.txt; checks after OpenSEO's audit (MIT, no code copied)
    report.sh            POST /admin/api/agent-report (never retried: a report is posted at most once)
    ship.sh              the only way it opens a PR: runs the site's gate; exit 0 pushes and opens it,
                         labelled `seo-growth`; a failing gate pushes nothing
    _token.sh, keychain_header.py   the Keychain read (20 s timeout) into a mode-600 curl header file
  tests/                 the deterministic scenarios on a fixture pull (run by tests/run_all.py)
../scripts/seo_growth_precheck.sh   tidy, kit checkout, pull, score: exit 1 skips the run
../scripts/seo_growth_tidy.sh       removes earlier runs' worktrees that left nothing behind
```

State lives in `~/.local/share/claude-kit/seo-growth/<site>/` (runs, ledger, panel). The agent keeps
nothing about a site: each site's data lives in its own repo, in `.claude/seo-growth/`, owner-edited:
`site.json` (origin, repo, gate, rules, allowed types, related map, feeds, guide cap),
`calendar.json` (demand peaks, each with an official source and the year it was checked for) and
`panel.json` (the fixed AI-citation prompts).

## What score.py enforces before Claude sees a candidate

- **Stops:** autopilot paused in the admin; no data; 2 open `seo-growth` PRs on GitHub.
- **Floor:** a candidate needs an estimated number of extra clicks over 28 days: 20 for an
  established site, and for a small one 10% of the site's own 28-day clicks, never under 2 (a new
  site with 18 clicks a month would otherwise never clear 20, and only fixed placeholder scores
  would). Sources: low CTR for the position, striking distance (positions 5-20), internal links
  from GSC co-occurrence (at most 3 per PR), decay, schema errors, technical errors (`tech-fix`: a
  noindex or a canonical elsewhere puts all the page's clicks at risk, other errors score like a schema
  fix; only when site.json allows the type), official news on a cluster with impressions, calendar
  peaks 4-8 weeks ahead, AI-panel gaps. Striking distance follows the site's best page for a query: when
  another page already ranks above 5 for it, it is dropped (the internal-links pair covers it).
- **Rank moves:** the queries whose GSC position moved most against the previous 28 days
  (`rank_moves`), rank tracking with no SERP API; informational, the report lists the losses.
- **CTR curve:** the site's own expected CTR per position bucket only when the bucket has 500
  impressions and 30 clicks; else the default curve. A new site's 7 clicks on 600 impressions made
  its own poor CTR the expectation, so no page ever looked low.
- **AI panel:** the fixed prompts, run every 28 days by the agent (never the precheck) through
  `panel_engines.py` on several engines under the owner's subscriptions, no API key: `claude -p`
  (Claude subscription; the API-key variables are removed from its environment) and OpenCode Go
  models with OpenCode's web search (`ai_panel.engines`). The first engine is the baseline the
  3-runs rule reads; the others show which engines cite the site (`ai_panel.engines` in
  candidates.json). It is a proxy,
  not Google AI Overviews. An uncited prompt becomes a candidate only when its page already ranks
  in the top 10 with 100 impressions; otherwise it is a ranking problem and only a note. Prompts that
  name the site (its domain, the name before the TLD, `brand_names` in site.json) are branded and stay
  out; the panel reports cited and mentioned (named without a link) per run, and the domains cited
  where the site is not.
- **Ledger rules:** no change on a page in its 28-day cool-down or with an open PR; nothing the owner
  closed in the last 90 days; never repeat a change that regressed; leave winners alone; a candidate
  a run read and passed on (`ledger.py pass`) stays out for 28 days unless its score doubles.
- **Freeze:** a verdict whose windows overlap a Google core or spam rollout (or the 28 days after
  it) is `confounded` and waits; decay is not acted on while a rollout runs. A rollout is not a reason
  to skip a change: it only delays the verdict.
- **Owner notes:** facts no PR fixes, from the admin summary: a week-on-week collapse of Google
  impressions, a low share of inspected pages indexed, released pages missing from the sitemap, no
  page in Bing's index, a jump in 404s, a robots.txt that keeps a search or AI-search crawler off the
  site, technical errors the site does not let the loop fix (`tech-fix` not in `allowed_types`). The precheck prints them on a skip and posts them as the
  run report.

## Free data sources: what is used and what is not

- Used: GSC and Bing through the site's admin, Cloudflare, CrUX, the sites' own pages and
  robots.txt, the panel on the Claude and OpenCode Go subscriptions.
- Bing, free with the key the admin already holds (both admins since 2026-12-07): `pull.sh` saves
  `GET /admin/api/bing` as `bing.json` (inbound links per page from GetLinkCounts, who links with
  what anchor from GetUrlLinks, weekly impressions and related searches from GetKeywordStats and
  GetRelatedKeywords); `/admin/api/queries` and `/pages` carry Bing's own rows in their `bing`
  field. score.py adds them to each candidate as `evidence.bing` (its pages' inbound links and Bing
  rows, its queries' Bing rows and keyword research) and sums them up in `bing` in candidates.json,
  with the Bing queries GSC does not have. Evidence only: Bing never makes a candidate nor changes a
  score, and a related keyword is wording evidence for a page that exists, never a reason for a new
  one. A site that does not serve the endpoint is a note, not a stop. The admin's own Bing notes go
  to `notes`; a GetRelatedKeywords HTTP 4xx (Bing refused the startDate/endDate the admin sends) is
  an owner note: the fix is in the site's admin Worker.
- Not used: Google autocomplete and Google Trends (no official API open to automated use; their
  terms forbid scraping), any paid API (DataForSEO, OpenAI): the owner pays for none.

## Owner steps, once

1. The analyst token, one for every site, is the Keychain item `seo-growth-analyst` (generic
   password, account `$USER`); the site keeps its SHA-256 as the `ANALYST_TOKEN_SHA256` secret.
   Check: `bash orca/seo-growth/scripts/pull.sh <site> --check` prints
   `ok ok autopilot=true site=<origin>`. Only `pull.sh` and `report.sh` read the item, and the token
   never reaches a shell variable, the environment, argv or an xtrace.
2. Read the site's `calendar.json` once and set `owner_reviewed_on`.
3. OpenCode's web search: open `opencode` once, ask anything that needs the web, and answer its
   "Web Search" question with Allow; until then the OpenCode engines answer from fetched pages only
   and the panel reports "websearch not enabled".
4. `sh orca/install.sh` (copies the precheck to `~/.local/share/claude-kit/bin/` and makes the
   kit checkout), then the automation, below.

## The automation

```sh
orca automations create --name "seo-growth <site>" --provider claude --repo path:<path> \
  --base-branch origin/main --setup skip --trigger "17 6 * * 1" --timezone Europe/Rome \
  --prompt "$(sed 's/@SITE@/<site>/g' orca/routines/seo-growth.md)" \
  --precheck "$HOME/.local/share/claude-kit/bin/seo_growth_precheck.sh <path> <site>" \
  --precheck-timeout 300
```

Monday, an hour apart between sites. A skipped week shows in `orca automations runs --id <id>` as
`skipped_precheck`, with the precheck's lines (decision, owner notes); a run that starts costs one
Opus session (about $1-1.6 in Nov-Dec 2026).

Tests: `python3 orca/seo-growth/tests/test_seo_growth.py`. The model-judged cases (picking, refusing
an injected instruction, unsourced numbers) live outside this repo, in `cases/seo-growth/`.
