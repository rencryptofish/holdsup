# Which quoted rules have to hold?

An agreement may stop applying while every other fact remains true. A draft that records that agreement only as a warrant prevents an evidence withdrawal from disabling the step.

[The source-only prototype](roles.py) proposes an alternate graph when the exact, uniquely anchored quotation signals a commitment, empirical custom or situated condition. It excludes likely explanatory principles, links an existing quoted claim or introduces one, and validates the graph to avoid cycles. The alternate requires the quoted claim together with the other inputs. This is a review suggestion. For example, a generic maxim about following rules can trigger a false positive. Ask whether the passage asserts an independently contestable practice, events or conduct, or simply explains why these premises suffice.

## Results on archived graphs

| Set and reader | Original full | Suggested full | All quoted warrants promoted |
|---|---:|---:|---:|
| GPT-6.3 revised, target 24 | 48.91% | 55.85% | 55.85% |
| GPT-6.3 revised, earlier 18 | 56.04% | 56.04% | 42.46% |
| Previous revised, target 24 | 48.51% | 51.49% | 52.08% |
| Previous revised, earlier 18 | 56.22% | 56.22% | 41.40% |
| Controlled 48, standard | 43.92% | 49.48% | 39.06% |
| Controlled 48, revised | 56.77% | 56.77% | 46.35% |
| Archived 30, single reading | 63.33% | 63.33% | 53.33% |

On the GPT-6.3 revised 24, exact paths rose from 58.40% to 65.34% and verdict agreement from 94.64% to 98.02%. False accepts fell from 20 to 5 of 480, and 20 more decisive tests passed. All 35 additional full passes came from four passages across three runs. The cues were designed after seeing the 24 and 18 cases. Later checks on the controlled contrasts and archived 30 found no losses. All passages are synthetic and repeats share the same sources. Do not estimate generalization from these numbers.

[Support differences](remaining.json) compare sorted premises, backing and conclusions after aligning claims, independent of objections and wording. Nine of 72 revised target graphs still differ. Three attach a usage restriction to an arithmetic count instead of its implication, two add an observation to its own rival explanation, and one omits the completeness of the candidate field. Check the earliest step where the extra fact is genuinely needed. Of 16 discrepancies in 54 earlier graphs, 15 omit backing for transfers from particular samples, measurements or proxies. A targeted question would ask what makes this sample, comparison or proxy informative about the wider claim. Keep assumptions separate from quoted premises. The v1 wording check may leave sound reconstructions unassessed.

## Replay

From repository root, run the following to regenerate [the ablation](roles.json) and [support comparison](remaining.json) from saved model answers. Neither command calls a model. The support comparison uses the references only after generating the alternate graph.

```sh
uv run --frozen python research/next-reader/structure/cohorts.py
uv run --frozen python research/next-reader/structure/remaining.py
```
