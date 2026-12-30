# Which reasoning path does the author use?

An argument for opening a shelter mentions a caretaker, a rising river and a forecast of frost. The three conditions might all be required. Either hazard might suffice when a caretaker is present. Or any two of the three might suffice. All three readings say to open the shelter tonight. They disagree about what happens if a reason disappears.

HoldsUp uses Z3 to find the smallest revealing change in the available facts. A reviewer then reads the passage independently. The review can also distinguish a direct inference from a route through an intermediate conclusion when the same starting facts suffice. The result describes an interpretation of the text. Evidence review remains a [separate step](inspection.md).

## Run the example offline

The [source and scripted completions](../examples/contrasts/extraction.json), [browser form](../examples/contrasts/review.html) and [saved workflow](../examples/contrasts/workflow.json) are fictional. No API key is needed. Run these commands at the repository root.

```sh
d=examples/contrasts
out=$(mktemp -d)
uv run --frozen holdsup extract-contrasts "$d/extraction.json" --panel > "$out/panel.json"
uv run --frozen holdsup contrast "$out/panel.json" --plan > "$out/plan.json"
uv run --frozen holdsup contrast "$out/panel.json" --packet > "$out/questions.json"
uv run --frozen holdsup contrast-form "$out/questions.json" > "$out/review.html"
uv run --frozen holdsup contrast-workflow "$d/workflow.json" --argument > "$out/selected.json"
uv run --frozen holdsup contrast-predict "$out/selected.json" --packet "$out/questions.json"
```

The adaptive workflow uses one question in its first round. The complete plan has two. The scripted reviewers retain `reading_2`. In that graph, a caretaker and either hazard justify opening. Removing the river still leaves the caretaker and frost. Removing the caretaker leaves both hazards without a supporting route. The answer concerns the author's stated rule.

## Start with an article

You can supply several existing `Argument` objects or run the optional extraction helper. The following Python example assumes a callable `reader(prompt)` that returns JSON text or a `Completion`. Use separate contexts for every call, including the two reviewers and any adjudicator. Reusing one chat history exposes prior answers.

```python
from holdsup import ContrastInput, extract_contrasts, review_contrasts


def inspect_article(text, reader):
    run = extract_contrasts(
        {"source": {"text": text}, "strategy": "dependencies", "count": 3},
        reader,
    )
    if run.status != "ready":
        return run
    panel = ContrastInput(readings=run.panel().readings, both_directions=True)
    return review_contrasts({"panel": panel, "questions_per_round": 3, "max_rounds": 2}, reader)
```

| Starting point | What the next reader sees | What stays available |
|---|---|---|
| Existing graphs | A public packet of questions after comparison | The full `ContrastInput`, including local IDs and every candidate graph |
| `strategy="dependencies"` | Source and renumbered stated claims from a dependencies draft after its certainty pass. The original steps, implicit assumptions, thesis marker and claim IDs stay private. | `baseline` is the first intact graph, `reading_1`. Subsequent calls begin at `reading_2`. |
| `strategy="inventory"`, the default | One role-neutral quoted inventory and the original source. It can also consume an existing `inventory` mapping. | All `count` graph proposals. The first stage can fragment statements and constrain all later readers. |

