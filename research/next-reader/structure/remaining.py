"""Find support structure disagreements after the source-only rule check."""

from __future__ import annotations

from cohorts import AUDIT, HERE, dump, raw_groups
from roles import variant

from holdsup.extraction import _measure


def shape(graph, names):
    def display(ids):
        return " + ".join(sorted(names[key] for key in ids))

    return sorted(
        f"{display(step.premises)} [{display(step.backing)}] -> {names[step.conclusion]}"
        for step in graph.steps.values()
    )


def inspect():
    groups = {}
    for group, suite, split, rows in raw_groups(AUDIT / "gpt-6.3", ["roles"]):
        disagreements = []
        for key, case in suite.select(split).items():
            ref = case.reference
            expected = shape(ref, {k: k for k in ref.claims})
            for run, graphs in enumerate(rows, 1):
                graph = variant(graphs[key])
                assert variant(graph) == graph
                measured = _measure(key, "primary", ref, graph, [], {})
                proposed = shape(graph, measured.claims)
                if expected != proposed:
                    disagreements.append(
                        {"passage": key, "run": run, "expected": expected, "observed": proposed}
                    )
        groups[group] = {
            "support_differences": disagreements,
            "graphs": len(rows) * len(suite.select(split)),
        }
        print(group, len(disagreements), "of", groups[group]["graphs"])
    return groups


if __name__ == "__main__":
    (HERE / "remaining.json").write_text(dump(inspect()))
