# Finding a premise that separates two readings

[Quick start](../README.md) · [Input contract](inputs.md) · [Evaluation rules](semantics.md)

Two readers can agree about every sentence and the conclusion while disagreeing about which reasons must hold together. HoldsUp searches for a small hypothetical change that exposes the difference. A reviewer can then check that particular dependence against the source.

## A worked example

Consider a proposal for evening bus service. One reading requires both a spare bus and a driver. Another treats either as sufficient. What happens if we withdraw the assumption that a bus is available?

```python
from holdsup import ContrastInput, ContrastSession

lines = {
    "bus": "The depot has a spare bus.",
    "staff": "A driver is available.",
    "route": "We should add evening service.",
}


def reading(*groups):
    return {
        "source": {"text": " ".join(lines.values())},
        "thesis": "route",
        "claims": {k: {"proposition": v, "quote": v} for k, v in lines.items()},
        "steps": {
            f"reason{i}": {"premises": group, "conclusion": "route"}
            for i, group in enumerate(groups)
        },
    }


panel = ContrastInput.model_validate(
    {
        "readings": {
            "joint": reading(["bus", "staff"]),
            "either": reading(["bus"], ["staff"]),
        }
    }
)
session = ContrastSession(panel)
report = session.compare()
(case,) = report.cases
w = case.witness
assert report.complete and case.status == "single_withdrawal"
assert w and w.before and w.removed
assert report.claims[w.removed].ids["joint"] == "bus"
assert w.after.outcomes["joint"].status == "unsupported"
assert w.after.outcomes["either"].status == "conditional"
assert w.after.outcomes["either"].steps == ["reason1"]
assert session.replay(case.readers, case.target, w.after.grants) == w.after
```

| Granted starting claims | Joint reading | Either reading |
| --- | --- | --- |
| Spare bus and driver | Conditional | Conditional |
| Driver alone | Unsupported | Conditional |

Withdrawing a premise removes a hypothetical grant. It leaves open whether the premise is true. The result describes what follows under each reading. It gives no preference to a reading.

## Running a comparison

Use `compare_passages(panel)` for a single report, or reuse a `ContrastSession` across questions to cache grounded evaluations. Both accept the input model or a plain dictionary. The command `holdsup contrast panel.json` accepts the JSON produced by `panel.model_dump_json()`. Load a stored result with `ContrastReport.from_json(raw)`.

Pass two to 32 readings of exactly the same source, including its metadata and original whitespace. By default the solver compares every pair on every shared derived claim, including intermediate conclusions. Set `targets` to a mapping such as `{"joint": ["route"]}` to restrict the search. It takes the union of requested occurrences wherever at least two readers can derive the target. Unknown names or IDs fail validation.

Each canonical claim ID binds the source, the occurrence's original half-open character offsets and every claim field except `quote` and `selector`. These two fields locate the occurrence. Different local IDs can align, and the same local ID can refer to unrelated claims. A repeated quotation needs a selector. Ambiguous, reconstructed or multiply assigned occurrences cannot align. Check `report.issues` for these cases, grounding conflicts and withheld steps. A detached or unaligned claim leaves other comparisons available.

- `report.claims[key]` gives the offsets, local IDs, readers where the claim is an eligible starting input, and readers where it is derived.
- `report.pairs` lists shared occurrences, common starting inputs, aligned targets, changes of role, and local IDs with missing matches or conflicting metadata.
- `case.roots` contains the shared eligible starting inputs relevant to either reader's target, including attacks and defenses. The solver never directly grants a thesis or an intermediate conclusion. Each reader keeps its own eligible defeasible steps enabled. Grounded evaluation retains objections and their prerequisites.
- `case.kind` describes the immediate premise and backing groups. `unmatched_inputs` flags an input missing a matching occurrence in the other graph. `incomplete` here describes an unanchored group. Search completion is reported separately.
- `report.revision` binds the exact source, readings and comparison settings. Changing the source or the panel invalidates the previous binding.

## Reading a result

Acceptance means that the target's grounded label is **in**. An undecided target is outside that set. Inspect the full statuses before using a difference as a yes/no question.

