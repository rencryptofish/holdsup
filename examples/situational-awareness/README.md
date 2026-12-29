# Which parts of Situational Awareness hold up?

I tested three arguments from Leopold Aschenbrenner's [June 2024 series](https://situational-awareness.ai/). The clearest distinction is between **increasing the resources available for research** and **shortening the time to a validated discovery**. The inputs support some useful calculations. Whether the calculations support a date depends on additional judgments about capabilities, experimentation and deployment.

**Scope.** I reconstructed 37 claims, 19 inference steps and three objections across three graphs. The graphs draw from the introduction and all eight essays. This is a sample of the main reasoning and two cross-checks. It does not cover every assertion. I supplied the extraction and the evidence review as separate inputs. HoldsUp checked the links, computed the formal results and ran the scenarios. The review uses evidence available by 28 December 2026 and marks later observations separately.

| Question | HoldsUp result under this review |
| --- | --- |
| Do the two projected ranges combine to 3–6 orders of magnitude? | **Supported** under the stated multiplicative model. |
| Does the case establish serious plausibility of full AI researcher substitution by 2027? | **Unsupported** until three open judgments are granted. With those grants it is **conditional**. |
| Does the end-of-decade forecast follow from the 2027 case alone? | **Unsupported**. Three further judgments are needed along the modeled route. |
| Is a continuous 10 GW load at least roughly state-sized? | **Supported** through the Washington reference even when the Oregon citation fails. |
| Does US federal engagement establish a national AGI development effort by 2027–28? | **Engagement is supported**. The more specific forecast remains **unsupported**. |

An unsupported forecast may come true. The label means that the available grounds and approved steps do not yet support it under this review. A grant explores what follows if one accepts a premise or connection. These are neither probabilities nor scores for the author.

## 1. From compute to a research worker

