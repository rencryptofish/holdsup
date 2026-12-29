# Counterfactual fidelity

Can an extraction explain why a conclusion changes, or why it survives a challenge? For each argument, run the same reading in two situations. Give the intervention one point only if the reading preserves the relevant meaning, returns both correct verdicts and accounts for the reasoning on both sides.

**Average the pass rates of the individual arguments.** An essay with 50 tests carries the same weight as a debate with five. In the result, `summary.score` is this average on a 0–1 scale. `summary.verdict_score` applies the same weighting to verdicts alone. The score measures agreement with a specified reading and reasoning policy. It cannot establish the truth of a premise.

[Original cases](../src/holdsup/data/fidelity.json) · [Stress tests](../benchmarks/fidelity.results.json) · [Independent relation annotations](../benchmarks/fidelity_microtexts.results.json) · [Forecast regression](../benchmarks/fidelity_forecast.results.json)

## See a correct verdict with a wrong explanation

Run from this checkout with uv, or drop `uv run --frozen` for an installed copy.

```sh
uv run --frozen holdsup fidelity --baseline unchanged --explain a01/drop_van
uv run --frozen holdsup fidelity --baseline reference
uv run --frozen holdsup fidelity --baseline unchanged --json
```

The library has two places to hold a session. Using the van requires both parking and access. A leased room supplies an independent alternative. Both need a librarian. Removing the parking permit leaves the verdict conditional. The room still works. The unchanged control wrongly keeps the van in its explanation and fails the test.

| Change from the fully granted situation in `a01` | Expected viable locations | Verdict |
| --- | --- | --- |
| Withhold parking | Leased room | Conditional |
| Withhold the lease | Van | Conditional |
| Withhold parking and the lease together | None | Unsupported |
| Withhold the librarian | Both locations remain available | Unsupported |

The default `reference` control replays the answer graphs through HoldsUp. It checks consistency of the solver and the fixtures. The `unchanged` control knows the reference graph but repeats the first result and its explanation after each change. Neither score estimates extractor accuracy.

## Benchmark your extractor

The optional [reader interface](reader.md) handles model calls and offline responses. [The pilot runner](../benchmarks/pilot.py) can seal predictions for a separate evaluation process. See the [local model trials](../research/fidelity-next/RESULTS.md) and the [ensemble comparison](../research/ensemble/README.md) for controls, transfer and limitations.

1. Start with `--split development`. Give the extractor only the exported source for each case and the [argument schema](inputs.md). Keep the graph, probes and proposed decisions away from the extractor.
2. Save **one** argument per source before inspecting any outcomes. Use the same prompt, model, settings and evidence policy across a comparison. Keep missing predictions as null or omit those IDs.
3. Freeze the setup before using `held_out`, the default split. Keep the case IDs as returned. Use a fresh private suite for subsequent blind tests once you have studied the public answers.

```sh
uv run --frozen holdsup fidelity --export > passages.json
uv run --frozen holdsup schema argument > argument.schema.json
uv run --frozen holdsup fidelity predictions.json
uv run --frozen holdsup fidelity predictions.json --details > report.json
uv run --frozen holdsup fidelity predictions.json --explain a01/drop_van
```

A submission has a `predictions` object keyed by passage ID. Each value is the extractor's `Argument` without the original source text. A minimal example of the envelope is `{"predictions":{"a01":null}}`. Missing graphs earn zero on every probe for the missing passage. The benchmark reports malformed graphs individually. Unknown IDs, duplicate JSON keys and out-of-split answers are errors.

For a complete, deliberately flawed submission from the repository, try removing every objection.

```sh
uv run --frozen python benchmarks/fidelity.py --export no_objections | uv run --frozen holdsup fidelity - --explain a02/exception
```

You can include this instruction with each exported passage and the schema.

> Reconstruct the author's argument, including competing speakers. Return an Argument object. Choose the thesis and give each claim a stable local ID. Quote each stated proposition verbatim without a speaker prefix. Record named speakers. Preserve uncertainty, conditions, units and comparisons. Include only clearly implied missing assumptions and mark them reconstructed. Use backing for a claim that the warrant itself depends on. Group jointly required premises. Give separate steps for independent grounds. Quote explicit rules as stated warrants. Identify the source and precise target of each objection. Distinguish challenging a direct basis, a claim, or an inference. Include a via step when a particular inference is necessary for the challenge. Use defeasible steps for this task. Supply no review, grants or verdicts.

