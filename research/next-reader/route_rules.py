"""Compare whole readings chosen by their treatment of a quoted rule."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from statistics import mean

from checked_study import ROOT, readings
from last_comparison import runs
from reader_study import BASE, comparison, digest, dump, graph_runs, read
from rule_match import compare_rule_roles

from holdsup import score_fidelity

HERE = BASE / "routing"
ARMS = ("checked", "roles", "grounded", "match", "always", "match_roles")
METRICS = ("passed", "paths", "verdicts")


def batches():
    """Three single methods on identical passages, including the late control."""
    alternatives = defaultdict(dict)
    for reader in ("roles", "grounded"):
        for group, _, n, graphs, _ in runs(reader):
            alternatives[group, n][reader] = graphs
        extra = HERE / reader if reader == "grounded" else BASE / "prospective" / reader
        for group, _, n, stages, _ in graph_runs(extra):
            assert group == "prospective"
            alternatives[group, n][reader] = stages["M"]
    for collection in ("known", "transfer", "validation", "prospective"):
        for g, s, n, stages, _ in readings(collection):
            methods = {"checked": stages["final"]} | alternatives.pop((g, n))
            assert all(
                method.keys() == methods["checked"].keys() for method in methods.values()
            )
            yield g, s, n, methods
    assert not alternatives


def choose(first, second, *, any_warrant=False):
    if first is None or second is None:
        return False
    if not any(step.warrant_quote for step in first.steps.values()):
        return False
    return any_warrant or bool(compare_rule_roles(first, second))


def selections(methods):
    first = methods["checked"]
    flags = {}
    selected = {}
    for name, control in (
        ("match", "grounded"),
        ("always", "grounded"),
        ("match_roles", "roles"),
    ):
        selected[name] = {}
        flags[name] = []
        for k, graph in first.items():
            other = methods[control][k]
            use = choose(graph, other, any_warrant=name == "always")
            if use:
                flags[name].append(k)
            selected[name][k] = other if use else graph
    return selected, flags


def measure(report):
    return {
        k: {
            "passed": row.passed.count,
            "total": row.passed.total,
            "paths": sum(t.paths for t in row.trials.values()),
            "verdicts": sum(t.verdicts for t in row.trials.values()),
            "false_accepts": sum(t.false_supports for t in row.trials.values()),
            "negatives": sum(t.negative_endpoints for t in row.trials.values()),
            "decisive": sum(t.decisive for t in row.trials.values()),
            "decisive_correct": sum(t.decisive and t.passed for t in row.trials.values()),
        }
        for k, row in report.cases.items()
    }


def aggregate(rows):
    pooled = Counter()
    for row in rows:
        pooled.update(row)
    return dict(pooled) | {"macro_" + m: mean(r[m] / r["total"] for r in rows) for m in METRICS}


def finish(group, records):
    table = {}
    for mode in ARMS:
        batches = [{"passages": r[mode]} for r in records]
        rows = [row for batch in batches for row in batch["passages"].values()]
        assert len(batches) == 3
        summary = aggregate(rows)
        data = table[mode] = {"summary": summary, "runs": batches}
        if mode != "checked":
            data["paired"] = {
                metric: comparison({group: table["checked"]}, {group: data}, group, metric)
                for metric in METRICS
            }
            for metric in METRICS:
                diff = (
                    summary["macro_" + metric] - table["checked"]["summary"]["macro_" + metric]
                )
                assert abs(diff - data["paired"][metric]["mean"]) < 1e-12
    for key in ARMS:
        table[key].pop("runs")
    return table


def verify_inputs():
    for line in (HERE / "inputs.sha256").read_text().splitlines():
        expected, path = line.split("  ", 1)
        assert digest((BASE.parents[1] / path).read_bytes()) == expected, path


def analyze():
    verify_inputs()
    stored = read(ROOT / "all.json")
    output = {"selection": {}, "table": {}}
    data = defaultdict(list)
    for g, suite, n, methods in batches():
        choices, flags = selections(methods)
        records = {}
        revisions = {}
        for reader, graphs in methods.items():
            scored = score_fidelity(
                suite, {"predictions": {k: v for k, v in graphs.items() if v is not None}}
            )
            records[reader] = measure(scored)
            revisions[reader] = scored.prediction_revision
        planned = [
            k
            for k, graph in methods["checked"].items()
            if graph and any(t.warrant_quote for t in graph.steps.values())
        ]
        changed = {}
        for name, subset in choices.items():
            control = "roles" if name == "match_roles" else "grounded"
            records[name] = {}
            for k, graph in subset.items():
                source = control if k in flags[name] else "checked"
                assert graph is methods[source][k]
                records[name][k] = records[source][k]
                if k in flags[name]:
                    changed.setdefault(k, {"checked": records["checked"][k]})[name] = records[
                        name
                    ][k]
        assert n == len(data[g]) + 1
        data[g].append(records)
        output["selection"].setdefault(g, []).append(
            {
                "suite": scored.suite_revision,
                "revisions": revisions,
                "request": planned,
                "switches": flags,
                "changed": changed,
            }
        )
    assert data.keys() == stored["groups"].keys()
    merged = [
        {
            mode: {f"{g}-{k}": v for g in data for k, v in data[g][i][mode].items()}
            for mode in ARMS
        }
        for i in range(3)
    ]
    for group, b in [("all", merged), *data.items()]:
        section = output["table"][group] = finish(group, b)
        for key, entry in section.items():
            stats = entry["summary"]
            print(
                group,
                key,
                *(f"{stats['macro_' + m]:.2%}" for m in METRICS),
                stats["false_accepts"],
                stats["decisive_correct"],
                flush=True,
            )
    for mode in ("roles", "checked"):
        original = stored[mode]
        result = output["table"]["all"][mode]["summary"]
        assert abs(result["macro_passed"] - original["macro"]) < 1e-12
        assert result["total"] == original["probes"]
        for m in (
            "passed",
            "paths",
            "verdicts",
            "negatives",
            "false_accepts",
            "decisive_correct",
            "decisive",
        ):
            assert result[m] == original[m]
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    opts = cli.parse_args()
    path = HERE / "results.json"
    result = analyze()
    if opts.check:
        if read(path) != result:
            raise SystemExit("different second-reader results")
    else:
        path.write_text(dump(result))
