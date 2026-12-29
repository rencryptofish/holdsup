# How HoldsUp loses the reasoning path

**The biggest error is a rule that the reader quotes correctly but never makes the solver check.** In the archived 24 passages, the reader identified all 24 theses and all 168 stated claims. Thirteen rules appeared both as an isolated claim and as text attached to an inference. The reference requires each as a separate input. Withdrawing the rule can therefore leave the reader’s conclusion standing.

[Open the interactive explorer](report.html) · [Read the case table](cases.csv) · [Inspect the full diagnosis](mechanisms.md) · [See the validation experiments](validation.md) · [GPT-6.3 results](gpt-6.3/README.md)

## What changed in fresh readings

We replaced the rule and objection instructions with [three operational questions](contrasts/roles.txt). All other instructions, six worked examples, certainty review and scoring stayed the same. New assistant contexts read 42 anonymous passages in three matched runs per prompt. The passages were already known to the study coordinator. This tests a way to improve the reader on these texts. A new, independently labeled collection is needed to measure generalization.

| Full reader including certainty review | Verdict agreement | Exact paths | Full fidelity | False accepts | Decisive passes |
|---|---:|---:|---:|---:|---:|
| Original 24, archived reading | 91.07% | 32.34% | 29.96% | 14/160 | 28/106 |
| Same 24, fresh standard prompt | 89.02% | 28.80% | 22.92% | 47/480 | 63/318 |
| Same 24, fresh revised prompt | **95.24%** | **63.36%** | **48.51%** | **15/480** | **144/318** |
| Earlier 18, fresh standard prompt | 77.27% | 53.17% | 49.16% | 44/267 | 98/219 |
| Earlier 18, fresh revised prompt | 81.04% | 58.07% | 56.22% | 42/267 | 114/219 |

The paired gain on the 24 was **25.60 percentage points**. The comparison uses new standard-prompt readings because the archived 29.96% is a different draw. All three runs improved, with a range of +13.89 to +39.78 points. After averaging repetitions within passages, 14 improved, six tied and four declined. The earlier 18 gained 7.05 points with wider uncertainty relative to the effect. The new average of 56.22% there remains below the prior 57.80% reading. [All runs, losses and sensitivity checks](replay/README.md) are included.

Percentages weight every passage equally and average all runs. Counts pool interventions across runs. The archived row is a single reading. A full pass requires the verdicts, exact explanation paths and relevant meaning checks to agree at both ends of an evidence change. A decisive intervention changes whether the reference accepts the thesis. The unchanged v1 scorer counts any predicted acceptance at a reference-negative endpoint as a false acceptance.

## Why the gap was so large

The archived reader got both verdicts right in 148 of 163 interventions. Of those, 48 passed fully, four failed only on meaning and **96 failed the exact path check**. We replayed all combinations of four changes to identify the smallest set that recovered each of those paths.

| What the path needs | Pairs |
|---|---:|
| A quoted rule made operational, sometimes alongside other changes | 57 |
| Remove a requirement to derive an objection along a particular route | 27 |
| Change an attack on a claim to a challenge to its evidence | 7 |
| Both changes to objections | 5 |

All 15 wrong-verdict pairs also needed a rule input. In the cup-final passage, the reader lets a passed lighting test keep the match on the calendar after the organizers’ promise is withdrawn. The same omission on the opposing side can let a sinkhole force postponement without the league rule. Requiring the two commitments fixes both errors.

The other discrepancies expose a second problem. The supplied scenarios sometimes cannot tell two readings apart. In all 96 verdict-correct path misses, the claim labels at both endpoints agreed. In 22, the only textual difference in the reasons was the name of a required objection route. Granting an attacker independently can still make that route requirement change a verdict. This is why the [expanded evidence check](mechanisms.md#how-far-does-the-agreement-extend) matters.

The four uniform edits together reproduce all 163 paths and 84.62% full fidelity **after inspecting the answers**. They also cut the earlier 18 from 57.80% to 37.78%. That replay explains the gap. Shipping it as a rule would encode the authors’ conventions.

## What to build next

1. **Ask about the local commitment during extraction.** If the case facts held and the policy, promise or criterion were withdrawn, would the move stand? When it would fail, use the quoted claim as a required input. Reserve a stated warrant for the author’s explanation of why the move is licensed. Keep the source anchor in either role. Flag an isolated duplicate for review.
2. **Test the objection in two directions.** Would independent proof of the attacking claim suffice if its offered derivation failed? Require a particular route only if the answer is no. Would independent proof of the target bypass the challenge? If so, the attack concerns direct evidence. Otherwise it can concern the proposition itself. When facts stand but the move fails, target the inference.
3. **Make the benchmark discriminate those readings.** Supply the objection independently, or add a second source for its target. Ask annotators to record which route survives before choosing graph labels. If the text leaves both readings open, store adjudicated alternatives separately. Keep exact v1 alongside these diagnostics.
4. **Separate speech from reported content.** The controlled study found an attribution mismatch between explicit speaker fields and sources mentioned inside sentences. Keep speaker, reported source and statement separate in the annotation guide. Preserve uncertainty and require review of genuinely different implicit assumptions.

A [blind local panel](validation.md#blind-local-review) and [18 fresh matched pairs](validation.md#fresh-controlled-contrasts) support the mechanism. On the controlled pairs the revised reader recovered every path on both sides in 54/54 comparisons versus 36/54. These are 18 deliberately explicit contrasts repeated three times. Full fidelity on the controlled passages rose from 52.08% to 60.88%. All studies used synthetic prose and related assistant contexts, without independent human adjudication.

## Try it and reproduce the audit

From the repository root, print the exact experimental draft prompt for a new article, essay or debate. It writes the prompt to standard output without sending the text to a provider.

```sh
uv run --frozen python research/path-audit/role_prompt.py < article.txt
```

Feed the resulting graph through the usual [passage reader](../../docs/reader.md). The reported full-reader experiment adds the standard M review of explicit certainty. The prompt helper only generates the initial request. The installed package, its default reader, the original references and the metric are unchanged.

Open [report.html](report.html) locally. All data and scripts are embedded. Try the four switches, compare other collections and inspect either endpoint of any intervention. The blind majority is a separate local review. The fresh end-to-end comparisons are in the evidence section.

```sh
uv run --frozen holdsup fidelity benchmarks/fidelity.natural.json --suite research/ensemble/natural.json
uv run --frozen python research/path-audit/path_audit.py --check
uv run --frozen python -m pytest -q research/path-audit
```

Omit `--check` to regenerate the [audit](results.json), [controlled results](contrasts/results.json), [reread results](replay/results.json) and explorer. This replays saved responses, validates prompt and submission hashes and recomputes the v1 scores. It makes no model calls. Generating fresh responses would be a different experiment.
