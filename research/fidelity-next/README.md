# Improving HoldsUp’s counterfactual fidelity

**Implementation update for 0.5** · [Measured reader results](RESULTS.md) · [Library and CLI](../../docs/reader.md) · [Independent review procedure](study.md)

The research plan below predates the implementation. The [new results](RESULTS.md) include failures, the locked Part 2 comparison, authored contrasts, source-level coverage and the cost of review. The first reader and proposed edits remain separate by default.

**First test whether a second reader can identify what each reason or objection is aimed at.** Give that reader the whole passage, the proposed thesis and the premise groups. Have it distinguish support for a claim, disagreement with a claim and a challenge to an inference. Compare it with a generic reread and a reader allowed to change only the relation type. The [pilot instructions](pilot.md) specify inputs, prompts, controls and stopping rules.

The [published result](../../benchmarks/fidelity_microtexts.results.json) remains **56.99%**. The tables on this page diagnose one archived extraction. New model submissions have their own [results file](reader-results.json). The [scorer](../../src/holdsup/fidelity.py) and its answers are unchanged.

| Research question | Work completed | Next decision |
| --- | --- | --- |
| [What did the reader misunderstand?](parsing.md) | Compared individual moves and whole readings with expert relations | Test joint choice of target and relation before adding a more complex decoder |
| [Which move deserves review?](review.md) | Ran two automatic selection rules and four simulated review policies | Use reader disagreement as well as explanatory impact. Test against random review |
| [How would we know the gain is real?](evaluation.md) | Checked grading edge cases and verified a second corpus | Test the frozen winner on new relation inputs, then on unpublished prose |
| [What can one edit fix?](retrospective.json) | Replayed 4,632 distinct edits across 94 arguments | Measure proposal quality and selection quality separately |

## Where the score went

The [v1 metric](../../docs/fidelity.md) gives a passage its fraction of successful interventions, then averages across passages. A success needs the right units and thesis, both verdicts and both reasoning paths. These are **relations between supplied segments**. The extractor here was one assistant reading short arguments. HoldsUp evaluates the resulting graph. A solver upgrade has no demonstrated benefit on this failure mode. Reference graphs replayed at 100%, a consistency check under the specified reasoning policy.

On the original 94 arguments, both verdicts agreed **81.33%** of the time by argument. The full score was 24.35 percentage points lower. Of 2,708 individual interventions, 1,499 passed and 731 more got the verdicts right while missing a path. Among 950 changes in acceptance, the reading explained 523 correctly. It falsely accepted 215 of 2,644 negative endpoints. No cases were missing. Pooled counts give more influence to arguments with many interventions.

| First difference or remaining differences | Arguments | Mean fidelity within group | Points lost across all 94 |
| --- | ---: | ---: | ---: |
| Different thesis | 1 | 0.00% | 1.06 |
| Same thesis, different premise groups | 12 | 1.65% | 12.55 |
| Same groups, different targets only | 11 | 9.87% | 10.55 |
| Same groups, different types only | 4 | 31.28% | 2.92 |
| Same groups, both targets and types differ | 16 | 6.46% | 15.92 |
| Exact graph | 50 | 100.00% | 0.00 |

These rows partition the [94 readings](retrospective.json). Group differences can mask other mistakes. Type and target can differ on separate moves. For an undercut, the target is the inference from an entire group. A comparison with a claim target counts as a type difference alone if the claim belongs to that group.

**27 arguments with the right thesis and groups but a different target account for 26.47 of the 43.01 lost points.** That locates the problem. It does not say how many points a new prompt will recover. The 47 passages with an expert undercut averaged 44.14%, compared with 69.84% on the other 47. Difficulty, length and other properties can differ between these sets.

## What one edit can change

The [diagnostic](diagnose.py) generated alternatives from the submitted graph and unit IDs. It held the thesis fixed, rejected invalid graphs, collapsed equivalent undercut spellings and scored every alternative against the original tests. An **oracle** then used the answers to keep the original or choose the best permitted edit per document. The numbers below are ceilings for these particular menus. They are unavailable to a real extractor.

| Allowed change per passage | Alternatives | Arguments improved by oracle | Oracle fidelity | Gain in points |
| --- | ---: | ---: | ---: | ---: |
| Change type at the same written destination | 511 | 17 | 62.55% | +5.56 |
| Change destination, retain type | 1,058 | 25 | 69.60% | +12.61 |
| Change one support target to another support target | 734 | 18 | 67.59% | +10.60 |
| Change one link’s type, destination or both | 3,663 | 33 | 81.24% | +24.25 |
| Split or merge a group | 969 | 21 | 66.51% | +9.52 |
| Either one link edit or one group edit | 4,632 | 40 | 89.64% | +32.65 |

