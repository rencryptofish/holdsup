"""Explain the frozen validation results. Only read files and print counts."""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from holdsup import score_fidelity
from holdsup.extraction import _measure

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from reader_study import BASE, graph_runs, pools, read


def reconstructed(graph):
    return {k for k, c in graph.claims.items() if c.origin == "reconstructed"}


def profile(ref):
    hidden = reconstructed(ref)
    derived = {s.conclusion for s in ref.steps.values()} - {ref.thesis}
    return Counter(
        passages=1,
        words=len(ref.source.text.split()),
        stated=len(ref.claims) - len(hidden),
        reconstructed=len(hidden),
        passages_with_reconstruction=bool(hidden),
        multiple_reconstructions=len(hidden) > 1,
        inferred_theses=ref.thesis in hidden,
        inferred_intermediates=len(derived & hidden),
        inferred_attackers=len(hidden & {o.by for o in ref.objections.values()}),
        questions=sum((c.quote or "").endswith("?") for c in ref.claims.values()),
        steps=len(ref.steps),
        linked=sum(len(s.inputs) > 1 for s in ref.steps.values()),
        stated_warrants=sum(bool(s.warrant_quote) for s in ref.steps.values()),
        objections=len(ref.objections),
        undercuts=sum(o.kind == "undercut" for o in ref.objections.values()),
    )


def arms(k):
    return "separate" if k[1] in "123" else "joint"


def main():
    saved = read(BASE / "final-results.json")
    suite = pools("validation")["validation"]
    oracle = score_fidelity(suite, baseline="reference")
    assert oracle.summary.score == 1
    counts = defaultdict(lambda: defaultdict(Counter))
    traces = {}
    for k, case in suite.cases.items():
        ref, row = case.reference, oracle.cases[k]
        hidden = reconstructed(ref)
        totals = counts[arms(k)]["reference"]
        totals.update(profile(ref))
        counts[arms(k)]["reference " + k[:2]].update(profile(ref))
        for probe, t in row.trials.items():
            nodes = set(row.expected[t.before].claims) | set(row.expected[t.after].claims)
            traces[k, probe] = nodes & hidden
            totals.update(
                probes=1,
                decisive=t.decisive,
                implicit_trace=bool(nodes & hidden),
                implicit_changed=bool(hidden & set(t.changed_inputs)),
            )

    for model, role in [("roles", "baseline"), ("grounded", "candidate")]:
        archive = BASE / "validation" / model
        result = read(archive / "results.json")["validation"]
        for _, data, n, graphs, reviews in graph_runs(archive):
            scored = score_fidelity(data, {"predictions": graphs["M"]})
            assert scored.suite_revision == oracle.suite_revision == result["suite_revision"]
            assert scored.prediction_revision == result["runs"][n - 1]["M_revision"]
            assert reviews == result["runs"][n - 1]["reviews"]
            for k, row in scored.cases.items():
                group = arms(k)
                ref, arg = suite.cases[k].reference, graphs["M"][k]
                assert row.status == "scored"
                record = saved[role][group]["runs"][n - 1]
                assert record["revision"] == scored.prediction_revision
                trials = list(row.trials.values())
                for metric in ("passed", "paths", "verdicts"):
                    assert (
                        sum(getattr(t, metric) for t in trials) == record["passages"][k][metric]
                    )

                match = _measure(k, "primary", ref, arg, [], {})
                errors = Counter(e.kind for e in row.reading.errors)
                hidden = reconstructed(ref)
                missing = hidden - set(match.claims.values())
                anchored = set(ref.claims) - hidden
                both_inferred = ref.thesis in hidden and arg.thesis in reconstructed(arg)
                stats = counts[group][model]
                stats.update(
                    graphs=1,
                    inferred=len(reconstructed(arg)),
                    missing_inferred=len(missing),
                    quoted_matched=len(anchored & set(match.claims.values())),
                    thesis_matched=not errors["thesis"],
                    unaligned_inferred_thesis=both_inferred and bool(errors["thesis"]),
                    steps=len(arg.steps),
                    same_step_count=len(ref.steps) == len(arg.steps),
                    matched_steps=len(ref.steps) - errors["grouping"],
                    all_steps_exact=not (errors["grouping"] or errors["extra_step"]),
                    objections=len(arg.objections),
                    matched_objections=len(ref.objections) - errors["missed_objection"],
                    all_objections_exact=not (
                        errors["missed_objection"] or errors["extra_objection"]
                    ),
                    structure_exact=row.reading.structure_exact,
                    all_paths=all(t.paths for t in trials),
                )
                for probe, t in row.trials.items():
                    traced = traces[k, probe]
                    tag = "inferred" if traced else "stated"
                    absent = traced & missing
                    assert not (absent and t.paths)
                    stats.update(
                        missing_inferred_in_trace=bool(absent),
                        missing_another_if_thesis_aligned=both_inferred
                        and bool(absent - {ref.thesis}),
                        wording_only=t.paths
                        and t.verdicts
                        and any(q.startswith("meaning_unassessed ") for q in t.meaning_issues),
                    )
                    for split in [tag, "decisive" if t.decisive else "stable", k[:2], k]:
                        counts[group][model + " " + split].update(
                            probes=1, verdicts=t.verdicts, paths=t.paths, passed=t.passed
                        )
    return counts


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, sort_keys=True))
