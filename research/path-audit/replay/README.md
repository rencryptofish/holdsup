# Fresh comparison on the original prose

[Design fixed before the reread](plan.md) · [Drafts](drafts.json) · [Certainty reviews](reviews.json) · [All scores](results.json) · [Return to the audit](../README.md)

The practical question was whether the [revised instructions](../contrasts/roles.txt) help on the 24 passages that motivated the study. We compared them to fresh readings with the standard prompt. The 18 earlier texts served as a separate check. These texts were known to the study coordinator. This is exploratory evidence about the reader, with no claim to an untouched test set.

## Procedure

The two arms used the same six demonstrations, passage order, graph schema, certainty review and v1 scoring. Within a run, each draft reader handled a shuffled batch containing 12 of the 24 and nine of the earlier texts. Each received the common instructions once and anonymous source tickets. A new context handled each batch, arm and role. No reader received references, trial states, topics, case IDs, earlier answers to the same task or grades. Readers could copy quotations by position and check formatting. The certainty reviewers saw a single proposed graph with each passage. Their batch assignment was shuffled again. All drafts were collected before preparing the reviews. We stored all reviews before scoring.

Three repetitions yielded 252 graphs and 252 independent review tasks. All submissions were valid. In each arm the review edited 11 of 72 drafts on the 24 and six of 54 drafts on the 18. The review can only change explicit certainty metadata, so paths and verdicts remain fixed. The revised draft instructions form a bundle. These comparisons do not attribute its effect to any one word or instruction.

## Full fidelity by run

| Collection | Run | Standard draft | Revised draft | Standard with review | Revised with review | Paired gain with review |
|---|---:|---:|---:|---:|---:|---:|
| 24 | 1 | 20.04% | 56.15% | 23.02% | 62.80% | +39.78 points |
| 24 | 2 | 24.21% | 43.65% | 25.99% | 49.11% | +23.12 points |
| 24 | 3 | 17.96% | 33.04% | 19.74% | 33.63% | +13.89 points |
| **24** | **Mean** | **20.73%** | **44.28%** | **22.92%** | **48.51%** | **+25.60 points** |
| 18 | 1 | 40.21% | 50.93% | 43.92% | 56.48% | +12.57 points |
| 18 | 2 | 48.54% | 53.31% | 52.25% | 58.86% | +6.61 points |
| 18 | 3 | 47.62% | 47.75% | 51.32% | 53.31% | +1.98 points |
| **18** | **Mean** | **45.46%** | **50.66%** | **49.16%** | **56.22%** | **+7.05 points** |

Differences use unrounded scores. The primary result is the paired mean on the 24. The variation from 33.63% to 62.80% across its three revised runs warrants caution. Each batch has common context and the assistant readers share model ancestry. Regenerating a sample can change the result.

We averaged the three paired differences for each passage and sampled passages with replacement 10,000 times using seed 1789. Each passage has its own topic. The middle 95% of the sampled means ranged from +10.78 to +41.01 points on the 24, and from −3.26 to +16.40 on the 18. These ranges describe sensitivity to the mix of passages conditional on these runs. They omit uncertainty about future readers, shared batches, prompt development, annotation and choice of texts. The earlier set’s range includes zero.

* On the 24, 14 passages improved, six tied and four declined. The declines were a02, a10, b01 and b10. The revised drafts sometimes recast a challenge to a basic claim as a rebuttal or undercut.
* On the 18, seven improved, ten tied and e06 declined. The change in e06 cost 57.14 points averaged over the three draws. The earlier reference requires a particular route for the objection about the gradient of a proposed footbridge. This is the convention that opposes the choice on the 24.

## Interventions pooled across runs

| Collection and prompt | Correct verdict pairs | Exact paths | Full passes | Right verdict, missed path | Decisive passes | False accepts | Unassessed |
|---|---:|---:|---:|---:|---:|---:|---:|
| 24 standard | 435/489 | 140/489 | 111/489 | 295 | 63/318 | 47/480 | 172/489 |
| 24 revised | 465/489 | 309/489 | 236/489 | 156 | 144/318 | 15/480 | 86/489 |
| 18 standard | 258/333 | 175/333 | 160/333 | 83 | 98/219 | 44/267 | 96/333 |
| 18 revised | 269/333 | 189/333 | 182/333 | 80 | 114/219 | 42/267 | 96/333 |

