# What improved counterfactual fidelity?

**Choosing the target before grouping reasons helped on short, authored prose. Descriptive relation names and examples helped on a second collection of numbered arguments. Neither experiment justifies automatically replacing the first reading.** The [reader interface](../../docs/reader.md) returns the draft and every review separately. Reviews are opt-in.

| Task | Control | Challenger | Paired gain in points | 95% interval | Main concern |
| --- | ---: | ---: | ---: | ---: | --- |
| 114 additional numbered arguments, 34 topics | 8.19% | 17.16% | +8.97 | +4.02 to +13.80 | More false support |
| 30 newly authored passages, development | 3.33% | 52.22% | +48.89 | +31.11 to +66.67 | Templates, tuning on development data and extra links |
| 18 passages in the existing public suite | 0.00% | 6.67% | +6.67 | 0.00 to +14.44 | Three wins and 15 ties. Performance remains low |
| 94 archived readings, retrospective assistant review | 56.99% | 50.51% | −6.48 | −12.43 to −0.99 | A second look often broke a correct reading |

**Read across rows only within a task.** The first row compares two one-call prompts using the same local model, grammar and budget. The next two compare free-form graph generation with sentence anchoring, constrained decoding and explicit target selection. The final row uses the earlier assistant's predictions and a separate assistant review. The 56.99% is still the original [v1 result](../../benchmarks/fidelity_microtexts.results.json). No automated experiment here establishes an improvement over that result.

The [v1 scorer](../../src/holdsup/fidelity.py) awards a probe only for preserving the required meaning or units, both verdicts and both reasoning paths. Each argument carries equal weight. The paired intervals use 10,000 bootstrap draws, seed 1789, holding related probes together. Part 2 resamples topic IDs. The prose comparisons resample sources within genre. These are exploratory intervals. They do not adjust for development choices, repeated comparisons or possible public training exposure.

## Numbered arguments

We ran 18 development arguments with 414 probes before the [locked comparison](transfer-plan.md). Both free-form formats initially failed. The notation prompt yielded zero valid graphs. Explicit JSON yielded one valid graph, also scoring zero. The runner retains failures, assigns zero and skips dependent reviews.

| Development method | Valid | Macro fidelity | Conservative false support |
| --- | ---: | ---: | ---: |
| Explicit JSON, guided choices | 18/18 | 7.64% | 51/480 |
| Descriptive moves, revised instructions and two invented examples | 18/18 | 26.92% | 193/480 |
| Also choose each side of the argument first | 18/18 | 13.87% | 114/480 |
| Choose the most matching links among three descriptive readings | 18/18 | 30.77% | 122/480 |

The three-reading gain was one win and one loss. Excluding the biggest win reversed it to −1.47 points. The best available independent reading chosen **with the answer key** reached 37.46% on the last development run. This diagnoses candidate quality and cannot be deployed as a selector.

### Review and joint decoding

- Shared D, generic B, fixed-destination F and free-destination T consumed 72 calls on each fully guided development pilot. With explicit moves all three full-reading reviews left fidelity at 7.64%. G also tied. With descriptive moves, the four reviews tied at 26.92%. T slightly improved exact attack F1 from 0.431 to 0.471 without improving the primary score.
- Asking for only an edit made F, T and G fall to 8.47%, 9.58% and 15.66% respectively on the descriptive draft. Keep an explicit fallback and inspect every change.
- The joint decoder evaluated 264 feasible complete graphs across 18 texts with no truncation. It scored 1.62% versus 1.16% for the first feasible combination and 7.64% for its original draft. Even choosing the best graph **after seeing the answers** reached only 10.42% in this pool. Improving the proposals matters more than searching this pool harder.
- With three descriptive readings and the link vote as the starting point, combined impact and disagreement, disagreement alone, impact alone and random clarification all scored 30.77%. Each asked 12 questions. The other six passages had no legal disagreement. An unrestricted fourth reading scored 25.89%. The targeted question earned no gain over the equal-budget alternatives. Earlier `U` controls held thesis and groups fixed. The last run explicitly uses `"fourth_control":"unrestricted"`.
- On [14 authored minimal pairs](pairs.py), the descriptive reader got 10/28 individual graphs and 0/14 complete pairs. It separated the reasons in all six jointly required variants. Full-reading reviews tied. Edit-only T got 6/28 and G got 9/28, still zero complete pairs. These tests measure exact graph agreement.

### Transfer

The development reviews did not clear their gates. We compared the much simpler one-call descriptive draft with the symbolic draft. This evaluates the entire prompt change. It cannot isolate the effect of relation names alone.

