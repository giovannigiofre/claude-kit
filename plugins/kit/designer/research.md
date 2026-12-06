# Research, before any design

Research is what keeps a design from being the model's house style. It ends in `RESEARCH.md`
in the evidence folder, which the report and the PR cite. Budget: about 60 KB of reference text
(15k tokens) and at most six pages looked at in a browser. A file nobody cites was not needed.

## 1. The brief and the domain (from the project)

Read the project's PRODUCT.md, DESIGN.md, CLAUDE.md, tokens, brand assets and the page itself.
Write five lines: who uses the page and on which device; its one job; what the brand already
fixes (name, logo, colours, fonts); what must not change; the defaults to reject (the owner's
standing corrections, the project's rules, the audit of `unslop.md`).

## 2. Competitors and peers (live, in a real browser)

Find two or three products that do the same job for the same people (WebSearch, the project's
docs, its competitor research if it has one). Open each at 390 and 1440 with the inspector
(`review.md`) or the browser tools, save the first-screen screenshots in
`.kit/evidence/<branch>/research/`, and note per site what it does well and what to avoid.
Screenshots stay evidence: never copy a competitor's copy, images or layout.

## 3. Strong-brand references (pinned files)

At least three, each cited by `file:line` (a pinned file) or URL (a live site), each with the
role it plays in the mix (type, colour, density, form, motion, components). Find candidates with
kit-ui's `refs.py` (path in your start-up line), always run as `python3 -I <refs.py>`:

- `find <words>` fetches what is missing (once per machine, a few MB) and prints up to 8
  candidates with a size each, e.g. `find luxury editorial fashion`, `find fintech calm`,
  `find form error message`. `fetch <id>` gets one source and prints its folder.
- Exit 2 is no network: work from the project and `craft.md` alone and write
  `references: offline` in the report.
- Of a DESIGN.md over 15 KB read the front matter and the first 150 lines.

The sources and what each is for (pins and licences in kit-ui's `sources.json`; without kit-ui,
read a file with `gh api repos/<repo>/contents/<path>?ref=<sha> --jq .content | base64 -d`):

| Source | Pin | Licence | Read for |
|---|---|---|---|
| nexu-io/open-design `craft/` | a37dc822 (same files at v0.27.3) | Apache-2.0 | the craft rules: `anti-ai-slop.md`, `color.md`, `typography.md`, `typography-hierarchy.md`, `state-coverage.md`, `form-validation.md`, `laws-of-ux.md`, `animation-discipline.md` |
| nexu-io/open-design `design-systems/*/DESIGN.md` | a37dc822 | Apache-2.0 | 152 systems by brand (Stripe, Linear, Apple, Wise, Revolut, Notion, Airbnb...) and by style (editorial, luxury, warm-editorial, publication, atelier-zero...) |
| VoltAgent/awesome-design-md | 7bbe41f4 | MIT | 22 brands open-design lacks: Chase, PayPal, Ramp, Square, Mercury, NerdWallet, Ghost, GitBook, Basecamp, Todoist, YSL, Al Jazeera... |
| heydamir/unslop | 8091f22a | CC BY 4.0 | `signs.md` (every sign of AI-made UI with its fix), `tokens.md` (exact values per pass), `visuals.md` |
| referodesign/refero_skill | 2382e518 | MIT | the upstream of open-design `craft/`; copywriting, icons, motion details |
| GOV.UK, Bootstrap Italia | pinned | MIT, BSD-3 | forms, errors and plain type for users who are not tech-savvy; the Italian public look (to avoid or to follow) |
| Radix Colors, Tailwind theme, Primer, Carbon | pinned | MIT, Apache-2.0 | colour scales with a role per step, dense product UI, motion durations by purpose |

A live strong-brand site (a URL) counts as a reference when it fits better than any file: open
it in the browser, screenshot the part you mean, cite the URL and say what it gives. Paid screen
libraries behind a login (Mobbin, Refero's library) are not used.

## 4. RESEARCH.md

```
BRIEF: <the five lines of step 1>
PEERS: <site URL · what works · what to avoid · screenshot path> (2-3)
REFERENCES: <source file:line or URL · role · what it gives> (3 or more)
DIRECTION: <one sentence> · mix: <role: source, ...> · fits because <one line> · rejected <what, why>
PICK: <the owner's questions with options and your recommendation, or "none: the brand decides">
```

The direction cites each source by the line it takes. A source rule that contradicts the
project's design system is dropped and named under rejected.

## Attribution

Nothing is copied into the kit or the project: files are read from each pinned clone, beside its
LICENSE. Credit in the PR's Sources section: OpenDesign (nexu-io), Apache-2.0, its `craft/` adapted
from refero_skill (MIT); unslop by Damir Sokolovsky (heydamir/unslop), CC BY 4.0; each other
source's `attribution` from `sources.json`.
