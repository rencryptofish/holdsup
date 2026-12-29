# Why did the support paths change?

**The focused reader made eight extra assumptions in seven transfer passages.** Dropping those inputs and moving five challenges to the inference they dispute restored 45 exact paths, 45 full passes and 36 verdict pairs in the archived replay. No probe regressed. Both readers found every reference claim and thesis on all 126 readings. The 14 focused probes labeled “missing” in [diagnostics](../../diagnostics.json) trace to a speaker label inside a quoted warrant on two readings of the same debate (`t5_7`). Roles did this once.

This collection made a different demand on the reader. All 252 reference claims in the 42 texts are explicit. The earlier 24 have two implicit premises and no quoted warrants. The earlier 18 have five implicit backing claims and three quoted warrants. Transfer has eight quoted warrants. A reconstructed claim absent from the reference receives no direct grant in any scenario, so requiring it can block an otherwise complete proof. Deleting all eligible assumptions from focused would cost 21 full passes on the 24 and 61 paths on the 18, raising false accepts there from 2 to 44.

## What correcting support alone would recover

The table counts gains out of 702 paired probes per arm across three runs. Each cell gives **full / exact path / verdict** gains. This diagnostic uses reference steps and warrants on copies, keeps claim wording and existing objections, and redirects attacks on removed assumptions to their sole consuming step. Each affected reading belongs to one row. No corrections lost a pass. Other errors can mask gains.

| Difference | Roles | Focused |
|---|---:|---:|
| Added inferred backing | 0 / 0 / 0 | 39 / 39 / 31 |
| Added inferred premise | 0 / 0 / 0 | 6 / 6 / 5 |
| Used a warrant as a premise | 14 / 18 / 18 | 18 / 36 / 33 |
| Kept a speaker label in a warrant | 7 / 0 / 0 | 14 / 0 / 0 |
| Split jointly needed inputs | 17 / 22 / 17 | 26 / 26 / 22 |
| Merged separate routes | 0 / 12 / 12 | 0 / 0 / 0 |
| Other misplaced input or conclusion | 23 / 23 / 9 | 32 / 32 / 9 |
| Added a step | 5 / 7 / 0 | 0 / 0 / 0 |
| **All** | **66 / 82 / 56** | **135 / 139 / 100** |

The path gap shrinks from 82 to 25 probes. Five of the eight added assumptions were sample representativeness, all in run 1. Two required ten names to denote different diners (`t1_3`). One assumed that opening a locker required scanning a card (`t5_5`). The split inputs often pair a reason for action with feasibility (`t1_7`, `t2_2`, `t2_6`).

Some reference choices are debatable. Both prompts tell readers to represent local agreements as premises. All six readings did so for paid rides after the last bus (`t2_1`), but the reference uses a warrant. Both readers also reused the opening sentence about sleeping until a sound woke the writer (`t4_5`). The reference relies only on the inferred station and route for the missed stop. Each mismatch costs both arms 18 paths and explains none of the gap.

## Two checks worth testing prospectively

* With three readings, remove a single-use assumption only if both peers use the same quoted inputs and conclusion without an assumption. Move attacks on that assumption to the inference. A looser singleton rule also deleted a real dependency when readers differed on premise versus backing, causing one false accept on the 24.
* Strip a speaker label from a warrant only if another claim names that speaker and both spans are unique, with the same end and the expected speaker on the shortened span.

Together these checks restored 47 full passes, 33 paths and 26 verdict pairs on focused transfer without losses. Passage-weighted full / path / verdict rose to 72.59% / 74.97% / 89.63%, against 67.88% / 82.06% / 88.62% on roles with the same checks. Focused gained seven paths and six verdict pairs on the 24 with full unchanged. Neither arm changed on the 18. These checks were developed after inspecting transfer. They share information across repetitions and cannot replace the original comparison.

For a single reading, try “When an objection disputes generalizing from a sample and the reply answers that dispute, target the inference. Add backing only for a separate necessary fact. Omit speaker prefixes from warrant quotes too.” The corresponding narrow graph check with speaker trimming recovered 41 full passes on focused transfer and left both earlier sets unchanged. The prompt itself is untested.

Run `uv run --frozen python -B research/next-reader/transfer-diagnosis/structure/diagnose.py` from the repository root. It verifies prediction revisions against diagnostics, calls the original v1 scorer offline, and regenerates [the results](results.json).