On [Arg-Microtexts Part 2](https://github.com/discourse-lab/arg-microtexts-part2/tree/99b652352212d69b76200f7ad85660b5b597c42a), both systems supplied all 114 graphs. The descriptive variant won 28 arguments, tied 79 and lost seven. There were 6,153 interventions. Thesis matches rose from 64 to 82. Exact attack F1 rose from 0.126 to 0.356. Correct supports restored versus broken were 109 versus 20. It restored 34 correct attacks and broke eight. Linked-premise F1 was only 0.120.

| Measure | Explicit control | Descriptive challenger |
| --- | ---: | ---: |
| Verdict agreement | 40.95% | 55.27% |
| Recall on decisive probes | 2.97% | 12.97% |
| Negative endpoints answered | 5,006/5,006 | 5,006/5,006 |
| Falsely accepted | 1,212/5,006 | 1,296/5,006 |
| Input / output tokens | 60,442 / 4,555 | 67,901 / 5,522 |
| Model calls | 114 | 114 |

False support increased from **24.21% to 25.89%**. Its paired interval spans −7.63 to +10.26 points. That is compatible with improvement or deterioration. The point estimate still failed the predeclared non-worsening rule. Do not adopt this change on the strength of fidelity alone.

The [extended adapter](extended.py) keeps the other 57 cases out of this comparison. It combines discontiguous spans of one argument unit in source order, renumbers the remaining units and withholds the inserted thesis. Reference replay succeeded for 549/549 probes on 23 extra explicit arguments and 1,845/1,845 probes on 34 implicit ones. This verifies conversion only. For a raw export, `--raw` retains unassigned visible context. For the supplied segmentation, `--export` contains the aligned units only. Use `--slice multiple` or `--slice implicit`. For an implicit submission supply `reading` with the missing thesis at the next integer ID and `thesis_text` with its reconstruction. Use `--packet predictions.json` only in the evaluator environment. `--submission predictions.json --decisions decisions.json` requires dated judgments keyed by ID with revision, reviewer, reviewed_on, reason and equivalent. Unapproved theses earn zero.

## Unsegmented articles, essays and debates

We authored [30 short passages](prose_cases.json), ten per genre, with hand-specified endpoint verdicts and 90 probes. They exercise linked versus independent reasons, counterarguments, shared claims, rules and hidden assumptions. The same researcher designed the templates and reader changes. This is a development test. We then ran the three variants on the [existing public suite](../../src/holdsup/data/fidelity.json) with 18 more passages and 111 probes. Neither set has independent human adjudication here.

| Set and reader | Valid | Fidelity | Claim and objection coverage | False / answered / all negative endpoints | Passages flagged for additions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Authored, free-form D | 16/30 | 3.33% | 44.17% | 3 / 42 / 87 | 14 |
| Authored, sentences, premises first | 30/30 | 33.33% | 95.00% | 3 / 87 / 87 | 18 |
| Authored, sentences, target first | 30/30 | 52.22% | 93.61% | 3 / 87 / 87 | 16 |
| Existing, free-form D | 5/18 | 0.00% | 18.65% | 8 / 27 / 89 | 5 |
| Existing, sentences, premises first | 18/18 | 2.96% | 77.45% | 7 / 89 / 89 | 18 |
| Existing, sentences, target first | 18/18 | 6.67% | 77.45% | 20 / 89 / 89 | 18 |

Count unanswered negatives as errors for the conservative bound. The target-first result on the existing suite has a lower conservative bound than free generation because it answered all 89 negatives. It has 13 more false acceptances than the other sentence reader. On the authored set, the target-first variant improved 16 passages and tied 14 relative to free generation. The unrestricted reader's B, T and G reviews all tied its low baseline. The sentence readers copy quotes directly and have no way to invent a needed implicit premise. Passing syntax checks did not solve most of the harder examples.

A flagged addition means that a claim, step, warrant or objection has no exact counterpart in the reference. Some are legitimate competing readings. Missing graphs can have no flags. Consult coverage and the separately [reviewed addition rate](study.md) before drawing conclusions. No system here has a measured human-verified rate.

## Historical control

The [assisted review](assisted-edits.json) recorded 15 changes to the original 94 readings using their text and draft graphs before per-case rescoring. It improved two arguments, hurt ten and tied 82. False acceptances rose from 215 to 352 out of 2,644. The historical results were already known in aggregate. This is a retrospective diagnostic with no comparable inference cost. The [89.64% ceiling](README.md#what-one-edit-can-change) uses answers unavailable at prediction time.

## Reproduce without a model

The [results](reader-results.json) include model revision, call counts, errors, token totals, wall time, arm contrasts, input and output hashes. [Predictions](reader-predictions.json) contain the numbered moves and the graphs for package-authored text. Licensed external passages, expert annotations and raw call histories are excluded. Use the source distribution or checkout for these scripts.

```sh
d=research/fidelity-next
uv run --frozen python "$d/replay.py"
uv run --frozen python "$d/prose.py" --check
uv run --frozen pytest -q tests "$d"
```

For the external tests use permitted separate copies of [Part 1](README.md#reproduce-the-diagnostics) and [Part 2](evaluation.md#2-run-a-public-transfer-experiment-now), subject to [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Follow the linked setup for the pinned revisions in `$work/corpus` and `$work/second`. The full replay verifies 94 arm files across 16 runs and recomputes four primary paired comparisons. These 94 files are separate from the historical sample of 94 arguments.

```sh
uv run --frozen python "$d/replay.py" --first "$work/corpus" --second "$work/second"
uv run --frozen python benchmarks/fidelity_microtexts.py "$work/corpus" \
  --split held_out --export > "$work/old.json"
uv run --frozen python "$d/assisted.py" "$work/old.json" "$work/retro" "$work/corpus"
uv run --frozen python "$d/extended.py" "$work/second" --slice multiple --reference
uv run --frozen python "$d/extended.py" "$work/second" --slice implicit --reference
```

## Run a new experiment

We used [MLX LM](https://github.com/ml-explore/mlx-lm) 0.32.2 with a local [Qwen3.5-9B-4bit snapshot](https://huggingface.co/mlx-community/Qwen3.5-9B-4bit/tree/8b2b98c00a6b4d291155e4890773ca8f769aee53) on Apple silicon. Temperature was zero, thinking mode disabled, output cap 1,024, no retries. The model received a single passage per call, with no IDs for the documents, topic labels, reference graphs or scores. The benchmark driver can also use any compatible Python callable. The experiments made 1,244 local calls including shared drafts, controls, failures and follow-ups. Actual token counts differ. Wall time varied with machine load. No monetary cost was supplied.

Set `MODEL` to the local snapshot directory. The optional commands below require an MLX-compatible Mac. Use a new private working directory. Exports are created by the evaluator. Pass only the export to the reader process. Protect the contents of the run directories, which include raw replies. A seal records file digests and detects accidental changes. Archive its digest separately before evaluation. Hashes cannot independently prove blinding or prevent deliberate replacement of a whole run.

```sh
d=research/fidelity-next
rev=mlx-community/Qwen3.5-9B-4bit@8b2b98c00a6b4d291155e4890773ca8f769aee53
pilot() {
  uv run --frozen --with mlx-lm==0.32.2 python benchmarks/pilot.py \
    "$@" --model "$MODEL" --revision "$rev"
}
uv run --frozen python benchmarks/fidelity_microtexts.py "$work/corpus" \
  --split development --export > "$work/dev.json"
pilot "$work/dev.json" "$work/development" --constrained --options "$d/explicit-options.json"
uv run --frozen python "$d/score.py" "$work/development" "$work/corpus" --split development

uv run --frozen python "$d/transfer.py" "$work/second" --export > "$work/part2.json"
for mode in explicit descriptive; do
  pilot "$work/part2.json" "$work/$mode" --constrained --options "$d/transfer-$mode.json"
done
uv run --frozen python "$d/contrast.py" "$work/second" --split transfer \
  --base "$work/explicit" D --trial "$work/descriptive" D

uv run --frozen python "$d/prose.py" > "$work/suite.json"
uv run --frozen python "$d/prose.py" --export > "$work/texts.json"
pilot "$work/texts.json" "$work/free" --passages B T G
pilot "$work/texts.json" "$work/target" --sentences --target-first --constrained
uv run --frozen python "$d/score.py" "$work/target" "$work/suite.json" --passages --split development
uv run --frozen python "$d/contrast.py" "$work/suite.json" --passages --split development \
  --base "$work/free" D --trial "$work/target" D

uv run --frozen python "$d/pairs.py" --export > "$work/pairs.json"
pilot "$work/pairs.json" "$work/variants" --constrained --options "$d/pairs-edit.json"
uv run --frozen python "$d/pairs.py" --score "$work/variants"
```

Use `--resume` only on an unsealed directory with identical inputs, model and settings. Use [the original options](development-options.json) without constraints to run the initial notation prompt. Use [descriptive options](descriptive-options.json) for full reviews or [edit options](edit-options.json) for local edits and link voting. The code changed during development. Recorded hashes identify each run. New generation on different software or hardware can vary. The archived outputs are the basis for exact score replay.

The next external test requires a new permissioned collection and independent reviews. See [the preparation and review workflow](study.md).
