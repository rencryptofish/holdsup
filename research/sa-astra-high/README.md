# Which parts of Situational Awareness depend on 2027?

[Open the interactive report](report.html) · [Read the source](https://situational-awareness.ai/) · [Inspect the numbers](summary.json) · [Methods and replay instructions](METHODS.md)

**The weakest link in the timeline is the move from more AI researchers to faster discoveries.** In two of three readings, the argument for superintelligence before 2030 can survive losing support for an AI researcher by 2027. All three need a much stronger productivity assumption along the way. The graph must support compressing about a decade of algorithmic progress into a year. The case for taking the risk seriously survives even if that claim fails.

These are dependencies in GPT-6.3 Astra’s reconstructions of Leopold Aschenbrenner’s June 2024 essays. The exercise measures what follows if we grant particular claims and inferences. It supplies no probability for a date. The evidence review below is separate.

HoldsUp 0.6.0 at [4996a01](https://github.com/rencryptofish/holdsup/commit/4996a01b792d036f949d19f6446d47a9aadd928d) · GPT-6.3 Astra · High reasoning effort · 29 December 2026

## Three questions that change the conclusion

**1. Does missing the 2027 milestone break the forecast?** [Essay I](https://situational-awareness.ai/from-gpt-4-to-agi/) argues for the plausibility of a model doing an AI researcher’s job by 2027. [Essay II](https://situational-awareness.ai/from-agi-to-superintelligence/) also contemplates partial automation, then full automation and a surge around 2028. [Parting Thoughts](https://situational-awareness.ai/parting-thoughts/) makes a much firmer prediction of superintelligence before 2030.

Across the three independently extracted full-series graphs, five important claims have **identical, uniquely located source sentences**. For each pair below, HoldsUp searched for a single assignment to the starting premises that supports the first claim and leaves the second without support.

| Can this claim have support without the other one? | A | B | C |
|---|---|---|---|
| Superintelligence before 2030 without an AI researcher by 2027 | Yes | Yes | No |
| Superintelligence before 2030 without a decade of progress in a year | No | No | No |
| Superintelligence before 2030 without the slower route | Yes | Yes | Yes |
| Government AGI project by 2027–28 without the 2030 forecast | Yes | Yes | No |
| Each reader’s overall policy recommendation without the government project prediction | No | No | No |

A “yes” establishes a concrete counterexample to necessity. It leaves open whether the missing claim is false in the world. A “no” means the two claims move together in every supporting case examined by the solver. A shared prior premise can explain this without a direct causal link. The policy recommendations differ slightly in wording. The [matched sentences, solver inputs and witnesses](scope.json) distinguish the date-specific forecast from the possibility of a slower route.

**Why C differs.** C included the slower route, but marked a sentence about difficult final tasks as likely. That sentence also contains weaker language. HoldsUp identified a conflict and withheld the claim. Removing only that tag, with the sentence and links unchanged, restored the slower route in C and let all seven original tests run and pass. This is a separate sensitivity check. The table preserves the original result.

**2. Does more research capacity actually buy the needed time?** Reading A moves from a large pool of fast model copies to the expected gain in algorithmic progress in one step. C additionally relies on learning across copies. The distinction matters if many copies repeat the same idea, compete for training time or spend most of their time waiting for feedback. A further weakness in A is that its calculation of research capacity can still run when the models are assumed to remain expert chatbots.

A [separate assumption review](assumptions.json) proposed 30 additional premises for A. In that stricter graph, 12 of them are necessary for the before-2030 prediction. Three are especially worth testing.

- Does matching a person’s rate of text generation produce comparable useful research?
- Do copies of one model generate a sufficiently diverse set of ideas?
- Can teams validate discoveries and incorporate them into working successors in the same year?

The minimum number of starting premises for the overall policy conclusion rose from 24 to 41 in this variant. The number depends on how a reader divides the text into claims. It gives no measure of probability or of the independent pieces of evidence needed.

**3. Does taking the risk seriously require the forecast?** In [the three separate Essay II graphs](probes/II.json), the answer is no. Each has a case where concern remains warranted while both tenfold progress and the fast transition lack support. For instance, A grants that senior scientists find a rapid transition plausible and that an early system could cause serious harm. These premises can justify attention without determining a date. In the report, try *What can the argument do without?* and open the two claims under the same assumptions.

## Controlled changes to the same reading

The [full sensitivity analysis](sensitivity.json) starts with one smallest supporting set of 24 premises in reading A. It varies objections, replies and inferences while holding everything else fixed. “Yes” means conditional support under that scenario.

| Scenario | Researcher by 2027 | Decade of progress in one year | Later route | Superintelligence before 2030 | Overall recommendation |
|---|---|---|---|---|---|
| One shortest route | Yes | Yes | No | Yes | Yes |
| Final tasks delay full automation | No | Yes | No | No | No |
| Add a timely catch-up | No | Yes | Yes | Yes | Yes |
| Keep catch-up possible, withhold the leap to a firm prediction | No | Yes | Yes | No | No |
| Experiments must wait for compute | Yes | No | No | No | No |
| Also grant the replies about smaller, better chosen experiments | Yes | Yes | No | Yes | Yes |
| Remove the inference from many copies to research speed | Yes | No | No | No | No |
| Withhold the inference to a government project | Yes | Yes | No | Yes | No |

The [17 named scenarios](series.py) are illustrative. A second test holds the 24 inputs and 56 inferences fixed and varies 10 additional premises in every combination. Of the 1,024 assignments, 135 support the decade-end prediction and 45 of those lack support for the 2027 milestone. These switches were chosen to test particular objections. They carry no probability weights, and some combinations may be unrealistic. The unrestricted results above use a separate symbolic search over eligible starting premises.

With no assumptions and no evidence, the main claim is unsupported. Granting all eligible starting premises also leaves it unsupported because this activates objections. In A, removing the chatbot limitation and one basis for the data ceiling restores a supporting case. An opinionated graph can hide this effect if it treats every sentence as evidence for the author.

### A timing check

Consider a fixed program of work that takes 120 months today. Let f be the fraction of its original duration that stays unchanged. Let s be the speedup of the rest, and d the **additional** months required to integrate results. The model asks when 120 × (f + (1 − f) / s) + d ≤ 12.

| Speedup on accelerated work | Extra integration | Maximum share that may stay at its old duration |
|---|---|---|
| 10× | 0 months | 0% |
| 20× | 0 months | 5.26% |
| 20× | 3 months | 2.63% |
| 100× | 3 months | 6.57% |

HoldsUp solved [162 configurations](schedule.json) with exact rational arithmetic and checked the boundaries independently. This simplified calculation assumes a fixed workload and serial integration. A change of research strategy could change the workload itself.

## What the evidence supports

Two additional Astra readers independently assessed 17 selected claims and 13 inferences against the same [14 dated notes](references.json). They agreed on 16 claim ratings. Both supported four claims at their stated strength, contradicted one and found eleven insufficient. They differed on the remaining claim about how extensive US national-security involvement will be. They agreed on the sufficiency of every step they assessed, with eight failures, three passes and two open questions. They differed on two judgments about the underlying rules. Agreement between same-model reviewers sharing evidence cannot establish truth.

- **Activity and autonomy.** [Anthropic’s work-trace analysis](https://www.anthropic.com/research/ai-changing-ai-research) found roughly nine times as many completed and used work units per person in the median measured AI R&D workstream in October 2026 as in January. Visibility and task mix may have changed. In a separate index in the same study, full autonomy was routine in zero of 542 broad workstreams. Individual tasks were sometimes autonomous. How the lab manages work affects the result.
- **Research progress.** [Anthropic’s December risk update, section 2.3](https://assets.claude.com/5138206ba4bff1f425c849a6198b806a4d962ad5.pdf#page=14) estimates a 2.17× acceleration in its capability index relative to historical progress, with a 95% interval of 1.74–2.67× and attribution uncertainty. [METR’s assessment](https://metr.org/blog/2026-11-05-anthropic-ai-rd-acceleration-assessment/) covers overlapping evidence. [OpenAI’s research update](https://openai.com/index/research-acceleration-jagged-frontier/) also reports greater experiment activity. The evidence favors a meaningful productivity gain. It leaves the translation into ten years of validated discoveries in one year unresolved.
- **Power.** The [cluster essay](https://situational-awareness.ai/racing-to-the-trillion-dollar-cluster/#training) gets the arithmetic right. A constant load of 10 GW for 8,760 hours is 87.6 TWh. The historical profiles cited there give [46.7 TWh for Oregon](https://www.energy.gov/sites/prod/files/2016/09/f33/OR_Energy%20Sector%20Risk%20Profile.pdf) and [92.3 TWh for Washington](https://www.energy.gov/sites/prod/files/2016/09/f33/WA_Energy%20Sector%20Risk%20Profile.pdf). The essay’s Oregon value of 27 TWh is materially low. This specific error leaves the broader comparison to a state’s electricity use plausible.
- **Government action.** The [Genesis Mission](https://www.whitehouse.gov/presidential-actions/2025/11/launching-the-genesis-mission/) and [NSPM-11](https://www.whitehouse.gov/presidential-actions/2026/06/national-security-presidential-memorandum-nspm-11/) show federal involvement. All three [Essay IV graphs](probes/IV.json) can support a national-security role while leaving the 2027–28 project prediction unsupported.

The [first](evidence-one.json) and [second](evidence-two.json) reviews are separate HoldsUp review records. The package could bind each review to five chapter graphs. Essay II and the combined reading contain blocked or ambiguous claims, so those assessments remain unbound and provisional. Neither review changes any scenario in the map. With those limited reviews alone, Essay I’s *plausibility* claim is supported, including direct evidence. This leaves the actual outcome open. The other assessed theses lack sufficient support in that restricted evidence set.

**The most useful measurement next** would follow comparable research projects from question selection to an independently replicated result. Vary the number of agents, hold compute constant in one comparison, and track human supervision, failures, queue time and integration into subsequent models. This tests the step from potential research effort to useful discoveries that both reviewers found insufficiently justified.

## Through the rest of the series

The map uses the first reading of each page. The counts below belong to those nine readings only. The last column draws on the separate [paired tests](probes/) and [reading notes](annotations/).

| Page | Claims | Inferences | Objections | Where the reasoning turns |
|---|---:|---:|---:|---|
| [Intro](https://situational-awareness.ai/) | 22 | 15 | 1 | The readers disagree about whether the main warning needs the claim that a race is already underway. |
| [I · AI researchers](https://situational-awareness.ai/from-gpt-4-to-agi/) | 110 | 59 | 13 | In all three readings, expert performance, independent work and another large gain in effective compute are jointly needed for the 2027 argument. |
| [II · Feedback](https://situational-awareness.ai/from-agi-to-superintelligence/) | 145 | 106 | 24 | The warning survives without tenfold progress. The forecast of a fast transition depends on it. |
| [IIIa · Infrastructure](https://situational-awareness.ai/racing-to-the-trillion-dollar-cluster/) | 180 | 127 | 16 | The case for building domestically can survive without the trillion-dollar cluster forecast. |
| [IIIb · Security](https://situational-awareness.ai/lock-down-the-labs/) | 107 | 78 | 12 | The case for escalating protection leans on government help. Only A also requires the particular claim that current protection is inadequate. |
| [IIIc · Alignment](https://situational-awareness.ai/superalignment/) | 126 | 101 | 11 | A rapid transition can pose a serious risk regardless of whether technical control proves solvable. |
| [IIId · Geopolitics](https://situational-awareness.ai/the-free-world-must-prevail/) | 141 | 97 | 17 | The case for a democratic lead assumes leaders can turn time gained into real safeguards. |
| [IV · The project](https://situational-awareness.ai/the-project/) | 101 | 86 | 14 | National-security involvement leaves the timetable for a government project open. |
| [V · Conclusion](https://situational-awareness.ai/parting-thoughts/) | 43 | 32 | 6 | The personal duty to prepare depends on how much influence insiders have and what they would do with it. |
| **Total** | **975** | **701** | **114** | Each page is a separate graph. The combined reading is an additional extraction. |

## What this reveals about HoldsUp

The extraction bottleneck is visible here. All three readers selected the same uniquely located thesis sentence in seven of nine pages. Across all nine, their exact source-span overlap was **78.82%**, but their complete premise-group overlap was only **28.51%**. They often find the same passage and assemble different reasons around it. These measures quantify repeatability. There is no human answer key for these essays, so neither number is a reasoning-fidelity score.

All 189 hypothetical checks the readers proposed for their own chapter graphs matched the solver. When directly granted intermediate conclusions were withheld with everything else fixed, **103 of 118** positive checks lost support. Those are legitimate changes to the premises. They also show why allowing a reader to supply its own shortcuts can conceal problems in the longer chain. The optional certainty reviewer encountered a second issue. The package discarded all nine batches, even though 142 of the 256 edits passed when checked individually and together as a subset.

Two changes worth testing against independent data are to require at least one successful case built entirely from starting premises, and to validate independent certainty edits separately before checking the surviving set together. Both need regression tests for unintended changes. The [methods](METHODS.md) preserve the original package behavior and report these as diagnostics.
