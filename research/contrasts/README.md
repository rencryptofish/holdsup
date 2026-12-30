# When does a second reading help?

**Use a disagreement to choose a question for a person to check.** On 168 previously studied passages, replacing a checked graph with the only graph that survived model review lowered full reasoning fidelity from 66.40% to 65.02%. Grouping the review queue by source put 906 of 1,068 failures in 76 passages. The other 92 passages still contained 162 failures.

[Inspect the reasoning paths](report.html) · [Use the package](../../docs/contrasts.md) · [Collect independent judgments](../../docs/contrast-benchmark.md) · [Replay the experiments](#replay)

## What we measured

An evidence change has two endpoints. In the v1 benchmark a full pass requires the verdict and the exact explanation trace to match at both endpoints, with the relevant meanings preserved. A decisive test changes acceptance in the reference. A false acceptance occurs when the reader accepts at a reference-negative endpoint. A probe that cannot establish the relevant meaning cannot earn a full pass. [Scoring contract](../../docs/fidelity.md)

Percentages average within each passage first. Counts pool tests or endpoints. A state can appear in several tests. Repeated draws of an article are correlated. We average the three paired differences within each article before resampling passages in the broad study. The segmented studies resample by topic. The intervals describe variation within these collections.

There are three separate kinds of evidence here.

* **Authored references.** The 168 passages, including the 24 everyday articles, essays and debates, have model-authored references. A high score means agreement with the recorded interpretation, which can encode the author’s notation preferences.
* **Published argument relations.** Arg-Microtexts provides expert segment boundaries and relations. The [original adapter](../../benchmarks/fidelity_microtexts.py) generates the v1 tests from those relations. The experts did not answer our new review questions.
* **Long essays.** The nine essays from [Situational Awareness](https://situational-awareness.ai/) have no independent answer key. We report agreement, conflict and compatibility with withheld model judgments. None of those establish fidelity, the truth of the premises or the probability of a forecast.

All texts had appeared in previous work. Historical split labels describe how the files were originally used. We have no fresh generalization set or new human judgments in this study.

### How the comparisons work

1. Retain several complete readings and identify corresponding claims using exact source occurrences and compatible meaning, scope and attribution. Grant only eligible, shared starting facts. Never grant a derived target to make the comparison work.
2. Use Z3 to find a small situation where both graphs support a claim, then remove a single premise. If that fails, look for a separating assignment or a shared positive result with different final inferences. A reverse search can test the opposite direction. The engine replays the examples under grounded semantics. [Solver details](../../docs/contrast-solver.md)
3. Ask up to three prioritized questions per panel. Two fresh reviewers see the source and questions. Each gives a support judgment and, when possible, the minimal sufficient sets of starting facts and the active final premises. A third independent reviewer sees only disputed questions. The third decides the entire question including both endpoints. In one Part 2 case this also revisited an agreed endpoint without switching the baseline.
4. Exclude each graph contradicted by a definite answer. A missing judgment, an incomplete test and a disagreement have different meanings. Retain the baseline unless one intact candidate is selected. A positive judgment can leave reasons unassessed, so a definite verdict alone does not verify a path. Save choices before scoring. The new API never changes the default reader or benchmark.

Fresh completions and votes used separate GPT-6.3 Astra high agent contexts, often batched by role. The archived three-draw comparison uses the original GPT-6.3 Astra medium readings. Agent-assisted runs allowed mechanical ID copying, JSON assembly and source or schema validation. These are not estimates of single-call reliability, cost or latency. Reviewers shared a model family and can make correlated errors. Fingerprints bind saved prompts, packets and replay files. They cannot establish independence. Review rationales and named missing premises are redacted to digests in the archives.

## The broad test

The [protocol](strong-plan.md) retained the existing checked reading, a dependencies reading and a roles reading for each of three draws on each passage. The latter two include the existing certainty pass. We reconstructed the exact [historical readings](../next-reader/routing/README.md). We pooled identical public questions only within the same passage. There were 155 distinct questions on 75 passages across 173 of 504 panels. The first two voters agreed on 123 and a third ruled on 32.

| Policy on the same 168 passages | Full fidelity | Exact paths | Verdicts | False accepts / 2,502 | Decisive passes / 1,956 | Unassessed / 3,066 |
|---|---:|---:|---:|---:|---:|---:|
| Checked baseline | 66.40% | 71.31% | 89.43% | 161 | 1,276 | 677 |
| Blind whole-graph review | 65.02% | 69.76% | 88.46% | 153 | 1,250 | 642 |
| Review with identical starting facts required | 66.40% | 71.31% | 89.43% | 161 | 1,276 | 677 |
| Review with shared starting facts allowed | 66.20% | 71.11% | 89.43% | 161 | 1,272 | 677 |
| Historical quoted-rule matcher | 68.75% | 73.26% | 88.81% | 133 | 1,326 | 580 |
| Dependencies alone | 63.38% | 68.65% | 85.50% | 135 | 1,209 | 514 |
| Roles alone | 53.02% | 67.57% | 85.36% | 171 | 990 | 536 |

Full fidelity fell by **1.38 percentage points** for the main comparison. The 95% paired interval ran from −3.03 to −0.09 points. Two passages improved, 160 tied and six declined. Full passes fell from 1,998 to 1,956. All 2,502 negative endpoints received answers. The procedure missed its five-point improvement criterion.

There were 41 unique selections, 65 ambiguous panels, 37 conflicts, 30 unresolved cases and 331 panels without questions. Only 27 selections switched the baseline, on 16 passages. Of those switches 21 used dependencies and six used roles. The strict guard allowed none and the relaxed guard allowed one. A retrospective oracle choosing the highest-scoring candidate per draw after reading the key could reach 73.39% if it required a question, or 77.28% without that restriction. These are upper bounds for the existing candidate pool.

| Collection | Checked | Blind review | Best candidate in hindsight |
|---|---:|---:|---:|
| Earlier 18 | 51.64% | 50.71% | 67.59% |
| Everyday 24 | 49.70% | 49.50% | 78.47% |
| First transfer 42 | 86.48% | 86.61% | 93.57% |
| Mixed validation 42 | 41.93% | 37.57% | 51.61% |
| More explicit 42 | 86.66% | 85.87% | 90.14% |
| Separately interpreted 21 within mixed validation | 6.61% | 5.03% | 15.50% |

On the 21 freely written passages with separately authored interpretations, even the oracle lost most tests. A better choice among those three readings could only recover a small part of the gap. The next extraction experiment needs materially different proposals, including implicit links and alternative segmentations.

[Ballots](strong.ballots.json) · [Selections](strong.choices.json) · [Paired scores](strong.scores.json) · [Scorer](strong_score.py)

## Prioritizing review

We inspected the question signal after the broad comparison. The [operational queue](../../docs/contrasts.md#prioritize-a-batch) consumes private plans before collecting any votes. It uses neither the chosen graph nor reference labels. We joined its IDs to the checked-reader errors only for this retrospective analysis.

| Cases sent to inspection | Draws / 504 | Tests / 3,066 | Failures / 1,068 | Correct verdicts with wrong paths / 582 | False accepts / 161 |
|---|---:|---:|---:|---:|---:|
| Only draws with questions | 173 | 1,072 | 712 | 412 | 137 |
| All draws of any source with a question | 225 | 1,389 | 885 | 498 | 159 |
| Also inspect incomplete comparisons | 228 | 1,410 | 906 | 501 | 161 |
| Also include [disagreement across three checked readings](../next-reader/triage/README.md) | 261 | 1,611 | 987 | 528 | 161 |

The last row is a secondary union with the historical flag. It uses additional readings. An audit sample would add to the listed workload. The table measures how many failures fell in each queue, without assuming reviewers would find or fix them.

**Why include incomplete panels?** All three draws on `validation/v1_3` lacked an eligible comparison and failed all 21 tests. The source-level queue adds this passage to the 75 with a question. That puts 84.83% of failures in 45.99% of tests. The 92 other passages still contained 81 right-verdict, wrong-path cases. Of those 92, 18 had failures, and two failed every test on every draw.

On the 21 separately interpreted validation texts, the same queue covers 95.49% of tests and 95.20% of failures. It provides almost no prioritization there. Treat the overall result as a property of this particular mix of passages. Check a sample outside the queue. Neither the failure rate among flagged passages nor the fidelity of the remainder replaces the unfiltered score.

[Queue manifest](strong.queue.json) · [Counts by cohort and review status](triage.json) · [Diagnostic code](triage.py)

## Fresh extractions on 24 everyday passages

We used the same [eight articles, eight essays and eight debates](../ensemble/natural.json) in two runs. Both produced three readings at high reasoning effort, with batches of eight sources, then used the same review policy on each panel. The question cap was three, with both directions enabled. A competing graph could replace the first only if it was the sole compatible reading.

| Run | Verdict agreement | Mean full fidelity | Full passes / 163 | False accepts / 160 | Decisive / 106 | Unassessed |
|---|---:|---:|---:|---:|---:|---:|
| Historical standard draft with certainty review | 91.07% | 29.96% | 48 | 14 | 28 | 14 |
| Shared quote inventory, after review | 74.40% | 13.79% | 22 | 18 | 15 | 114 |
| Dependencies first, before review | 100% | 77.88% | 127 | 0 | 81 | 7 |
| Dependencies first, after review | 100% | 77.88% | 127 | 0 | 81 | 7 |

The original 29.96% result is a historical comparison. A later [dependencies run](../next-reader/README.md) had already reached 75.69% on these same passages across three draws at medium effort. Here the two fresh approaches differ in prompting, examples, segmentation, meaning information and the first candidate’s construction. The 64.09-point difference between their full scores cannot be attributed to one change. The incremental result of blind graph selection was **zero** in both experiments.

### What each reader saw

* **Quote inventory.** Generate an untyped list of source claims, then hide all other readers’ work and ask for readings in source order, backward from the thesis and starting from objections. No worked examples. Missing or clipped units carry into every graph. Mean claim and objection coverage was 62.52%. Only six passages produced questions, seven in total. One selection changed the first graph without changing the score. Even a best-graph oracle scored 13.79%. [Plan](prose-plan.md) · [Replies](prose.responses.json) · [Review](prose.review.json) · [Scores](prose.scores.json)
* **Dependencies first.** Run the package’s dependencies draft with six development examples and a separate certainty pass. Keep it intact. Renumber the stated inventory, hide its links, thesis marker and implicit claims, and ask for the other two structures independently. Mean claim and objection coverage reached 94.34%. Their full scores were 70.14% and 69.54%. The three-graph oracle reached 83.83%, or 137 full passes. Five passages produced eight questions. The first two votes agreed on five. Of those five passages, three remained ambiguous, one conflicted, and one selected the original graph. [Plan](strong-plan.md) · [Replies](anchor.responses.json) · [Review](anchor.review.json) · [Scores](anchor.scores.json)

The second run matched 163 verdict pairs and 130 exact paths. Of the 36 full misses, 33 differed on the path and three more failed the meaning checks alone. In `a07` the reference uses section count and width to find whether a model railway will fit. It uses count and assembly rate to estimate readiness. The reader also required the fair’s admission rule in both calculations. Withdrawing the rule leaves both readings unable to conclude that the railway qualifies, but only one preserves those intermediate calculations. [Inspect before and after](report.html#paths).

### Changing the target of an objection

Six of the eight passages with full errors differed on the scope of a reply. A rebuttal defeats a claim across routes. Undermining challenges its direct basis and allows an independent derivation. If the target has only direct support, the two roles can produce the same verdict and different explanation traces.

After seeing the errors we tested a deliberately broad edit. Change every rebuttal of a stated starting claim with no incoming step into an attack on its direct basis. The edit uses only the proposed graph. It never changes a reference. No tested endpoint changed verdict.

| Retrospective edit | Full fidelity before → after | Paths gained / lost | Full passes gained / lost |
|---|---:|---:|---:|
| New dependencies-first run, 24 passages | 77.88% → 88.19% | 21 / 0 | 17 / 0 |
| Archived checked reader, all 168 passages | 66.40% → 57.19% | 43 / 314 | 43 / 306 |

Every gain in the second row was on the overlapping 24. Every other group declined. A general rewrite would teach the package one set of reference conventions. We kept this [diagnostic](attack_probe.py) out of the reader. [All results](attack_probe.json)

## Short texts with published relation annotations

We compared intact readings produced by the existing two-pass ensemble, its draft and an independent reading. The first 94 use H as the baseline. The 114 compatible items from Part 2 and the additional 23 requiring a span merge use the corresponding Part 2 adapter. Each score below uses every passage in its group, including identical panels and those with no test. [Initial plan](plan.md) · [Last-inference question](direct-plan.md) · [Follow-up](followup-plan.md) · [Transfer plan](transfer-plan.md)

On the first 94, 61 panels were identical, nine offered no question and 24 produced 31 questions. Three of the nine lacked aligned derived targets. The [first comparison](micro.scores.json) went from 67.31% to 67.23% with three wins, 88 ties and three losses. False accepts rose from 149 to 157. The hindsight oracle reached 72.99%. Asking four additional reverse-direction questions raised the [same group](both.scores.json) to 69.44% with two wins and no losses. It kept 149 false accepts.

That improvement failed to carry over. On the [114 Part 2 passages](second.scores.json) the same bidirectional policy produced 51 questions, two wins, 104 ties and eight losses. False accepts rose from 934 to 1,008. One panel lacked aligned derived targets. Dropping the final-step field from the same votes would have scored 68.38% on the 94 and 35.84% on the 114. That is a replay of the same votes, with no new independent reading.

### A narrower change to paths

After seeing the results on the first two groups, we designed an [exploratory guard](path-plan.md). It requires a reviewed difference on the final inference in the thesis argument and equal acceptance across all common eligible root assignments for aligned derived claims. The default requires identical root sets. It allowed **zero** changes here.

The optional `shared_roots` scope allows some claims to change between basic and derived roles and reports them separately. Its guarantee covers only common starting facts. It cannot establish equivalence on the changed roles or exclude disagreements about meaning. The package keeps the baseline accessible.

| Passage group | Baseline | Bidirectional review | Shared roots | Wins / ties / losses vs baseline | 95% topic interval for gain in points |
|---|---:|---:|---:|---:|---:|
| Original 94 | 67.31% | 69.44% | 68.38% | 1 / 93 / 0 | 0.00 to 3.80 |
| Part 2 compatible 114 | 39.25% | 37.43% | 40.84% | 2 / 112 / 0 | 0.00 to 3.85 |
| Additional 23 merged passages | 47.22% | 46.65% | 47.80% | 1 / 21 / 1 | −11.30 to 13.04 |
| All 231 by passage | 51.46% | 51.37% | 52.74% | 4 / 226 / 1 | — |

Exact path rates equal full fidelity on these relation-only runs. The relaxed scope switched nine passages and raised exact graphs from 110 to 113. Pooled full passes rose from 3,919 to 4,032 of 9,410. Decisive passes rose from 1,297 to 1,345. Verdict agreement held at 80.12%, with 1,185 false accepts in 8,208 negative endpoints. On the additional 23 texts, pooled passes **fell** from 286 to 277 of 549 even as passage-weighted fidelity rose. All three topic intervals include zero. This is weak evidence for a small path benefit. [Choices](paths.json) · [Scores](paths.scores.json)

We also tried a [single local relation edit](../../docs/contrast-edit.md). A critic suggested a change and two independent readers reconstructed the disputed moves. Across 208 texts, 44 edits were confirmed, 134 went unconfirmed, 19 left the draft unchanged and 11 were invalid. Invalid calls preserved the draft. Full fidelity went from 67.31% to 56.43% and from 39.25% to 40.54%, respectively. Agreement among model critics can reinforce a shared misreading. [Responses](roles.answers.json) · [Results](roles.scores.json)

## Situational Awareness

For the nine complete essays we reused the three archived high-effort readings per essay. A comparison is one pair of readings and one aligned derived target. The search completed 1,090 comparisons. One withdrawal separated 323. Another 25 differed on an assignment without such a withdrawal. In 406 comparisons the graphs had no shared positive state, and in 336 their acceptance never differed over the common assignments.

The reviewers initially agreed on 22 of 27 questions and a third reviewer ruled on five. Of these questions 25 had definite support judgments. A definite answer may leave the reasons unassessed. Only the introduction retained a single graph, reading C. **All three candidates conflicted with at least one definite review judgment in every other essay.** Plausible causes include missing premises, incorrect grouping and inconsistent reviewer assumptions. There is no independent key for separating them.

The [review file](essays.review.json) also includes two diagnostic rows outside those totals.

* `example` isolates a mobilization argument. Two questions retained reading C, where the cluster plans must hold alongside either the budget or power premise.
* `fresh` uses an independent 37-claim inventory on the introduction. The first reviewers disagreed on all three questions. No graph matched the final judgments.

We repeated the introduction again with a [dependencies draft](intro-anchor.responses.json). It had 24 claims and 21 steps. The two challengers had 15 and 14 steps. The initial certainty response tried to assign an ambiguous degree of certainty. The validator rejected it. The agent omitted the one ambiguous annotation and the archive replays the rejection as well as the accepted response. Of 20 comparisons, 12 had a single withdrawal, three had no joint support and five had no acceptance difference. The reviewers agreed on two of three questions. After adjudication two judgments were definite. One contradicted all three graphs. [Results](intro-anchor.review.json)

### Can an edit transfer to a hidden question?

An early pilot allowed a held-out question to share an endpoint or a target with the visible feedback. We replaced that design with a [stricter retest](revision-plan.md) on eight archived conflicts and the fresh quote-inventory introduction. We hid one definite question about a distinct target per essay, chose a base using only visible feedback and asked for a local correction when needed. The editor could still see the source and the starting graph. The controls were within the same essays.

| Checks | Before | After |
|---|---:|---:|
| Visible judgments on the selected bases | 11 / 16 | 16 / 16 |
| Withheld target in each essay | 1 / 9 | 1 / 9 |
| Separate fit with all judgments disclosed | 13 / 25 | 23 / 25 |

Five cases needed editor calls in the controlled run. Four stayed unchanged. Matching the disclosed questions did not improve the withheld score. Fitting all labels shows how much the graph language can express, with no independent test of the edits. No edit was installed as the author’s argument. [Controlled results](essays.control.json) · [All-label fit](essays.fit.json) · [Redacted votes](essays.ballots.json)

## Replay

The [driver](verify.py) reconstructs plans, validates stored answers and compares regenerated artifacts byte for byte. It runs without new calls to a model or the network. Use the repository root with Python assertions enabled. The first two commands after `uv sync` need only the source tree.

```sh
uv sync --frozen
d=research/contrasts
work=.holdsup-runs/contrast-study
uv run --frozen python "$d/verify.py" prose --work "$work"
uv run --frozen python "$d/verify.py" strong --work "$work"
```

The prose replay includes both extractions, their reviews, the original v1 scores and the [offline explorer](report.html). The broad replay checks the original 504 panels, pooled votes, review queue, scores, prioritization and objection diagnostic. To rebuild just the explorer from the saved results, run `uv run --frozen python research/contrasts/report.py`. It writes `.holdsup-runs/contrast-study/report.html`.

For the segmented studies, use permitted copies of the [original release](https://github.com/peldszus/arg-microtexts/tree/6707c133de713130cabe647f2f218681d65fdc15) by [Peldszus and Stede](https://peldszus.github.io/files/eca2015-preprint.pdf) and [Part 2](https://github.com/discourse-lab/arg-microtexts-part2/tree/99b652352212d69b76200f7ad85660b5b597c42a) described by [Skeppstedt, Peldszus and Stede](https://aclanthology.org/W18-5218/). Both are distributed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The package excludes those texts, annotations and prompts. Run the first four commands below only when setting up new checkouts.

```sh
git clone https://github.com/peldszus/arg-microtexts.git "$work/arg-microtexts"
git -C "$work/arg-microtexts" checkout --detach 6707c133de713130cabe647f2f218681d65fdc15
git clone https://github.com/discourse-lab/arg-microtexts-part2.git "$work/arg-microtexts-part2"
git -C "$work/arg-microtexts-part2" checkout --detach 99b652352212d69b76200f7ad85660b5b597c42a
uv run --frozen python "$d/verify.py" microtexts --work "$work"
```

The optional essay replay requires the previous `research/sa-astra-high` study checkout with its response archive, adapters and matching `.holdsup-runs/sa-astra-high/text` snapshot. These inputs are separate from the distribution. With that checkout and no local snapshot, `uv run --frozen python research/sa-astra-high/sources.py` fetches the public text and compares it to the pinned digest. A changed page requires the original snapshot. Preserve the original if it already exists. With all prerequisites available, `verify.py all` reproduces the four groups.

```sh
uv run --frozen python "$d/verify.py" essays --work "$work"
uv run --frozen python "$d/human.py" --work "$work"
```

### Collect independent human judgments

The second command prepares nine offline forms under `$work/essays/human/forms/index.html`. They contain the full source text. Keep them private until you have decided who may see the source. No human votes have been collected. Keep two reviewers separate. Use distinct IDs and a separate folder of downloads for each, containing only their ballot JSON files. Use one ID consistently across all nine essays.

```sh
uv run --frozen python "$d/human.py" --work "$work" first-folder second-folder
```

If disagreements remain, the importer prepares `$work/essays/human/disputes/index.html` for a third reviewer. Rerun with `third-folder` as the final argument after those forms are complete. The private decision files are under `$work/essays/human/private`. The review checks the proposed interpretations on a selected set of difficult questions. To measure accuracy independently, add agreement controls and fresh articles, collect expert reference graphs including acceptable alternatives, and freeze them before scoring with the [benchmark protocol](../../docs/contrast-benchmark.md).
