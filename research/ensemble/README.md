# What changes when a second reader checks the argument?

[Interactive comparison](report.html) · [Use the package](../../docs/ensemble.md) · [Predicted graphs](../../benchmarks/microtexts.ensemble.json) · [Original v1 score file](../../benchmarks/fidelity_microtexts.ensemble.results.json)

On 94 previously studied arguments, review raised **counterfactual fidelity from 56.99% to 67.31%**. The difference using full precision was **+10.33 percentage points**. Exact graph matches rose from 50 to 60, and false acceptances fell by 66. The first reviewers gave little improvement on a separate collection of 114. Replacing them on the original drafts produced a **1.78-point loss**. In the [final paired test](#repeat-with-new-revisions), new drafts and new revisions gained **6.54 points** on the original texts and **2.38 points** on transfer. Both intervals include zero. A single revision also performed well. Treat the peak as a result of tuning on public texts.

The [v1 evaluator](../../docs/fidelity.md) asks whether a graph predicts the right conclusion **and why** before and after a change in evidence. It checks the target, both verdicts and the reasoning paths. It averages pass rates over arguments, with equal weight for a short argument and a complex one. Truth in the world is outside its scope.

## Results on the original 94

Every column uses the same 2,708 paired interventions. All submissions were valid on all 94 texts. The 2,644 negative endpoints all received answers.

| Measure | Archived draft | First pass | Both passes |
| --- | ---: | ---: | ---: |
| Counterfactual fidelity | 56.99% | 65.93% | **67.31%** |
| Verdict agreement | 81.33% | 84.21% | 84.05% |
| Exact graphs | 50 | 59 | 60 |
| Passed interventions | 1,499 | 1,728 | 1,852 |
| Correct verdicts with a wrong path | 731 | 556 | 455 |
| Decisive changes recovered out of 950 | 523 | 608 | 634 |
| False acceptances out of 2,644 | 215 | 146 | 149 |
| Online readings with early stopping and an existing correction bank | 0 | 152 | 262 |

The final procedure changed 22 graphs. Sixteen arguments improved, four became worse, and 74 had unchanged scores, including two edited graphs. Decisive recall rose from 55.05% to 66.74%. False support fell from 8.13% to 5.64%. Of 208 joint withdrawals, passes rose from 107 to 137. Both readings recovered 93 theses. The main difference was how they represented the reasons.

One useful distinction was between disputing a fact and weakening the argument made from it. The final graphs restored seven correct undercuts while breaking two. Exact undercut F1 rose from 0.723 to 0.796. Support F1 rose from 0.825 to 0.866. Joint-premise F1 rose from 0.625 to 0.733, with only 16 such groups in the references.

The second pass has a real tradeoff. Compared with the first, three arguments improved, two worsened, 89 tied and there were three extra false acceptances. The incremental gain was 1.39 points with a descriptive interval from −2.25 to +5.65. The library enables the first panel when you request an ensemble. The second requires `second_pass=True`.

## Starting drafts and transfer

The table compares the two-pass graph with its own draft. The second and third drafts reuse the same other readings as the archived comparison. They check sensitivity to the starting graph. The comparisons use the same texts and share model answers.

| Collection and draft | Before → after | Gain in points | Paired 95% interval | Win / tie / loss | False acceptances | Decisive probes passed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original 94, archived H | 56.99% → 67.31% | +10.33 | +4.82 to +16.08 | 16 / 74 / 4 | 215 → 149 | 523 → 634 |
| Original 94, fresh I | 54.73% → 64.58% | +9.85 | +1.77 to +17.99 | 15 / 75 / 4 | 242 → 145 | 504 → 614 |
| Original 94, post-selection L | 53.60% → 61.28% | +7.68 | +1.62 to +12.99 | 11 / 77 / 6 | 337 → 293 | 479 → 567 |
| Transfer 114, I | 39.31% → 39.25% | −0.06 | −3.60 to +3.47 | 6 / 103 / 5 | 927 → 934 | 594 → 565 |
| Transfer 114, L | 38.53% → 38.51% | −0.02 | −3.24 to +3.18 | 8 / 100 / 6 | 1,055 → 981 | 594 → 592 |
| Reserved 23, I | 49.86% → 47.22% | −2.64 | −8.67 to 0.00 | 0 / 22 / 1 | 112 → 102 | 117 → 98 |
| Reserved 23, L, supplementary | 46.65% → 54.21% | +7.56 | 0.00 to +17.12 | 3 / 20 / 0 | 212 → 102 | 84 → 119 |

On the 114 texts, 6,153 interventions include 1,850 decisive changes and 5,006 negative endpoints. The I comparison lost a graph match, from 41 to 40. Joint-premise F1 fell from 0.182 to 0.143. Better recognition of undercuts did not make up for weak grouping. The previous [local model](../fidelity-next/RESULTS.md) scored 17.16% here. Different readers, examples and inference budgets preclude attributing that gap to the ensemble.

On 23 additional texts the adapter aligns multiple spans to a unit. The 549 probes include 168 decisive changes and 558 negative endpoints. The simple A reader scored 52.36%. The initial B/C/A panel and the final procedure starting with I both scored 47.22%. The supplementary L result reverses the sign. These passages were reserved until selection, but the adapter had already been checked, and topics can overlap with the transfer set. They provide weak evidence either way.

The intervals use 10,000 paired resamples of whole topics, with seed 1789. There were 40 groups in the original comparison, 34 in transfer and 20 in the reserved set. Treating the original 23 untitled teaching texts as one group instead of 23 puts the H interval at +5.51 to +15.89 points. All intervals describe sample variation. They omit model variation, shared training examples and the cost of searching many alternatives. No correction for selection has been made.

## How the procedure was chosen

Read the [initial protocol](protocol.md) and the [decision recorded before the reserved comparison](decision.md). The original scorer, historical submission and split were preserved. The corpus calls this split `held_out`, but its errors had been studied before this work. The search used results on both public collections. The 94 should now be treated as a development benchmark.

The first plan was to vote over three independent readings B, C and A. It reached 58.62% with 295 false acceptances, versus 215 for H. B alone did better at 61.22% but still made 249 false acceptances. A larger vote alone did not solve the problem.

The selected rule is simple enough to run on another text without access to the benchmark.

1. Start with a draft. Ask B to use separate worked examples. Ask A for an independent reading, then ask X to check A against patterns in corrected examples. Combine **draft, B and X**. Only the revision votes, so A does not receive two votes.
2. Select a valid graph that maximizes complete move agreement. Include the entire linked premise set and the exact target of any undercut. Resolve ties in panel order. If a proposed graph changes the thesis, retain the draft. Also retain it if it newly supports the conclusion in more than 25% of endpoints on a common panel of withdrawals of draft leaves. The [withdrawal check](../../docs/ensemble.md#how-the-withdrawal-check-works) has no access to reference outcomes.
3. If the selected graph equals the draft, optionally ask C for the dialogue structure and D to focus on objections. Ask R to compare the distinct A, B and C readings without identities or vote counts. Vote once more with **draft, D and R** using the same constraints. Otherwise finish after step 2.

### Search ledger

The [replayable search](search.py) covers the two main grids in [search-results.json](search-results.json). Each row is a single rule applied to every argument. The score columns are macro percent, exact graph count, decisive passes, false acceptances and verdict percent. The screen rounds percentages to three decimals. The final results use the full official evaluator.

| Grid | Settings | Count | Winner |
| --- | --- | ---: | --- |
| First panel | Add two or four from B X F A C D R Y in that order. Try no guard, 12.5% or 25%. | 294 | B and X at 25% |
| Additional panel | Try each pair from F A C D R Y J K. Always update, require pair agreement, require B/X disagreement or require the first panel to keep the draft. | 112 | D and R after an unchanged first reading |

For the two original starting points H and I, require at least the starting number of decisive passes and at most its false acceptances. 212 first policies and all 112 follow-ups meet these criteria. Rank them by the smaller improvement across H and I. The selected policies also maximize the H score among eligible policies. The unguarded B/X vote on H scored 66.28% with 226 false acceptances. This explains why removing the guard would have been a poor trade.

Earlier exploratory work also screened reader order and weights, self-reported confidence, learned link ranking, alternative judges and sensitivity limits. The 406 policies cover the two reproducible grids. Earlier pilots add further selection uncertainty. None of the learned models is required at runtime. No case ID, topic, reference graph, result or test order is a voting feature. Topic labels are used only for separating examples and evaluating paired results.

### Data and costs

Separate assistant contexts read shuffled numbered segments in batches. Their common ancestry and public inputs make independence and lack of prior exposure impossible to guarantee. The original batch requests conveyed the same tasks as the library but used different formatting. Replaying frozen answers through the API verifies graph choices. Generating fresh answers with the package is a separate experiment.

- H is [the archived reading](../../benchmarks/microtexts.held-out.json). A, I and L are new readings without expert examples. A also received the 18 development items without answers. L was generated after the decision.
- B, C, D and F used the 18 Part 1 development demonstrations. They emphasize immediate targets, dialogue, objections or an alternate reading. The development texts can share topics with evaluation texts.
- X and Y used four folds per collection. X saw paired drafts and corrections. Y saw expert examples without the draft. The calibration examples exclude the target topic. The teaching texts are a single group during calibration. Training never uses a reserved example. X saw 70–71 examples per original fold or 82–88 per transfer fold.
- E reviews disagreements and G reconsiders unanimous readings. The unused subset of each individual arm retains the B/C/A result. R uses the appropriate reviewer on each subset. J and K chose among anonymous alternatives on 135 disagreements, retaining I on the rest.
- The [batch manifest](generation.json) records 2,598 numbered tasks including development, ranking and calibration, and 354 whole-passage tasks across the two prose rounds. These are item-level readings in 35 batches. They exclude the earlier archived studies and the fresh replication. We lack comparable token counts, wall times or financial costs.

On H, the first panel proposed 19 changes and the guard blocked two. Of 77 follow-ups, eight proposed changes and three were blocked. Asking for only the required roles would consume 282 additional readings for the first pass or 513 for both. An optional optimization stops a vote as soon as the first two readers agree on the complete graph. No third vote could then win at any unit. The independent reading is requested later if needed for adjudication. With `skip_decided=True`, those counts drop to 152 and 262. [All 14 comparisons](efficiency.json) preserve the selections at both depths across all starting drafts. These are simulated costs with fixed answers and an existing bank of corrected examples. Preparing the original examples also required independent readings. For H, 60 of those were skipped by the online shortcut but were still needed as examples for other folds. Fresh stochastic answers can depend on order.

## Raw passages

The [original controls and new readings](results.json) and [additional trial](prose-results.json) cover two separately authored suites. The bundled 18 test passages include 111 probes. The 30 newer development passages include 90. Neither suite has independent human validation. Use these as diagnostics for English articles, essays and debates.

| Reader | 18 original passages | 30 authored passages |
| --- | ---: | ---: |
| Earlier local model with sentence targets | 6.67% | 52.22% |
| Assistant with sentence targets | 40.37% | 90.00% |
| Compact outline | 53.15% | 63.33% |
| Outline with built-in examples | 53.15% | 90.00% |
| Whole graph from the source | 50.03% | 63.33% |
| Whole graph with six development examples | **56.48%** | 63.33% |
| Six examples and an additional checklist | 52.41% | 90.00% |
| Checklist plus two candidate graphs | 52.41% | 90.00% |
| Checklist and 36 examples | 51.61% | Used as training data |

The six-example reading gained 6.46 points on the 18 relative to the plain whole-graph reading. Four passages improved, 14 tied and none declined. All 18 graphs were valid. Claim and objection coverage rose from 81.53% to 87.80%, decisive passes rose from 36 to 38 out of 73 and false acceptances stayed at 14 of 89. Even this reading left 28.83% of interventions unassessed. The sentence reader had one invalid graph. Changes in model family and context confound comparisons with the earlier local model.

The [follow-up plan](prose-plan.md) tested a checklist, reconciliation and further training examples. None met the five-point target on the original 18. The [literal annotation trial](literals-plan.md) applied an optional English rule set to every valid reading, preserving missing cases and comparing all [17 before-and-after results](literals-results.json). Two claims per reader on the original set received fields. All scores stayed unchanged. Additional guards for minus signs and comparative suffixes landed during the initial verification. The full comparison was rerun with the final implementation and all predictions and outcomes were identical between versions.

## Fresh readers in every role

The first three comparisons on the original set changed only the starting draft. For the [full replication](replication-plan.md) we regenerated every role on the 94 original and 114 transfer arguments. We collected [1,456 new readings](replication-predictions.json) in 14 batches. N denotes the fresh starting draft. For a second check on the original texts we reused the new reviewers with the archived H draft. Both comparisons use the [same decision procedure](decision.md).

| Collection and draft | Draft → first → both | Gain after both | Paired 95% interval | Win / tie / loss | False acceptances | Decisive probes passed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original 94, new N | 53.48% → 57.28% → 57.76% | +4.29 | −1.19 to +9.27 | 14 / 74 / 6 | 225 → 188 | 459 → 559 |
| Original 94, archived H | 56.99% → 57.75% → 55.21% | −1.78 | −6.65 to +3.50 | 4 / 83 / 7 | 215 → 177 | 523 → 527 |
| Transfer 114, new N | 35.16% → 39.48% → 39.81% | +4.64 | +0.54 to +8.95 | 14 / 96 / 4 | 1,151 → 1,043 | 503 → 652 |

The new runs fell short of the five-point goal. All negatives were answered. On N the number of exact graphs rose from 46 to 50 on the original set and from 35 to 40 on transfer. With H, review lost two exact matches. The second pass made four arguments worse and improved none over the first pass on H. The new reviewers alone account for a 12.11-point gap between the two runs starting at H. The data cannot isolate the effects of stochastic generation, batch order and prompt formatting.

The [replication report](replication-results.json) includes the individual contrasts. With the correction examples already prepared, early stopping on N would use 386 instead of 610 readings on the original collection and 452 instead of 717 on transfer, including the initial drafts. Given H, the new group would need 291 instead of 540 additional readings. To build those same examples from scratch during the experiment, we still needed 50 independent readings on the original set and 63 on transfer omitted by the N shortcut. On H, 55 independent readings served that purpose. The actual experiment collected all seven roles on each text.

## Paired revisions

We next looked for a rule less sensitive to reviewer variation. The [paired search](paired_search.py) combines corresponding roles from the initial and replication batches. For example, X1 is the first study's example-guided revision of an independent draft, and X2 is its equivalent in the replication. The [plan](paired-plan.md) records this search and freezes one procedure before collecting more readings.

We tried 249 combinations of roles, weights and sensitivity limits in both reviewer orders. In the [search table](paired-search.json), 15 configurations maintained or improved both decisive passes and false acceptance counts for every starting draft in both orders on both collections. The largest minimum gain on the original set among these was 5.10 points. That procedure gives one vote to the starting draft and one each to X1 and X2, with the same 25% withdrawal check. It is available as [paired review](../../docs/ensemble.md#pair-two-independent-revisions).

| Starting draft | Original 94, X1 and X2 | Transfer 114, X1 and X2 |
| --- | ---: | ---: |
| H | 56.99% → 62.09% | No H draft |
| I | 54.73% → 60.47% | 39.31% → 40.37% |
| L | 53.60% → 59.49% | 38.53% → 39.35% |
| N | 53.48% → 62.03% | 35.16% → 37.54% |

All of these texts and reader outputs had participated in the search. The original two-pass score and the results below remain separate.

### Repeat with new revisions

We collected [1,040 further readings](paired-predictions.json) across both collections. M is a new starting draft. For each of X3 and X4, a new reader supplied a separate draft and four reviewers per collection received corrections for the other topic groups. We applied the same procedure to each available starting point. The comparisons share X3 and X4. **M is the primary comparison** because all its answers are new. Each group of readers received the actual package prompt content with a shared prefix per batch. Every negative endpoint received an answer.

| Collection and draft | Draft → X3 and X4 vote | Gain in points | Paired 95% interval | Win / tie / loss | Exact graphs | False acceptances | Decisive passes | Early stops |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original, M | 52.47% → 59.00% | **+6.54** | −1.66 to +14.60 | 16 / 69 / 9 | 44 → 51 | 303 → 296 | 453 → 523 | 57 |
| Original, H | 56.99% → 62.45% | +5.46 | −1.31 to +12.27 | 11 / 79 / 4 | 50 → 55 | 215 → 166 | 523 → 567 | 67 |
| Original, I | 54.73% → 63.32% | +8.59 | +0.38 to +16.34 | 15 / 73 / 6 | 47 → 56 | 242 → 171 | 504 → 587 | 59 |
| Original, L | 53.60% → 58.78% | +5.19 | −1.46 to +11.64 | 10 / 78 / 6 | 46 → 51 | 337 → 291 | 479 → 530 | 66 |
| Original, N | 53.48% → 62.12% | +8.64 | +0.68 to +15.30 | 17 / 70 / 7 | 46 → 55 | 225 → 210 | 459 → 562 | 58 |
| Transfer, M | 34.87% → 37.24% | **+2.38** | −3.18 to +8.04 | 11 / 98 / 5 | 35 → 36 | 1,073 → 976 | 528 → 636 | 60 |
| Transfer, I | 39.31% → 39.32% | +0.01 | −5.00 to +4.59 | 9 / 97 / 8 | 41 → 39 | 927 → 829 | 594 → 624 | 66 |
| Transfer, L | 38.53% → 37.32% | −1.22 | −7.41 to +4.57 | 10 / 96 / 8 | 39 → 36 | 1,055 → 935 | 594 → 639 | 67 |
| Transfer, N | 35.16% → 38.72% | +3.55 | −1.66 to +9.44 | 13 / 95 / 6 | 35 → 38 | 1,151 → 1,004 | 503 → 665 | 62 |

The point estimate met the five-point criterion on all five original drafts. It fell short on all four transfer drafts. Both primary intervals include zero. Every comparison recovered more decisive probes and made fewer false acceptances. With four additional readings per argument, each early stop saves two. Including the draft and assuming prepared correction banks, M would use 356 of 470 possible readings on the original set and 450 of 570 on transfer. Preparing these exact cross-fold examples required the independent readings behind the skipped X4 reviews too. That adds 57 and 60 readings respectively. The experiment collected all 1,040 answers to verify the shortcut. The [replay](paired.py) verifies both paths for every case against the [stored results](paired-results.json).

### Did the vote itself help?

| Single revision | Before → after | Gain in points | Paired 95% interval | False acceptances | Decisive passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original, A3 → X3 | 52.37% → 59.14% | +6.77 | −2.04 to +14.59 | 317 → 301 | 444 → 537 |
| Original, A4 → X4 | 52.70% → 59.85% | +7.15 | −2.60 to +15.61 | 259 → 283 | 474 → 538 |
| Transfer, A3 → X3 | 37.57% → 38.73% | +1.16 | −5.09 to +7.43 | 1,147 → 824 | 574 → 695 |
| Transfer, A4 → X4 | 38.96% → 40.22% | +1.26 | −4.07 to +6.58 | 1,048 → 822 | 595 → 657 |

The matched controls caution against attributing the entire gain to voting. On M the vote scored 0.14 and 0.85 points below X3 and X4 alone on the original set, and 1.49 and 2.97 below them on transfer. An individual revision needs two readings from scratch, plus a bank of labeled corrections. The paired procedure helps preserve an existing draft and provides a record of disagreement. The evidence is insufficient to recommend its extra cost solely for fidelity.

## Focused reviews of complete passages

This [separate study](patch-plan.md) keeps the numbered-argument results and the v1 metric fixed. It includes a [new set of 24 fictional arguments](natural.json) written in two fresh assistant sessions. Each author wrote four articles, four essays and four debates. They independently specified one reference reading and expected verdicts for each scenario before extraction. All 163 interventions passed the reference consistency check. The writers could see the package schema and reference checker. They had no access to earlier examples, the proposed edits, other authors' work or results. The set has 24 distinct topic labels and no independent human adjudication. The new cases accompany the source distribution and leave the bundled benchmark unchanged.

A plain model first reads a whole passage. A separate reading uses six development examples. From the latter, M asks for explicitly expressed degrees of certainty, O checks objection targets, and A proposes new assumptions as required backing. The three checks see the same original draft with no other edits. Combinations below apply only the named changes. All added assumptions remain unquoted. We also tested an optional contextual English rule set, developed without access to cases. The [354 saved responses](patch-predictions.json) comprise 84 new whole-graph readings and 270 checks in eight separate contexts. All were structurally valid. The [report](patch-results.json) includes failures, coverage, all individual scores and paired estimates.

| Procedure | Original 18, archived | Original 18, fresh | New 24, fresh | Earlier 30, archived |
| --- | ---: | ---: | ---: | ---: |
| Plain whole graph | 50.03% | 31.88% | 20.63% | 63.33% |
| Six worked examples, D | 56.48% | 54.10% | 26.29% | 63.33% |
| D with certainty check, M | **62.04%** | **57.80%** | **29.96%** | **63.33%** |
| D with objection check, O | 56.48% | 56.48% | 23.71% | 63.33% |
| D with both M and O | 62.04% | 62.04% | 27.38% | 63.33% |
| D with assumptions, A | 17.06% | 11.51% | 12.20% | 36.67% |
| D with all three changes | 22.62% | 17.06% | 12.20% | 36.67% |
| D with contextual literal rules | 54.26% | 51.88% | 24.01% | 53.33% |

**Primary comparison.** On the original 18, M raised the archived six-example result by **5.56 points**. One text improved, 17 tied and none worsened. All six recovered probes came from one argument. The 95% interval was 0.00 to +16.67. The check changed no verdicts. Decisive recovery rose from 38 to 42 of 73, false acceptances stayed at 14 of 89, and 32 of 111 interventions remained unassessed. Coverage increased to 89.19%. Compared with the earlier plain reading, the combined gain was 12.01 points. That difference includes a different model reading and demonstrations.

**Fresh readings of the same 18.** M gained 3.70 points over D. M and O together gained 7.94 points over D, with two wins and 16 ties. The comparison with the new plain reading is especially sensitive to its low baseline. The archived and fresh plain readers differed by 18.15 points. New completions can have a larger effect than the review procedure.

**New 24.** The six examples gained 5.65 points over plain, and M added 3.67 more, below its five-point target. Three texts improved over D and 21 tied. The paired 95% interval for M over D was 0.00 to +8.04. Compared with the plain reading, six examples plus M gained **9.33 points** with five wins, 18 ties and one loss. The corresponding interval was +1.39 to +19.35. Gains use unrounded scores.

| New 24, 163 interventions | Plain | Six examples | Six examples and M |
| --- | ---: | ---: | ---: |
| Verdict agreement | 85.52% | 91.07% | 91.07% |
| Both verdicts correct but wrong path | 83 | 96 | 96 |
| Passed interventions | 33 | 42 | 48 |
| Decisive changes with correct paths out of 106 | 18 | 24 | 28 |
| False acceptances out of 160 | 16 | 14 | 14 |
| Unassessed interventions | 83 | 14 | 14 |

The last reading got both verdicts right on 148 interventions. Only 52 had both reasoning paths correct, and 48 also cleared the meaning checks. The remaining disagreements included 20 missed and 20 extra objections, 14 premise grouping errors and 13 warrant discrepancies. One redirected objection can count on both sides of the ledger. These are disagreements with a single authored interpretation.

**What to keep optional.** Extra assumptions can turn a defeasible reason into a conjunction that always needs another grant. Automatically accepting all such edits cost 39.42 points on the archived 18. The fall in false acceptances from 14 to 4 came with a fall in decisive passes from 38 to 12. Inspect these proposals separately. The standalone contextual rules did not improve any of the 17 earlier submissions. A plausible extra field can disagree with a sparsely annotated reference even when the quotation is unchanged.

Both the [archived 18 predictions](../../benchmarks/fidelity.focused.json) and [new 24 predictions](../../benchmarks/fidelity.natural.json) are ready to score with the CLI.

```sh
uv run --frozen holdsup fidelity benchmarks/fidelity.focused.json
uv run --frozen holdsup fidelity benchmarks/fidelity.natural.json --suite research/ensemble/natural.json
```

## Reproduce the study

Use the checkout or source archive, with Python 3.11 or later. No model is needed to replay the stored responses. These commands need no external corpus.

```sh
d=research/ensemble
uv run --frozen python "$d/reproduce.py"
uv run --frozen python "$d/efficiency.py"
uv run --frozen python "$d/prose_study.py"
uv run --frozen python "$d/literals_study.py"
uv run --frozen python "$d/literals_study.py" --export worked --before | uv run --frozen holdsup fidelity -
uv run --frozen python "$d/patch_study.py"
uv run --frozen python "$d/patch_study.py" export --arm M | uv run --frozen holdsup fidelity -
uv run --frozen python "$d/patch_study.py" export --batch fresh --group natural --arm M | \
  uv run --frozen holdsup fidelity - --suite "$d/natural.json"
uv run --frozen pytest -q "$d"
```

The first command checks the 48 prose results from the main experiment. The second checks every saved early stopping decision with placeholder units. The next two replay the additional prose studies. The fifth shows the six-example reader in the ordinary benchmark CLI. The next three commands check focused edits and score the primary and confirmation submissions. The tests also recompute both original macro scores directly from the published per-argument counts.

### Rescore against expert relations

Obtain permitted copies of the two Arg-Microtexts releases. The [first collection](https://github.com/peldszus/arg-microtexts/tree/6707c133de713130cabe647f2f218681d65fdc15) is described by [Peldszus and Stede](https://peldszus.github.io/files/eca2015-preprint.pdf). For the [second collection](https://github.com/discourse-lab/arg-microtexts-part2/tree/99b652352212d69b76200f7ad85660b5b597c42a), see [Skeppstedt, Peldszus and Stede](https://aclanthology.org/W18-5218/). Both collections are distributed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Their texts, expert annotations and the prompts containing them remain outside the package. The stored graph predictions contain only unit numbers and relations. Raw quoted passages in the prose study belong to the package's own examples.

```sh
d=research/ensemble
work=$(mktemp -d)
git clone --quiet https://github.com/peldszus/arg-microtexts.git "$work/corpus"
git -C "$work/corpus" checkout --quiet --detach 6707c133de713130cabe647f2f218681d65fdc15
git clone --quiet https://github.com/discourse-lab/arg-microtexts-part2.git "$work/second"
git -C "$work/second" checkout --quiet --detach 99b652352212d69b76200f7ad85660b5b597c42a
uv run --frozen python benchmarks/fidelity_microtexts.py "$work/corpus" > "$work/before.json"
uv run --frozen python benchmarks/fidelity_microtexts.py "$work/corpus" \
  --submission benchmarks/microtexts.ensemble.json > "$work/after.json"
cmp "$work/before.json" benchmarks/fidelity_microtexts.results.json
cmp "$work/after.json" benchmarks/fidelity_microtexts.ensemble.results.json
uv run --frozen python "$d/reproduce.py" --first "$work/corpus" --second "$work/second"
uv run --frozen python "$d/search.py" --first "$work/corpus" --second "$work/second"
uv run --frozen python "$d/replication.py" --first "$work/corpus" --second "$work/second"
uv run --frozen python "$d/paired_search.py" --first "$work/corpus" --second "$work/second"
uv run --frozen python "$d/paired.py" --first "$work/corpus" --second "$work/second"
```

[Reproduction](reproduce.py) checks input digests, the original and updated submissions, the [fold assignments](folds.py) and training prompts, the [voting decisions](policy.py), costs, full v1 reports and paired estimates. [Search replay](search.py) caches each distinct graph's score for a document only after constructing complete submissions. It never scores the reserved slice. The last three commands verify the [full replication](replication.py), both reviewer orders in the paired search, and the [paired repeat](paired.py). They check the prompts for the fresh readings against those produced by the public API.

### Generate another run

With the same corpus paths, create a fresh private workspace for the readers. In a separate context for each task batch, supply the folder's `instructions.txt`, the shared JSON and the new prompts in `tasks.jsonl`. Each line consists of a ticket and an input. Merge the fields from `shared.json` into each input. Save one line per ticket in that folder's `out.txt`. A line such as `023 1 2!1 3~2 4>1` identifies ticket 023 and a complete reading. Give readers only their own folder. The keys, original documents, scores and other calibration folds belong to the coordinator.

```sh
mkdir -m 700 "$work/readers"
uv run --frozen python "$d/replication.py" prepare --first "$work/corpus" \
  --second "$work/second" --work "$work/readers"
# Complete the five independent batches before generating dependent prompts.
uv run --frozen python "$d/replication.py" later --first "$work/corpus" \
  --second "$work/second" --work "$work/readers"
# Complete the eight calibration folds and the adjudicator in fresh contexts.
uv run --frozen python "$d/replication.py" seal --first "$work/corpus" \
  --second "$work/second" --work "$work/readers" > "$work/another-run.json"
uv run --frozen python "$d/replication.py" json --first "$work/corpus" \
  --second "$work/second" --archive "$work/another-run.json" > "$work/another-result.json"
```

The same four actions are available in `paired.py`. Use a fresh `--work` folder. Answer the three direct batches across its two subfolders, use `later` to construct 16 correction batches, complete them separately and seal. Never show a reader the other folds. These commands may reproduce the procedure with different answers. They cannot reproduce an inference seed.

For the raw study, `patch_study.py prepare --work "$work/edits"` expects a new empty directory. The initial folders contain common instructions, one JSON task per line, and a common suffix. Use a separate model context for each. Return the answers in `out.json`, one dictionary from ticket to object in each folder. Run `later` to construct the three dependent batches. Use `seal` to print the archive after those are read. Give `json --archive` the saved file to score a new collection of answers. This path requires no external data.