| Case status | What the solver established |
| --- | --- |
| `single_withdrawal` | Both readings accept the target under the initial grants. With one grant removed, exactly one reading still accepts it. |
| `difference_without_single_withdrawal` | Both can accept the target together, and some grants separate them. No single withdrawal from a jointly accepting state separates them. The witness gives a separating assignment. |
| `no_joint_support` | No allowed assignment makes both accept the target. An after-only witness is present if one reading can accept it. |
| `no_acceptance_difference` | The readers can accept the target together and accept it on exactly the same assignments. A witness, when available, exposes different active direct premise or backing groups under joint acceptance. |
| `incomplete` | The time budget expired or the solver returned unknown. The case has no witness. |

The search uses shared Boolean switches for source-aligned starting claims and separate grounded argument graphs. It minimizes the number of granted inputs in the initial state, breaking ties by source order and then by the earliest withdrawal. For after-only witnesses it minimizes the grants in that state. HoldsUp verifies every witness with the grounded evaluator. `before` and `after` expose canonical grants. Each outcome lists active local claim, inference and objection IDs, plus a trace of the surviving routes, defended challenges and unmet prerequisites.

The path check compares active direct support groups whose inputs all align. Reordering a group or duplicating a step with identical premises and backing preserves the group. Different attacks can change which groups are active even when both readings contain the same groups. Identical acceptance without a witness leaves deeper route differences and differences involving unaligned inputs unresolved. Inspect intermediate targets and the grounding diagnostics.

The default search budget is 30,000 milliseconds across the panel after alignment, configurable from 1 to 60,000. The default `max_cases` is 512, configurable from 1 to 10,000. Check `complete` and `partial` before counting results. A missing requested target, no comparable targets, a limit or a timeout leaves a partial report. Completion covers only the eligible aligned comparisons. The pair diagnostics retain the full inventory of eligible comparisons even when the search stops early.

`solver_checks` records how many solver calls this run needed. The initial feasible assignment guides the search bounds, so reordering equivalent input maps can change that count. Completed searches still use the same tie-breaking rule for witnesses.

## Checking the opposite direction

Set `both_directions=True` in Python or `"both_directions": true` in the input JSON. A single withdrawal can favor one interpretation while leaving an important disagreement untested. Suppose the first reading treats a budget increase as an objection to an inference from cluster estimates. The second treats it as an independent reason to expect an investment surge. With cluster estimates and power contracts initially granted, removing the contracts might distinguish the readers without ever activating the budget claim. Granting only the budget increase can then expose the opposite interpretation.

The solver keeps the primary result. If exactly one reader accepts the target in `case.witness.after`, the additional search asks whether the other reader can be the sole accepting reader on the same set of eligible switches. It minimizes the number of grants and breaks ties by source order. It replays that assignment on both graphs and verifies that the accepting reader actually changes. A successful `case.reverse` has only an `after` state. Its grants can differ from the primary assignment in several places.

This works for single withdrawals, differences without a single withdrawal, and cases without joint support where one reader can accept the target. A path-only contrast has no acceptance direction to reverse. Check that the option was enabled and the report is complete before interpreting a missing reverse witness. If the shared time budget expires during this search, the verified primary stays available, `complete` is false, and `partial` identifies the unfinished comparison. Omitting the option or setting it to false preserves existing comparison revisions. Enabling it binds the expanded search to a new revision.

## Replaying a question

Use `replay_contrast(panel, readers, target, grants)` or `session.replay(...)` with canonical target and grant IDs. A reader may ignore a grant in its derivation, but the input must be an eligible starting claim in every requested graph. To test a fresh reading use `ContrastSession.single("fresh", graph).replay(["fresh"], target, grants)`. Missing matches or a changed role cause a validation error.

Keep reports private during independent review. They reveal the graph IDs and predictions. Use `holdsup contrast panel.json --packet` for the blind questions.

## Scope of the comparison

All claims, inferences and objections must use the author layer. External evidence and repairs have their own review and comparison operations. A repaired step could otherwise mask a gap in the author's own argument. Uniquely stated author claims can be aligned. Reconstructed claims remain in their local graphs and cannot become shared grants.

When both readings accept exactly the same inputs, a `no_acceptance_difference` case can still have a witness. HoldsUp asks whether any jointly accepting input activates different final premise or backing groups. An aligned immediate input becomes a code in the [blind last-step question](contrast-review.md#what-support-alone-cannot-distinguish). A missing witness concerns this specified test. It cannot certify all internal links, opposing moves, certainty, source fidelity or equivalence under real evidence.
