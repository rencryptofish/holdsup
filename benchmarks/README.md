# Verification and benchmark scope

## Counterfactual fidelity

The [two-pass submission](microtexts.ensemble.json) reached **67.31%** against the same 94 references as the archived 56.99% result. The [score file](fidelity_microtexts.ensemble.results.json) preserves all per-argument counts. Follow the [reproduction guide](../research/ensemble/README.md#reproduce-the-study) to verify either file. Search used these public texts. Replacing the reviewers gave a 1.78-point loss on the archived drafts and a 4.29-point gain on newly generated drafts. An independent [paired revision repeat](../research/ensemble/README.md#repeat-with-new-revisions) gained 6.54 points on the original 94 and 2.38 on the 114 transfer texts. Results on transfer vary with the draft and the reviewers.

To generate new predictions, use [the reader guide](../docs/reader.md) and [pilot.py](pilot.py). The [reader experiments](../research/fidelity-next/RESULTS.md) include an actual local-model comparison, paired intervals and the separate whole-source audit. The original three controls below remain frozen.

The [scoring guide](../docs/fidelity.md) defines one point per paired intervention for the correct meaning, both verdicts and both reasoning paths. The primary score averages the pass rates of individual arguments. The three evaluations have separate inputs and scores.

| Evaluation | Input | Reproduce |
| --- | --- | --- |
| [Passage controls](fidelity.results.json) | 24 fictional texts with 134 interventions, including 18 held-out texts and 111 interventions | `uv run --frozen python benchmarks/fidelity.py` |
| [Focused passage review](fidelity.focused.json) | Six development demonstrations and a separate certainty check on the original 18, 62.04% | `uv run --frozen holdsup fidelity benchmarks/fidelity.focused.json` |
| [New passages](fidelity.natural.json) | Same procedure on 24 newly authored passages with 163 interventions, 29.96% | `uv run --frozen holdsup fidelity benchmarks/fidelity.natural.json --suite research/ensemble/natural.json` |
| [Relation extraction](fidelity_microtexts.results.json) | Frozen readings of 94 additional English microtexts with supplied segmentation | `uv run --frozen python benchmarks/fidelity_microtexts.py /tmp/holdsup-microtexts` |
| [Forecast regression](fidelity_forecast.results.json) | The reviewed Situational Awareness graph under all 4,096 settings | `uv run --frozen python benchmarks/fidelity_forecast.py` |

To submit a new extraction, run `uv run --frozen holdsup fidelity --export` and follow the [submission instructions](../docs/fidelity.md#benchmark-your-extractor). For the relation comparison, obtain the pinned corpus as described [below](#comparison-with-published-annotations) and use the separate numbered move format. The 18 earlier passages serve as development data. The 94 [additional predictions](microtexts.held-out.json) are frozen separately.

## Regression cases

```sh
uv run python benchmarks/solver.py
uv run python benchmarks/extraction.py
uv run python benchmarks/meaning.py
uv run python benchmarks/extraction.py --export | uv run holdsup grade -
```

The [solver benchmark](solver.py) times a grounded pass and full report construction separately. The automated tests compare small attack graphs to PyArg, generated argument structures to explicitly expanded trees, symbolic queries to brute force on 150 seeded graphs, and all 256 essay scenarios to the stored reference outcomes.

[extraction.json](extraction.json) contains six short fictional passages. Each split contains one article, one essay and one debate. Dates are simulated and preserved. Held-out sources and topics never appear in development. The reference readings and written adjudication notes were constructed for this package. They have no independent human adjudication. The canopy essay has an intentional ambiguity about linked premises.

Replace `predictions` in the exported JSON with extractions keyed by passage ID. The scorer aligns unique quoted spans, then stable claim IDs. It compares the thesis, attribution, selected meaning fields, grouped premises and warrant backing, objections and signed downstream changes. Each intervention grants all defeasible inferences and varies specified claim grants. The grading result reports every reference reading and the closest match for each passage. Missing predictions remain in the denominator. Invalid graphs fail validation. This tests the annotated distinctions and cannot certify unrestricted paraphrases.

The mutation example deliberately changes modality, period, quantification and speaker, drops an objection and splits a joint inference. Only the alternate essay reading should match exactly. This tests the grader. It cannot establish an extractor's general accuracy.

[The minimal pairs](meaning.py) also hold the complete structure and citations fixed while changing only the thesis. In this controlled set, three near paraphrases pass meaning review, three reversals fail, and three freer rewrites remain unassessed. See [grading and identity](../docs/meaning.md) for how to supply independent decisions. Reference quote coverage and passage coverage over an entire document answer separate questions.

## Comparison with published annotations

The independent comparison uses Andreas Peldszus and Manfred Stede, [*An annotated corpus of argumentative microtexts*](https://peldszus.github.io/files/eca2015-preprint.pdf), First European Conference on Argumentation, Lisbon, 2015. The [corpus repository](https://github.com/peldszus/arg-microtexts/tree/6707c133de713130cabe647f2f218681d65fdc15) contains the texts and expert annotations. The [corpus license](https://github.com/peldszus/arg-microtexts/blob/6707c133de713130cabe647f2f218681d65fdc15/LICENSE) is CC BY-NC-SA 4.0. Obtain it separately for permitted uses. No original passages or expert annotation files are included here. The source-level dates of individual microtexts were unavailable, so this comparison is separate from the dated fixture split.

```sh
git clone https://github.com/peldszus/arg-microtexts.git /tmp/holdsup-microtexts
git -C /tmp/holdsup-microtexts checkout 6707c133de713130cabe647f2f218681d65fdc15
uv run python benchmarks/microtexts.py /tmp/holdsup-microtexts
```

I selected the lexicographically first document for each of the 18 named topics. I recorded [predictions](microtexts.predictions.json) from the English text and supplied segments before inspecting those documents' expert relation labels. This is one reading by the coding assistant. The corpus is public, so prior exposure during model training cannot be excluded. The evaluation does not test segmentation or establish accuracy on future articles.

The first integer is the central claim. `2+3>1` means 2 and 3 jointly support 1. `2!1` is a rebuttal and `3~2` challenges the move originating at 2. Support by example is grouped with support. A linked move must match its entire premise set and target. The [adapter](microtexts.py) converts attacks into explicit defeater inferences so an undercut can contest another attack. For an undercut, scoring compares the source group of the targeted move. The target's own relation type is scored separately.

| Measure | Fixed comparison |
| --- | ---: |
| Thesis agreement | 17 of 18 |
| Complete graph agreement | 9 of 18 |
| Matched support moves | 28 of 35 reference, 36 predicted |
| Matched attacks | 20 of 31 reference, 27 predicted |
| Matched linked moves | 2 of 4 reference, 7 predicted |
| Matched grounded labels | 170 of 188 paired hypothetical scenarios |

[Saved aggregate counts](microtexts.results.json) include 66 accepted in both sets of graphs, 74 accepted on the reference graphs and 76 accepted on the predicted graphs. Both graphs use the same hypothetical grants over common leaves, excluding both thesis IDs. Every inference is provisionally enabled. HoldsUp computes the labels. The annotators provided the relation structures. Scenarios within a passage are dependent. The matched label count can look strong even when the reconstructed reasoning differs substantially.