For raw prose, try the dependencies option first, or compare it with the [checked reader](reader.md#check-the-graph-against-the-readers-own-examples). Both use established prompts. A shared inventory can propagate the same mistake into every graph. A long source plus examples may exceed a provider's context. Inspect the actual prompts before running a large job.

Use `holdsup extract-contrasts input.json --prompts` for offline extraction. Supply a JSON object containing `source` and optionally `strategy`, `count` and `responses`. Put each reply back into `responses` under its exact task key and rerun until `status` is `ready`. A dependency draft uses `D` then `M`, followed by `reading_2` and `reading_3` with the default count. The basic method uses `inventory` followed by `reading_1` through `reading_3`. Each structural answer copies the inventory revision. An omitted claim requires an explanation. A separately added implicit assumption is marked reconstructed and never assigned a quotation. A failed call blocks panel export. Inspect `calls`, `anchor_error`, `baseline` and `pending`.

## Prioritize a batch

Collect the first-round private plans before requesting ballots. A solver question identifies a place to compare interpretations. On a [retrospective test](../research/contrasts/README.md#prioritizing-review), this was more useful than switching graphs automatically. Leave some review time for cases where all readers may share a mistake.

```python
from pathlib import Path

from holdsup import ContrastPlan, queue_contrasts

plans = {"example": ContrastPlan.from_json(Path("plan.json").read_bytes())}
queue = queue_contrasts({"plans": plans, "by_source": True, "audit_size": 5, "seed": 1789})
print(queue.incomplete, queue.questioned, queue.related, queue.audit)
```

The same JSON object goes to `holdsup contrast-queue input.json`. Supply an ID for each panel. Use plans from `contrast_plan(panel, limit=3)` or `holdsup contrast panel.json --plan --limit 3`. Keep the original plans and panels. The queue returns IDs and plan fingerprints, omitting the article and graph contents.

| List | How to use it |
|---|---|
| `incomplete` | Inspect `plan.partial` for missing alignments, targets or search limits. A partial plan cannot select a reading. |
| `questioned` | Send only the public packet to reviewers. A zero question cap can hide all candidates. `needs_packet` identifies those cases so you can raise the cap. |
| `related` | With `by_source=True`, inspect other draws of a source that raised a question or had an incomplete search. The source and all metadata must match exactly. |
| `audit` | Check the passage independently. Sampling covers up to `audit_size` otherwise unflagged panels, or whole sources with `by_source=True`. The hash order is repeatable for a given seed and set of inputs. |
| `unflagged` | Keep these cases in the denominator. Missing candidates, shared mistakes or restrictions on eligible grants can leave the solver with no question. |

The default is one panel at a time and no audit sample. The queue uses no human or model answers and never changes a graph. Do not use a later round that already excludes questions to measure the original disagreement.

## Ask questions without revealing the graphs

Generate the private plan once. Save it with the exact input. Export only the public form for reviewers. Each file embeds the entire supplied source, so check that it is appropriate to share. The HTML runs offline in a browser. It has no upload endpoint and no persistent storage. A reviewer enters their assigned ID, records every answer and downloads a JSON ballot. A second independent reviewer uses a separate copy of the same form.

```python
from pathlib import Path
from holdsup import ContrastInput, contrast_form, contrast_plan

panel = ContrastInput.from_json(Path("panel.json").read_bytes())
plan = contrast_plan(panel, limit=3)
Path("plan.json").write_text(plan.model_dump_json(indent=2))
Path("questions.json").write_text(plan.packet.model_dump_json(indent=2))
if plan.packet.questions:
    Path("review.html").write_text(contrast_form(plan.packet))
```

If the two ballots differ, a third reviewer can decide the disputed questions. This example accepts the HTML downloads as they are. It rejects stale revisions, reused reviewer identities and out-of-scope answers.

```python
from pathlib import Path
from holdsup import (
    ContrastBallot,
    ContrastInput,
    ContrastPlan,
    ContrastReviewInput,
    contrast_form,
    dispute_packet,
    resolve_contrasts,
)

panel = ContrastInput.from_json(Path("panel.json").read_bytes())
plan = ContrastPlan.from_json(Path("plan.json").read_bytes())
votes = [ContrastBallot.from_json(Path(name).read_bytes()) for name in ("a.json", "b.json")]
disputed = dispute_packet(plan.packet, votes)
judge = None
if disputed.questions:
    Path("third.html").write_text(contrast_form(disputed))
    if Path("third.json").exists():
        judge = ContrastBallot.from_json(Path("third.json").read_bytes())
review = ContrastReviewInput(request=panel, plan=plan, ballots=votes, adjudicator=judge)
Path("review.json").write_text(review.model_dump_json(indent=2))
decision = resolve_contrasts(panel, plan, votes, adjudicator=judge)
print(decision.status, decision.remaining, decision.issues)
```

The CLI equivalents are `holdsup contrast-disputes questions.json a.json b.json --form` and `holdsup contrast-review review.json`. Without `--form`, the disputes command emits a packet. Its questions are empty when no adjudication is needed. One abstention or missing answer leaves the question unresolved. Each adjudication covers an entire ticket, including both endpoints when present.

The adaptive alternative, `holdsup contrast-workflow workflow.json --prompts`, repeats the procedure on remaining candidates and avoids prior questions. Use `r1.review_1`, `r1.review_2` and, if requested, `r1.adjudicate` as response keys. Inspect each round's `omitted` count. A unique survivor can stop the loop even when the cap leaves other questions unseen. To check every available witness at once, use `contrast_plan(panel)` without a limit. Solver completion describes the search, not the completeness of the review.

## What justifies changing a graph?

* **Check the underlying choice.** `selected` means one intact reading met the assessed constraints. `ambiguous` retains alternatives. `unresolved` records missing information or an incomplete comparison. `conflict` means all offered readings failed. Keep the source, ballots, incompatible readings and issue lists. A baseline retained after conflict can itself be contradicted.
* **Check a path change.** `guard_paths({"review": review, "baseline": "reading_1"})` requires a definite final inference on the thesis or a connected intermediate. The starting graph must disagree on the final inference, and the new graph must match. The solver rechecks the entire pair on every aligned derived target, even if the initial question list was restricted. The default `same_roots` retains the baseline if a starting fact changes role. Opt into `scope="shared_roots"` to restrict the equivalence test to shared eligible inputs. Inspect `comparison.pairs[0].role_changes`. This guarantees equal acceptance within the tested domain only. Nonacceptance labels, truth, real evidence, implicit bridges and interventions on changed roles can still differ.
* **Propose a local correction.** `revise_contrasts({"review": review, "holdout": [ticket]})` chooses a starting graph using only definite visible judgments. Supply a reader or replay the `revise` response. The source, original claims, thesis, checked grants and derived targets stay fixed. The editor can replace defeasible inferences and objections within the visible portion. A checked target must keep a derivation. `before` and `after` record every question, including withheld controls. `compatible` means every definite judgment matched. An open question stays open. `regression` means a previously matched question was lost. The optional candidate is never installed automatically.
* **Evaluate separately.** Use the [paired benchmark](contrast-benchmark.md) for reviewed withdrawal pairs. Add an independently reviewed graph when scoring exact intermediate routes. Use agreement controls as well as disagreements, and reserve a separate group of unseen articles before choosing a policy.

An incomplete search returns `incomplete_search` from `revise_contrasts` even when some useful votes exist. Keep withheld targets and situations distinct from visible feedback when measuring transfer. Randomly hiding one ticket can still expose another version of the same question. The [experiments](../research/contrasts/README.md) show why matching visible votes is an insufficient test.

## Reference

[Solver and scope](contrast-solver.md) · [Blind ballots](contrast-review.md) · [Benchmark protocol](contrast-benchmark.md) · [Numbered relation edits](contrast-edit.md). Use `holdsup schema contrast-extraction-input`, `holdsup schema contrast-review`, `holdsup schema path-guard` or `holdsup schema contrast-revision-input` for machine-readable contracts.
