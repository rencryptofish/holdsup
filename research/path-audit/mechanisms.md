# Where the original 24 lost credit

[Open the local explorer](report.html) · [Inspect all 24 cases](cases.csv) · [Machine-readable audit](results.json)

We replayed the [archived reading](../../benchmarks/fidelity.natural.json) against its [original suite](../ensemble/natural.json). The [study plan](../ensemble/patch-plan.md) used two assistant authors, each supplying four articles, four essays and four debates. Each text has one accepted graph. They are fictional passages without independent human adjudication.

## From verdicts to explanations

The scorer asks about a pair of situations. For example, what happens before and after withdrawing the commitment to hold Friday’s match? A pass requires both thesis verdicts, the exact sets of reasons for both verdicts, and agreement on the meaning of the claims and warrants the probe checks. The reasons include surviving alternatives, blocked attempts, missing inputs and answered objections in the relevant part of the graph. See [the trace](../../src/holdsup/_counterfactual.py#L136) and [the three checks](../../src/holdsup/fidelity.py#L295).

| Result on an intervention | Pairs | Equal weight per passage |
|---|---:|---:|
| Passed all checks | 48 | 29.96% |
| Verdicts and paths matched, meaning failed | 4 | 2.38% |
| Verdicts matched, paths differed | 96 | 58.73% |
| Wrong verdict at one or both endpoints | 15 | 8.93% |

The 91.07% verdict score falls to 32.34% for exact paths and to 29.96% for full fidelity. The path requirement accounts for **58.73 of the 61.11 percentage points** between the first and last figures when applied before meaning. Of the 96 path misses with both verdicts right, 20 also fail meaning. One of the 15 verdict failures also fails meaning. Changing the order of checks changes how overlap is counted.

Raw counts pool 163 interventions. The percentages take the mean of the 24 passage rates. Each passage has six or seven interventions. The 326 endpoints reuse 180 distinct evidence states. Thirteen states across ten passages yield the 15 verdict failures. Twelve of those states wrongly accept and one wrongly rejects. Reuse gives 14 false acceptances in 160 negative endpoints.

## The initial reconstruction

All 24 theses match. Each of the 168 stated claims has a unique matching source span, proposition and speaker. Eleven extra claims have no links. The scorer pairs two reconstructed claims by elimination, which does not establish that their meanings agree. In total, 166 of 170 reference claims are identical objects.

The strict comparison matches 51 of 65 inference steps and 19 of 39 objections. To check whether the reader lost the argument, we also performed a separate correspondence check. For each step, compare its conclusion, force, scheme and union of required inputs. For this check only, include the isolated claim that exactly duplicates a stated warrant and ignore the distinction between premise and backing. Each of the 65 steps then has exactly one partner. Each of the 39 objections also has exactly one partner on attacking claim and target when we set aside its scope and route. One unmatched objection in the strict comparison inherited its target step’s mismatch in b11. The other 19 differ on route or scope.

That pairing permits a diagnostic comparison of the solver’s internal labels. On **every one of the 96 path misses**, both graphs agree on every aligned claim, step and objection label and on every set of successful supporting steps at both endpoints. In 27 pairs the recorded direct grounds differ. In the other 69 all of those observables agree. The exact reasons can still differ because they record which inputs are required and what kind of objection was made. These observations do not establish equivalence on other evidence states.

## Four changes explain the strict path errors

We inspected the answers first. We then replayed all 16 combinations of four uniform edits to the draft graphs. The [edits](path_inputs.py) take only a draft and its source. Each runs wherever eligible, without consulting the passage ID, labels, states or scores. Their design is retrospective. No change was made to a reference, the solver, the scorer or any stored prediction.

* **R · Rule input.** A stated warrant exactly duplicates a single quoted claim, including its proposition. The quotation has one location and the claim is otherwise isolated. Make that claim a required premise and remove the duplicate warrant fields. Its source text stays in the graph.
* **V · Objection route.** Remove the requirement to use a particular derivation of the attacking claim when that claim has just one incoming step. Retain the derivation itself.
* **L · Scope of challenge.** Change a rebuttal of a non-thesis claim with no incoming support step to a challenge to its direct evidence.
* **B · Assumption role.** Move a reconstructed backing claim into the premises. Both roles require the claim for the step to succeed.

For each failure we looked for all inclusion-minimal sets of changes that recovered the verdicts and both exact traces. Each had one such set. Every superset worked for that intervention on this collection. This prevents giving all of an interaction’s credit to whichever change ran last.

| Minimal set | Both verdicts right, path wrong | Wrong verdict | Also fail meaning across both columns |
|---|---:|---:|---:|
| R | 30 | 10 | 0 |
| R + L | 11 | 1 | 0 |
| R + L + B | 7 | 1 | 8 |
| R + B | 6 | 0 | 6 |
| R + V | 3 | 3 | 0 |
| V | 27 | 0 | 7 |
| L | 7 | 0 | 0 |
| V + L | 5 | 0 | 0 |
| **Total** | **96** | **15** | **21** |

**57 of 96** require the rule change, including 27 that need another change as well. The remaining 39 split into 27 route-only, seven scope-only and five requiring both. Treating all misses in the 11 rule-bearing passages as rule errors would count 59. The factorial replay distinguishes those two extra cases.

| Replay | Verdict pairs | Exact paths | Full passes | Macro fidelity | Decisive passes / 106 | False acceptances / 160 |
|---|---:|---:|---:|---:|---:|---:|
| Original | 148 | 52 | 48 | 29.96% | 28 | 14 |
| R | 163 | 92 | 88 | 53.77% | 54 | 0 |
| V | 148 | 79 | 68 | 42.76% | 43 | 14 |
| L | 148 | 59 | 55 | 34.33% | 34 | 14 |
| B | 148 | 52 | 48 | 29.96% | 28 | 14 |
| R + V | 163 | 125 | 114 | 70.14% | 72 | 0 |
| R + V + L | 163 | 149 | 138 | 84.62% | 89 | 0 |
| R + V + L + B | 163 | 163 | 138 | 84.62% | 89 | 0 |

The last row shows what explains the inspected paths. **84.62% is a retrospective diagnostic.** It cannot be used as a new benchmark result.

### A rule can disappear inside a correct quote

The [draft instructions](../../src/holdsup/passage_reader.py#L25) ask for explicit rules as stated warrants. In the [model](../../src/holdsup/models.py#L214) only premise IDs and backing IDs are required inputs. The [benchmark grants the defeasible steps](../../src/holdsup/fidelity.py#L258) during each evaluation, so a warrant alone does not depend on granting its quoted claim.

In b03 the draft effectively says that the lights passed, therefore play on Friday. It quotes the organizers’ promise separately. Withdrawing the promise still leaves a successful inference. The reference requires the promise and the passed test together. The same passage contains the opposite failure. A sinkhole prompts postponement even after withdrawing the league’s safety rule. Restoring that rule as a required input removes an unjustified objection. The single representational issue can lead to both over-acceptance and over-rejection.

All 13 duplicate rules in the 11 passages behave this way. In a11 all supplied situations grant the rule, so its omission affects paths alone. Two controls isolate the mechanism. Dropping the warrant without linking the rule changes no passes or paths. Linking it while retaining the duplicate warrant fixes every verdict and raises paths to 92, but passes stay at 48. Once a step aligns, v1 also checks the extra warrant against a reference that has none. Meaning-compatible pairs fall from 138 to 82. Choosing a single intended role matters.

### A correct explanation can contain more information

In a08 the brother infers the bird was green from a receipt for enamel. The heading says the purchase was for garden chairs. Both graphs target the inference from the receipt. The draft also ties the objection to that particular inference. The reference lets the claim that the bird was green count however established. At the heading state the draft traces the defense against the brother’s argument. The direct objection in the reference is inactive and its source claim is unchallenged, so the [trace skips it](../../src/holdsup/_counterfactual.py#L188). The result is zero of six exact path pairs despite six correct verdict pairs.

Of the 27 route-only misses, 22 differ only in the literal route marker on the objection. The other five involve the richer defense trace above. This is a reason to design evidence states that distinguish the intended dependence before labeling it.

### Why a universal rewrite fails

| Same edit everywhere | New 24 | Fresh reading of 18 | Earlier reading of same 18 | Other 30 |
|---|---:|---:|---:|---:|
| Original | 29.96% | 57.80% | 62.04% | 63.33% |
| Require duplicate rules | 53.77% | 42.99% | 62.04% | 63.33% |
| All four changes | 84.62% | 37.78% | 52.59% | 53.33% |

All three matching rules in the fresh 18 are explicitly represented as warrants in their references. There is no separate reference claim to grant. Requiring a new input makes those arguments fail. In the older reading of those texts and in the 30 development drafts, no quoted warrant has the eligible isolated duplicate claim. The rule edit does nothing there.

All 22 challenges to basic claims in the new 24 are labeled as attacks on evidence. All 15 analogous challenges in the earlier 18 reference graphs are rebuttals. The 30 have three of each. Both writers of the 24 left every derived attack independent of its route. The one derived attack in the earlier 18 requires a route. The sources and authors also differ, so this comparison cannot isolate the effect of author habits.

## How far does the agreement extend?

[Behavior checks](behavior.py) enumerate three possible statuses for every reference claim other than the thesis. An input is withdrawn, granted or contradicted. Corresponding IDs get the same status in both graphs. The 11 isolated extras are never granted. This gives 30,132 assignments across 24 graphs. Each assignment uses the benchmark’s independent three-valued equations. For the 180 authored situations we also checked the production analyzer on both graphs, including all labels, direct bases and supporting steps. There were no solver disagreements. The two original graphs disagree on the thesis in 5,047 of the expanded assignments. The counts below compare each change with its unchanged draft only where that change applies.

| Change | Authored situations with changed verdict | Expanded assignments with changed verdict | Other effects in expanded assignments |
|---|---:|---:|---|
| Rule input | 13 / 82 | 1,702 / 17,739 | No change when all those rules are already granted |
| Objection route | 0 / 68 | 3,585 / 14,823 | No change without granting an attacking claim directly |
| Scope of challenge | 0 / 62 | 0 / 10,692 | Direct basis differs in 1,179 assignments |
| Assumption role | 0 / 16 | 0 / 4,374 | All measured outcomes and supports agree |

For the bird example, separately grant that the bird was green, the blue fleck exists and the restorer made a promise. Withhold the receipt. The route-specific objection fails, so the draft still accepts the restoration decision. With an open objection, the independently granted historical color now blocks it. This is a concrete counterexample to treating those graphs as interchangeable. The direct basis distinction is also real. If a claim has no other support, defeating the claim or removing its only basis often has the same visible effect. A second independent source can separate them.

These are finite stress checks, with fixed graphs and the v1 evidence policy. They weight large graphs much more heavily and include unlikely combinations. They do not estimate real-world error probabilities. Only a02 and b01 among the passages with path errors agree with the reference on the thesis in every enumerated assignment.

## The 25 remaining meaning checks

| Passage | Pairs | Meaning difference |
|---|---:|---|
| a04 | 5 | The reader marked “could therefore explain” as possible. The reference retained the quote with no structured qualifier. |
| b05 | 6 | The reader preserved “I suspect” but supplied no plausible tag. The [certainty cue list](../../src/holdsup/passage_patch.py#L24) omits that expression. Four pairs fail on this alone. |
| a11 | 7 | The implied membership claim uses a first-person pronoun in one version and “the writer” in the other. The scorer leaves the wording unassessed. |
| b07 | 7 | The reference assumes only Nell and Kit are contenders. The draft allows others with fewer minutes than Nell. A third keeper with 460 minutes distinguishes the readings. This also remains unassessed. |

Unassessed wording does not authorize automatic acceptance. The b07 example shows why a good explanation can require a weaker assumption than the one specified in a reference.

## Identifier checks

In [the identifier audit](invariance.py), fresh IDs and reverse insertion order leave every trial flag unchanged on this collection. Renaming the references the same way still gives full credit. Two narrower v1 issues are worth addressing in a separately versioned scorer.

1. Reusing corresponding reference step IDs in the drafts leaves verdicts, paths and passes unchanged, yet shifts 56 probes from meaning agreement to unassessed. The [same-ID fallback](../../src/holdsup/extraction.py#L235) can pair warrants for comparison even when their steps have different input shapes. [Path alignment](../../src/holdsup/extraction.py#L450) rejects such step matches. The headline is stable here, the diagnostic breakdown is sensitive to naming.
2. Two parallel steps can have identical premises and conclusions with an objection to only one step. In the supplied minimal example, renaming the two steps preserves the verdict and flips full credit from one to zero. Greedy pairing matches the names in the opposite order. No step shapes repeat within a passage in the 24. A future alignment test should consider incident objections when breaking ties.

Neither issue warrants altering the original v1 results. The [saved audit](results.json) includes the mismatched traces and ID test counts.
