# What should HoldsUp check next?

**Implementation update for [HoldsUp 0.2](../README.md).** The observations below describe the earlier 0.1 behavior. The [query guide](../docs/queries.md) documents the implemented interfaces. The [case runner](../examples/situational-awareness/README.md#review-queries-in-holdsup-02) exercises them on the essay series. The [extraction benchmark](../benchmarks/README.md) separates constructed contrast cases from a comparison with published expert annotations.

| Release check | Executable examples |
| --- | --- |
| Review revisions, grounding, precision and proof handoffs | [Trust tests](../tests/test_trust.py) |
| Author, external and repaired views, cutoffs and challenges | [Disagreement tests](../tests/test_disagreement.py) |
| Replay, attack cycles, constraints and joint withdrawals | [Scenario tests](../tests/test_scenarios.py) |
| Dependence bounds, dated scoring and decision value | [Uncertainty tests](../tests/test_uncertainty.py) |
| Alternative readings, grouping and downstream changes | [Extraction tests](../tests/test_extraction.py) |

The original proposal follows. Its experiments use copies of the inputs. Proposed interfaces are sketches.

**Recommendation.** Keep the grounded solver and Z3. Start by making it hard to prove the wrong proposition. Then make HoldsUp identify exactly where reasonable readings, assumptions or evidence policies would change the answer. Only introduce probabilities for questions that have a defined sample space and a defensible source of estimates.

Run the [probes](limits.py) from the repository root. They use the existing dependencies and leave the case files unchanged.

```sh
uv run python research/limits.py
```

## 1. Bind a review to the meaning it checked

**Observed.** I changed the intermediate power claim from 87.6 TWh to 876 TWh. The ID and quoted text stayed the same. The old review still reported `supported` with no warning. In a separate experiment I left the prose alone and changed only the next step's translation to 876 TWh. Both local proofs were `entailed`. Making the two formulas refer to the same annual consumption revealed an inconsistency.

The [reference validator](../src/holdsup/models.py) checks the existence of IDs and coverage of premises. [Each formal check](../src/holdsup/logic.py) has its own symbol table. A locally valid proof can therefore be attached to the wrong sentence or consume an incompatible result.

**Build first**

- Keep a stable ID for editing and an immutable revision for reasoning. Record exactly which claim revisions, warrant, translation, source snapshot and review policy each finding depends on. When one changes, mark affected conclusions stale and retain independent routes. A legacy unbound review should be visibly unbound. Never silently bless an old review by computing a revision from today's text.
- Store a typed proposition alongside the original sentence. Start with subject, relation, value or interval, units, denominator, population, reference period, polarity, modality and attribution. Use only the fields required by its kind. Mark unresolved fields explicitly. A quotation match establishes location. It gives no guarantee about the normalized meaning.
- Give each reusable quantity a scoped identity. In this case the upstream energy output and the downstream comparison must share one annual-consumption variable. A binding from a formula to a claim should specify units, time and scenario. Require an explicit conversion where these differ.
- Before endorsing a formal chain, check joint consistency within each compatible proof path. Keep hypothetical scenarios, rival speakers and competing readings separate. Combining all statements in a debate into one conjunction would turn ordinary disagreement into inconsistency.

The provenance relationships in [W3C PROV-O](https://www.w3.org/TR/prov-o/) and the [Web Annotation text selectors](https://www.w3.org/TR/annotation-model/#text-quote-selector) provide useful conventions. A simple typed JSON representation is sufficient here.

**Acceptance test.** A changed quantity, deadline or negation must invalidate dependent reviews. A whitespace correction should preserve a reviewed value when the original span can be reliably re-anchored. A wrong meaning on the very first extraction must still be caught by separate grounding checks.

## 2. Answer the question the author actually asked

The [essay's range](https://situational-awareness.ai/from-gpt-4-to-agi/#next-four) admits physical gains of 2–3 and algorithmic gains of 1–3 orders of magnitude. Under the additive model, I queried the proposition and its negation.

| Threshold for the sum | Existing forward check | Result of testing both sides |
| --- | --- | --- |
| At least 3 | Entailed | Required by the ranges |
| At least 5 | Counterexample | Possible either way. 2 + 1 misses, 3 + 2 meets. |
| At least 7 | Counterexample | Ruled out by the ranges |

Let `P` stand for the domain plus premises. Check `P` for consistency, then `P ∧ C` and `P ∧ ¬C` for feasibility. Return witnesses for the feasible sides. Preserve timeouts as unknown and flag conclusions already settled by the domain alone. A best guess asks about central tendency. A single feasible counterexample cannot refute it.

A more useful numerical result is the boundary. For a gain of five orders, efficiency must add at least `5 − hardware`. At a hardware gain of two orders, efficiency must reach the top of its range. At three, it need only reach two. Ask for the measurement that locates the forecast relative to this boundary.

**Preserve precision.** A 10 GW load running for a standard year uses 87.6 TWh. At the reviewer's 90% threshold both 92 and [92.3 TWh](https://www.energy.gov/sites/prod/files/2016/09/f33/WA_Energy%20Sector%20Risk%20Profile.pdf) support the Washington comparison. At a hypothetical 95% threshold, 87.6 exceeds 87.4 but falls short of 87.685. Keep the source precision and expose when a result depends on rounding. Do not silently assign a tolerance to “about.”

### Choose a check by the kind of claim

| Claim form | A useful output |
| --- | --- |
| “The source says X” | Exact span, speaker and attribution, separate from evidence for X itself. |
| “A implies B” | Proof or countermodel under the specified scope. Test for restatements and irrelevant premises. |
| “A makes B more likely” | Baseline, comparison group, strength of update and dependence on shared evidence. |
| “A caused B” | Alternative explanations, comparison or intervention, temporal order and identifying assumptions. If data and a causal model are supplied, an adapter can follow [DoWhy's identification and estimation workflow](https://www.pywhy.org/dowhy/main/getting_started/index.html). |
| “B by 2027” | Operational event definition, deadline, observation protocol, evidence cutoff and resolution source. Preserve “possible,” “plausible,” “likely” and “certain” as distinct. |
| “We should do A” | Goals, affected parties, feasible alternatives, value judgments and thresholds where the preferred action changes. |

A recommendation to prepare can hold even when a forecast is unlikely. A forecast can be likely and still fail to justify a particular intervention. Make the value premises inspectable.

## 3. Separate an author's case from the reviewer's additions

Return three related results for the same target.

1. **As argued.** Do the author's reasons support the stated strength of the conclusion?
2. **With external evidence.** Is there independent support for the conclusion, including evidence unavailable when the piece was written?
3. **With an explicit repair.** Which added premise or narrower conclusion makes the argument work? Show the exact edit and its cost in scope.

In the [library example](../src/holdsup/data/library.json), external attendance records could establish an increase in total visits. The Sunday-only inference would still fail. The current report contains the supporting pieces. A reader should not have to reconstruct this distinction from a single headline and multiple local statuses.

For an LLM, ask for the strongest faithful reading and at least one materially different reading **only where the text is ambiguous**. Keep candidate reconstructions separate. Two mutually exclusive interpretations are not two independent supporting arguments. Compare replies on the same target and identify the smallest interpretive difference that flips the result. Never infer an author's confidence from how often an LLM sampled a reading.

Use contrast tests. Change “some” to “all,” “may” to “will,” a speaker to a quoted opponent, or Sunday visits to weekly visits. A translation that verifies every stronger variant deserves review. These tests complement the current proof-core warnings. [GUARD](https://arxiv.org/abs/2609.16991) is a related research preprint on testing whether an inferred warrant still depends on the original premise and selects the intended conclusion.

## 4. Make uncertainty visible before giving it a number

The [current assumption search](../src/holdsup/analysis.py) finds minimal grants with the other optional switches left off. A different question asks which choices guarantee support **however the remaining switches are set**. I enumerated all 256 combinations again and minimized the partial assignments that answer the second question.

| Target | Required grants | Objections that must stay inactive |
| --- | --- | --- |
| Researcher role by 2027 | `sustain`, `transfer`, `autonomy` | `data_wall` |
| Superintelligence by decade's end | The same three plus `deploy`, `compress`, `leap` | `data_wall` and `serial_limit` |

These conditions are exact for the eight switches in this reconstruction, with other review decisions fixed. An inactive objection means the scenario did not grant it. That is weaker than establishing that the objection is false.

Report what holds in **every**, **some**, or **no** allowed completion, alongside examples of opposite outcomes. Keep “out” and “undecided” distinct. An empty set of allowed completions is an inconsistent specification. A partial search needs a coverage flag. This approach follows the distinction between possible and necessary acceptance in [incomplete argumentation frameworks](https://www.ijcai.org/proceedings/2024/372). [Dependencies between uncertain arguments](https://www.ijcai.org/proceedings/2021/27) matter when some combinations are impossible.

**Counts depend on the unit of analysis.** The default search needs six grants for the end-of-decade forecast. Allowing a direct grant of the intermediate claim `fast` gives the pair `fast + leap`. Both answers are correct for their candidate sets. Expose the candidate policy and distinguish a newly supplied conclusion from a justified inference. Track a shared disputed assumption once across every place it is used. Do not use the count as a score for argument quality.

## 5. Model evidence and disagreement explicitly

The current policy gives any negative evidence finding a veto over the whole claim. Repeated origins produce warnings within a claim. Those are explicit, conservative defaults. They cannot distinguish a misquoted statistic, an outdated measurement, a replication failure and evidence against the entire conclusion.

- Represent a finding as a link from an observation to a specific claim revision. Record source, study or dataset family, collection period, availability date, scope, evaluator, stance and rationale. Let a challenge target that link. A weak citation can fail while other evidence survives.
- Keep positive and negative records independently visible. Offer a conservative policy, a source-priority policy with explicit reasons and a comparison across defensible policies. Show when the policy chooses the winner. Never resolve a dispute simply by counting repeated articles.
- Allow objections themselves to be contested. In the current graph, accepting the source of an objection activates its edge. If the relevance of the attack is disputed, require a separate reviewed inference to the defeater. The same applies to a contestable warrant buried in free text.
- Support `as_of` and withdrawal of a whole evidence family across claims. Apply the cutoff to statements, checks, reviewer-added alternatives and eligible grants. Separate publication time, event time and review time.

**Observed.** The [METR evaluation](https://metr.org/blog/2026-11-20-q4-2026-capability-update/) supplies both the favorable coding finding and the judgment limitation in the case. Withdrawing only the limitation lets an intentionally generous reviewer-added shortcut through. Withdrawing both findings but keeping the shortcut makes the now-unverified later coding result available as a hypothetical grant. For a historical view, remove the whole later probe. The [case runner](../examples/situational-awareness/run.py) already does this by hand. The package can make this a first-class operation.

## 6. Add probability bounds with a declared interpretation

Separate three uncertainties. Did we faithfully reconstruct the passage? How often does the argument survive across a specified distribution of reviews? How likely is a real event by a deadline? An answer to one cannot stand in for either of the others. [Hunter et al.](https://www.mthimm.de/pub/2021/Hunter_2021b.pdf#page=36) survey different meanings of probability in argumentation.

I used a toy population of reviews where each of the six positive switches is granted in 80% of cases. Both objections stay inactive throughout. There is no empirical basis for these numbers. The experiment isolates what dependence changes.

| Support event | With independent grants | Allowing any dependence consistent with those marginals |
| --- | ---: | ---: |
| Three required grants for the 2027 case | 51.2% | 40–80% |
| Six required grants for the later case | 26.2144% | 0–80% |

The [probe](limits.py) assigns one nonnegative mass to each of 64 grant combinations. It requires the masses to sum to one and the total mass for each grant to equal 0.8. Z3 minimizes and maximizes the total mass of combinations that HoldsUp accepts. For the first row, the three 20% failure groups can overlap completely or be disjoint. For the second, the failures can cover the entire population. This is an application of [probabilistic entailment](https://ijcai.org/proceedings/1995/239).

Start with explicit constraints, including shared causes or paired outcomes where justified. If the constraints are incompatible, return the conflicting assumptions. If the bounds are wide, show which dependency or missing measurement would narrow them. Reserve point estimates for an explicit model with an observable target. Evaluate dated event forecasts prospectively with calibration plots, a baseline and a [proper scoring rule](https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf) such as Brier score. Never convert the percentage of arbitrary switch combinations into a probability of AGI.

## 7. Tell the reviewer what to check next

The [question generator](../src/holdsup/analysis.py) currently leads with the IDs in minimal grant sets. That favors items on a path to acceptance. A reviewer also needs the fastest credible way to challenge the conclusion.

1. With no probability estimates, show shared dependencies, live objections and minimal sets of withdrawals that jointly remove every surviving route. Show a supporting scenario and the closest opposing scenario under explicit edit costs. If two independent routes survive, a single withdrawal may look harmless even though losing both is decisive.
2. For each potential check, show which branches change if the answer is favorable, unfavorable or unresolved. Distinguish measurements from value choices. Prioritize questions that discriminate between competing explanations. Include cost and whether the check is feasible.
3. When actions, payoffs, response probabilities and test reliability are specified, rank tests by expected improvement in the best decision after observing the result, minus test cost. [Value of information](https://www.nationalacademies.org/read/12568/chapter/7) is useful here. Without those inputs, show structural impact instead of inventing an expected value.

In the AI case, a concrete question is how much of a fixed program's critical path remains sequential and unimproved when researcher copies are added. A measured lower bound over 10% would defeat the one-year compression in that model even with a perfect labor supply. A result below 10% clears one objection. It does not prove the speedup. If agents can redesign the work, test that as a different mechanism.

## 8. Scale the query engine without changing its meaning

A tiny example with eleven unverified premises jointly required by a granted step hits the current ten-candidate limit. Yet the only route is visible immediately. Increasing the cap would still leave exponential cases.

- Slice the graph to the target and its defenses. Propagate fixed gates, share subgraphs and cache reused evaluations. First answer one decision query, such as whether any completion works, or whether a counterexample exists.
- For acyclic dependencies, compile the shared Boolean conditions for acceptance and defeat. Ask Z3 for a minimum-cost change, or use a decision diagram for repeated queries when compact. Keep costs explicit. A minimum-cost answer need not be the smallest set of IDs.
- For attack cycles, preserve the grounded least fixed point. One reference encoding starts forced-out nodes as out and everyone else undecided. At each round, a node enters if enabled and all attackers were out, and goes out if disabled or an attacker was in. Stop once stable, bounded by the number of nodes. Avoid arbitrary Boolean fixed points that choose a winner in a mutual attack. Use this reference to test any optimized encoding.
- Enumerate additional explanations on demand. Report bounds, time spent and completeness. A family of independent pairs of alternatives can have exponentially many minimal explanations. No language change removes that output cost.

## Delivery order and quality gates

| Release goal | Smallest useful interface | Regression check |
| --- | --- | --- |
| Trust the review | Revision-bound evidence and formulas, shared quantities, two-sided feasibility | Reject stale reviews and incompatible handoffs. Distinguish feasible from impossible thresholds. |
| Explain disagreement | Source, external and repaired views, evidence cutoffs, mandatory grants and blockers | Removing a study affects all dependent uses. A historical run never proposes a future observation. Every displayed scenario can be replayed. |
| Find decisive checks | Minimal withdrawals, robust support queries, witness pairs and bounded search | Match brute force on small graphs, including all 256 case scenarios and attack cycles. Answer the 11-input conjunction without enumerating the power set. |
| Quantify justified uncertainty | Optional constraints over scenarios and a separate resolved-event forecast interface | Recover the exact toy bounds. Flag incompatible inputs. Compare forecasts with a preregistered baseline on held-out dates. |

For the extraction layer, build a small, adjudicated set of articles, essays and debates with alternate readings. Split by source and topic and keep dates intact. Track unsupported upgrades in modality, scope and attribution, missed objections, incorrect grouping of linked premises, and whether a changed input flips the right downstream claims. Test against experts on the same passage. The existing solver tests are valuable, but cannot measure whether the graph represents what the author argued.

I would keep the Python API and the current grounded engine as a reference implementation. Add each new analysis behind an explicit query with a typed result and a replayable witness. A caller asking about arithmetic should never have to supply a probability distribution or a decision model.
