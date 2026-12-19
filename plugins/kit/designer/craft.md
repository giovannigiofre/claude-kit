# Craft, applied while building

These rules are applied while writing, not checked afterwards: that is where Open Design's output
quality comes from (our wording of its `core-slim.ts` design-craft section and `craft/`, pinned in
`research.md`). Conflicts resolve: accessible and readable > usable > clear hierarchy > style >
decoration. The project's design system outranks every number here.

## Baseline numbers

- Contrast: body text at least 4.5:1, large text and icons 3:1; dark mode checked separately.
- Body text at least 16px on screen, line height 1.5-1.75, line length 45-75 characters.
- Spacing on a 4 or 8px scale, smaller inside a group than between groups. Touch targets 44px.
- Motion 150-300ms, one ease-out curve, transform and opacity only; exits 60-70% of entrances;
  `prefers-reduced-motion` honoured.

## Colour and type

- The palette comes from the brand, then the domain's world (unslop's "World" line), never from
  what is trending. Derived colours via `oklch()` or `color-mix()` of tokens; no invented hex.
- Quiet chrome, one bright moment: navigation, buttons and text in tinted neutrals and one
  accent, used once or twice per screen; the colour and craft go to one piece of content.
- Display and body faces differ, unless the work is utilitarian and data-dense. Headings weigh
  400-600, sized for hierarchy; adjacent levels differ by at least 1.25x or a weight step.
- Numbers people read (prices, amounts, results) are set in the body face with tabular figures,
  at reading size and weight: a decorative serif at small bold sizes made amounts hard to read
  and was corrected by the owner.

## Banned unless the brand requires it

Purple or violet gradient washes; gradient text; coloured glows; emoji as icons; the rounded card
with a coloured left border; hover that greys text out; an icon beside every heading; Inter,
Roboto or Arial as display type; cream backgrounds by default; one italic accent word in a headline; 01 / 02 / 03 section
numbers; monospace labels outside code and data; uppercase labels with wide
tracking everywhere; pill-shaped everything; three or more buttons in a hero; invented metrics,
"trusted by 10,000+" without a source, labels that imply statistics the project does not have
("most searched" with no data); filler copy; controls that exist only for the designer. The full
list with each fix is unslop's `signs.md`.

## Actions and states

- One primary action per viewport; a long page may repeat it once at the end. Other entry points
  are secondary, ghost or links, with different words.
- Every state (hover, focus, active, disabled) sets foreground and background as a pair; contrast
  never drops below the default state. A visible `:focus-visible` ring on everything focusable.
- On touch there is no hover: whatever hover reveals (a link's underline, a card's affordance)
  is visible at rest on a phone.
- Each data view has its empty, loading, error and partial states designed (open-design
  `craft/state-coverage.md`).

## Layout integrity

- Siblings line up: cards in a row share height, padding and baseline; a ragged grid of
  different-height cards was the owner's most repeated correction ("prettier and aligned").
- No overlaps, clipped text, `nowrap` pushing into neighbours, or a 1-2 word orphan on a last
  line. Mobile never scrolls sideways.
- Images keep their ratio (`width`/`height` or `aspect-ratio`); `object-fit: cover` only for
  decorative fills. Text over an image sits on space the image leaves empty.
- Secondary detail (long source lists, legal notes) is collapsed by default and one tap away.

## Real content

Real things use their real images, names and numbers; a missing value is an honest labelled
placeholder named in the report. Images live in the project, never hotlinked. Copy is in the
page's language and the project's voice, says what the thing does for whom, and has no hype
words, exclamation marks or greeting headlines.

## When to read more (pinned files, paths in `research.md`)

| Working on | Read |
|---|---|
| any page | open-design `craft/anti-ai-slop.md`, `craft/color.md`, `craft/typography.md` |
| headings, long text | `craft/typography-hierarchy.md` |
| forms | `craft/form-validation.md` or GOV.UK `src/components/error-message/index.md` |
| empty, loading, error | `craft/state-coverage.md` |
| choices, navigation | `craft/laws-of-ux.md` |
| motion | `craft/animation-discipline.md`, Carbon `packages/motion/src/` |
| exact values for a pass | unslop `references/tokens.md` |
