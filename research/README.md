# Checking the reasoning in an article, essay or debate

**HoldsUp 0.4** · [Research plan for improving counterfactual fidelity](fidelity-next/README.md) · [Run the extraction pilot](fidelity-next/pilot.md)

**Give every inference an ID.** Once an LLM extracts the claims, show it the original passage and the claim IDs together. Ask which claims the author uses together, which conclusion they support, and why. A list containing A and B alone cannot distinguish “A because B” from “B because A.” Keeping the steps makes it possible to dispute one use of a statistic while preserving other reasons for the conclusion.

For a first version, I’d use **Toulmin** to expose assumptions, **Walton** to choose questions, and a small **AIF-style graph** to keep track of dependencies. Keep the original JSON. Use **PyArg** when you need to propagate objections through an argument. Use **Z3** selectively for steps with precise meanings. You can get useful results before adding either solver.

[Example input](library.json) · [Python experiment](check.py) · [Carneades equivalent](library.yml) · [Framework comparison](#which-framework-answers-which-question) · [Evaluation plan](#how-to-evaluate-it)

## One number, three different questions

Toronto Public Library [expanded Sunday service in October 2025](https://blogs.tpl.ca/news-releases/2025/10/all-100-toronto-public-library-branches-now-open-sundays/). It [reported 50% more Sunday visits](https://tpl.ca/news/city-council-approves-2026-budget-to-expand-library-hours-and-services/) from mid-October through December 2025 than in the same period in 2024. Those two reports supply the example’s inputs. The following editorial is invented.

> The library expanded Sunday hours. Sunday visits rose by 50%. That proves total visits rose. The longer hours caused the increase. We should keep Sunday hours. Some residents can only visit on Sundays. That alone is reason enough.

| Step | What to check | Result with just the two reports |
|---|---|---|
| Scope | Does growth on Sundays guarantee growth across the week? | No. The other six days could offset the gain. The actual total remains open. |
| Cause | If total visits grew, did Sunday hours cause the increase? | Open. Look for a comparison group, prior trend and concurrent changes. |
| Decision | Would additional visits justify the cost? Would access for Sunday-only readers justify it independently? | Two value judgments. Check the access premise separately and ask which trade-offs the reader accepts. |

A **counterexample** makes the first gap concrete. Suppose Sunday visits went from 100 to 150 and visits on other days from 900 to 850. The total stays at 1,000. These counts are illustrative. Holding the other days steady is one sufficient extra assumption. More generally, the Sunday gain must exceed any combined loss elsewhere.

A **counterargument** need not deny the conclusion. Here the counterexample defeats the word *proves*. It cannot tell us whether total visits actually rose. Even if the attendance argument fails, the access argument may survive.

## Which framework answers which question?

| Question | Framework and code | Limits |
|---|---|---|
| What did the author argue? | [Argument mining](https://aclanthology.org/J19-4006/) extracts units and relations. [DeepA2](https://aclanthology.org/2022.starsem-1.2/) and [Pirozelli et al.](https://arxiv.org/abs/2605.13793) address reconstruction, including omitted steps. See the latter’s [pipeline](https://github.com/do-ald533/llm_argumentation). | Several reconstructions can fit the text. Preserve alternatives where the choice affects the result. |
| What connects the evidence to the conclusion? | [Toulmin](https://owl.purdue.edu/owl/general_writing/academic_writing/historical_perspectives_on_argumentation/toulmin_argument.html) separates grounds, claim, warrant, backing, qualifier and exceptions. The warrant explains why those grounds support that conclusion. Store it on the inference. | A plausible unstated warrant is an analyst’s proposal. It needs its own justification. |
| What should we ask next? | [Walton, Reed and Macagno](https://www.cambridge.org/core/books/argumentation-schemes/9AE7E4E6ABDE690565442B2BD516A8B6/listing) pair recurring reasoning patterns with critical questions. Try [Rust templates](https://docs.rs/argumentation-schemes/latest/argumentation_schemes/) or [Carneades schemes in YAML](https://github.com/basakkurtuldu/walton-argumentation-schemes-for-carneades-4). | A question can expose uncertainty. An answer with evidence can establish an objection. |
| How good is the support? | Score [acceptability, relevance and sufficiency](https://aclanthology.org/E17-1017/) separately. Can I accept this premise? Does it bear on this conclusion? Are the premises together enough for the stated strength? | A premise can be credible and relevant yet insufficient. Avoid a single truth score. |
| How do we store the reasoning? | [AIF](https://www.arg-tech.org/wp-content/uploads/2011/09/aif-spec.pdf) separates propositions, inference applications and conflicts. [Arguebuf](https://github.com/recap-utr/arguebuf-python) builds graphs in Python. [Argdown](https://argdown.org/syntax/) provides a readable notation. | Parsing and graph checks establish structure. They cannot establish that the warrant is reasonable. |
| Which arguments survive objections? | [ASPIC+](https://webspace.science.uu.nl/~prakk101/pubs/ASPICtutorial.pdf) builds arguments from premises and strict rules or defeasible rules, which allow exceptions. [Dung semantics](https://www.cambridge.org/core/journals/knowledge-engineering-review/article/abs/an-introduction-to-argumentation-semantics/B168A719570B2DBB29CAB4EF1451CD0F) evaluates the resulting defeats. [PyArg](https://daphneodekerken.github.io/PyArg/aspic_examples.html) implements both. | Acceptance is relative to the supplied premises, rules and priorities. A bare Dung graph has arguments and attacks, with no internal premise logic. |
| What if different issues need different standards? | [Carneades 4](https://github.com/carneades/carneades-4/blob/master/USAGE.md) supports schemes, exceptions, weights and issue-specific proof standards in YAML. | Someone has to justify the thresholds. Start with linked premises and explicit exceptions. |
| How sensitive is a judgment to competing reasons? | [Quantitative bipolar argumentation](https://arxiv.org/abs/2509.18215) propagates support and attack from initial strengths. [QBAF-Py](https://github.com/TimKam/Quantitative-Bipolar-Argumentation) is one implementation. | The resulting strength depends on the chosen aggregation rule. Treat it as a sensitivity measure unless calibrated. |
| What can be proven? | [Z3](https://microsoft.github.io/z3guide/docs/logic/propositional-logic/) checks satisfiability, finds counterexamples and handles [arithmetic](https://microsoft.github.io/z3guide/docs/theories/Arithmetic/). | The solver checks the encoding. It has no way to know that “visits” and “visitors” were accidentally conflated. |

### Extensions by task

- **For an existing end-to-end prototype**, [Argument Debugger](https://github.com/namin/argument-debugger) sends extracted claims and inferences to Clingo for structural checks such as circular support. [ARGIR](https://github.com/namin/argir) adds argumentation semantics and optional first-order proof. Keep machine-suggested repairs out of the source graph.
- **For debates**, store the speaker, turn and speech act separately from the proposition. “My opponent claims X” attributes X to the opponent. [DialAM](https://aclanthology.org/2024.argmining-1.8/) models that distinction. [oAMF](https://arg-tech.github.io/oAMF/) provides modular mining pipelines using xAIF.
- **For factual evidence**, [AVeriTeC](https://fever.ai/dataset/averitec.html) is a useful example of evidence questions, answers, sources and justifications. [ArgCheck](https://github.com/ZyraChen/ArgCheck) searches for opposing evidence and [uses argumentation to resolve conflicts](https://aclanthology.org/2026.emnlp-main.1207/). Its graph concerns retrieved evidence. Keep that distinct from the author’s original argument.
- **For checking citations**, natural language inference (NLI) can flag whether a passage supports a specific subclaim. [WiCE](https://aclanthology.org/2023.emnlp-main.470/) pairs subclaims with minimal evidence sets and documents how difficult this is on real text. Treat model predictions as triage. A passage can accurately convey a mistaken assertion.

## The interface between extraction and checking

A claim can be the conclusion of one step and a premise of the next. Give each proposition a stable ID. Use an array of premises for reasons needed **together**. Use two step records for **independent** reasons to accept the same conclusion.

```text
sundays           ──► [scope]       ──► total
counterexample    ──┤ [scope]             (undercuts this step)
expanded + total  ──► [attribution] ──► caused
caused            ──► [usage]       ──► keep
access            ──► [inclusion]   ──► keep
```

In the [JSON example](library.json), `expanded` and `total` are linked premises. Removing either blocks that use of `attribution`. Removing `usage` leaves `inclusion` available. This is why a flat list of claims or a collection of pairwise `supports` edges can lose important information.

**Extraction prompt to adapt**

> Reconstruct the argument as stated. For each claim, give an ID, exact supporting span, speaker, normalized proposition and kind. Preserve time, population, comparison, units, negation and words such as “may,” “all” and “should.” For each inference, give its ID, jointly required premise IDs, conclusion ID, apparent strength, candidate scheme, warrant, whether the warrant is stated or reconstructed, and one question whose answer would change the assessment. Separate independent reasons. Represent objections by target ID and target type. Mark ambiguities. Do not invent supporting evidence or assign verdicts.

Run a second pass to find counterreadings and missing assumptions. Keep any proposed repair separate from the original. In particular, adding “if these premises, then this conclusion” can make almost anything provable. [GUARD](https://arxiv.org/abs/2609.16991), a research preprint, tests whether a formalization still needs the original premise and whether it accidentally proves stronger claims.

### What the checker does

1. **Check fidelity.** Verify that spans exist and IDs resolve. Flag changed units, scope, modality, speakers and circular support. Exact string matching alone cannot confirm that the paraphrase is faithful.
2. **Check evidence.** For each factual premise store the source, date, passage, scope, evidence direction and verdict. Distinguish supported, contradicted, conflicting and insufficient evidence. Group reports that repeat the same underlying source. Separate “the library reported X” from an independent audit of X.
3. **Check each inference.** For strict claims, first verify that the premises are consistent. Then test the premises together with the negated conclusion. A satisfying model is a counterexample. Unsatisfiability means entailment under the encoding. A timeout or unknown result stays open. For weaker claims, use the questions below.
4. **Route each objection.** An *underminer* disputes a premise. A *rebuttal* argues for an opposing conclusion. An *undercutter* challenges the use of a rule here. Preserve the precise target so an unrelated argument can survive.
5. **Recompute and explain.** Start with grounded semantics. Accept arguments whose attackers have all been defeated, starting with unattacked arguments. Mark arguments they defeat as out. Repeat until no label changes and leave remaining arguments undecided. Withhold one questionable premise at a time, then test combinations where independent routes exist. Prioritize checks whose answers change which reasons survive.

For example, a checker could return these separate judgments for the argument above. A product can link each result back to a quote, a proof, a counterexample or an unresolved question.

```json
{
  "claim_evidence": {"sundays": "reported", "total": "insufficient", "access": "unverified"},
  "step_checks": {"scope": "counterexample", "attribution": "open"},
  "reasons_for_keep": {"usage": "blocked", "inclusion": "conditional on access and its value"},
  "next_question": "Which residents would lose their only feasible visiting day?"
}
```

| Reasoning pattern | Useful question | What to look for |
|---|---|---|
| Sample → population | Who could never have entered the sample? | Sampling frame, coverage and nonresponse |
| Association → cause | What would have happened without the change? | Prior trends, a comparison group, other interventions |
| Expert → claim | Is this the expert’s actual view, within their field? | Original statement, qualifications, contrary expert evidence |
| Analogy → prediction | Do the cases differ on a feature that drives the outcome? | A matched comparison on that feature |
| Benefit → recommendation | Which goal matters, what does it cost, and what else could achieve it? | Alternatives, affected groups, stated values |
| Subgroup → whole | Could changes elsewhere reverse the result? | All groups, consistent units and denominators |

Use schemes as a checklist, then ask a question specific to the passage. A [2026 study on critical-question generation](https://aclanthology.org/2026.inlg-long.34/) found that scheme-aware prompting hurt performance for 23 of 34 open-weight models tested. The two templates I tried asked about alternatives and trade-offs. Checking whether the metric changed from Sunday to all days required a separate question.

### What changes in a debate?

Take the hypothetical line “Our principal says phone bans improve focus, so our school should adopt one.” Confirming the quote establishes who said what. There are still two steps, from testimony to an expected effect and from that effect to a decision.

| Possible reply | Target | What changes |
|---|---|---|
| “The transcript says the principal was quoting a parent.” | Attribution premise | Undermines the claim that the principal endorsed the view. |
| “Her experience is entirely with much older students.” | Use of testimony | Challenges transfer to this population, even if the quote is accurate. |
| “Our pilot found that concentration fell.” | Predicted effect | Offers a competing conclusion whose evidence also needs checking. |
| “A phone-free lesson could get the same benefit without an all-day ban.” | Policy choice | Challenges the need for this remedy while conceding a possible benefit. |

## What ran locally

```sh
uv run research/check.py
# Optional, with the Carneades 4 executable on PATH
uv run research/check.py --compare
```

The Python experiment uses a hand-written reconstruction and two manually sourced inputs. It needs no LLM key. The first run resolves dependencies. The example treats 50% as exact, maps the counterexample to an objection about the word *proves*, and grants both policy warrants for comparison. A weaker claim such as *suggests* would call for a different test.

**What to verify first depends on the question.** To audit the statistic, get the other six days’ totals. To assess the recommendation, the script finds two minimal ways to restore support once the scope objection stands. One needs only the access premise. The other needs both independent evidence of total growth and a defensible causal link. With equal checking costs, I’d investigate access first. The example enumerates eight combinations of three inputs. That search doubles with each added input, so limit it to disputed premises near the decision.

| Trial | Observed behavior |
|---|---|
| [Argdown core](https://argdown.org/argdown-core/index.html) 2.0.1 | Parsed a related four-statement example into two premises, an intermediate conclusion and a main conclusion. Accepted the supplied inference labels without judging them. I pinned 2.0.1 because npm could not resolve a highlighter dependency for 2.0.3 here. |
| [argumentation-schemes](https://argumentation.dev/reference/argumentation-schemes/) 0.2.0 | The installed Rust catalog exposed 25 schemes. Correlation-to-cause and positive-consequences each produced three questions from supplied bindings. |
| [Arguebuf](https://github.com/recap-utr/arguebuf-python/releases/tag/v4.1.3) 4.1.3 | Exporting and reloading AIF preserved all 11 links, including the attack on `scope`. Custom warrant data did not survive this round trip. |
| [xAIF](https://github.com/arg-tech/xaif) 0.3.6 | The Python import required installing pandas separately. `is_valid_json_aif()` rejected a missing edges array but accepted an edge to a nonexistent node. Check references yourself. |
| [Z3](https://microsoft.github.io/z3guide/programming/Z3%20Python/Introduction/) 5.5.0 | Found the offset counterexample. With other days held steady, no counterexample existed. Both results concern arithmetic only. |
| [PyArg](https://daphneodekerken.github.io/PyArg/) 2.0.2 and [Carneades](https://github.com/carneades/carneades-4) 4.3.1 | Agreed on whether a reason survived in all 16 combinations of objection, access, separate evidence for total growth and causal warrant. Direct AIF import into Carneades produced scheme mismatch errors. The [native YAML](library.yml) worked. |

These are small compatibility and behavior tests. They do not measure how accurately an LLM reads new text. The other tools were reviewed from papers or documentation. The [Carneades build instructions](https://github.com/carneades/carneades-4/blob/master/INSTALL.md) describe the optional Go CLI. I used commit `d19d5431b36d`.

## How to evaluate it

Start with a small set of editorials and debates independently annotated by two readers. Preserve disagreements over plausible reconstructions. Compare a claims-only baseline with claims plus steps, then add critical questions and objection handling.

- **Structure** — measure span and relation F1, plus exact matches of premise sets, conclusion and objection target. Use [persuasive essays](https://aclanthology.org/J17-3005/) for structure, [Webis editorials](https://webis.de/data/webis-editorials-16.html) for discourse roles and [DialAM](https://aclanthology.org/2024.argmining-1.8/) for speaker attribution.
- **Warrants and questions** — have readers judge fidelity, relevance and whether an answer could change the assessment. [ARCT](https://aclanthology.org/N18-1175/) tests implicit warrants, but [shortcut effects](https://aclanthology.org/P19-1459/) make it insufficient alone. [CQs-Gen](https://aclanthology.org/2025.argmining-1.23/) targets questions.
- **Judgments** — score evidence quality alongside verdicts, as in [AVeriTeC](https://aclanthology.org/2024.fever-1.1/). Test [insufficient support](https://aclanthology.org/E17-1092/) separately. Swap “some” for “all,” “may” for “must,” or “Sunday” for “weekly.” Remove one linked premise or add a second independent reason. Check that only the expected results change.

A useful answer to the reader is concrete. *The Sunday number is sourced. The claim about total visits needs counts for the other days. Even if total visits grew, attribution is still open. Access could independently justify the policy if both the access claim and its value judgment hold.*
