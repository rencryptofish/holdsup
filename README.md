# HoldsUp

HoldsUp checks how an argument fits together. Give it the claims and reasoning steps extracted from an article, essay or debate. Supply evidence and judgments separately. It reports which reasons survive, where the reasoning breaks and which additional assumptions would change the conclusion.

It runs locally as a **Python library and CLI**. It needs no API keys, model server or database. You supply the extraction, sources and reviews. HoldsUp does not retrieve evidence or decide whether a passage is true.

**New in 0.7** · [Test competing reasoning paths](docs/contrasts.md) · [Open a blind review form](examples/contrasts/review.html) · [Explore the results](research/contrasts/report.html)

[Combine readings and check a draft](docs/ensemble.md) · [Benchmark results](research/ensemble/README.md) · [Interactive comparison](research/ensemble/report.html)

[Read and review arguments](docs/reader.md) · [Counterfactual fidelity](docs/fidelity.md) · [Local model experiments](research/fidelity-next/RESULTS.md)

[Inspection and strict review](docs/inspection.md) · [Meaning and identity](docs/meaning.md) · [Multiple sources and passage coverage](docs/sources.md) · [Investigation and competing explanations](docs/investigation.md) · [Audit results](research/holdsup-03.md)

## Try it

Use Python 3.11 or later. From the source directory, run the example with [uv](https://docs.astral.sh/uv/).

```sh
uv run holdsup demo
uv run holdsup demo --assume access
uv run holdsup inspect src/holdsup/data/library.json --review src/holdsup/data/library.review.json
```

For a regular installation, run `python -m pip install .` in a virtual environment. Use `holdsup` or `python -m holdsup` after installation. The remaining CLI examples assume an installed package. With uv, prefix them with `uv run`.

### What the demo finds

A fictional columnist argues that Sunday library hours should continue. Two Toronto Public Library announcements provide the background for the [expansion](https://blogs.tpl.ca/news-releases/2025/10/all-100-toronto-public-library-branches-now-open-sundays/) and [reported growth in Sunday visits](https://tpl.ca/news/city-council-approves-2026-budget-to-expand-library-hours-and-services/). The example treats 50% as exact and grants two value judgments for discussion.

| Question | Result |
| --- | --- |
| Does 50% more Sunday traffic prove that overall visits increased? | No. Sunday visits could rise from 2 to 3 while other visits fall from 1 to 0. Both totals are 3. These counts illustrate one possible outcome. |
| Would higher totals establish that expanded hours caused the gain? | The causal step still needs a review of alternative explanations. |
| Is there an independent reason to keep Sunday service? | Yes, if some readers can only visit on Sundays and preserving that access is enough to justify the cost. |

The first command returns `unsupported`. The second returns `conditional` through the access argument. The counterexample to the attendance inference still stands. Neither result decides the real policy question.

For a longer example, see [the Situational Awareness case study](examples/situational-awareness/README.md). It tests a 2027 AI forecast, checks two cited electricity figures and separates government involvement from a specific development program. Run it offline with `uv run python examples/situational-awareness/run.py`.

### Check the reading, the reasoning and the alternatives

The `inspect` command and `Analyzer.inspect()` keep three questions separate.

| Question | What to inspect |
| --- | --- |
| **Faithfulness** · Did the extraction preserve the argument? | Locate the exact passages, check the meaning of claims and warrants, and account for omitted qualifications and objections. |
| **Soundness under review** · Which reasons support the conclusion? | Compare the current and strict verdicts. Inspect evidence stances, objection rulings, causal checks and assumptions hiding in proofs. |
| **Robustness** · What can change the result? | Find indispensable assumptions, jointly decisive withdrawals, pending objections that could flip the verdict, and disagreement across supplied readings. |

Try a [fictional case with three documents](examples/sources). The ledger uses different words from the meeting minutes. The example contains a reviewer's assessment of that paraphrase. Recording the source review binds that decision to these inputs. Use this command on your own material only after checking the decisions.

```sh
d=examples/sources
work=$(mktemp -d)
uv run holdsup bind-sources "$d/argument.json" --review "$d/review.json" \
  --sources "$d/pack.json" --without-text > "$work/receipt.json"
uv run holdsup inspect "$d/argument.json" --review "$d/review.json" \
  --sources "$work/receipt.json" --strict
uv run python examples/survey.py
```

The first example passes strict review. The [survey](examples/survey.py) exposes a proof that depends on treating respondents and residents as identical populations. The script tests how far the survey can overstate support before a majority ceases to follow.

Existing reviews retain the original evaluation policy by default. Use `--require objections`, `--require causal`, `--require domain`, `--require warrants` or `--require sources` individually, or `--strict` for all five. `--require-bound` separately requires a current review receipt. Source checks are limited to supplied documents. The English rules leave uncertain interpretations open for review.

### Find what has to be true

```sh
case_dir=examples/situational-awareness
uv run holdsup robust "$case_dir/trajectory.json" --review "$case_dir/trajectory.review.json" \
  --target agi_2027 --query examples/queries/robust.json
uv run holdsup bounds examples/queries/bounds.json
```

For the 2027 claim, `conditions` contains one guarantee across the eight requested switches. Grant `sustain`, `transfer` and `autonomy`, and keep `data_wall` inactive. An inactive objection can still be true in the world. It simply received no grant in this scenario. The result includes a supporting example, a counterexample, exact switch costs, and coverage indicators.

The numerical query asks how large the efficiency gain must be for a five-order increase if hardware contributes three. The minimum is two orders. Testing five against the original ranges alone gives `possible_either_way`. A counterexample would disprove a guarantee while leaving a possible outcome open.

## Connect your extractor

To compare whole readings, try [contrast review](docs/contrasts.md). HoldsUp finds an evidence change or a final inference that separates two interpretations. Reviewers see the passage and the question. If all candidates fail, the result records the conflict. The [paired benchmark](docs/contrast-benchmark.md) can score the surviving reasons and, with reference graphs, the full route. Model votes alone measure consistency with those readings.

```sh
uv run holdsup extract-contrasts examples/contrasts/extraction.json --panel > /tmp/holdsup-panel.json
uv run holdsup contrast /tmp/holdsup-panel.json --form > /tmp/holdsup-review.html
uv run holdsup contrast-workflow examples/contrasts/workflow.json --argument
```

Use [the reader interface](docs/reader.md) to supply a model callable, request prompts or replay saved answers. It keeps the draft and each proposed revision separate. A model cannot grant evidence or approve its own reading through these interfaces. Use [`review-passages`](docs/reader.md#compare-complete-passage-readings) to compare competing graphs under the same withdrawals.

For an article, essay or debate, start with [roles or dependencies](docs/reader.md#trace-the-dependencies-of-a-conclusion). Both ask which conditions are required, which reasons stand on their own and what an objection actually challenges. Roles was stronger on the blind comparison between these two prompts. Dependencies did better on the original 24. You can also [ask the reader for hypothetical tests](docs/reader.md#check-the-graph-against-the-readers-own-examples) of its own graph. Replay the examples offline.

```sh
uv run --frozen holdsup extract --dependencies examples/dependencies.json --argument M
uv run --frozen holdsup check-passage examples/checked-passage.json
uv run --frozen holdsup suggest-passage examples/passage-suggestions.json
```

In Python, use `extract_passage(text, reader, strategy="roles", reviews=["M"])` or set `strategy="dependencies"`. This sends a draft prompt with six worked examples and then requests a separate check of explicit uncertainty. Omit the reader to inspect the prompt. The standard prompt remains the default.

Use `extract_with_checks(text, reader)` for a graph with its own temporary evidence scenarios. The solver compares the predicted outcomes and can request one repair. Even a consistent reading can disagree with the author. Keep proposed speaker, certainty and policy edits on [separate review copies](docs/reader.md#review-source-cues-on-a-copy).

```sh
uv run holdsup extract examples/passage.json --argument T
uv run holdsup extract examples/sentences.json --sentences --argument D
uv run holdsup relations examples/relations.json
uv run holdsup ensemble examples/ensemble-review.json --argument
uv run holdsup ensemble examples/paired.json --argument
uv run holdsup extract examples/patches.json --argument M+O
uv run holdsup extract examples/outline.json --outline --examples --argument D
```

In the [workshop example](docs/ensemble.md), two readers treat a grant as an answer to an objection about rent. This distinction matters if the other reasons for keeping the workshop disappear. Use `consensus_relations` for saved graphs or `extract_ensemble` for a draft and a model. The second pass, [paired revisions](docs/ensemble.md#pair-two-independent-revisions) and the shortcut for already decided votes are opt-in. For unsegmented text, [focused edits](docs/reader.md#review-specific-parts-of-a-reading) let you inspect uncertainty, objections and hidden assumptions separately.

For an extractor that already produces full graphs, use the following steps.

1. Give your LLM the [extraction instructions](docs/inputs.md) and `holdsup schema argument`. Keep the original text outside its output.
2. Check the returned JSON against the original. For each inference, list the premises required **together**. Give independent reasons separate steps, even if they lead to the same conclusion.
3. Have a person or evidence system create a separate `Review`. Run the analysis again to see which conclusions that review supports.
4. Use a [source pack](docs/sources.md) for multiple documents and evidence references. Run `holdsup sources` to see unaccounted passages and unsupported interpretations.
5. Once checked, explicitly save a revision-bound review. On later runs, the package quarantines changed findings. Existing reviews without a saved binding remain visibly `unbound`. Use `--require-bound` to reject unbound or stale input.

The [fictional school debate](examples/debate.txt) demonstrates this workflow. Ravi challenges the principal's expertise. The school's own pilot remains a separate reason to predict an improvement.

```sh
holdsup validate examples/debate.json --source examples/debate.txt
holdsup analyze examples/debate.json --source examples/debate.txt \
  --review examples/debate.review.json --json
```

### Python

```python
from pathlib import Path
from holdsup import Analyzer, Argument, Review

examples = Path("examples")
argument = Argument.from_extraction(
    (examples / "debate.json").read_bytes(),
    source=(examples / "debate.txt").read_text(encoding="utf-8"),
)
review = Review.from_json((examples / "debate.review.json").read_bytes())
report = Analyzer(argument, review).evaluate()

assert report.steps["expert"].status == "defeated"
assert report.claims["focus"].supporting_steps == ["local"]
assert report.verdict == "conditional"
print(report.next_questions[0].text)
```

`analyze(argument, review)` is the single-call API. Both inputs also accept dictionaries. For multiple scenarios, reuse an `Analyzer` and call `evaluate(assume=["some_id"])`. `report.model_dump_json(indent=2)` includes the source, evidence, checks, objections, questions and sensitivity results. Treat those reports as copies of the supplied material when sharing them.

### CLI

```sh
holdsup example argument > argument.json
holdsup example review > review.json
holdsup bind argument.json --review review.json > checked.json
holdsup audit argument.json --review checked.json --require-bound
holdsup analyze argument.json --review review.json --candidate access
holdsup analyze argument.json --review review.json --assume total --assume attribution
holdsup analyze argument.json --review review.json --format dot > argument.dot
holdsup schema review
holdsup schema report
```

Use `-` for one input from stdin. `--no-explore` skips sensitivity analysis. `--timeout-ms` sets the Z3 budget per formal check. `--format dot` emits Graphviz source. A completed analysis exits with code 0 for every verdict. Invalid input or usage exits with code 2. `validate` checks the input and its translations. A valid encoding can have a counterexample.

Use `holdsup --help` for all queries. Each query is independent. The [query guide](docs/queries.md) includes Python and CLI examples for comparing evidence policies, interpreting probability bounds, scoring dated forecasts and evaluating the expected value of a test.

## Benchmark an extractor

Counterfactual fidelity asks whether a reading preserves the author's meaning and correctly explains what changes when evidence, assumptions or objections change. Each argument counts equally. The [guide](docs/fidelity.md) explains the score and the three evaluation sets.

```sh
uv run --frozen holdsup fidelity --baseline unchanged --explain a01/drop_van
uv run --frozen holdsup fidelity --export > passages.json
uv run --frozen holdsup fidelity benchmarks/fidelity.natural.json --suite research/ensemble/natural.json --breakdown
```

Give each exported passage to your extractor. Save one argument per ID under `predictions` in a JSON file, then run `uv run --frozen holdsup fidelity predictions.json`. Running without predictions checks agreement with the supplied reference graphs. It cannot measure an extractor.

On 94 [pre-segmented arguments](docs/fidelity.md#independently-annotated-relations), two review passes raised fidelity from **56.99% to 67.31%**. Exact graph matches increased from 50 to 60 and false acceptances fell from 215 to 149 out of 2,644 negative endpoints. This was an [exploratory search](research/ensemble/README.md) on public texts with model readings and labeled examples from other texts. The same reviewers showed little change on a separate 114 arguments.

Results depend on who reads the text. Replacing all reviewers lowered the archived 56.99% result to 55.21%. With a new draft as well, the gain was 4.29 points. In a separate [paired revision test](research/ensemble/README.md#repeat-with-new-revisions), fresh readings gained **6.54 points** on the original collection and **2.38** on transfer. Both uncertainty intervals include zero. A single corrected reading performed competitively. The [interactive comparison](research/ensemble/report.html) shows the repeated runs, individual starting drafts and error counts.

### Everyday articles, essays and debates

On the [bundled raw passages](src/holdsup/data/fidelity.json), a plain whole-graph reader scored **50.03%** on the 18 test cases. A separate reading with six worked examples scored 56.48%. A focused check for explicit degrees of certainty brought it to **62.04%**. The last gain came from one passage.

On [24 newly authored passages](research/ensemble/README.md#focused-reviews-of-complete-passages) the same comparisons scored **20.63%, 26.29% and 29.96%**. The final reading agreed on the verdicts 91.07% of the time by argument weight. Wrong reasoning paths accounted for much of the difference. Both sets use fictional texts with authored references and no independent human adjudication. Automatically adding proposed assumptions made fidelity worse. Inspect them individually.

```sh
uv run --frozen holdsup fidelity benchmarks/fidelity.focused.json
uv run --frozen holdsup fidelity benchmarks/fidelity.natural.json --suite research/ensemble/natural.json
```

In a [GPT-6.3 Astra follow-up](research/next-reader/README.md), the dependencies reader raised full fidelity on those 24 from **48.91% to 75.69%** and exact paths from **58.40% to 79.43%** relative to the revised roles prompt. Those passages had informed development. The same candidate lost 4.10 points on a fresh 42.

Across [all 168 passages](research/next-reader/self-check/README.md), asking for an interpretation and hypothetical tests raised full fidelity from **53.02% to 66.40%** against roles. The first 126 passages had informed development. On the 42 fresh, more explicit passages, the checked reader scored **86.66%** versus **56.84%** for roles. On 21 freely written passages with separately supplied interpretations, it scored just **6.61%**. [Explore the errors by passage](research/next-reader/report.html). All these texts and references were authored by models.

In a [review experiment](research/next-reader/triage/README.md), three checked readings disagreed on 58 of 168 passages. Those passages contained 71% of the failed trials. A recurring error was treating a local policy as an inference rule. Use [`review-passages --rule-roles`](docs/reader.md#compare-a-quoted-rule) to locate this disagreement in two readings.

In the [contrast experiment](research/contrasts/README.md), switching to the one graph that survived model review when available reduced full fidelity from **66.40% to 65.02%**. We kept the reader defaults. The [review queue](docs/contrasts.md#prioritize-a-batch) flagged 76 of 168 passages with a solver question or incomplete comparison in any draw. They contained 906 of 1,068 failures and all 161 false acceptances on these known passages. The other 92 still had 162 failures. [Inspect individual paths and change the queue policy](research/contrasts/report.html).

The [local reader experiments](research/fidelity-next/RESULTS.md) compare actual predictions on separate inputs. The [whole-passage audit](docs/reader.md#check-a-submission) also counts uncovered claims, mismatched objections and unanswered negative cases. It reports these diagnostics alongside the original v1 score. Use [`--breakdown`](docs/fidelity.md#locate-a-failure) to identify each trial's first failure or [`--wording`](docs/reader.md#export-unresolved-wording-for-review) to review unresolved paraphrases separately.

## Solver design

- **Python** handles the typed input, evaluation policy and a custom [grounded argumentation solver](src/holdsup/grounded.py). One pass takes linear time in the compiled graph. Shared reasons stay shared even if there are exponentially many ways to combine them.
- **Z3** checks explicit Boolean and linear arithmetic translations. It can return a concrete counterexample or identify inconsistent premises. The result is only as good as the translation.
- **Reviewers** judge evidence, relevance, warrants and sufficiency for ordinary defeasible arguments. The [evaluation rules](docs/semantics.md) describe what counts as support, how objections propagate, and when a question remains open.

The test suite compares the solver against PyArg on every three-argument attack graph and against an independent expansion into proof trees on generated examples. PyArg is a development dependency. The runtime dependencies are Pydantic and Z3.

```sh
uv run pytest
uv run ruff check src tests examples benchmarks
uv run mypy
uv run python benchmarks/solver.py
uv run python benchmarks/extraction.py
uv run python benchmarks/meaning.py
uv run python benchmarks/fidelity.py
uv run python research/ensemble/efficiency.py
uv run python research/ensemble/reproduce.py
uv run python research/ensemble/patch_study.py
uv run python benchmarks/fidelity_forecast.py
uv run python research/audit_02.py
uv build
```
