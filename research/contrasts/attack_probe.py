"""Post-hoc v1 sensitivity to rebut versus undermine on stated starting claims.

This diagnostic perturbs archived graphs only. It makes no reader or policy changes.
The anchor passages overlap the checked study. Never pool the two experiments.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from anchored import extract
from prepare import HERE, ROOT, WORK, read, save
from prose_batch import roster, suite
from strong import BASE
from strong_score import prior

from holdsup import Argument, score_fidelity


def perturb(graph: Argument) -> tuple[Argument, int]:
    """Look only at the proposed graph, including steps outside the active path."""
    derived = {step.conclusion for step in graph.steps.values()}
    edits = {
        key: obj.model_copy(update={"kind": "undermine"})
        for key, obj in graph.objections.items()
        if obj.kind == "rebut"
        and obj.target not in derived
        and graph.claims[obj.target].origin == "stated"
    }
    return graph.model_copy(update={"objections": graph.objections | edits}), len(edits)


@dataclass(frozen=True)
class Draw:
    passage: str
    edits: int
    before: dict[str, int]
    after: dict[str, int]
    changes: Counter


def transitions(before, after):
    """Count correctness transitions and any actual endpoint verdict changes."""
    assert before.status == after.status == "scored"
    assert before.expected == after.expected and before.trials.keys() == after.trials.keys()
    changes = Counter()
    for key, left in before.trials.items():
        right = after.trials[key]
        assert (left.before, left.after) == (right.before, right.after)
        assert left.negative_endpoints == right.negative_endpoints
        for field in prior.METRICS:
            a, b = getattr(left, field), getattr(right, field)
            changes[field + "_wrong_to_right"] += b and not a
            changes[field + "_right_to_wrong"] += a and not b
        changes["verdict_pair_changed"] += any(
            before.observed[k].verdict != after.observed[k].verdict
            for k in (left.before, left.after)
        )
    return changes


def measure(report):
    rows = prior.measure(report)
    for key, case in report.cases.items():
        rows[key].update(
            wrong_path=sum(t.verdicts and not t.paths for t in case.trials.values()),
            unassessed=sum(t.unassessed for t in case.trials.values()),
        )
    return rows


def paired(group, benchmark, graphs, revisions, *, serialize=lambda graph: graph):
    # Both archives have a valid graph for every passage. Fail on omissions.
    assert graphs.keys() == benchmark.passages().keys() and all(graphs.values())
    variants = {k: perturb(g) for k, g in graphs.items()}
    before = score_fidelity(
        benchmark, {"predictions": {k: serialize(g) for k, g in graphs.items()}}
    )
    assert (before.suite_revision, before.prediction_revision) == revisions
    after = score_fidelity(
        benchmark, {"predictions": {k: serialize(g) for k, (g, _) in variants.items()}}
    )
    assert before.suite_revision == after.suite_revision
    left, right = measure(before), measure(after)
    for key in graphs:
        yield (
            key,
            Draw(
                f"{group}/{key}",
                variants[key][1],
                left[key],
                right[key],
                transitions(before.cases[key], after.cases[key]),
            ),
        )


def summarize(draws, repeats):
    """Equal repeat counts and identical probes make summed pass deltas exact for ties."""
    counts = Counter(d.passage for d in draws)
    assert set(counts.values()) == {repeats}
    totals = {}
    deltas = Counter()
    changes = Counter()
    for d in draws:
        assert (
            totals.setdefault(d.passage, d.before["total"])
            == d.after["total"]
            == d.before["total"]
        )
        deltas[d.passage] += d.after["passed"] - d.before["passed"]
        changes.update(d.changes)
    before = prior.aggregate([d.before for d in draws])
    after = prior.aggregate([d.after for d in draws])
    for field in prior.METRICS:
        assert after[field] - before[field] == (
            changes[field + "_wrong_to_right"] - changes[field + "_right_to_wrong"]
        )
    return {
        "passages": len(counts),
        "draws": len(draws),
        "passages_changed": len({d.passage for d in draws if d.edits}),
        "draws_changed": sum(bool(d.edits) for d in draws),
        "objections_changed": sum(d.edits for d in draws),
        "before": before,
        "after": after,
        "interventions": dict(changes),
        "wins": sum(n > 0 for n in deltas.values()),
        "ties": sum(n == 0 for n in deltas.values()),
        "losses": sum(n < 0 for n in deltas.values()),
    }


def anchor():
    # Use the same submission serialization and score as prose_results.measure.
    sys.path[:0] = [str(HERE.parent / p) for p in ("ensemble", "fidelity-next")] + [
        str(ROOT / "benchmarks")
    ]
    from patch_study import as_submission, score_prose

    archive = read(HERE / "anchor.responses.json")
    choices = read(HERE / "anchor.choices.json")
    items = roster()
    assert items.keys() == archive.keys() == choices.keys()
    graphs = {}
    for ticket, (key, source) in items.items():
        record = archive[ticket]
        result = extract(source, record["responses"])
        assert {c.task: c.prompt_sha256 for c in result.calls} == record["prompt_sha256"]
        graphs[key] = result.panel().readings[choices[ticket]["review"]]
        assert graphs[key].source == source

    benchmark = suite()
    frozen = read(HERE / "anchor.scores.json")
    control = frozen["readers"]["review"]
    data = {"review": {"predictions": {k: as_submission(g) for k, g in graphs.items()}}}
    assert score_prose(benchmark, "held_out", data, [])["readers"]["review"] == control
    revisions = frozen["suite_revision"], control["prediction_revision"]
    groups = defaultdict(list)
    for k, draw in paired("anchor", benchmark, graphs, revisions, serialize=as_submission):
        assert draw.before["passed"] == frozen["passes"][k]["review"]
        assert draw.before["total"] == frozen["passes"][k]["total"]
        groups["all"].append(draw)
        groups[benchmark.cases[k].genre].append(draw)
    table = {name: summarize(rows, 1) for name, rows in groups.items()}
    assert table["all"]["passages"] == frozen["arguments"] == 24
    assert table["all"]["before"]["total"] == frozen["probes"] == 163
    assert table["all"]["before"]["macro_passed"] == control["macro_fidelity"]
    assert table["all"]["before"]["wrong_path"] == control["correct_verdict_wrong_path"]
    return table


def checked():
    prior.verify_inputs()
    controls = read(prior.HERE / "results.json")["selection"]
    frozen = read(HERE / "strong.scores.json")["table"]
    groups = defaultdict(list)
    seen = Counter()
    for group, benchmark, n, methods in prior.batches():
        seen[group] += 1
        assert seen[group] == n
        control = controls[group][n - 1]
        revisions = control["suite"], control["revisions"][BASE]
        for key, draw in paired(group, benchmark, methods[BASE], revisions):
            groups["all"].append(draw)
            groups[group].append(draw)
            # Overlaps validation and the pool, as in strong_score.evaluate.
            if group == "validation" and key.startswith(("v1_", "v2_", "v3_")):
                groups["validation_separate"].append(draw)
    assert groups.keys() == frozen.keys()
    table = {name: summarize(rows, 3) for name, rows in groups.items()}
    for group, row in table.items():
        expected = frozen[group][BASE]["summary"]
        assert all(row[k] == expected[k] for k in ("passages", "draws"))
        assert all(value == expected[k] for k, value in row["before"].items())
    assert table["all"]["passages"] == 168 and table["all"]["draws"] == 504
    return table


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=WORK)
    work = parser.parse_args().work
    if not __debug__:
        raise ValueError("run with Python assertions enabled")
    results = {"anchor": anchor(), "checked": checked()}
    save(work / "attack_probe.json", results)
    for name, table in results.items():
        row = table["all"]
        print(
            name,
            row["before"]["macro_passed"],
            row["after"]["macro_passed"],
            row["interventions"],
        )
