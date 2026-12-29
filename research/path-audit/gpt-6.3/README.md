# GPT-6.3 on the HoldsUp extraction benchmark

**GPT-6.3 reached 48.91% full fidelity with the revised prompt on the 24 target passages.** The previous run of that prompt scored 48.51%. The 0.40 percentage point difference is small compared with the variation from one run to another. Exact reasoning paths fell from 63.36% to 58.40%. The earlier experiment did not record its exact model or effort, so these numbers cannot establish a model upgrade effect.

[Plan](plan.md) · [Model settings](settings.json) · [Draft graphs](drafts.json) · [Certainty reviews](reviews.json) · [Scores by run and passage](results.json) · [Earlier experiment](../replay/README.md)

## What the prompt changed on GPT-6.3

| Passages | Prompt | Draft fidelity | Verdict agreement | Exact paths | Full fidelity after review | False accepts | Decisive passes |
|---|---|---:|---:|---:|---:|---:|---:|
| Target 24 | Standard | 22.32% | 90.61% | 29.13% | 24.97% | 42/480 | 68/318 |
| Target 24 | Revised | 47.06% | 94.64% | 58.40% | **48.91%** | 20/480 | 144/318 |
| Earlier 18 | Standard | 53.79% | 81.53% | 57.50% | **57.50%** | 42/267 | 116/219 |
| Earlier 18 | Revised | 50.49% | 79.81% | 56.04% | 56.04% | 42/267 | 113/219 |

Each passage gets equal weight. An intervention earns a full pass only if the reading captures the relevant meaning and matches both verdicts and the exact explanations before and after an evidence change. False accepts count endpoints where the reference withholds acceptance. Decisive passes count full passes where reference acceptance changes. Both counts pool all three repetitions.

| Full fidelity by run | Standard on 24 | Revised on 24 | Standard on 18 | Revised on 18 |
|---|---:|---:|---:|---:|
| 1 | 21.03% | 52.08% | 56.88% | 56.48% |
| 2 | 25.99% | 53.87% | 57.80% | 56.48% |
| 3 | 27.88% | 40.77% | 57.80% | 55.16% |

On the target 24, the [revised instructions](../contrasts/roles.txt) gained **23.94 points**. Eleven passages improved, nine tied and four declined. On the earlier 18 they lost **1.46 points**. Three improved, 13 tied and two declined. The middle 95% of 10,000 passage resamples ranged from +8.56 to +40.08 points on the 24 and −9.66 to +5.60 on the 18. These describe sensitivity to passage mix given the observed runs. They exclude uncertainty about future generations, model versions, shared batch context and annotations.

## What still fails

On the 24, the revised prompt produced 238 full passes across 489 paired interventions, compared with 236 in the [earlier revised run](../replay/results.json). The almost unchanged total hides a shift.

| Outcome per intervention | Earlier revised run | GPT-6.3 revised |
|---|---:|---:|
| At least one verdict wrong | 24 | 27 |
| Both verdicts correct, path differs | 156 | 178 |
| Both verdicts and paths correct, meaning check fails | 73 | 46 |
| Full pass | 236 | 238 |

* **A required promise, target b03.** The organizers agree to keep a final on the calendar if the lights pass. With the promise withdrawn, the lighting test alone cannot establish the conclusion. The standard prompt missed this intervention three times. The revised prompt passed all three.
* **An objection's target, target b12.** A sign-in record disputes the statement that the tutor arrived late. GPT-6.3 treated the record as opposing the statement itself. The reference treats it as challenging the direct evidence for the statement. All 21 revised verdict pairs agreed, yet all 21 failed the path check. Supplying independent evidence about the arrival time would help distinguish those interpretations.
* **Dependence on one piece of evidence, earlier e06.** The reference makes the objection about a steep footbridge depend on a reviewer's measurement. All three revised readings let the objection stand independently of that measurement. This passage fell from seven of seven to three of seven in every run.

An exploratory replay changed objections against basic claims to attacks on their direct evidence. It recovered 83 of the 178 missed paths and 55 full passes on the 24, while losing 15 full passes on the 18. That sensitivity argues for clarifying the intended target with additional evidence. The official scores above use the original model answers unchanged.

## How the test ran

We requested `gpt-6.3-astra` at medium reasoning effort through Codex for both stages. Each of 24 separate contexts received one batch of 21 anonymized tasks without the parent conversation. The 12 draft batches used the same prompt and ticket hashes as the earlier study. Each reader had six examples and the passage text. Separate reviewers saw the passage and its proposed graph, with permission to edit only explicit certainty. Responses were saved before scoring. All 252 drafts and 252 reviews were valid. No response was retried or selected by score.

The two prompt variants each ran three times on the same 42 synthetic passages. The study coordinator had seen them, and the revised instructions were developed after inspecting the 24. These passages have one reference reading each without independent human adjudication. This is a repeatability and prompt comparison on known material. Raw provider build, token budget and sampling parameters are unavailable. The package's default reader and [v1 scoring rules](../../../docs/fidelity.md) are unchanged.

## Verify and inspect

Run these commands from the repository root. The first replays the saved responses, verifies their scores and exports all 24 combinations of collection, run, prompt and stage. The other commands inspect the same intervention with both prompts. No model call is needed.

```sh
d=research/path-audit
out=$(mktemp -d)
uv run --frozen python "$d/raw_scores.py" --archive "$d/gpt-6.3" --check --export "$out"
for prompt in stock roles; do
  uv run --frozen holdsup fidelity "$out/natural-1-$prompt-M.json" \
    --suite research/ensemble/natural.json --explain b03/remove_pledge
done
uv run --frozen python -m pytest -q "$d"
```

Use `natural` for the target 24, `existing` for the earlier 18, `D` for the draft and `M` for the certainty-reviewed graph. Omit `--suite` for the earlier 18. The saved model answers make exact rescoring possible. Drawing new samples can change the result.
