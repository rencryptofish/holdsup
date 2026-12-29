# Attribution and certainty on the 42 validation passages

**Keep the independent certainty review. Offer source changes only as reversible suggestions.** The strict attribution check helped two roles passages in one run. No frozen proposal changed grounded. This retrospective replay leaves the [blind comparison](../../validation/design.md) intact.

Across three runs per arm, full fidelity weights passages equally. Counts pool 753 intervention pairs. M compares the reviewed reading with draft D. Other rows compare review copies with M. [Named](../../transfer-diagnosis/wording/wording_review.py) requires an explicit reporting subject. Both adds [conjecture](../../meaning/metadata.py) to named. Prior combines broader speaker removal with conjecture.

| Arm | Reading | Field edits | Passes | Full fidelity | Gains / losses |
|---|---|---:|---:|---:|---:|
| roles | D | 0 | 186 | 25.90% | 0 / 0 |
| roles | M | 30 | 259 | 36.19% | 73 / 0 |
| roles | named | 3 | 266 | 37.11% | 7 / 0 |
| roles | conjecture | 0 | 259 | 36.19% | 0 / 0 |
| roles | both | 3 | 266 | 37.11% | 7 / 0 |
| roles | prior | 16 | 280 | 39.12% | 21 / 0 |
| grounded | D | 0 | 174 | 24.42% | 0 / 0 |
| grounded | M | 30 | 229 | 32.09% | 55 / 0 |
| grounded | named | 0 | 229 | 32.09% | 0 / 0 |
| grounded | conjecture | 0 | 229 | 32.09% | 0 / 0 |
| grounded | both | 0 | 229 | 32.09% | 0 / 0 |
| grounded | prior | 0 | 229 | 32.09% | 0 / 0 |

All observed traces, paths and verdicts stayed fixed. False accepts stayed at 76/555 negative endpoints for roles and 79/555 for grounded. Every edited field matched its exact-quote reference. The [suite builder](../../transfer/build.py) assigns speakers only to debate turns, so this agreement tests a convention. No human adjudication was available.

## Which sources moved

All named edits occurred in roles run 1. In v4_4 “My brother reckons” gained one pair, in v6_3 “My neighbor objects” gained six, and in v5_4 “My sister says” gained none because certainty still differed. Prior moved 16 fields in 12 readings. It gained six each on v4_1 (manager), v5_1 (projectionist and usher) and v6_3, plus three on v4_4. Other moves on v2_4 (director), v3_4 (coach), v4_2 (caretaker and Mrs Bell), v5_3 (Nell), v5_4 and v6_2 (secretary) gained nothing.

Prior moved two names absent from the sentence, “My brother” for “he’d” in v4_4 and “Nell” for “she” in v5_3. Even named treats “The clerk reports for duty at nine” as a report. Preserve the original speaker, source offsets and quote for inspection. Speaker changes can affect [claim identity](../../../../src/holdsup/identity.py).

## Certainty review

M made the same ten edits in all runs of both arms. Gains for roles / grounded were v3_2 4/4, v4_1 9/15, v4_7 15/0, v5_1 12/18, v5_7 18/18 and v6_1 15/0. Edits on v1_1, v1_2, v2_2 and v5_5 gained no full passes.

All six rejected reviews concerned v6_7 c2, “I think it’s likely we could fill another small group on Tuesdays.” M proposed the reference degree “likely”. The [validator](../../../../src/holdsup/passage_patch.py) counts both “likely” and “could” and requires one cue. Draft fallback left 15 otherwise correct pairs per arm. Surface these conflicts for review. Choosing the first cue automatically risks confusing ability with probability.

The conjecture guard skipped v2_4 (“could”) and v5_4 (“of”) on roles. Grounded already marked both plausible. A negative control, “I suspect the newly appointed treasurer”, triggered a spurious conjecture. Grounded also missed “absolutely cannot” in v5_6 (15 pairs) and “I wonder if” in v5_5 (six). Neither phrase reliably fixes a degree across contexts.

Run the [offline replay](replay.py) from the repository root. The two illustrative controls are excluded from all scores.

```sh
uv run --frozen python research/next-reader/validation-diagnosis/metadata/replay.py --check --details
```