Every negative endpoint received an answer. False accepts fell on the 24 in every run, from 16 to three, 15 to three and 16 to nine. On the earlier 18 they fell from 16 to 14 and then stayed at 14 in both arms on runs two and three. Repeated probes from the same topic share evidence states. The full fidelity percentages above weight each passage equally.

## What happened to the original points of disagreement?

We located the same 47 decision sites identified in the archived 24 graphs, then described what the new drafts did there. The units below are sites repeated over three runs.

| Original sites | Fresh standard | Fresh revised |
|---|---|---|
| 13 rules × 3 | 2 inputs, 37 warrants | 28 inputs, 11 warrants |
| 10 route choices × 3 | 30 require the derivation | 30 leave the attack open |
| 22 basic-claim challenges × 3 | 38 undermine, 27 rebut, 1 unpaired | 14 undermine, 49 rebut, 3 unpaired |
| 2 implicit assumptions × 3 | 5 required, 1 other | 4 required, 2 other |

We count a rule as linked if **any** step ending at the same conclusion requires the claim. We also check for the exact warrant quote at that conclusion. No drafts had both at the same site. This check does not verify that every other premise on the step agrees. A challenge must have a unique matched attacker and target, with an exactly aligned step for an undercut. Unpaired entries can reflect other differences in the graph. These counts describe the submissions and cannot assign causal effects to prompt phrases.

## What the new reader still misses

In the 489 reviewed, revised interventions on the 24, 236 passed. Another 73 matched verdicts and paths but failed meaning. Of the rest, 156 matched verdicts but missed paths, and 24 missed a verdict. The following diagnostic was designed **after** inspecting these outcomes. It measures sensitivity to uniform graph edits. It is excluded from the prompt comparison.

| Change to the revised drafts | Of 156 paths recovered | Of 24 verdicts repaired | Extra passes on the 24 | Passes lost on the 18 |
|---|---:|---:|---:|---:|
| Four original switches | 71 | 0 | 49 | 18 |
| Basic-claim scope alone | 71 | 0 | 49 | 18 |
| Turn isolated or stand-alone quoted rules into required inputs | 14 | 15 | 18 | 45 |
| Both scope and rule changes | 107 | 15 | 84 | 63 |

The original rule switch only catches a quotation duplicated as an isolated claim. It had no effect in the revised drafts. The revised reader sometimes attached a rule to a step without extracting a corresponding claim at all. The expanded check adds a uniquely anchored quoted claim in that situation and makes it a premise, preserving attribution returned by the grounding checker. It added 11 claims on the 24 and nine on the 18 over the three runs. The combined check cost 51 correct verdict pairs on the earlier 18. **An automatic rewrite would make this regression worse.**

Even after those two changes, 49 right-verdict path misses and nine wrong-verdict pairs remain on the 24. They occur in eight passages over ten passage/run combinations. The saved results contain the actual unmatched structures under each revised run’s `remaining` field.

| Remaining structural difference | Affected passages | Pairs | Verdict misses |
|---|---|---:|---:|
| Extra input required by an inference | a04 twice, a11, b12 | 24 | 5 |
| Missing assumption about other contenders | b07 twice | 14 | 2 |
| Attack on inference instead of direct claim evidence | a10, b09 | 9 | 0 |
| Additional challenge and reply | a03 | 6 | 0 |
| Poll objection split into different claims | a09 | 5 | 2 |

A useful next test would elicit an independent reason for the disputed claim and ask whether the objection survives. A second test would withdraw each proposed input before evaluating the immediate conclusion. These can distinguish a missing commitment, an unnecessary extra input and an attack on a specific use of evidence. Preserve a record of genuinely ambiguous readings for human review.
