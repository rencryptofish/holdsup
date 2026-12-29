# Why the separate readings disagree

**Both readers missed every exact path that used a reconstructed claim in the separate references.** Each half has 21 passages and 2,233 whitespace-separated words. The separate references have 127 stated and 27 reconstructed claims, the joint ones 126 and 2. Of the 27, 24 are derived intermediate claims and 15 supply objections. These roles overlap. The first two annotators contributed 25. The [joint brief](../../transfer/assignment.md) limited implied necessary facts to one per passage. The [separate brief](../../validation/annotation.md) used only the format section and eight separate texts have multiple reconstructions. Topics, prose and annotation policies vary together.

These are pooled counts over three runs per reader. A trace includes both endpoints. The [primary scores](../../final-results.json) weight passages equally.

| Agreement with the reference | Separate roles | Separate grounded | Joint roles | Joint grounded |
|---|---:|---:|---:|---:|
| Stated claims aligned by v1 | 378/381 | 365/381 | 377/378 | 378/378 |
| Same number of steps | 14/63 | 13/63 | 56/63 | 60/63 |
| All step groupings exact | 4/63 | 1/63 | 50/63 | 46/63 |
| Objections matched, including exact target | 26/129 | 19/129 | 74/81 | 73/81 |
| Exact paths with inferred claims in the reference trace | 0/228 | 0/228 | 0/15 | 11/15 |
| Exact paths with only stated claims in the trace | 44/171 | 18/171 | 289/339 | 247/339 |

Only 11 of 133 separate probes change a reconstructed input, yet 76 trace one. Across runs, at least one such claim lacks a v1 alignment in 213 of 228 roles trials and 227 of 228 grounded trials. The remaining gap includes differences in grouping and what counts as an assertion. Separate references use nine questions as claims and 27 undercuts among 43 objections. Joint references use zero and 7 of 27 respectively.

* In the repair café passage (`v1_3`), all six readings infer the move to the annex. They argue directly from the observations and the proposed hours. The reference first infers that current hours poorly fit demand. The [aligner](../../../../src/holdsup/extraction.py) pairs reconstructed claims by normalized text or a unique remaining pair. It misses the proposed thesis here and in `v2_3` across both arms. Even pairing those theses alone would leave a second unmatched inferred claim in every one of the 39 trials per reader.
* In park chess (`v3_5`), the reference treats Sal’s question about attracting players as a hypothesis supported by Inez’s promised return. All three roles readings preserve that link. Grounded omits the question as a claim, consistent with its [instructions](../../prompts/grounded.txt). Exact paths fall from 10/21 to 0/21.

All 252 graphs scored. All six rejected certainty reviews concern joint `v6_7`, where “likely” and “could” trigger the single-cue guard. The 11 grounded wording-only misses concern joint `v5_2`, an inferred clearance claim whose wording remains unassessed. Neither explains the separate gap.

Run `.venv/bin/python -B research/next-reader/validation-diagnosis/structure/diagnose.py` from the repository root. It verifies the archived revisions and passage totals, then prints the counts without modifying the study.
