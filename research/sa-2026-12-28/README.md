# Situational Awareness under two possible timelines

**HoldsUp 0.2.0 · 28 December 2026**  
[Argument maps](graphs/README.md) · [Original case](../../examples/situational-awareness/README.md) · [Additional claims and evidence](extension.json) · [Run](replay.py) · [Results](results.json)

**0.3 follow-up** · [Review findings](../holdsup-03.md) · [Source receipts](timeline.sources.json) · [Run the new checks](inspect_case.py) · [Saved inspection](inspection.json)

**My assessment** is that Aschenbrenner made a stronger case for AI accelerating research than for the timing of superintelligence. There is now evidence of the first effect. The missing measurement is how quickly a team can get from a question to a validated finding when more agents join it.

## A second path changes what has to be true

[Essay I](https://situational-awareness.ai/from-gpt-4-to-agi/) asks whether a system doing an AI researcher's or engineer's full job by 2027 is a serious possibility. [Essay II](https://situational-awareness.ai/from-agi-to-superintelligence/) also sketches a **slower alternative**. In that scenario, the first generation of agents speeds up human work, a later generation automates most of the research process, and the resulting gains help solve the last problems of autonomy. The author presents these as possible stages. He supplies no measured probability for each.

| Question | What the analysis found |
| --- | --- |
| Does the original 2027 argument hold? | Conditional on continued scaling, transfer to original research judgment, and reliable independent work over weeks. A binding data constraint would interrupt this route. |
| Does the decade-end claim require the 2027 conclusion? | Only in the original, single-route model. Removing the 2027 inference leaves a route through later automation. The expanded graph still needs substantial additional assumptions. |
| Do the two routes support the stronger conclusion independently? | They share four open judgments. Sustained scaling, timely deployment of productive copies, a tenfold research speedup, and a further leap to broad superhuman performance are each essential in this reconstruction. |
| Does accepting the first productivity milestone settle the timeline? | No. In a deliberately generous review the early claim becomes supported. The 2027 role, tenfold research acceleration and decade-end forecast all remain unsupported. |

I used the same eventual research role and the same deployment and speedup mechanisms on both paths. Sharing the scaling premise is a modeling choice. An argument based on a different mechanism might have different dependencies. The reviewer accepts expert judgment and independent execution together as enough for a plausibility argument. Requiring a demonstration of those abilities in one system adds another unresolved step.

### What changes if the first deadline slips?

With all ten favorable judgments granted and the two hypothetical obstacles inactive, **withdrawing any one of the four shared judgments** removes support for the decade-end forecast. Withdrawing any one judgment specific to a single path leaves the other path available. There are eight minimal two-item withdrawals, each breaking one link on each path.

In a separate run I withdrew `substitution`, the inference to the 2027 conclusion. The following assumptions still yielded conditional support for the later forecast.

- The gains in compute and efficiency continue (`sustain`).
- Assisted engineering yields the initial productivity gain (`start`). Automation expands past 90% (`expand`), triples progress (`triple`) and solves the remaining problems in time (`finish`).
- Productive copies arrive at scale (`deploy`), research progresses ten times as fast (`compress`) and those gains generalize before the deadline (`leap`).

Withdrawing an inference leaves its conclusion unestablished. It does not prove the event will fail to occur. This example shows that the later reasoning can survive losing an argument for the earlier date.

## What the 2026 evidence actually measures

| Source | Observation | What remains open |
| --- | --- | --- |
| [Anthropic, 21 December](https://www.anthropic.com/research/ai-changing-ai-research) | By late November, agents led about half of measured AI R&D work with human oversight. None of the 542 workstreams met the index's full-autonomy category. Individual tasks sometimes did. | Oversight also reflects access and approval policies. Deployment data alone cannot establish what a model could do if given full authority. |
| [OpenAI, 23 December update](https://openai.com/index/research-acceleration-jagged-frontier/) | Logged experiments per active experimenter in late November were 2.83 times the 2025 baseline. | How often did extra experiments produce useful results, and how much more compute went into them? |
| [METR, 5 November](https://metr.org/blog/2026-11-05-anthropic-ai-rd-acceleration-assessment/) | The growth rate of Anthropic's capability index was estimated at 1.9 times the earlier pace, with a reported 95% interval of 1.5–2.8. | This is one lab's benchmark trend. Causal attribution is uncertain and parts of the underlying assessment were redacted. |
| [METR, 20 November](https://metr.org/blog/2026-11-20-q4-2026-capability-update/) | Strong coding and optimization results coexist with weaker judgment on tasks with slow or ambiguous feedback. | Reliable performance across a whole research project remains a separate question. |

It is tempting to match the 1.9× estimate to the author's illustrative 1.5–2× early productivity gain. The two measurements have different denominators. I tested both withholding that inference and accepting it. The headline result was unchanged. The sources overlap in labs and evaluation methods, so I did not count them as independent votes.

## The timing test

Suppose a fixed research program originally takes ten years. Let `f` be the fraction of the original calendar time that must still run sequentially at its old speed. The rest speeds up by a factor of `k`. In this simplified schedule, elapsed years become `10 × (f + (1 − f) / k)`.

| Speedup on the accelerated part | Largest unchanged share compatible with one year | Duration if 10% stays unchanged |
| ---: | ---: | ---: |
| 10× | 0% | 1.90 years |
| 20× | 5.26% | 1.45 years |
| 100× | 9.09% | 1.09 years |

At 20×, the exact limit is 1/19. The percentage of tasks that agents can do tells us little about the share of time occupied by the slowest dependent experiments. The author explicitly discusses experiment budgets and ways to redesign the work. Better experiments that eliminate slow steps would change this calculation. The model supplies a threshold to measure, with no estimate of the actual unchanged fraction.

**The most informative next test** would compare matched teams on unfamiliar research questions with fixed compute and supervision budgets. Vary the number of agents. Measure calendar time to an independently replicated result, including failed attempts and human interventions. Record how much time goes to choosing the next experiment, waiting for runs and validating results. This separates more activity from faster progress and tests both paths.

## Cross-checks from the original case

- **Compute.** In [Essay I](https://situational-awareness.ai/from-gpt-4-to-agi/#next-four), if physical compute and algorithmic gains compound on the same task, the projected ranges yield 1,000× to 1,000,000×. The 100,000× best guess falls inside that range. The ranges alone give no central estimate. At 100× hardware growth, efficiency must reach 1,000× to hit the best guess. At 1,000× hardware growth, 100× efficiency is enough.
- **Power.** [Essay IIIa](https://situational-awareness.ai/racing-to-the-trillion-dollar-cluster/) correctly converts continuous 10 GW operation to 87.6 TWh in a 365-day year. Its linked historical [Oregon profile](https://www.energy.gov/sites/prod/files/2016/09/f33/OR_Energy%20Sector%20Risk%20Profile.pdf) says 46.7 TWh where the essay uses 27. The [Washington profile](https://www.energy.gov/sites/prod/files/2016/09/f33/WA_Energy%20Sector%20Risk%20Profile.pdf) gives 92.3 TWh. The cluster reaches 94.91% of that figure, enough for the reviewer's 90% comparison. At 95%, rounding Washington to 92 changes a failure to a pass. Fixing Oregon restores an independent route.
- **Government.** The [Genesis Mission](https://www.whitehouse.gov/presidential-actions/2025/11/launching-the-genesis-mission/) and [NSPM-11](https://www.whitehouse.gov/presidential-actions/2026/06/national-security-presidential-memorandum-nspm-11/) provide separate grounds for federal engagement. Neither establishes the narrower claim in [Essay IV](https://situational-awareness.ai/the-project/) of a dedicated US effort to develop AGI by 2027–28. This is a judgment about these records. The deadline remains ahead.

## Scope and reproduction

I used the existing reconstruction of 37 claims, 19 steps and three objections across the series, then expanded only the technical timeline to 30 claims, 16 steps and four objections. I matched the original 23 text anchors across nine pages, checked three extra passages in Essay II and re-read both linked electricity-consumption figures. Locating a passage does not verify its meaning. This is a sample of the argument, reviewed by the assistant, without independent human adjudication.

The [receipt](review.binding.json) records the expanded review against its claim and step revisions. The earlier graph and the alternative reviews are separate inputs. The historical comparison excludes later records and uses the current reviewer's reconstruction of the author’s reasoning. It is not a forecast registered in 2024.

I replayed all 256 original switch combinations and checked the expanded model's symbolic conditions against grounded results for 4,096 combinations of twelve switches on eight targets. Combinations have no probability weights. No AGI event probability is estimated.

From the repository root, replay offline or check the sources again.

```sh
d=research/sa-2026-12-28
uv run python "$d/replay.py" | diff -u "$d/results.json" -
uv run python "$d/replay.py" --verify-anchors
uv run python examples/situational-awareness/run.py --verify-doe --json
```

The last command requires Poppler's `pdftotext`. To inspect the decisive counterfactual separately, use the bound review with the package CLI.

```sh
tmp=$(mktemp -d)
uv run python "$d/replay.py" --emit argument > "$tmp/argument.json"
uv run python "$d/replay.py" --emit review > "$tmp/review.json"
uv run holdsup robust "$tmp/argument.json" --review "$tmp/review.json" \
  --require-bound --as-of 2026-12-28 --withdraw substitution
```
