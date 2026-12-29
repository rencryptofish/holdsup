# What HoldsUp 0.2 can miss

This is a historical account of the 0.2 behavior. [The 0.3 results](holdsup-03.md) revisit the same probes. Running the script now prints results for the installed package.

**The first priority is checking that the graph preserves the argument.** A reviewer can currently approve a graph whose thesis reverses the author's recommendation. All the downstream checks can then agree about that graph. Keep the grounded engine and Z3. Make the changes in meaning, evidence and assumptions visible before presenting a verdict.

[Run the probes](audit_02.py) · [Current semantics](../docs/semantics.md) · [Full forecast graph](sa-2026-12-28/graphs/README.md)

## 1. A structural match can reverse the thesis

I copied the primary readings of all three held-out fictional passages. I changed only the text of each thesis. Quoted spans, speakers, structured fields, premises, targets and objections stayed fixed.

| Passage | Reference | Changed reading |
| --- | --- | --- |
| Schedule | The series may expand. | The series may shrink. |
| Canopy | We should plant trees. | We should remove the trees. |
| Rooms | We should rent the rooms. | We should decline to rent them. |

The [grader](../src/holdsup/extraction.py#L124) returned **3/3 exact** for both sets. As a control, deleting the objection in the rooms debate reduced the score to 2/3 and flagged a changed downstream result. The grader successfully checks structure, selected meaning fields and certain grounding conflicts. It has no general equivalence test for the proposition or warrant.

The [saved comparison with expert annotations](../benchmarks/README.md#comparison-with-published-annotations) shows why testing the whole graph matters. The predicted and reference graphs agreed on the main claim in 17 of 18 passages, on the complete structure in 9 of 18, and on just 20 of 31 reference attacks. Those were supplied segments and one set of predictions. These figures and the three mutations above do not estimate future extractor accuracy.

**Change the score.** Report structural agreement and meaning agreement separately. Require either a checked interpretation or an explicit “meaning unassessed” for each decisive proposition and warrant. Keep a faithful paraphrase and a minimal meaning reversal beside each reference. A text equality test would fail the paraphrase.

## 2. Exact quotations can lose their context

The [grounding code](../src/holdsup/grounding.py#L78) found a unique span and raised no issue for every example in the first four rows.

| Source | Reading | Current result |
| --- | --- | --- |
| Visits rose by 5%. | Visits fell by 5%. | No issue |
| Demand hit 10 GW. | Demand hit 10 MW. | No issue |
| The library will open on Sundays **only if funding passes**. | The library will open on Sundays. | No issue when the quote ends before the condition |
| No workers left. | All workers left. | No issue |
| Some members did not vote. | Not all members voted. | Conflict, even though the ordinary readings agree |
| Visits rose by 5%. | Visits rose by 9%. | Correctly flagged |

In the first test, changing a claim **after** binding correctly made the receipt stale. Submitting the wrong reading at the outset with a mistaken `supports` finding produced `current`, `supported` and no warnings, even with the original “rose” sentence in the evidence quote. [Binding](../src/holdsup/provenance.py#L146) records the reviewed inputs. [Evidence selection](../src/holdsup/reviewing.py#L195) trusts the reviewer’s stance.

**Change the reading workflow.** Give each extracted span its sentence, adjacent qualification and speaker. Check who did what, direction, unit, denominator, comparison, conditions, negation scope and whether a speaker endorsed or merely reported the statement. Keep uncertain cases reviewable. For the reverse direction, account for each argument-bearing passage as represented, deliberately omitted with a reason, or unresolved. Flag unaccounted exceptions and alternative reasons first.

### What this means for Situational Awareness

The expanded [case](sa-2026-12-28/README.md) has a current receipt and zero warnings. One of 30 claims has a structured `meaning`. The 15 stated claims are all marked `no_source` in the offline report. The remaining 15 are reconstructed. None of the 15 findings sets `snapshot`. The [original case runner](../examples/situational-awareness/run.py#L114) and [extension runner](sa-2026-12-28/replay.py#L32) check anchors separately. Those checks are useful, but a reader of the bound report cannot recover their results from it.

Allow one argument to reference multiple versioned sources. Save the source identifier, revision, location and check result for each span and each evidence link. This can work without bundling entire articles. Distinguish “passage located”, “interpretation reviewed”, “evidence supports claim” and “conclusion follows under this review”.

## 3. Objections need their own justification

The library test fixes the passage, one supported observation about a full library and the review of an inference to extending Sunday hours. Each version has its own fresh receipt. Additional observations are supported when included.

| Extraction | Result |
| --- | --- |
| Omit the one-off festival that explains the crowd | Supported, no warning |
| Use the festival as a direct objection to inferring normal demand | Unsupported |
| Instead use the fact that the lobby was repainted as the direct objection | Unsupported, no review question |
| Ask whether repainting caused an unusual crowd through a separate unapproved inference | Supported, with a question about that inference |

[Direct objections](../src/holdsup/grounded.py#L95) become effective once their source claim is accepted. The truth of the repainting observation tells us little about its bearing on demand. For LLM-created attacks, require an explicit judgment about relevance and target or use the existing `via` option to identify an inference establishing the challenge. A claim by a speaker, a proposed objection, and an effective defeat should be distinguishable.

## 4. The hardest premise can disappear inside a proof

A survey finds 60% of respondents favor a project. Does a majority of all residents favor it? Both claims specify their different populations and denominators. The variables are percentages between 0 and 100.

| Treatment of the survey rate and the town rate | Local result | Thesis | Named proof inputs |
| --- | --- | --- | --- |
| Leave the rates free to differ | Counterexample | Unsupported | None |
| Put equality of the two rates into `domain` | Entailed | Supported | Survey |
| Make exactly the same equality a separate, explicitly granted premise | Entailed | Conditional | Survey and equality |

Z3 correctly proves the formulas it receives. The problem is that equating a sample and a population is the contested generalization. The [proof core](../src/holdsup/logic.py#L180) tracks named premises while the domain is fixed. The [scope checks](../src/holdsup/chains.py#L169) cover units, periods and scenarios. They do not require an explanation for equating different populations.

**Expose the assumption.** For each material domain constraint, test whether removing it admits a counterexample. Display the constraints that matter, including jointly necessary groups if there are redundant encodings. Allow reviewed definitions and mathematical invariants to remain background. Promote empirical assumptions to named, challengeable premises. The survey alone gives no reason to assume exact equality.

There is a related gap for causal reasoning. Given reversed timing, [`check_causal`](../src/holdsup/empirical.py#L106) returns `temporal_conflict`. A separate [graph evaluation](../src/holdsup/analysis.py#L216) allows a reviewer to approve “the May program caused the April increase” with three passing grades. The example deliberately supplies that mistaken judgment. A causal scheme currently adds questions. Let a step reference a dated check result, show unperformed checks, and require an explicit resolution of any conflicting result before calling the step reviewed.

## 5. Surface the checks that can eliminate every remaining route

On the expanded forecast, no single default check immediately changes the unsupported baseline. The [planner](../src/holdsup/planning.py#L183) next considers the steps directly supporting the target and the count of affected items. Several indispensable checks fall near the bottom.

| Required by both forecast routes under the 12 modeled switches | Default position among 32 checks |
| --- | ---: |
| Sustaining compute and efficiency gains | 9 |
| Tenfold research acceleration | 24 |
| Deploying productive copies | 25 |
| Generalizing the gains across fields | 28 |

The existing [robustness query](../src/holdsup/scenarios.py#L181) already identifies all four. Withholding the acceleration inference leaves **no** admissible way to support the forecast. Withholding the transfer from exam performance to expert judgment leaves the staged route available. Withholding the final step of the staged route leaves the direct route available.

Grant both routes, then withdraw the 2027 role inference. The intermediate claim `ready` loses one of its two supports. The final verdict stays conditional and the last step is still `leap`, so the planner's `distinguishes_routes` is false. The route changed upstream.

**Change the review queue.** Show immediate effects and remaining possibilities separately. For each check, ask which possible routes disappear if it fails, which other questions become unnecessary, and which routes survive. Track changes through intermediate claims. Keep feasibility and cost visible. A necessary assumption can be expensive to measure. Structural importance is independent of how likely the assumption is to be true.

## Suggested release gate

1. Separate grading of structure, meaning and source coverage. The three changed theses must fail meaning review or remain explicitly unassessed. Equivalent readings must have a path through review.
2. Require a reason for decisive objections and expose decisive background assumptions. A wrong first review must be distinguishable from a later stale edit.
3. Connect specialist checks to the inferences they assess. Show a conflict or a recorded override when they disagree.
4. Run the forecast as a planning regression. Its two alternatives, four common requirements and two hypothetical blockers should be visible before the reviewer grants anything.

## Reproduction

From the repository root, run the following offline after installing the locked dependencies.

```sh
uv run --frozen python research/audit_02.py
uv run --frozen pytest -q
```

The [probe script](audit_02.py) prints the observations as JSON and changes only in-memory copies. It uses synthetic cases, the existing benchmark fixtures and the saved 28 December 2026 review. It does not call a model, retrieve current sources or estimate the probability of the forecast. No package behavior was changed for this audit.
