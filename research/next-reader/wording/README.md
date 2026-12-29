# How much would paraphrase review change?

We sent all 21 eligible unresolved wording pairs from the checked reader's three mixed-prose runs to three fresh GPT-6.3 Astra contexts. Each reviewer saw the source and both statements in randomized order. The [instructions](instructions.txt) withheld which was the reference and all intervention outcomes. We added four controls per reviewer. The [plan](plan.md) required unanimous decisions and perfect controls.

All 12 control judgments agreed with the controls. Eight pairs were unanimously equivalent, nine unanimously different and four split. The [results](results.json) include both wordings, votes and reasons. See the uncombined [first](judge1.json), [second](judge2.json) and [third](judge3.json) answers.

| Mixed 42 | Automatic v1 | Secondary model review |
|---|---:|---:|
| Full fidelity | 41.93% | 43.20% |
| Exact paths | 47.47% | 47.47% |
| Correct verdicts | 74.33% | 74.33% |
| Passes | 297 / 753 | 307 / 753 |
| Passes when acceptance changes | 172 / 459 | 178 / 459 |

The reviewers can reasonably be challenged. In `v1_3` all three accepted “Fewer tables would materially limit repairs” as interchangeable with “The annex would leave too little working space.” A change in layout might separate those claims. Even unanimous model review cannot establish the author's intent. The reader and reviewers share a model family. This is a sensitivity check on eligible pairs only. Omitted claims, different support structures and wrong targets are outside its scope.

The automatic score stays fixed. The [review API](../../../docs/reader.md#export-unresolved-wording-for-review) can bind an independent decision to the exact pair and graph versions. Run `uv run --frozen python research/next-reader/wording/judge.py --check` from the root to validate the question order, controls and separate scores.
