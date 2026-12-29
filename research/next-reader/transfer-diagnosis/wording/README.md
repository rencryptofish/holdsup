# Keep meaning review separate from reasoning

On the 42 transfer passages, the reviewed **roles** reader got both verdicts and paths right on 576 of 702 intervention pairs. Only 468 passed fully. A stricter attribution check plus the [earlier conjecture proposal](../../meaning/metadata.py) raised this to **533** on review copies. All observed solver traces stayed identical. These are retrospective results on inspected texts. No archived answers, grades or adjudications changed.

## Full fidelity across three runs

Each percentage weights passages equally, then averages runs. Counts pool interventions. “Named” requires the proposed speaker to appear as the subject of a reporting verb in a complete, uniquely located narrative sentence. “Prior” uses the earlier, broader attribution check plus conjectures. All proposals are applied for measurement.

| Reader and suite | As read | Named | Conjecture | Both | Prior | Both gains / losses |
|---|---:|---:|---:|---:|---:|---:|
| Roles, natural 24 | 48.91% | 49.54% | 51.88% | 53.11% | 54.73% | 21 / 0 |
| Roles, earlier 18 | 56.04% | 56.04% | 56.04% | 56.04% | 56.04% | 0 / 0 |
| Roles, transfer 42 | 67.09% | 73.81% | 69.47% | 76.19% | 78.10% | 65 / 0 |
| Focused, natural 24 | 79.93% | 79.93% | 79.93% | 79.93% | 79.93% | 0 / 0 |
| Focused, earlier 18 | 59.65% | 59.65% | 59.65% | 59.65% | 59.65% | 0 / 0 |
| Focused, transfer 42 | 66.24% | 66.24% | 66.24% | 66.24% | 66.24% | 0 / 0 |

The stricter combination proposed 14 speaker and six degree edits across 19 of 126 roles transfer readings. The 65 gains came from nine passages, including 18 from one conjecture. The [transfer builder](../../transfer/build.py) assigns speakers only to dialogue turns. Its convention accounts for much of the return. The broader rule recovered 12 more transfer pairs, but on the natural set it also moved names absent from their sentences.

## Recommended boundary

**Extractor.** Keep who uttered a sentence separate from whom it reports. Preserve the speaker on direct turns. For “The clerk says the account is closed,” keep the whole sentence and retain “clerk” with its source offsets in the review record. The [prototype](wording_review.py) skips known narrators, possible dialogue, partial spans, ambiguous quotes and explicit structured attribution. Preserve the original reading. Attribution also affects [claim identity](../../../../src/holdsup/identity.py) outside this benchmark.

**Certainty review.** Check the full cue and the proposition it qualifies. “I suspect” can introduce a conjecture or identify a suspect. The earlier length check can misread “I suspect the newly appointed treasurer.” The remaining 24 certainty misses on transfer involve “may well” and “I’m convinced” in just two texts. The current reviewer recognizes “may” alone and cannot express the second cue. Flag these for contextual review and test with new authors before assigning a fixed degree.

**Evaluator.** Retain v1. Report overlapping issues. Of 61 focused failures on the earlier 18 with correct verdicts and paths, 33 had unassessed wording alone and 28 also had warrant or structured meaning errors. Reserve independent review for matching anchors with unresolved wording. A weaker comparison assumption can sound similar to an exhaustive candidate list.

## Offline verification

The [replay](wording_replay.py) checks archives and prediction revisions, rescores in-memory alternatives and compares observed traces, statuses, paths and verdicts. [Results](replay.json) include per-run scores and passage deltas. Run from the repository root.

```sh
uv run --frozen python research/next-reader/transfer-diagnosis/wording/wording_replay.py --check
uv run --frozen python -m pytest -q research/next-reader/transfer-diagnosis/wording
```
