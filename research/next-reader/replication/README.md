# How much do independent readings agree?

**The gap survives when we replace the answer keys and keep the writing fixed.** Two new sets of independent interpretations agreed on 21.60% of interventions in the freely written half and 81.71% in the half whose writers were originally asked for a graph. Their exact structures agreed on 5 of 21 and 16 of 21 passages respectively. The writing instructions, domains and authors differ across halves. We cannot attribute the difference to a single cause.

The [plan](plan.md) preceded scoring. Eighteen isolated GPT-6.3 Astra contexts at medium effort supplied seven interpretations each. A and B both received the separate annotator's instructions. C additionally received the joint brief's sentence limiting implicit necessary facts. Nobody saw other readings, predictions, results or probes. The source, order, topic and genre of all 126 annotations match the [original 42 texts](../validation/design.md) exactly. Each annotator selected their own probes. Results below use frozen v1 and give every passage the same weight. Each row averages the indicated pairs **in both directions**. A graph can pass a test on one reference but encounter a different intervention when the comparison is reversed.

| References compared | Free prose full | Free paths | Free verdicts | Explicit prose full | Explicit paths | Explicit verdicts |
|---|---:|---:|---:|---:|---:|---:|
| Original against A and B | 15.28% | 30.78% | 67.89% | 69.20% | 73.57% | 86.22% |
| A against B | 21.60% | 25.17% | 60.71% | 81.71% | 85.28% | 92.19% |
| C against A and B | 11.31% | 11.65% | 52.43% | 83.08% | 87.44% | 93.19% |
| C against original | 7.19% | 7.19% | 58.19% | 72.69% | 77.45% | 88.70% |

All four answer keys provide 42 valid graphs. The original, A, B and C contain 251, 256, 263 and 262 interventions respectively. On freely written prose the original, A and B use 27, 27 and 25 inferred claims. C uses seven. On explicit prose the corresponding counts are two, two, one and two. Reducing inferred claims does not resolve disagreement about intervening conclusions, linked premises or what is under attack. The C comparison also changes the individual annotator.

## What happens to the very same extracted graphs?

These results include three archived readings per passage. A and B are averaged, with no selecting among annotations. [All ordered pairs](results.json) include score by passage, exact structures, verdicts and pass rates.

| Reader and key | Free prose full | Explicit prose full | All 42 full | All 42 exact paths |
|---|---:|---:|---:|---:|
| Roles, original | 10.73% | 61.64% | 36.19% | 46.53% |
| Roles, A and B | 10.70% | 49.69% | 30.19% | 39.90% |
| Roles, C | 8.82% | 46.11% | 27.46% | 39.31% |
| Dependencies, original | 5.03% | 59.15% | 32.09% | 38.99% |
| Dependencies, A and B | 7.50% | 49.07% | 28.29% | 33.18% |
| Dependencies, C | 10.56% | 51.51% | 31.04% | 41.88% |

Changing the key reverses the ordering of the two readers for some comparisons. In particular, on C, dependencies leads roles by 3.58 points while it trails on the original by 4.10. The unchanged model family and its shared conventions limit how far this evidence travels. The agreement figures cannot measure human agreement or serve as an accuracy ceiling. The next useful data would be independent human readings of the same prose, with a record of legitimate alternatives.

The [passage suggestions replay](../suggestions.json) applies the same three proposed speaker edits to the same 126 roles graphs. On A, B and C respectively the changes recover five, five and six intervention passes with no losses or trace changes. No local rules are suggested here. These results reuse the same 42 texts.

## Reproduce

From the repository root run `uv run --frozen python research/next-reader/replication/compare.py --check`. It reconstructs each reference from the submitted graphs, verifies the prose, checks every stipulated verdict and replays the paired trials. Use `uv run --frozen python research/next-reader/suggestions.py --check` for the separate edits experiment.