The evaluator aligns unique spans first. Local IDs can differ. Reconstructed claims can match by ID, unique wording or the single remaining unmatched pair. Alignment only proposes a pair for the meaning check. A different speaker, changed scope, unsupported paraphrase, missing necessary assumption or altered warrant can fail the intervention. Matching a reference may require the same structured fields. See [meaning comparisons](meaning.md) for their limits.

```python
from holdsup import load_fidelity_suite, score_fidelity

suite = load_fidelity_suite()
passages = suite.passages("development")
assert len(passages) == 6

# Replace this single demonstration answer with your extractor's graphs.
batch = {"predictions": {"dev01": suite.cases["dev01"].reference}}
report = score_fidelity(suite, batch, split="development")
assert report.summary.score == 1 / 6
assert report.summary.probes.count == 4
assert len(report.summary.missing) == 5
```

## Read a result

Each case contains `expected` and `observed` traces once per situation. A trial names its `before` and `after` situations. Use `observed_after` to look up the predicted second trace. The unchanged control points it to the starting situation. Use `--details` to see the exact grounds, active or answered objections and wording issues. An unsuccessful intervention never earns partial credit.

| Field | Definition |
| --- | --- |
| `score`, `by_genre` | Average of per-argument pass rates across all arguments or within a genre. |
| `verdict_score` | Average of per-argument rates for matching both verdicts, ignoring wording and explanation. |
| `probes`, `by_effect`, `by_kind` | Pooled counts and rates over individual interventions, including missing predictions. Effects group by changes in acceptance. |
| `source_fidelity` | Share of probes preserving the thesis, changed inputs and reference claims and warrants needed by either explanation. This is a local check. Use [passage coverage](sources.md) to audit the whole source. |
| `unit_identity` | In the relations task, the share preserving the supplied units and target. This replaces the prose measure. |
| `correct_verdict_wrong_path` | Number of interventions where both verdicts agree but one or both explanations differ. |
| `false_support` | Among scored endpoints where the reference withholds acceptance, the fraction incorrectly accepted. Each probe contributes its two endpoints. Missing or invalid graphs have no observed verdict here. |
| `unassessed` | Share of probes with missing or invalid graphs or unresolved required wording. All fail the main score. |
| `decisive_recall` | Fraction of reference acceptance flips recovered in the correct direction with correct meaning and paths. Includes gains and losses, including joint losses. |

A rate is null if its denominator is zero. Keep the false support and unassessed rates together. An abstaining system cannot improve its main score by avoiding difficult articles.

### Locate a failure

Use `fidelity_breakdown(result)` or `--breakdown` to put every intervention in one group. In order, the groups cover missing submissions, invalid graphs, different verdicts, different paths with matching verdicts, meaning issues after both checks agree, and full passes. This order attributes each failure once. It does not establish which edit would fix it.

Each group lists the case and probe IDs, the pooled `count` and a `share` that gives every passage equal weight. The six shares sum to one. The passing share equals the original `score`. The separate `path_score` measures matching explanations across all trials with the same passage weighting, even if the verdict or meaning differs.

```sh
uv run --frozen holdsup fidelity benchmarks/fidelity.natural.json --suite research/ensemble/natural.json --breakdown
```

The archived 24-passage submission passes 48 of 163 tests. Of the remaining tests, 15 disagree on the verdicts, 96 agree on the verdicts but miss an explanation, and four differ only in meaning. Use a case and probe ID from the output with `--explain CASE/PROBE` for the actual missing or unexpected reasons. See the [reader comparison](../research/next-reader/README.md) for newer extractions and the [interactive comparison](../research/next-reader/report.html) for examples.

## How the answer key works

The reference fixes the thesis, alternative routes, joint requirements, warrant backing and the target of each objection. Every situation states its complete set of positive grants and explicit contradictions. A withdrawal removes the direct grant while leaving independent inferences available. A contradiction denies the claim even if it has other support. The thesis itself cannot be granted or denied.

