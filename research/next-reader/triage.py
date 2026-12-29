"""Measure whether disagreement can prioritize reviews without seeing answer keys."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from statistics import mean

from attacks.archive import raw_trials
from checked_study import ROOT, readings
from reader_study import BASE, digest, dump, graph_runs, read

from holdsup import review_passages

HERE = BASE / "triage"


def flag(graphs):
    """Compare as supplied. Proposal text, author, topic and reference never enter."""
    result = review_passages({"readings": graphs})
    if result.issues:
        return "claims"
    return "links" if result.differences else "agree"


def decisions(rows, control):
    result = []
    assert len(rows) == len(control) == 3
    for i, current in enumerate(rows):
        other = rows[(i + 1) % 3]
        result.append(
            {
                "pair": flag({"current": current, "other": other}),
                "roles": flag({"current": current, "other": control[i]}),
            }
        )
    # Equality of whole graphs after alignment is symmetric and transitive.
    # Compare all three directly to keep the issue label unambiguous.
    triple = flag({f"draw{n}": graph for n, graph in enumerate(rows, 1)})
    assert (triple == "agree") == all(r["pair"] == "agree" for r in result)
    for row in result:
        row["triple"] = triple
    return result


def mark():
    checked = defaultdict(list)
    roles = defaultdict(list)
    for group in ("known", "transfer", "validation", "prospective"):
        for g, _, n, graphs, _ in readings(group):
            for k, graph in graphs["final"].items():
                assert graph and n == len(checked[g, k]) + 1
                checked[g, k].append(graph)
        if group != "known":
            for g, _, n, stages, _ in graph_runs(BASE / group / "roles"):
                for k, graph in stages["M"].items():
                    assert graph and n == len(roles[g, k]) + 1
                    roles[g, k].append(graph)
    for batch in raw_trials():
        g = batch.label.split("-")[-1]
        for k, graph in batch.graphs.items():
            assert graph and batch.run == len(roles[g, k]) + 1
            roles[g, k].append(graph)
    assert roles.keys() == checked.keys() and len(checked) == 168
    return {key: decisions(group, roles[key]) for key, group in checked.items()}


def summarize(rows):
    output = {"readings": len(rows)}
    if not rows:
        return output
    for key in ("passed", "paths", "verdicts"):
        output["macro_" + key] = mean(r[key] / r["total"] for r in rows)
    for key in ("passed", "total", "false_accepts", "negatives"):
        output[key] = sum(r[key] for r in rows)
    output["missed"] = output["total"] - output["passed"]
    output["no_passes"] = sum(r["passed"] == 0 for r in rows)
    return output


def contrast(rows, method):
    groups = defaultdict(list)
    labels = Counter()
    for r in rows:
        label = r[method]
        labels[label] += 1
        groups["agree" if label == "agree" else "flagged"].append(r)
    return {"labels": dict(labels), **{k: summarize(groups[k]) for k in ("agree", "flagged")}}


def analyze():
    marks = mark()
    data = read(ROOT / "diagnosis.json")
    overall = read(ROOT / "all.json")["checked"]
    details = defaultdict(list)
    for (g, k), labels in marks.items():
        runs = [r for r in data[g]["passages"] if r["case"] == k]
        assert [r["run"] for r in runs] == [1, 2, 3]
        for r, flag_set in zip(runs, labels, strict=True):
            combined = {"collection": g, **r, **flag_set}
            details[g].append(combined)
            if g == "validation":
                details["separate" if k[1] in "123" else "joint"].append(combined)
            details["all"].append(combined)
    all_rows = summarize(details["all"])
    assert all_rows["total"] == overall["probes"]
    assert all_rows["passed"] == overall["passed"]
    assert all_rows["false_accepts"] == overall["false_accepts"]
    assert abs(all_rows["macro_passed"] - overall["macro"]) < 1e-12
    output = {}
    for g, rows in details.items():
        data = output[g] = {"original": summarize(rows)}
        for method in ("pair", "triple", "roles"):
            c = data[method] = contrast(rows, method)
            a, b = c["agree"], c["flagged"]
            assert a.get("total", 0) + b.get("total", 0) == data["original"]["total"]
            print(
                g,
                method,
                a["readings"],
                b["readings"],
                f"{a.get('macro_passed', 0):.2%}",
                f"{b.get('macro_passed', 0):.2%}",
                b.get("missed", 0),
                data["original"]["missed"],
            )
    return {
        "plan": digest((HERE / "plan.md").read_bytes()),
        "summary": output,
        "readings": details["all"],
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    output = analyze()
    target = HERE / "results.json"
    if args.check:
        if read(target) != output:
            raise SystemExit("Review flags or outcomes changed")
    else:
        target.write_text(dump(output))
