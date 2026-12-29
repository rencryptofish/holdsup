"""Compare exact held-out readings and locate structural disagreements on failed trials."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from statistics import mean

from attacks.archive import raw_trials
from diagnostics import issue
from final_selection import COUNTS, select
from reader_study import BASE, comparison, dump, graph_runs, read

from holdsup import score_fidelity
from holdsup.extraction import _measure

SIZES = COUNTS | {"validation": 42}
STATS = ("passed", "paths", "verdicts")


def mismatch(reference, graph):
    """Structural differences between the full readings, before observing trial outcomes."""
    if not graph:
        return "no_graph"
    alignment = _measure("comparison", "primary", reference, graph, [], {})
    ids = alignment.claims | alignment.steps
    if ids[graph.thesis] != reference.thesis:
        return "thesis"
    targets = {k: k for k in reference.claims | reference.steps}

    def moves(arg, names):
        return Counter(
            (
                names[s.conclusion],
                tuple(sorted(names[k] for k in s.premises)),
                tuple(sorted(names[k] for k in s.backing)),
            )
            for s in arg.steps.values()
        )

    def objections(arg, names):
        return Counter(
            (names[o.by], o.kind, names[o.target], names.get(o.via))
            for o in arg.objections.values()
        )

    def omit(data, i):
        return Counter(row[:i] + row[i + 1 :] for row in data.elements())

    left, right = objections(reference, targets), objections(graph, ids)
    if moves(reference, targets) == moves(graph, ids):
        if left == right:
            return "other"
        if omit(left, 1) == omit(right, 1):
            return "objection_kind"
        if omit(left, 3) == omit(right, 3):
            return "objection_via"
        return "objection_target_or_presence"
    needed = {k for s in reference.steps.values() for k in s.inputs}
    used = {k for s in graph.steps.values() for k in s.inputs}
    if any(reference.claims[k].origin == "reconstructed" for k in needed - set(ids.values())):
        return "missing_implicit"
    if any(graph.claims[k].origin == "reconstructed" and ids[k] not in targets for k in used):
        return "extra_implicit"
    want = {s.warrant_quote for s in reference.steps.values() if s.warrant_quote}
    got = {s.warrant_quote for s in graph.steps.values() if s.warrant_quote}
    if any(graph.claims[k].quote in want for k in used) or any(
        reference.claims[k].quote in got for k in needed
    ):
        return "role_of_rule"
    if left != right:
        return "support_and_objections"
    if len(reference.steps) != len(graph.steps):
        return "number_of_routes"
    return "required_inputs"


def runs(reader):
    if reader == "roles":
        for t in raw_trials():
            yield t.label.split("-")[-1], t.suite, t.run, t.graphs, None
    for group in ("", "transfer", "validation"):
        if not group and reader == "roles":
            continue
        archive = BASE / group / reader
        saved = read(archive / "results.json")
        for g, suite, n, readings, _ in graph_runs(archive):
            record = saved[g]["runs"][n - 1]
            yield g, suite, n, readings["M"], record["M_revision"]


def analysis(reader):
    record = defaultdict(
        lambda: {
            "runs": [],
            "outcomes": Counter(),
            "structural_misses": Counter(),
            "meaning_only": Counter(),
            "by_genre": defaultdict(list),
        }
    )
    for group, suite, n, graphs, revision in runs(reader):
        assert len(graphs) == SIZES[group]
        report = score_fidelity(suite, {"predictions": graphs})
        if revision:
            assert report.prediction_revision == revision
        for label in [group] + (["separate", "joint"] if group == "validation" else []):
            block = record[label]
            assert len(block["runs"]) == n - 1
            batch = {"passages": {}, "revision": report.prediction_revision}
            for k, c in report.cases.items():
                if label != group and (k[1] in "123") != (label == "separate"):
                    continue
                structure = mismatch(suite.cases[k].reference, graphs[k])
                for unit in c.trials.values():
                    block["outcomes"][issue(unit)] += 1
                    if not unit.verdicts or not unit.paths:
                        block["structural_misses"][structure] += 1
                    elif unit.meaning_issues:
                        problems = {q.split(" ")[0] for q in unit.meaning_issues}
                        specific = problems - {"different", "unassessed"}
                        block["meaning_only"][" + ".join(sorted(specific or problems))] += 1
                batch["passages"][k] = {
                    "total": c.passed.total,
                    "structure": structure,
                    "passed": c.passed.count,
                    "verdicts": sum(t.verdicts for t in c.trials.values()),
                    "paths": sum(t.paths for t in c.trials.values()),
                    "fp": sum(t.false_supports for t in c.trials.values()),
                    "negatives": sum(t.negative_endpoints for t in c.trials.values()),
                    "decisive": sum(t.decisive for t in c.trials.values()),
                    "recovered": sum(t.decisive and t.passed for t in c.trials.values()),
                }
                block["by_genre"][c.genre].append(c.passed.rate)
            block["runs"].append(batch)
    for group, item in record.items():
        rows = [c for run in item["runs"] for c in run["passages"].values()]
        assert len(rows) == 3 * SIZES.get(group, 21)
        macro = {m: mean(c[m] / c["total"] for c in rows) for m in STATS}
        pooled = {
            m: sum(c[m] for c in rows)
            for m in (*STATS, "fp", "decisive", "recovered", "total", "negatives")
        }
        assert pooled["total"] == sum(item["outcomes"].values())
        assert pooled["total"] - pooled["passed"] == sum(
            item["structural_misses"].values()
        ) + sum(item["meaning_only"].values())
        item.update(macro=macro, pooled=pooled)
        item["by_genre"] = {k: mean(v) for k, v in item["by_genre"].items()}
        print(reader, group, *(f"{macro[m]:.2%}" for m in STATS), dict(item["outcomes"]))
    return dict(record)


def run():
    selected = select()
    assert read(BASE / "final-selection.json") == selected
    trial = selected["profile"]
    original = analysis("roles")
    candidate = analysis(trial)
    paired = {}
    for key in original:
        result = {m: comparison(original, candidate, key, m) for m in STATS}
        print(
            key,
            *(f"{m} {r['mean']:+.2%}" for m, r in result.items()),
            result["passed"]["won_tied_lost"],
        )
        paired[key] = result
    return {"profile": trial, "baseline": original, "candidate": candidate, "paired": paired}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    opts = cli.parse_args()
    data = run()
    path = BASE / "final-results.json"
    if opts.check:
        if data != read(path):
            raise SystemExit("Replayed scores or diagnostics differ")
    else:
        path.write_text(dump(data))