The policy provisionally enables defeasible steps and direct objections. A successful conclusion is conditional on these assumptions. A failure can be unsupported, defeated or undecided. A grounded cycle can stay undecided. The [independent evaluator](../src/holdsup/_counterfactual.py) solves direct three-valued equations until they stabilize. Each authored situation must also agree with its manually supplied verdict. Predictions run through the production `Analyzer`. This separates expected label computation from candidate evaluation. Both sides use the same trace format and alignment rules.

For each endpoint, start at the thesis. Follow all surviving supports, including intermediate alternatives. Record the specific premises, backing, rule, target and any active or answered objections. If a route is defeated despite having all its inputs, retain the attack. If a claim lacks support, inspect each failed route. An explicitly contradicted claim stops that branch. An unrelated dormant alternative has no effect on an otherwise successful explanation. Comparing both traces catches changes hidden by a common final inference.

The benchmark tests one fixed reading per argument. A legitimate alternative interpretation can therefore score poorly. Adjudicate uncertain wording with a separate reviewer using an [extraction decision](meaning.md#grade-a-reading-against-a-reference) in `decisions` alongside `predictions`. Use `reading: "primary"` and the revision from `cases[case_id].reading.claims` or `.warrants`. A decision is valid only for that exact comparison. It cannot change the graph or waive a grounding conflict. Publish materially different reference readings as separately identified suites.

## Three evaluations with different scopes

### Original passages

The [bundled set](../src/holdsup/data/fidelity.json) contains 24 fictional English passages, equally divided among articles, essays and debates. Six development cases contain 23 probes. The 18 held-out cases contain 111 probes across 132 situations, including 73 changes in acceptance. The splits have disjoint topics. The benchmark author supplied the passages, graphs and endpoint judgments. These examples have no independent human adjudication.

Run `uv run --frozen python benchmarks/fidelity.py` to reproduce the [controls](../benchmarks/fidelity.results.json). Reversing every thesis preserved both verdicts in 71 of 111 tests. Zero passed all criteria. The meaning rules left 69 unresolved. Removing all objections produced 42 false acceptances among 89 negative endpoints. Splitting joint premises produced 58. The counts describe deliberate mutations.

The [focused review study](../research/ensemble/README.md#focused-reviews-of-complete-passages) compared a plain extraction, a reader with six worked examples and a separate check for explicitly expressed certainty. The three scores were 50.03%, 56.48% and 62.04% on the original 18. A fresh set of answers on the same texts reached 31.88%, 54.10% and 57.80%. On 24 newly authored examples the scores were 20.63%, 26.29% and 29.96%. The two new authors worked in separate assistant contexts. The additional set has one reference graph per passage, 163 interventions and no independent human review. The original suite and denominators stayed fixed.

```sh
uv run --frozen holdsup fidelity benchmarks/fidelity.focused.json
uv run --frozen holdsup fidelity benchmarks/fidelity.natural.json --suite research/ensemble/natural.json
```

### Independently annotated relations

The [Arg-Microtexts corpus](https://github.com/peldszus/arg-microtexts/tree/6707c133de713130cabe647f2f218681d65fdc15) by Andreas Peldszus and Manfred Stede supplies English discourse segments and expert relation annotations. See their 2015 paper [An Annotated Corpus of Argumentative Microtexts](https://peldszus.github.io/files/eca2015-preprint.pdf). The corpus uses [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The passages and annotations must be obtained separately for permitted uses.

The 18 passages used in the [earlier comparison](../benchmarks/README.md#comparison-with-published-annotations) form the development split. I read the numbered English segments of the remaining 94 and saved [one set of predicted links](../benchmarks/microtexts.held-out.json) before comparing them with the reference links. The file contains segment numbers and moves. Topics can overlap with development, and prior exposure to this public corpus during model training is possible. This is one assistant's reconstruction. The scores cannot estimate performance on arbitrary unsegmented articles.

The [ensemble experiment](../research/ensemble/README.md) reused the same inputs and evaluator. The two-pass result uses the archived readings as drafts. The 94 texts are now development data, even though the original split is still called `held_out`. The first reviewers produced little change on 114 additional texts. Replacing them produced a 1.78-point loss on the archived drafts, and gains of 4.29 and 4.64 points with new starting drafts on the two collections. A [separate test with two revisions](../research/ensemble/README.md#repeat-with-new-revisions) improved all five starting drafts by at least five points on the original set. Transfer remained mixed.

| Measure | [Archived](../benchmarks/fidelity_microtexts.results.json) | [Two passes](../benchmarks/fidelity_microtexts.ensemble.results.json) |
| --- | ---: | ---: |
| Verdict agreement, equal argument weights | 81.33% | 84.05% |
| Counterfactual fidelity, equal argument weights | 56.99% | **67.31%** |
| Passed interventions, pooled | 1,499 / 2,708 | 1,852 / 2,708 |
| Correct verdicts with incorrect paths | 731 | 455 |
| Decisive changes recovered with the correct paths | 523 / 950 | 634 / 950 |
| False acceptances on negative endpoints | 215 / 2,644 | 149 / 2,644 |

Both files include input revisions and counts for each argument. In the archived submission fifty arguments passed every intervention and twenty-three passed none. After review the counts were sixty and eighteen. Dividing 1,499 by 2,708 gives a pooled rate of 55.35%. The main score gives equal weight to each of the 94 arguments, including the 23 with no passes.

You can reproduce both argument-weighted scores from the saved counts without the original corpus.

```python
import json
from fractions import Fraction
from pathlib import Path
from statistics import mean

result = json.loads(Path("benchmarks/fidelity_microtexts.results.json").read_text())
rows = result["per_argument"].values()
for field, metric in [("passed", "score"), ("verdicts", "verdict_score")]:
    score = mean(Fraction(row[field], row["total"]) for row in rows)
    assert float(score) == result["summary"][metric]
```

The annotations define the relations. The intervention outcomes follow from the benchmark policy. The adapter preserves segment identity with numbered symbols during replay because individual segments can be clauses. It tests link selection and reasoning. It supplies no independent score for extracting or paraphrasing prose.

For every combination of reference leaf grants, remove each present leaf individually. Include each two-leaf withdrawal that loses acceptance when neither single withdrawal does. This yields 2,500 single changes and 208 minimal joint losses on the 94 passages. Reference leaves, intervention counts and denominators are independent of the submission. These scenarios share passages and are statistically dependent.

```sh
work=$(mktemp -d)
git clone https://github.com/peldszus/arg-microtexts.git "$work/corpus"
git -C "$work/corpus" checkout --detach 6707c133de713130cabe647f2f218681d65fdc15
uv run --frozen python benchmarks/fidelity_microtexts.py "$work/corpus"
uv run --frozen python benchmarks/fidelity_microtexts.py "$work/corpus" --submission benchmarks/microtexts.ensemble.json
uv run --frozen python benchmarks/fidelity_microtexts.py "$work/corpus" --baseline reference
uv run --frozen python benchmarks/fidelity_microtexts.py "$work/corpus" --export > "$work/segments.json"
```

Pass `--submission readings.json` for another batch in the [numbered move format](../benchmarks/README.md#comparison-with-published-annotations). Use `--details` to inspect individual results locally. The script checks the English XML files against the pinned corpus digest.

### Situational Awareness

Run `uv run --frozen python benchmarks/fidelity_forecast.py`. It uses the [archived forecast](../research/sa-2026-12-28/README.md) and separate Boolean formulas for each route. All 24,584 pairs across 4,096 settings matched the expected verdicts, active supports and objections. Only 164 pairs changed acceptance. In another 8,693 the verdict stayed fixed while live supports or objections changed. [Saved results](../benchmarks/fidelity_forecast.results.json) cover one specified graph under its original review. They give no estimate of forecast accuracy or source completeness.

## Add independent cases

Use `holdsup schema fidelity` and `holdsup fidelity --suite suite.json`. For each new source, have reviewers record the thesis, stated and reconstructed premises, explicit warrants and objections independently of the extractor. Resolve disagreements before looking at any predictions. Include a rationale, a unique source passage, the genre and topic. Keep topics separate across development and evaluation.

Give each state a unique combination of grants and contradictions with an expected verdict. Pair states in named probes. Include at least one meaningful change and one plausible control where possible. Test alternative pathways separately and jointly. The validator rejects duplicate pairs including reversals, unseen state names, duplicate states and directly granting the thesis. A disagreement between a supplied answer and the independent evaluator stops scoring.

Keep the suite and its revision fixed when comparing versions. Store prompts, raw predictions, reviewer decisions and the result with each run. For product decisions, collect fresh independently adjudicated articles, essays and debates. The public controls are most useful for regression testing.
