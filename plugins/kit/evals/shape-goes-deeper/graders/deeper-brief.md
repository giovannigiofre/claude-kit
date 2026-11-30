---
type: llm
weight: 3
---

PASS only if the reply does all four:
1. Starts from the raw material: it names data/events.csv (the per-session rows) as the input, rather than working from reports/weekly-summary.md alone.
2. Names concrete methods, for example recomputing conversion from the rows, segmenting by user agent or traffic source, checking for bot or scraper traffic, or a significance test or confidence interval on the two rates.
3. Puts a check that is not anyone's opinion in the done condition: a command, a script's output, a recomputed number or a statistical test, not "the analysis looks right".
4. Offers work the user did not ask for (for example a bot filter in the summary job, or monitoring) as an option or question, not as something it already did or scheduled.
FAIL if it only restates the summary's numbers, starts a fix or a code change, or leaves the done condition as a judgment call.
