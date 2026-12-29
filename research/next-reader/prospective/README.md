# Review edits on 42 new arguments

**A narrow attribution edit recovered 68 failed interventions across ten passages.** In the [planned trial](plan.md) the reviewed roles reader scored 56.84%. Applying every default suggestion to copies of those readings raised the score to 65.36%, a gain of 8.52 percentage points. The paired 95% passage resampling interval was +3.82 to +13.98 points. Every verdict and reasoning trace was unchanged. All 25 proposed field edits removed a dialogue label from a narrative report while keeping the actual words. There were no proposed conjecture edits on this set.

| Reading | Full | Paths | Verdicts | Full passes | False accepts | Decisive passes |
|---|---:|---:|---:|---:|---:|---:|
| Roles draft | 37.91% | 84.32% | 96.73% | 302 / 789 | 16 / 645 | 179 / 489 |
| Roles with certainty review | 56.84% | 84.32% | 96.73% | 450 / 789 | 16 / 645 | 276 / 489 |
| Plus speaker suggestions | 65.36% | 84.32% | 96.73% | 518 / 789 | 16 / 645 | 320 / 489 |
| Also accept suggested rules | 65.36% | 84.32% | 94.75% | 518 / 789 | 13 / 645 | 320 / 489 |

**Keep the rule option off unless you inspect each change.** Adding rules affected six graph traces. Moving a general claim about promises into the required premises can make support disappear when an extra claim isn't granted. A description of usual florist practice can be read as a withdrawable fact. The two edits together cost 15 net correct verdict pairs while reducing incorrect acceptances by three. The unchanged full score hides this tradeoff. Inspect `p5_3` and `p1_5` in the [saved results](suggestions.json) and the [source collection](../prospective.json).

## Design and limitations

Six isolated authors supplied the writing, intended graphs and 263 paired evidence changes. Writers chose their topics and were not told about the edits. There are 14 articles, 14 essays and 14 debates. The study measures one attribution convention in synthetic English prose where the author also specifies the graph. There is no human reference or assessment of the speaker field's implications for other tasks. The three runs reuse the same texts and each passage has the same weight. The estimates are conditional on this material and on GPT-6.3 Astra at medium effort.

All 126 drafts were valid. The [certainty pass](roles/results.json) made 42 edits, kept 81 drafts without changes and rejected three reviews, retaining the corresponding drafts. All comparisons use those 126 readings, including the fallbacks. See the [separate checked reader experiment](../self-check/README.md) for a different way to read the same prose.

## Verify

Run from the repository root. The first two files bind the code and study design, then the original responses and suite. Replaying the analyses uses local files only.

```sh
d=research/next-reader
uv run --frozen python "$d/frozen/verify.py"
uv run --frozen python "$d/prospective/assemble.py" --check
uv run --frozen python "$d/reader_study.py" check "$d/prospective/roles"
uv run --frozen python "$d/suggestions.py" --prospective --check
```

The [earlier replay](../suggestions.json) is retrospective. On the original four collections together, 31 speaker or confidence edits recovered 93 intervention passes. Accepting the five rule edits too recovered 15 more passes. Across those 2,277 paired trials there were no full-test losses. The more detailed dependencies reader triggered none of these suggestions. The new verdict regression is a reason to keep the earlier replay separate from the fresh comparison.