[Essay I](https://situational-awareness.ai/from-gpt-4-to-agi/#next-four) sets a demanding target. A system would perform a researcher's or engineer's entire role, including independent work over weeks. I evaluated the author's **plausibility claim** separately from the later forecast that the capability will arrive, scale up and transform research.

### What the numbers establish

The [author's chart](https://situational-awareness.ai/wp-content/uploads/2024/06/overview_ooms_2023to2027.png) assigns 2–3 orders of magnitude to physical compute and 1–3 to algorithmic improvements. It leaves the extra benefit of converting chatbots into agents unquantified. If the two quantified factors multiply on the same workload, Z3 confirms that their exponents add to 3–6. That is 1,000× to 1,000,000×.

The low end matters. A gain of 100× in compute and 10× in efficiency satisfies both ranges yet yields only 1,000×. That is below both the author's central estimate of 100,000× and the estimated lower end of the previous leap, about 31,600×. This counterexample tests a **guarantee**. It does not invalidate a best guess, and the essay explicitly acknowledges potential stalls.

The historical inputs have empirical support. [Epoch AI](https://epoch.ai/publications/training-compute-of-frontier-ai-models-grows-by-4-5x-per-year) estimates roughly fourfold to fivefold annual growth for frontier training compute. [Ho et al.](https://arxiv.org/abs/2403.05812) estimate that the compute required for a fixed result on two language benchmarks halved about every eight months, with considerable uncertainty. The measurement targets differ. Combining and projecting both trends onto a future frontier run requires an explicit judgment.

### Which inferences carry the dates?

The table shows the six open inference IDs. Each question describes evidence that would help a reviewer decide whether to grant it.

| ID | What must hold | Useful check |
| --- | --- | --- |
| `sustain` | Both improvements continue on the same workload through 2027. | Compare frontier runs at a common performance target with data, training and inference budgets accounted for. |
| `transfer` | Scaling transfers from test performance to original research judgment. | Compare blinded expert ratings on unfamiliar problems with slow or ambiguous feedback. |
| `autonomy` | Tool use and error recovery support independent work over weeks. | Track human interventions, restarts and failed handoffs on complete projects. |
| `deploy` | The role capability materializes in time and the available fleet can run many productive copies. | Count independent, validated contributions per unit of inference and supervision. |
| `compress` | Many researchers can shorten ten years of progress to one year. | Hold the experiment budget fixed and measure time to a replicated result as more agents join. |
| `leap` | Enough iterations fit before 2030 and produce broadly superhuman capabilities. | Measure sequential training cycles, generalization and diminishing returns. |

The first three together support the 2027 case conditionally. The next two add the rapid research scenario. The sixth adds the end-of-decade conclusion from [Essay V](https://situational-awareness.ai/parting-thoughts/). With all six granted, removing any one drops support for that final forecast. This dependence is specific to the reconstructed route and the default candidate set.

**A judgment the reviewer made.** I accepted the combination of expert reasoning and sustained independent work as sufficient for a plausibility argument. If the reviewer also requires an integrated demonstration in one system, the search adds a fourth open step, `substitution`. The scenario results are sensitive to that standard.

**A later evidence check.** The [GPT-4 technical report](https://arxiv.org/abs/2303.08774) and [ReAct](https://arxiv.org/abs/2210.03629) support earlier exam and tool-use gains. [METR's November 2026 evaluation](https://metr.org/blog/2026-11-20-q4-2026-capability-update/) adds strong coding performance alongside weaker judgment where clear feedback is scarce. I added an intentionally generous shortcut, `proxy`, from the later coding results to autonomous work. The judgment gap undercuts that shortcut. Removing the entire 2026 probe leaves the author's future-improvement route and the same three grants. I do not attribute the shortcut to the author.

### How much research does a token buy?

[Essay II, footnote 5](https://situational-awareness.ai/from-agi-to-superintelligence/#footnote-5-71) uses a rounded budget of one trillion tokens per hour, sets aside half for experiments, and assigns 6,000 tokens per hour to a worker. Those inputs allow about **83.3 million simultaneous streams**. That is consistent with an order-of-magnitude estimate near 100 million. An exact floor of 100 million would need 1.2 trillion tokens per hour at that allocation. Neither number measures useful research output.

[The author addresses bottlenecks](https://situational-awareness.ai/from-agi-to-superintelligence/#bottlenecks), including limited experiment compute and the last tasks left for humans. He suggests smaller experiments, better selection and greater efficiency. A separate Z3 test puts a boundary on that response. In a fixed ten-year program, if more than 10% of the original time must still run sequentially at the old speed on the critical path, that portion alone exceeds one year. Granting this objection blocks the speedup while leaving the 2027 role case intact. The 10% boundary is a conditional calculation. We have no measurement of the actual fraction, and changing the work itself can change the bound.

[Trajectory graph](trajectory.json) · [Review and formulas](trajectory.review.json)

## 2. A wrong citation with a surviving conclusion

[Essay IIIa](https://situational-awareness.ai/racing-to-the-trillion-dollar-cluster/#training) illustrates a future cluster's size by comparing a continuous 10 GW load to two states. In a 365-day year, 10 GW for 8,760 hours is **87.6 TWh**. I checked page 1 of both linked Department of Energy profiles, using the annual electricity **consumption** row and excluding generation.

| Comparison | Essay | Cited DOE profile | Cluster / cited consumption |
| --- | ---: | ---: | ---: |
| [Oregon](https://www.energy.gov/sites/prod/files/2016/09/f33/OR_Energy%20Sector%20Risk%20Profile.pdf) | 27 TWh | 46.7 TWh | 1.88× |
| [Washington](https://www.energy.gov/sites/prod/files/2016/09/f33/WA_Energy%20Sector%20Risk%20Profile.pdf) | 92 TWh | 92.3 TWh | 0.95× |

The Oregon comparison would have been 3.24× using the essay's figure. The arithmetic still follows from that number, but the cited source contradicts its input. HoldsUp blocks that route. Washington alone supports the weaker scale comparison. I used at least 90% of one cited state's annual consumption as the threshold. Correcting Oregon in a separate copy restores both routes. These historical profiles answer the citation question. Current state demand would require newer data.

**A separate stress test.** A 100 GW cluster at full load for a non-leap year uses 876 TWh. The [IEA's 2030 base case, table A.4](https://www.iea.org/files/3179f7f8-01f6-4dd6-bffa-c9f7b73f1dc9/KeyQuestionsonEnergyandAI.pdf#page=110) puts all US data centres together at 426 TWh. One such US cluster at full load for that entire year would require more than twice that forecast. A later start, lower utilization, different geography or a substantially different supply scenario would change the comparison. The IEA projection offers an alternative scenario. Actual demand could exceed it.

[Power graph](power.json) · [Citations and formulas](power.review.json)

## 3. A federal role versus a specific project

[Essay IV](https://situational-awareness.ai/the-project/#path) predicts a government-orchestrated effort by 2027–28 and allows contracts and partnerships. I used a dedicated US effort **to develop AGI** as the test. This does not require nationalization. The later [Genesis Mission order](https://www.whitehouse.gov/presidential-actions/2025/11/launching-the-genesis-mission/) establishes AI coordination for science. [NSPM-11](https://www.whitehouse.gov/presidential-actions/2026/06/national-security-presidential-memorandum-nspm-11/) directs national security cooperation with industry. Each supports the narrower engagement claim. The stated purposes of these two documents leave the specific AGI development mandate open.

Two independent arguments could change the result in this reconstruction.

- **Security.** [Essay IIIb](https://situational-awareness.ai/lock-down-the-labs/) discusses protection of model weights. [RAND](https://www.rand.org/pubs/research_reports/RRA2849-1.html) supports taking the threat seriously. The two extra judgments are that lighter institutional arrangements cannot suffice (`exclusive`) and that the need triggers the specific program in time (`security_trigger`).
- **Mobilization.** [Essay IIIc](https://situational-awareness.ai/superalignment/) describes an oversight challenge. The [International AI Safety Report](https://internationalaisafetyreport.org/publication/2026-report-executive-summary) supports concern about evaluation and safeguard limitations. The additional grants cover the decisive advantage expected in [Essay IIId](https://situational-awareness.ai/the-free-world-must-prevail/) (`strategic`), timely recognition by officials (`recognition`) and a rapid institutional response (`mobilize`).

The government could act on **anticipated** capability. Neither route requires superintelligence to have arrived first. This is why I kept this forecast separate from the technical timeline.

[Institutional graph](institutions.json) · [Review](institutions.review.json)

## Reproduce the test

From the repository root, run the offline case and then inspect the 2027 scenario.

```sh
case_dir=examples/situational-awareness
uv run python "$case_dir/run.py"
uv run holdsup analyze "$case_dir/trajectory.json" --review "$case_dir/trajectory.review.json" \
  --assume sustain --assume transfer --assume autonomy
uv run holdsup analyze "$case_dir/power.json" --review "$case_dir/power.review.json"
uv run pytest -q tests/test_situational_awareness.py
```

To repeat the live source checks, use `uv run python "$case_dir/run.py" --verify-sources`. The script checks 23 short text anchors against their assigned pages and validates the reconstruction against the normalized article text in memory. An anchor locates the source. It does not guarantee that a paraphrase is faithful. The other 14 claims are explicitly reconstructed. The original articles are not redistributed.

For the two linked PDF citations use `uv run python "$case_dir/run.py" --verify-doe --json` with Poppler's `pdftotext` available. This also runs the nine page checks. It verifies the live links and extracts the two electricity figures. Other evidence judgments are supplied in the review files.

The [saved run](results.json) includes the inputs and results of the stricter numerical tests, both power cases, alternative review standards and all 256 combinations of six technical grants and two hypothetical objections. A set bit in a row index selects the corresponding `inputs` entry. A set bit in `accepted_masks[row]` marks an accepted `outputs` entry. The combinations have no probability weights. [Source map](sources.json) · [Runner](run.py) · [Regression tests](../../tests/test_situational_awareness.py)

## Review queries in HoldsUp 0.2

```sh
case_dir=examples/situational-awareness
uv run holdsup robust "$case_dir/trajectory.json" --review "$case_dir/trajectory.review.json" \
  --query examples/queries/robust.json --target agi_2027
uv run holdsup analyze "$case_dir/trajectory.json" --review "$case_dir/trajectory.review.json" \
  --as-of 2024-06-30
uv run holdsup withdrawals "$case_dir/institutions.json" --review "$case_dir/institutions.review.json" \
  --target engagement
uv run holdsup probability "$case_dir/trajectory.json" --review "$case_dir/trajectory.review.json" \
  --query examples/queries/population.json
```

The default files are editable, unbound examples. Use `holdsup bind` after reviewing a particular version. The [query guide](../../docs/queries.md) explains how to require a current review and replay witnesses.

For the role forecast, the three technical grants must hold and `data_wall` must stay off for support across every remaining switch setting. The decade forecast needs all six grants and both `data_wall` and `serial_limit` off. The stored `robustness` summaries also include a separate toy population of reviews with 80% grant rates and both objections always off. The sharp intervals for review acceptance are 40–80% and 0–80%. These are illustrations of dependence, with no empirical event-probability interpretation.

The 2024 cutoff excludes the later METR claims, assessment, objection and alternative route. `--withdraw-family metr_2026` removes both findings while leaving the hypothetical probe in the graph. `--withdraw-finding metr_gap` removes just the qualification. The latter lets a favorable result from the same study through alone.

The power calculation and both comparisons share a scoped annual-consumption quantity. A downstream translation of 876 TWh conflicts with the 87.6 TWh calculation. Changing the threshold to 95% also reveals why keeping 92.3 TWh matters. The rounded comparison passes while the source-precision one fails. The [saved run](results.json) records both thresholds, the efficiency boundary for a possible five-order gain, and four minimal two-item withdrawals that remove both routes to institutional engagement.

