# Which link deserves a second reading?

**Ask about a disputed link whose interpretation changes the explanation.** First establish that readers actually disagree about what the text says. A solver can show the consequences of moving a link, but even a dramatic change gives no evidence that the original link was wrong.

## A development experiment

I used the [18 existing development readings](../../benchmarks/microtexts.predictions.json), with 63 moves and 493 distinct legal alternatives that change one move’s role, target or both. I kept the thesis and premise groups fixed. No model calls or human annotations were collected.

For each passage I enabled every inference and tried every subset of the original reading’s leaf claims. For each possible removal of one granted leaf I compared both endpoints across graphs. A disagreement meant a different verdict at either endpoint, or, for the full comparison, a different [explanation](../../src/holdsup/_counterfactual.py) at either endpoint too. All 16 legal switches between rebuttal and undercut at the same unit changed some explanations. **None changed a verdict** on this panel.

These hypothetical inputs come from the original prediction. An edit can turn a leaf into an intermediate claim, so the original grants can mask changes. These inputs are only for ranking. The [unchanged v1 evaluator](../../benchmarks/fidelity_microtexts.py) uses its own reference interventions for scoring after ranking.

| Selection policy | Development macro fidelity | Information used after ranking |
| --- | ---: | --- |
| Keep original | 53.405% | None |
| Pick the graph agreeing most often with all generated graphs on paired verdicts | 52.016% | None |
| Same, require explanations too | 36.276% | None |
| Ask about a uniformly random move | 57.559% | One simulated answer |
| Ask about a random move directly targeting the thesis | 56.183% | One simulated answer |
| Ask about the move most likely to change a verdict under uniform edits | 53.405% | One simulated answer |
| Same, include changes in explanation | 58.961% | One simulated answer |

Automatic selection counted each distinct graph once, including the original. That gives arbitrary rewrites the same vote as the source reading. It failed badly here. [Shi et al. (2022)](https://aclanthology.org/2022.emnlp-main.231/) found execution agreement useful among model-generated programs. That result motivates testing candidates independently drawn from the text. It offers no basis for treating enumerated edits as samples of author intent.

For the simulated review, each move’s priority was the average fraction of changed pairs across its legal rewrites. I averaged ties exactly. The simulator returned the expert relation for the selected source group only when that exact move was representable by one legal edit. Otherwise it kept the original. It never selected the edit with the highest score. **One passage accounted for the entire gain from prioritizing explanation changes.** Excluding it puts this policy 2.44 percentage points below random. This is exploratory evidence about question selection, with an idealized respondent and a small sample.

## Next experiment with and without a reviewer

Use the [target and role experiment](parsing.md) with a shared first reading. Keep its thesis and groups fixed to isolate selection. Make two more independent readings of the relations from the passage and groups, hiding earlier links. Cache the same three readings for every selection policy. Track malformed proposals and preserve the first valid reading on failure. Score a missing document as zero.

1. **Automatic selection.** Among the three complete readings compare first valid, most matching typed links, most matching paired verdicts, and most matching paired verdicts plus explanations. Use the same hypothetical inputs in every arm. Break ties in generation order. Count each draw once, even if two produce the same graph. Measure the best available graph per passage only after sealing all choices. If this upper bound cannot beat the first pass by two points on development data, work on proposal diversity before tuning the selector.
2. **One question.** Take the strongest automatic baseline on development data. For each move, substitute each of the other readers’ proposed links in that graph. Rank by the mean fraction of changed explanation or verdict pairs across the other readers, counting agreement as zero. This equals the disagreement fraction times mean impact given disagreement. Record illegal substitutions and give them zero priority. Compare with random, disagreement alone, and impact over all legal rewrites. Use identical response options, averaging random ties over fixed seeds. When no valid disagreements exist, keep the graph and record the skipped question.
3. **Answer it from the source.** Show the full numbered passage and highlight the selected source group. Ask “Which statement does this support or dispute, or which inference does it challenge even if the premise holds?” Require a target and textual cue, or allow “unclear” and “wrong group.” Keep the graph on either of those answers, invalid edits or timeout. Hide votes, current choice, scores and reference labels. Log the answer and replay the changed graph. A separate reviewer or model can make mistakes. Track correct links broken as well as repaired.

For a model respondent, compare three readings plus one question with three plus an unrestricted fourth reading under the same model and total token cap. Log actual tokens, latency and fallback rates. For humans, cap each policy at one question and 60 seconds per passage. Randomize independent reviewers across policies so nobody sees the same passage twice. Report seconds and unanswered questions. Keep human and model results separate. [Staniek and Riezler (2021)](https://aclanthology.org/2021.splurobonlp-1.6.pdf) tested clarification with both derived and human answers in semantic parsing. [Kees et al. (2021)](https://aclanthology.org/2021.insights-1.20.pdf) found no advantage over random sampling in a related argument strength task. Both comparisons matter here.

**Proposed decision rule.** On development data require a two-point macro fidelity gain over the best equal-budget control to justify a larger test. If random review matches targeted review, retain the simpler policy. If neither beats unchanged readings, stop automatic edits. Freeze one selector and its controls before testing on fresh documents. Follow the [confirmation protocol](evaluation.md#3-confirm-on-unseen-prose), including the paired uncertainty interval, worthwhile gain and coverage, false support and decisive recall checks. Report performance separately on segmented relations and unsegmented prose.

## Integration boundaries

- Use [`Analyzer`](../../src/holdsup/analysis.py) and `trace(argument, observed(report), names)` with aligned identifiers. For prose align claims by source span and speaker, steps by aligned inputs and conclusion, and attacks by kind and target. Route ambiguous alignments to review. Never feed reference graphs, interventions or labels to proposal or selection code.
- [`plan_checks`](../../src/holdsup/planning.py) varies evidence within a graph. A changed link requires two graph evaluations. Preserve failed routes and answered objections even when the thesis is unsupported. For larger graphs share a seeded, bounded panel of grant sets and single and paired withdrawals across candidates.
- Treat disagreement as a ranking signal. Only use [`evaluate_decision`](../../src/holdsup/decisions.py) for expected value after estimating answer error, inconclusive rates and costs on independent examples. Three related generations do not establish calibrated probabilities.

## Reproduce the development table

[The experiment](review.py) ranks all 18 readings before loading any reference. It uses the same [candidate generator](diagnose.py) as the retrospective analysis. From the repository root with the [pinned corpus](README.md#reproduce-the-diagnostics), run the following command.

```sh
uv run --frozen python research/fidelity-next/review.py "$work/corpus"
```
