"""Explain v1 misses without changing labels, accepting paraphrases or altering scores."""

from __future__ import annotations

from collections import Counter, defaultdict

from attacks.archive import raw_trials
from path_inputs import dump, read
from reader_study import BASE, comparison, graph_runs

from holdsup import score_fidelity


def issue(t):
    if not t.verdicts:
        return "verdict"
    if not t.paths:
        return "path"
    if t.meaning:
        return "pass"
    for marker, why in [
        ("meaning_unassessed ", "wording"),
        ("anchor ", "missing"),
        ("attribution ", "speaker"),
        ("modality ", "certainty"),
    ]:
        if any(q.startswith(marker) for q in t.meaning_issues):
            return why
    return "other_meaning"


def results_for(name, archive=None):
    cases = defaultdict(
        lambda: {
            "runs": [],
            "outcomes": Counter(),
            "by_genre": defaultdict(Counter),
            "by_author": defaultdict(Counter),
        }
    )
    if archive is None:
        batches = ((t.label.split("-")[-1], t.run, t.suite, t.graphs) for t in raw_trials())
    else:
        batches = ((g, n, s, r["M"]) for g, s, n, r, _ in graph_runs(archive))
    for group, _run, suite, graphs in batches:
        report = score_fidelity(suite, {"predictions": graphs})
        row = cases[group]
        losses = Counter()
        counts = {}
        for key, c in report.cases.items():
            categories = Counter(issue(t) for t in c.trials.values())
            losses.update(categories)
            counts[key] = {
                "passed": c.passed.count,
                "total": c.passed.total,
                "verdicts": sum(t.verdicts for t in c.trials.values()),
                "paths": sum(t.paths for t in c.trials.values()),
            }
            for summary in [row["by_genre"][c.genre]] + (
                [row["by_author"][key.partition("_")[0]]] if group == "transfer" else []
            ):
                summary["n"] += 1
                summary["full"] += c.passed.rate
                summary["paths"] += counts[key]["paths"] / c.passed.total
                summary["verdicts"] += counts[key]["verdicts"] / c.passed.total
        assert losses["pass"] == report.summary.probes.count
        row["outcomes"].update(losses)
        row["runs"].append(
            {"outcomes": losses, "passages": counts, "revision": report.prediction_revision}
        )
    for group, row in cases.items():
        for field in ("by_genre", "by_author"):
            row[field] = {
                k: {m: totals[m] / totals["n"] for m in ("full", "paths", "verdicts")}
                for k, totals in row[field].items()
            }
        print(name, group, dict(row["outcomes"]))
    return dict(cases)


def compare(first, second):
    return {
        group: {
            metric: comparison(first, second, group, metric)
            for metric in ("passed", "paths", "verdicts")
        }
        for group in first
    }


def main():
    choice = read(BASE / "selection.json")["profile"]
    historical = results_for("previous")
    candidate = results_for(choice, BASE / choice)
    blinded = BASE / "transfer"
    a = results_for("previous", blinded / "roles")
    b = results_for(choice, blinded / choice)
    for corpus, archive in [
        (candidate, BASE / choice),
        (a, blinded / "roles"),
        (b, blinded / choice),
    ]:
        saved = read(archive / "results.json")
        for g, section in corpus.items():
            for row, old in zip(section["runs"], saved[g]["runs"], strict=True):
                assert row["revision"] == old["M_revision"]
    for g, section in historical.items():
        for row, old in zip(
            section["runs"],
            read(BASE.parent / "path-audit" / "gpt-6.3" / "results.json")[g]["runs"],
            strict=True,
        ):
            assert row["revision"] == old["roles"]["M_revision"]
    report = {
        "baseline": historical | a,
        "candidate": candidate | b,
        "paired": compare(historical, candidate) | compare(a, b),
    }
    for g, metrics in report["paired"].items():
        for field, stats in metrics.items():
            print(g, field, stats["mean"], stats["passage_resampling"], stats["won_tied_lost"])
    return report


if __name__ == "__main__":
    (BASE / "diagnostics.json").write_text(dump(main()))
