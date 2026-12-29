# HoldsUp 0.3 · What changed under a stricter review

The [0.2 audit](holdsup-02-audit.md) found that a graph could reverse an author's thesis, hide an empirical assumption inside a proof or defeat a good argument with an irrelevant fact. The new inspection separates **faithfulness to the passage**, **support under a review** and **robustness to alternatives**.

[Inspection guide](../docs/inspection.md) · [Audit probes](audit_02.py) · [Forecast inspection](sa-2026-12-28/inspection.json) · [Source receipt](sa-2026-12-28/timeline.sources.json)

## What the release catches

| Capability | Reproducible result |
| --- | --- |
| Proposition and warrant meaning | The three reversed theses keep 3/3 structural matches and 3/3 citation matches. Meaning agreement drops to 0/3. Three controlled paraphrases pass. Three freer rewrites remain unassessed. |
| Passage completeness | Omitting a one-off festival from a library argument leaves a passage labeled as an alternative. A short citation ending before an “only if” condition leaves the missing text visible. |
| Evidence verification | Multiple document revisions, offsets, context, stance judgments and stale records travel with an audit. In the trial example, locating a paraphrase leaves its evidence link pending until the supplied reviewer decision is bound. |
| Objection review | The paint record is accepted as an observation. The reviewed objection fails relevance and has no effect. The approved objection about festival attendance defeats the inference about normal demand. |
| Hidden assumptions | The survey proof depends on equating two rates. The solver identifies the equality even when encoded twice in opposite orders. Strict review withholds that inference. |
| Causal integration | A check reporting that the alleged cause came after the effect defeats an otherwise approved step. An override leaves the conflict and the reviewer's rationale visible. |
| Investigation planning | The six settings required across both modeled forecast routes rank first among 32 checks. The planner detects a lost upstream route even when the final verdict and final inference stay unchanged. |
| Rival explanations | Two illustrative accounts predict more experiments under supervision. They differ over the time to an independently validated result. The proposed measurement distinguishes those accounts. |
| Claim identity | A changed target or unresolved attribution no longer counts as stable acceptance of the same proposition. Pair judgments attach to the compared revisions. Evidence stays separate. |

The [meaning benchmark](../benchmarks/meaning.py) tests controlled mutations of three fictional held-out passages. It measures these cases only. The English comparisons do not settle arbitrary paraphrases, author intent or real-world truth. The [survey example](../examples/survey.py) demonstrates another limit. Support among 60% of respondents implies a town majority if the overstatement is **less than** ten percentage points. Allow exactly ten points and a tie becomes possible. No evidence in the example establishes the size of that gap.

## Situational Awareness

