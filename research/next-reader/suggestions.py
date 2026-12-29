"""Replay the two opt-in edits on sealed readings, including any failures."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict

from last_comparison import runs
from reader_study import BASE, combine, comparison, dump, graph_runs, read, summarize
from replication.compare import suites

from holdsup import score_fidelity, suggest_passage_edits


def replay(suite, batches):
    entries = {name: {"runs": []} for name in ("original", "metadata", "rules")}
    for n, graphs, expected in batches:
        assert graphs.keys() == suite.select("held_out").keys()
        original = score_fidelity(suite, {"predictions": graphs})
        if expected:
            assert original.prediction_revision == expected
        for mode, entry in entries.items():
            assert len(entry["runs"]) == n - 1
            row = {"edits": {}, "passages": {}}
            if mode == "original":
                report = original
            else:
                proposals = {
                    k: suggest_passage_edits(g, include_rules=mode == "rules")
                    for k, g in graphs.items()
                    if g is not None
                }
                row["edits"] = {
                    k: [x.model_dump(exclude_none=True) for x in p.suggestions]
                    for k, p in proposals.items()
                    if p.suggestions
                }
                reviewed = {k: p.argument for k, p in proposals.items()}
                report = score_fidelity(suite, {"predictions": reviewed})
            changed = []
            gains, losses = [], []
            for k, case in report.cases.items():
                before = original.cases[k]
                if before.observed != case.observed:
                    changed.append(k)
                assert before.status == case.status
                for key, trial in case.trials.items():
                    if trial.passed != before.trials[key].passed:
                        (gains if trial.passed else losses).append(f"{k}/{key}")
                row["passages"][k] = {
                    "passed": case.passed.count,
                    "total": case.passed.total,
                    "paths": sum(t.paths for t in case.trials.values()),
                    "verdicts": sum(t.verdicts for t in case.trials.values()),
                }
            if mode == "metadata":
                assert not changed
            assert report.summary.probes.count - original.summary.probes.count == len(
                gains
            ) - len(losses)
            row.update(
                summary=summarize(report),
                gains=gains,
                losses=losses,
                changed_traces=changed,
                revision=report.prediction_revision,
            )
            entry["runs"].append(row)
    for name, entry in entries.items():
        rr = entry["runs"]
        assert len(rr) == 3
        entry.update(
            aggregate=combine([r["summary"] for r in rr]),
            interventions_gained=sum(len(r["gains"]) for r in rr),
            interventions_lost=sum(len(r["losses"]) for r in rr),
            readings_changed=sum(len(r["edits"]) for r in rr),
            trace_changes=sum(len(r["changed_traces"]) for r in rr),
            edits=dict(
                Counter(
                    e["kind"] for r in rr for actions in r["edits"].values() for e in actions
                )
            ),
        )
        entry["paired"] = (
            comparison(entries, entries, "original")
            if name == "original"
            else comparison(entries, {"original": entry}, "original")
        )
        a = entry["aggregate"]
        pair = entry["paired"]
        print(
            suite.name,
            name,
            f"{a['macro']:.2%} / {a['macro_path']:.2%} / {a['macro_verdict']:.2%}",
            entry["edits"],
            entry["interventions_gained"],
            entry["interventions_lost"],
            pair["won_tied_lost"],
            flush=True,
        )
    return {"suite": original.suite_revision, "options": entries}


def run():
    out = {}
    for reader in ("roles", "grounded"):
        out[reader] = {}
        grouped = defaultdict(list)
        for key, s, n, g, rev in runs(reader):
            grouped[key].append((n, g, rev))
            if n == 3:
                out[reader][key] = replay(s, grouped[key])
                official = read(BASE / "final-results.json")[
                    "baseline" if reader == "roles" else "candidate"
                ][key]
                assert [
                    r["revision"] for r in out[reader][key]["options"]["original"]["runs"]
                ] == [r["revision"] for r in official["runs"]]
        if reader == "roles":
            for key, s in suites().items():
                if key != "original":
                    out[reader]["annotation_" + key] = replay(
                        s, [(i, g, None) for i, g, rev in grouped["validation"]]
                    )
    return out


def prospective():
    folder = BASE / "prospective" / "roles"
    official = read(folder / "results.json")["prospective"]["runs"]
    batches = []
    suite = None
    for group, suite, n, graphs, _ in graph_runs(folder):
        assert group == suite.name == "prospective"
        batches.append((n, graphs["M"], official[n - 1]["M_revision"]))
    assert suite is not None
    return replay(suite, batches)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--prospective", action="store_true")
    opts = cli.parse_args()
    target = BASE / ("prospective" if opts.prospective else "") / "suggestions.json"
    result = prospective() if opts.prospective else run()
    if opts.check:
        if result != read(target):
            raise SystemExit("Replayed proposal results differ")
    else:
        target.write_text(dump(result))
