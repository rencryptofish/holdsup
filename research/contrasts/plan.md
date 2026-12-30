# Can a targeted question recover the right reasoning path?

Protocol set before generating new ballots or scoring the method. This is an exploratory replay on known data. The graph proposals and the primary baseline already exist. No new human judgments are available for the questions.

## Primary comparison

Use all 94 English test items from the original [Arg-Microtexts](https://github.com/peldszus/arg-microtexts/tree/6707c133de713130cabe647f2f218681d65fdc15) release at the pinned revision in [the existing adapter](../../benchmarks/fidelity_microtexts.py). Peldszus and Stede supplied the segmentation and expert relations. Keep the source texts and reference annotations outside this repository. These texts have previously been used to develop the ensemble. The word “held_out” here refers to the historical split only.

1. The unchanged starting graph is the two-pass [ensemble](../../benchmarks/microtexts.ensemble.json). Candidate alternatives are the [old draft](../../benchmarks/microtexts.held-out.json) and the independent reading from [replication](../ensemble/replication-predictions.json) at answers.old.independent. Deduplicate graphs by thesis and normalized moves in that order. No reference graph enters proposal generation, question selection or review.
2. Construct questions using the English segments as shared text. Run the public contrast solver and planner on the distinct graphs. Use at most three questions per passage in one batch. Only grant shared, grounded basic premises. Any question requiring the model to supply extra facts is eligible for a missing or ambiguous answer.
3. Request two independent source-only readings of each packet from GPT-6.3 Astra at high reasoning effort. Use a fresh blind third reading for conflicts. Preserve full reasons where supplied. These are judgments by the same model family, with potentially correlated errors. Save de-identified choices and prompt/packet digests for replay without redistributing passages.
4. Switch only on a unique selection by the public review procedure. Retain the starting graph on a tie, ambiguity, no question, conflict, incomplete search or failure. Preserve unresolved cases in the review record. No mixing parts of graphs or choosing which passages to score.
5. Freeze the choices, then run the original fidelity v1 evaluator on the identical 94 items, using the original abstract unit encoding and all 2,708 interventions derived from expert relations. Report macro paired fidelity as the primary outcome, its change in percentage points, wins/ties/losses, verdict agreement, exact graphs, false support and question coverage. Also report the best possible choice among these whole candidates retrospectively to distinguish limited alternatives from poor selection. This upper bound uses answers and is unavailable at inference time.

## Long essays

Separately replay all three archived GPT-6.3 Astra high readings of each of the nine [Situational Awareness](https://situational-awareness.ai/) essays. Report alignment, solver outcomes, partial work and the fraction of questions resolved. Inspect up to three prioritized questions per essay in one batch using the same blind procedure, plus the introductory mobilization example if it is absent. Judge the example separately if added. Do not treat model agreement or selection as fidelity, human annotation or verification of the author's real-world claims.

## Other checks

Test fresh common-inventory extraction independently of the archived panels, exercise the adaptive multi-round workflow and verify selected witnesses against grounded replay. Disclose any additional exploratory comparisons separately. Keep the existing extractor and benchmark defaults unchanged. A negative result is grounds to withhold automatic rollout.