**The decade-end forecast remains unsupported in the supplied review.** The original [essay on a 2027 research role](https://situational-awareness.ai/from-gpt-4-to-agi/) and [essay on later acceleration](https://situational-awareness.ai/from-agi-to-superintelligence/) allow two paths in this reconstruction. Both need assumptions the evidence review leaves open. An unsupported forecast can still come true.

### 1. How much of the argument was checked?

The [expanded graph](sa-2026-12-28/README.md) contains 30 claims, 16 inference steps and four proposed objections. The previous review receipt remains current. The old 4,096-scenario replay still reproduces [the same results](sa-2026-12-28/results.json).

The [new source inventory](sa-2026-12-28/timeline.sources.json) has 13 archived documents. All 15 stated claims have unique locations in four essays. The remaining 15 claims are reconstructions. Of 15 evidence links, 14 have text locations and one points to a transcription of the [compute projection](https://situational-awareness.ai/wp-content/uploads/2024/06/overview_ooms_2023to2027.png). The receipt records the image hash, selected region, transcription method and text revision. No full essay or image is bundled.

**Zero of the 15 interpretations and zero of the 15 evidence stances were independently approved in these source receipts.** The original review's supporting judgments remain available in ordinary mode. All 15 are withheld by source-strict evaluation. Three locations come from excerpts of [Anthropic's research report](https://www.anthropic.com/research/ai-changing-ai-research) and [OpenAI's report on research acceleration](https://openai.com/index/research-acceleration-jagged-frontier/). Direct downloads of those pages returned HTTP 403. A refresh preserves the checked excerpt receipts unless independently obtained replacements are supplied. See the [source workflow](../docs/sources.md).

The four essays have **1,293 unresolved text segments** in the reverse coverage pass. A segment can be a heading, a phrase beside a mapped quote, or part of a longer sentence. Review these segments individually. The count cannot tell us how many arguments were missed. The graph covers the selected forecast. It does not establish comprehensive coverage of the essays.

### 2. What supports the forecast?

Under the original policy, either of the following sets of grants can make the forecast conditional. Both must avoid a binding data constraint and an unimproved limit on sequential research work.

| Route | Additional requirements after the four common grants |
| --- | --- |
| 2027 research role | Benchmark performance transfers to expert research judgment, and agents work reliably over long periods. |
| Staged automation | Assistance speeds up work, most work becomes automated, research progress triples, and the remaining gap to full automation closes in time. |

Every modeled success needs the same four judgments. Scaling gains continue (`sustain`), productive copies arrive in time (`deploy`), research accelerates tenfold (`compress`), and advances generalize across fields (`leap`). Treating those judgments as shared is a modeling choice. Withhold `compress` and both routes close. Withhold `transfer` and the staged route survives. Withhold `finish` and the 2027 route survives.

With all strict checks enabled, **none of the remaining permissible grants suffices**. The strict policy withholds unchecked source links and four steps missing causal review, namely `autonomy`, `deploy`, `compress` and `leap`. It also withholds all four direct objections pending review. Varying those objection rulings alone cannot establish the forecast. The strict and ordinary runs have different eligible switches, so their scenario counts are not comparable probabilities.

### 3. What would change the analysis?

A more generous review accepts indirect indicators as sufficient for the initial productivity milestone. This changes the label of `early` alone. The 2027 role and decade-end forecast remain unsupported.

If both timelines are granted and the inference to a 2027 research role (`substitution`) is withdrawn, the intermediate claim `ready` loses one support. `finish` still supplies it. The final step remains `leap`. Varying **all 30 enabled gates** after granting both timelines yields 34 minimal withdrawals, consisting of 14 single losses and 20 pairs. The [earlier case](sa-2026-12-28/README.md) varied only the ten favorable grants. Its four single losses and eight pairs answer the narrower question.

**The most useful new observation would measure end-to-end research time.** In a separate illustrative comparison, both hypotheses accept the supplied review's experiment-count and supervision observations. One predicts that agent assistance cuts median time from question to independently validated finding by at least a third on matched projects with fixed staffing and compute budgets. The other predicts a smaller gain. The one-third threshold represents a 1.5× speedup. The review contains no observation of this measure. Even a positive result would leave a substantial gap to the tenfold assumption. The comparison establishes neither causal identification nor a probability for either explanation.

## Reproduce offline

```sh
uv sync --frozen
uv run --frozen python research/audit_02.py
uv run --frozen python benchmarks/meaning.py
uv run --frozen python examples/survey.py
study=research/sa-2026-12-28
uv run --frozen python "$study/source_pack.py"
uv run --frozen python "$study/inspect_case.py" --cuts
uv run --frozen pytest -q
```

The [inspection script](sa-2026-12-28/inspect_case.py) checks the actual stored graph and source receipts. The optional `--cuts` search uses a higher limit, checks each withdrawal by grounded replay and reproduces [inspection.json](sa-2026-12-28/inspection.json). Without that option it skips the final all-gates search. The comparison of rival explanations projects two existing observations into a separate graph with one proposed measurement. It never changes the bound forecast.

To inspect the same inputs with the installed command line, run the following from this checkout.

```sh
work=$(mktemp -d)
study=research/sa-2026-12-28
uv run --frozen python "$study/replay.py" --emit argument > "$work/argument.json"
uv run --frozen python "$study/replay.py" --emit review > "$work/review.json"
uv run --frozen holdsup inspect "$work/argument.json" --review "$work/review.json" \
  --sources "$study/timeline.sources.json" --require-bound --as-of 2026-12-28
```

Append `--strict` to apply the five requirements to the entire scenario search or `--json` to retain all results. The report's source binding records inspected text and choices. It cannot authenticate a speaker, independently reproduce redacted material or certify a reviewer's judgment.
