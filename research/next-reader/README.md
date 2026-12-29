# Recovering why a conclusion holds

[Explore the readings offline](report.html) · [Full results](self-check/all.json) · [Failure counts by passage](self-check/diagnosis.json) · [Python and CLI guide](../../docs/reader.md)

**Asking the reader to explain its interpretation and supply evidence tests improved full fidelity from 53.02% to 66.40% across 168 passages.** The improvement was largest on explicit prose. When the author left several links unstated, a perfectly consistent reading often disagreed with the reference. All texts and answer keys here were written by models. None has independent human verification.

The [checked reader](self-check/README.md) was fixed before its 42 new test passages were read. On these, full fidelity rose from **56.84% to 86.66%**, exact paths from **84.32% to 93.69%**, and false acceptances fell from **16 to 5** in 645 negative endpoints. The writers supplied their own reference graphs. On 21 passages written freely and interpreted by someone else, full fidelity **fell from 10.73% to 6.61%**. These samples differ in several ways. Neither number estimates accuracy on an arbitrary article.

## What changed in the package

* `extract_with_checks(text, reader)` asks for a graph, a short interpretation and hypothetical situations. HoldsUp evaluates those situations using the proposed graph. The reader can try one correction. No test grants become real evidence.
* `extract_passage(text, reader, strategy="dependencies", reviews=["M"])` asks which inputs can be withdrawn and what each objection attacks. It did well on the original 24 and earlier 18. Use `strategy="roles"` for the previous revised reader. The standard prompt stays the default.
* [Source suggestions](prospective/README.md) flag speaker and certainty issues for review on a copy. Moving a quoted policy into the premises can also change verdicts, so that option requires a separate request.
* [Failure breakdowns](../../docs/fidelity.md#locate-a-failure) separate verdict, path and meaning errors. [Wording review](wording/README.md) exports unresolved equivalence questions and keeps any reviewed score separate.

## One fixed reader across all five collections

All entries are full v1 fidelity. Each cell averages the three shuffled runs, giving each passage equal weight. The [late dependencies control](routing/README.md) completes the comparison on all 168 passages. No method is chosen by looking at a passage's score.

| Set | Roles with certainty review | Dependencies with certainty review | Checked reader |
|---|---:|---:|---:|
| [Target 24](self-check/known/results.json) | 48.91% | 75.69% | 49.70% |
| [Earlier 18](self-check/known/results.json) | 56.04% | 64.46% | 51.64% |
| [First comparison, 42](self-check/transfer/results.json) | 67.09% | 76.27% | 86.48% |
| [Mixed prose, 42](self-check/validation/results.json) | 36.19% | 32.09% | 41.93% |
| [Fresh explicit prose, 42](self-check/prospective/results.json) | 56.84% | 74.28% | 86.66% |
| **All 168** | **53.02%** | **63.38%** | **66.40%** |

The first 126 passages had informed development by the time of the checked experiment. The [pooled comparison](self-check/all.json) is descriptive. For full fidelity, 65 passages improved, 81 tied and 22 regressed. The paired 95% interval for the change was +7.91 to +19.02 percentage points. We resampled passages 10,000 times after averaging each passage's three differences. This measures variation across sampled texts. It excludes uncertainty about who annotated them, model choice and study design.

| Measure | Roles | Checked | Change in points | 95% paired interval |
|---|---:|---:|---:|---:|
| Full fidelity | 53.02% | 66.40% | +13.38 | +7.91 to +19.02 |
| Exact paths | 67.57% | 71.31% | +3.73 | −0.35 to +7.67 |
| Verdict agreement | 85.36% | 89.43% | +4.07 | +2.10 to +6.20 |

Changes use unrounded values. [Counting interventions](self-check/all.json) gives 1,597 versus 1,998 full passes in 3,066 trials. Of the 1,956 trials where the reference changed acceptance, 990 versus 1,276 passed. False acceptances fell from 171 to 161 in 2,502 negative endpoints. Correct verdicts accompanied by wrong paths remained common, at 569 versus 582 trials. The overall increase in exact paths is uncertain.

## Where to spend a second read

**Three checked readings disagreed on 58 of 168 passages.** Those passages contained 756 of 1,068 failed interventions. Ten other passages had unanimous readings that failed every intervention. The [review study](triage/README.md) has a working Python example. In the [report](report.html), select All 168 passages and use the Checked readings filter. Full scores for a filtered subset never replace the full benchmark.

A [second experiment](routing/README.md) used the dependencies reader when it required the same quoted rule as an extra premise for the same conclusion. It scored **68.75% full, 73.26% paths and 88.81% verdicts** with 133 false acceptances. This improved the inspected target 24 but reduced fidelity on the latest 42. The paired interval for the full gain over checked included zero. Use [rule comparison](../../docs/reader.md#compare-a-quoted-rule) to inspect the disagreement before adopting either reading.

## The largest remaining errors

1. **Which intermediate conclusions are needed?** In the workbench essay (`v1_5`), a drawer hits the author's shin and a rough new bench helps the author finish more work. The first checked reading takes each incident as a separate reason for regretting the delay. The reference first infers instability and improved productivity, then requires both. Removing one observation leaves an independent route in one reading and breaks the sole route in the other. All four readers in the [explorer](report.html) scored zero on all seven tests in all three runs. Select Mixed prose and search for `v1_5`.
2. **What does the objection challenge?** On the [freely written half](self-check/diagnosis.json) the checked reader aligned 348 of 381 stated claims but only 22 of 81 inferred claims and 21 of 129 objections including their targets. Only 4 of 63 graphs matched exactly. Among 228 trials whose reference explanations touched an implicit claim, 168 lacked at least one such alignment. The reader recovered 28 exact paths but **zero full passes**. All 228 had some unassessed meaning. The [diagnosis](self-check/diagnosis.json) groups 174 misses on graphs with both support and objection differences. These counts describe co-occurring differences and cannot assign a unique cause.
3. **Is a quoted rule a fact that can be withdrawn?** In the target 24, 147 of the checked reader's 248 misses occurred on graphs that treated a quoted rule differently from the reference. The dependencies reader did much better there. A [combined prompt](blend/README.md) improved that set but failed the predeclared test on the earlier 18.
4. **How stable is the reference?** On the same texts, [two independent interpretations](replication/README.md) agreed on 21.60% of tests for freely written prose versus 81.71% for more explicit prose. These are model comparisons, with no human ceiling implied. [Reviewing unresolved paraphrases](wording/README.md) moved the mixed score only from 41.93% to 43.20%. Clarifying wording alone leaves much of the gap intact.

The strongest next test would give the same unedited passages to independent human readers. Ask each to mark which claims are implied, which premises must stand together and what each objection challenges. For disagreements, record an evidence change that distinguishes the readings. Preserve alternate defensible interpretations before scoring any new model. Continue to report agreement with the original key separately.

## How we chose the dependencies prompt

The comparison uses GPT-6.3 Astra at medium effort through isolated Codex agents. The baseline is the [revised roles prompt](../path-audit/gpt-6.3/README.md) from the previous GPT-6.3 test. The prompt comparisons below use the same six demonstrations, batch sizes, three orders and independent certainty check. The package's default prompt is a different starting point. On the target 24 it previously scored 24.97% with these examples and the same check. The earlier 29.96% came from a run whose exact model was unrecorded.

A full pass requires the correct verdicts and exact explanations on **both** sides of an evidence change, plus the relevant meaning checks. We score the fraction of tests passed per text, then average across texts and runs. False accepts count negative endpoints incorrectly accepted. Decisive passes count full passes when the reference changes acceptance. Endpoint and intervention counts pool the three runs. They reuse texts, states and often the same disputed phrase.

### All prompt attempts on inspected material

| Draft instructions | Full on 24 | Paths on 24 | Full on 18 | Paths on 18 | Full on first 42 | Paths on first 42 | Full on all 84 |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Previous revised](../path-audit/gpt-6.3/results.json) | 48.91% | 58.40% | 56.04% | 56.04% | 67.09% | 82.06% | 59.53% |
| [Evidence](evidence/results.json) | 47.35% | 58.07% | 56.04% | 75.49% | — | — | — |
| [Trace](trace/results.json) | 71.86% | 80.13% | 57.49% | 80.51% | — | — | — |
| [Third pilot](dependencies/results.json) | 65.71% | 70.97% | 60.54% | 79.98% | — | — | — |
| [Focused](focused/results.json) | **79.93%** | **83.86%** | 59.65% | 77.02% | 66.24% | 70.21% | 68.74% |
| [Scope](scope/results.json) | 66.77% | 79.37% | 54.81% | 69.09% | **80.24%** | 81.03% | 70.94% |
| [Grounded](grounded/results.json) | 75.69% | 79.43% | **64.46%** | 79.63% | 76.27% | 77.06% | **73.58%** |

All rows include certainty review. Dashes indicate untested combinations. The public strategy is named `dependencies`. The selected research prompt is [grounded](prompts/grounded.txt). The third pilot happens to have the directory name `dependencies` and was excluded before the first blind test.

**First comparison.** The [initial plan](plan.md) and [selection rule](selection.md) chose focused on 42 known arguments. We then tested it against the previous reader on [42 unseen arguments](transfer/authors.md). [Focused](transfer/focused/results.json) scored **66.24%** versus [67.09%](transfer/roles/results.json), a loss of 0.85 points. Seven passages improved, 24 tied and 11 declined. Exact paths fell by 11.85 points. Both recorded 17 false accepts in 555 negative endpoints. The [paired results](diagnostics.json) preserve this failure. We subsequently treated the first 42 as development data.

The swarm found three effects behind the regression.

* **The same reply can target a fact or its source.** A reader doubts a count because it was taken during a festival. A reply supplies the dates and shows that the festival was over. The author of `t6_1` treats that answer as rebutting the criticism. Focused attacked the evidence for the criticism instead. In the [objection analysis](transfer-diagnosis/paths/README.md), 52 exact paths differed on graphs with only an objection type mismatch. A broad rewrite hurt earlier cases.
* **Extra assumptions create extra ways to fail.** Focused required eight implicit claims on a set where the authors supplied none. [Removing them in a diagnostic replay](transfer-diagnosis/structure/README.md) recovered 45 paths. Applying the same deletion to the earlier 18 cost 61. The new instructions distinguish an explicit attack on a sample from an indispensable omitted premise.
* **The narrator can report someone else's testimony.** The answer keys in the new collections attach a speaker to a labeled dialogue turn. A report inside narrative prose keeps attribution in the quote. A [separate metadata experiment](transfer-diagnosis/wording/README.md) recovered 65 full passes on copies of the previous reader's submissions without changing the underlying traces. These representation gains can hide structural losses.

**Second comparison.** The [follow-up plan](round2.md) compared scope and grounded after reviewing the initial failure. We [fixed the choice rule](round2-selection.md) before running grounded. Only grounded improved full fidelity on all three collections and preserved aggregate verdict and path scores. Its development verdict agreement was 92.29% versus 88.45%, and exact paths were 78.29% versus 69.73%. Its paths still fell from 82.06% to 77.06% on the first transfer collection. No candidate improved paths everywhere. The [frozen record](final-selection.json) includes fingerprints of the final suite, prompts, study plans and all development scores used to select the reader.

### Development results for the shipped strategy

| Set and reader | Draft full | Reviewed full | Verdicts | Exact paths | False accepts | Decisive passes |
|---|---:|---:|---:|---:|---:|---:|
| Target 24, previous | 47.06% | 48.91% | 94.64% | 58.40% | 20 / 480 | 144 / 318 |
| Target 24, new | 71.83% | 75.69% | 99.01% | 79.43% | 0 / 480 | 234 / 318 |
| Earlier 18, previous | 50.49% | 56.04% | 79.81% | 56.04% | 42 / 267 | 113 / 219 |
| Earlier 18, new | 60.14% | 64.46% | 94.71% | 79.63% | 9 / 267 | 128 / 219 |
| First 42, previous | 52.01% | 67.09% | 88.62% | 82.06% | 17 / 555 | 308 / 471 |
| First 42, new | 58.02% | 76.27% | 87.41% | 77.06% | 24 / 555 | 352 / 471 |

The [original diagnosis](attacks/README.md) identified incompatible conventions for attacks on a basic claim. Every such challenge in the 24 was an undermine. Every such challenge in the earlier 18 was a rebuttal. Further tests isolated [quoted dependencies](structure/README.md) and [speaker and certainty metadata](meaning/README.md). On inspected answers, [combining three proposed edits](combined.json) raised the previous reader from 48.91% to 75.76% on the 24. On the first 42 the same edits reduced exact paths from 82.06% to 77.46%. Those edits are research diagnostics. They are excluded from all prompt comparisons. The opt-in review helper separately tests a narrower set of edits.

The [second blind comparison](final-results.json) reversed the aggregate gain. On 42 mixed passages, dependencies fell from 36.19% to 32.09% against roles, with six wins, 27 ties and nine losses. The paired 95% interval was −14.37 to +6.14 points. Paths fell from 46.53% to 38.99%, verdict agreement from 67.79% to 65.18%, and false acceptances rose from 76 to 79 in 555 negative endpoints. Both readers scored much lower on the separately interpreted half. See [design](validation/design.md), [repeated readings](validation-diagnosis/agreement/README.md), [structure](validation-diagnosis/structure/README.md) and [attribution](validation-diagnosis/metadata/README.md).

## Reproduce without a model

Run these commands from the repository root. They check the historical fingerprints and compare the published aggregate with the per-passage records, then replay the checked reader on the 42 fresh passages and export all three runs. Use a new output directory each time.

```sh
d=research/next-reader
out=$(mktemp -d)
uv run --frozen python "$d/frozen/verify.py"
uv run --frozen python "$d/rollup.py" --check
uv run --frozen python "$d/checked_study.py" check prospective --export "$out"
uv run --frozen holdsup fidelity "$out/prospective-1-checked.json" --suite "$d/prospective.json" --breakdown
```

For the [original comparison](../path-audit/gpt-6.3/README.md) and the experiments here, run `uv run --frozen python research/next-reader/verify.py`. The replay checks local files and makes no model calls. The [interactive file](report.html) embeds the passage text, original and predicted graphs, verdicts, missing or extra reasons and meaning issues. Open it directly in a browser. The package wheel contains the reader prompts and six development examples. The research data and scripts are included in the source archive only.
