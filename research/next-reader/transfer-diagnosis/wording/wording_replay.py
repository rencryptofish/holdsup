"""Replay two attribution conventions on frozen readings with the original v1 score."""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from wording_review import propose_reports

from holdsup import score_fidelity

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from attacks.archive import raw_trials  # noqa: E402
from meaning.metadata import propose  # noqa: E402
from reader_study import AUDIT, BASE, digest, dump, graph_runs, read  # noqa: E402


def verified(root):
    record = read(root / "results.json")
    for file, expected in record["checksums"].items():
        assert digest((root / file).read_bytes()) == expected
    return record


def batches():
    verified(AUDIT / "gpt-6.3")
    for b in raw_trials():
        yield "roles/" + b.label.split("-")[-1], b.suite, b.graphs, b.score(b.graphs)
    for name in ("focused", "transfer/roles", "transfer/focused"):
        root = BASE / name
        record = verified(root)
        for group, suite, n, readings, _ in graph_runs(root):
            graphs = readings["M"]
            base = score_fidelity(suite, {"predictions": graphs})
            assert base.prediction_revision == record[group]["runs"][n - 1]["M_revision"]
            assert base.suite_revision == record[group]["suite_revision"]
            yield root.name + "/" + group, suite, graphs, base


def proposals(graph):
    if graph is None:
        return dict.fromkeys(["as_read", "named", "conjecture", "both", "prior"])
    named, moves = propose_reports(graph)
    for m in moves:
        assert graph.source.text[m.start : m.end].casefold() == m.speaker.casefold()
        assert graph.claims[m.claim].speaker == m.speaker
    return {
        "as_read": graph,
        "named": named,
        "conjecture": propose(graph, reporting=False).reading,
        "both": propose(named, reporting=False).reading,
        "prior": propose(graph).reading,
    }


def summarize(base, result, graphs, suggestions):
    rows = Counter()
    changed = {}
    for k, before in base.cases.items():
        after = result.cases[k]
        assert after.status == before.status and before.observed == after.observed
        original, proposed = graphs[k], suggestions[k]
        if original != proposed:
            rows["readings_edited"] += 1
            for claim_id, claim in original.claims.items():
                other = proposed.claims[claim_id]
                if claim.speaker != other.speaker:
                    rows["speaker_edits"] += 1
                if claim.meaning != other.meaning:
                    rows["degree_edits"] += 1
                assert (
                    claim.model_copy(
                        update={"speaker": other.speaker, "meaning": other.meaning}
                    )
                    == other
                )
            assert original.model_copy(update={"claims": proposed.claims}) == proposed
        for key, old in before.trials.items():
            new = after.trials[key]
            assert (new.paths, new.verdicts) == (old.paths, old.verdicts)
            rows.update(
                gained=int(new.passed and not old.passed),
                lost=int(old.passed and not new.passed),
                meaning_lost=int(old.meaning and not new.meaning),
            )
            if new.verdicts and new.paths and not new.meaning:
                rows["meaning_only"] += 1
                kinds = {i.split()[0] for i in new.meaning_issues}
                if "meaning_unassessed" in kinds:
                    rows[
                        "wording_with_other_errors"
                        if kinds - {"meaning_unassessed", "unassessed"}
                        else "wording_alone"
                    ] += 1
        delta = after.passed.count - before.passed.count
        if delta:
            changed[k] = delta
    return {
        "full": result.summary.score,
        "passed": result.summary.probes.count,
        "probes": result.summary.probes.total,
        **rows,
        "changed": changed,
    }


def replay():
    out = defaultdict(lambda: defaultdict(list))
    for name, suite, graphs, base in batches():
        alternatives = {k: proposals(g) for k, g in graphs.items()}
        for profile in next(iter(alternatives.values())):
            alt = {k: v[profile] for k, v in alternatives.items()}
            report = base if graphs == alt else score_fidelity(suite, {"predictions": alt})
            out[name][profile].append(summarize(base, report, graphs, alt))
    summary = {}
    for name, profiles in out.items():
        summary[name] = {}
        for profile, runs in profiles.items():
            assert len(runs) == 3
            delta = Counter()
            counts = Counter()
            for run in runs:
                delta.update(run["changed"])
                counts.update({k: v for k, v in run.items() if k not in ("changed", "full")})
            row = summary[name][profile] = {
                **counts,
                "full": mean(run["full"] for run in runs),
                "by_run": [run["full"] for run in runs],
                "passage_deltas": dict(delta),
            }
            print(name, profile, f"{row['full']:.2%}", row["gained"], row["lost"])
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    path = HERE / "replay.json"
    args = parser.parse_args()
    data = dump(replay())
    if args.check:
        assert data == path.read_text()
    else:
        path.write_text(data)
