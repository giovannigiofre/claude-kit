# The unslop pass

Adapted from unslop by Damir Sokolovsky ([heydamir/unslop](https://github.com/heydamir/unslop),
CC BY 4.0), pinned at 8091f22a: its audit, direction lines and nine-pass order, in our words and
cut to what the designer needs. Its full sign list (`references/signs.md`) and exact values
(`references/tokens.md`) are read from the pinned clone (`refs.py fetch unslop`); its scripts,
images and story video are not used.

Generated UI fails in the same predictable ways: every surface glows, labels carry emoji,
spacing is whatever was typed, the copy shouts. Removing that is half the job; a clean screen
that could belong to any product is the next template. The result is a screen only this product
could have.

## Run it twice

1. **Audit before designing** (step 2 of the agent): go through every group of `signs.md`
   (surfaces and colour, type, icons, spacing, copy, components, landing pages, visuals, motion,
   template look) and list each sign found, one line each, with the file and line or the
   element. Then grade it:
   - heavy (signs across colour, type, icons and copy): the full direction and all nine passes;
   - light (mostly designed, a few signs): polish only, the brand's palette, type, layout and
     visual kept; bigger ideas go to the report as suggestions;
   - none: say so and suggest at most three refinements with exact values. A good screen is
     not changed just to be different.
2. **Audit the result** (step 6, `review.md`): the same list on the rendered page at 390 and
   1440. Every sign still there is fixed or named in the report.

## Direction lines (with the research)

- **Product:** what it does and for whom, one plain sentence.
- **Character:** two or three concrete words (`exact, warm, unhurried`). Not clean, modern,
  sleek, minimal or premium: they describe every template.
- **World:** the place or material the product belongs to (a tailor near cloth, chalk and
  thread; a payroll tool near ruled paper and receipts). It tints the neutrals and picks the
  accent and the visual.
- **The bright moment:** the one or two pieces of content that carry the colour and the craft.
- **Signature:** one small detail only this product would have.

## Nine passes, in this order, each across the whole screen

1. Spacing (rhythm first: everything reads differently once it is right).
2. Colour (one neutral ramp tinted toward the world, one accent with a meaning).
3. Icons (one set, one size, one stroke, or none).
4. Copy (before type and layout: the headline's length decides them).
5. Type (few sizes from the scale, weights 400-600, tabular figures).
6. Layout (asymmetry or a large product view instead of everything centred and stacked).
7. Details (radius by size, hairlines, focus rings, states).
8. Visuals (the product itself or one concrete metaphor; never a glossy blob).
9. Motion (static unless it explains something).

When nearly every line changes, plan the passes in order, then write the new screen in one go.