Menus overlap. Never add their gains. A split gives both parts the original outgoing link. A merge inherits either input’s link, so it can also redirect a reason. Incoming pointers stay on their written unit. Restricting group changes to splits and same-link merges gives +5.43 points. The broad menu brought **33 of 44 imperfect graphs** to full credit, all 33 exactly matching the expert graph. Seven could improve partially and four could not improve this way. On the [18 development readings](development.json), the same broad menu reached only 72.32% from 53.41%, with three perfect repairs. The opportunity varies substantially between samples.

Three results shape the plan.

1. **Keep the original available.** Only 203 edits improved fidelity, 3,356 hurt and 1,073 tied. Forcing one uniformly random edit per passage would average 9.24% fidelity. Even requiring every previously passed probe to survive and every previously correct negative state to stay negative left an oracle ceiling of 89.58%. Only an evaluator can enforce those conditions.
2. **Measure which good candidates are offered.** In 23 arguments exactly one edit helped. With the original plus three uniformly sampled alternatives per argument, even perfect selection would gain only 3.89 points on average. With five, the gain is 6.00 points. These are exact expectations over sampling without replacement. Compute the best available result for a text-generated shortlist on development data after freezing the real selections.
3. **Spend review effort selectively.** Given perfect answers, a random ten of 94 passages would yield an expected +3.47 points. Perfect identification of the ten most valuable passages and the best edits would give +10.64. The [actual development simulation](review.md) found that choosing by impact alone was fragile. A single example explained its advantage over random review.

## Research sequence

| Order | Experiment and budget | Continue when |
| --- | --- | --- |
| 1 | [Target and type](pilot.md). Up to 72 calls for 18 texts across four arms, sharing one first pass | Free targeting beats both the generic and fixed-target reviews on macro fidelity, improves exact attack F1 over fixed targeting and preserves the guardrails |
| 2 | [Grouping and joint decoding](parsing.md). Up to 36 more calls on the same texts | Grouping improves independently tested contrasts. Joint selection beats a simpler valid choice on identical candidates |
| 3 | [Selective review](review.md). Three independent readings and at most one question, with matched controls | Reader disagreement times impact beats random and disagreement alone at equal cost. Account separately for humans |
| 4 | [Transfer](evaluation.md). Compare one frozen challenger with a fresh baseline on 114 public arguments from 34 topics | A paired gain survives a topic-level analysis and safety checks. Treat this as exploratory |
| 5 | [Raw passages](evaluation.md#3-confirm-on-unseen-prose). Pilot 30 unseen sources, then size a separate confirmation set | A paired 95% interval excludes zero on the positive side, the observed gain clears the proposed five-point adoption threshold and coverage and safety hold |

The five-point threshold is a proposed practical target for adoption. The two-point threshold for review is a proposed incremental benefit over an equal-cost selector. Across all arms, track decisive recall, false support including unanswered negatives, unassessed probes, invalid graphs, correct links broken and inference cost. Require no deterioration in decisive recall, false support, negative coverage or unassessed rate relative to the predeclared control. [The evaluation note](evaluation.md) defines independent source review and measurement uncertainty.

**Where to put the work.** Start outside the core solver with an optional extractor-side review step. Preserve the original reading, proposed change, quoted cue and chosen graph. Use [the numbered adapter](../../benchmarks/microtexts.py) for this task. For real prose keep [Argument](../../src/holdsup/models.py), [source coverage](../../docs/sources.md) and [alternative readings](../../docs/meaning.md) available. A real premise may support several conclusions. The one-outgoing-move convention applies only to these microtexts. Use [the forecast replay](../../benchmarks/fidelity_forecast.results.json) as a regression control when changing the analyzer. Its 24,584 checks concern one specified graph.

## Reproduce the diagnostics

Use a permitted copy of [Peldszus and Stede’s Arg-Microtexts](https://github.com/peldszus/arg-microtexts/tree/6707c133de713130cabe647f2f218681d65fdc15) under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). See [their corpus paper](https://peldszus.github.io/files/eca2015-preprint.pdf). The stored result files contain aggregates only. From the repository root run the following.

```sh
work=$(mktemp -d)
d=research/fidelity-next
git clone --quiet https://github.com/peldszus/arg-microtexts.git "$work/corpus"
git -C "$work/corpus" checkout --quiet --detach 6707c133de713130cabe647f2f218681d65fdc15
uv run --frozen python "$d/diagnose.py" "$work/corpus" --split development > "$work/dev.json"
uv run --frozen python "$d/diagnose.py" "$work/corpus" --split held_out > "$work/retro.json"
cmp "$d/development.json" "$work/dev.json"
cmp "$d/retrospective.json" "$work/retro.json"
uv run --frozen python "$d/review.py" "$work/corpus"
uv run --frozen pytest -q "$d"
```

The split name `held_out` belongs to the original benchmark. Since its errors have now been inspected, use it only for retrospective analysis and regression. The [transfer instructions](evaluation.md#2-run-a-public-transfer-experiment-now) use a separate corpus and suite revision.
