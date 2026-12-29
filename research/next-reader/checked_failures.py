"""Decompose the self-tested readings into visible and unspoken dependencies."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from statistics import mean

from checked_study import ROOT, readings
from last_comparison import mismatch
from reader_study import dump, read, summarize

from holdsup import score_fidelity
from holdsup.extraction import _measure


def diagnose():
    rows = defaultdict(
        lambda: dict(
            graphs=Counter(),
            traces=defaultdict(Counter),
            misses=Counter(),
            passages=[],
            by_case=defaultdict(Counter),
        )
    )
    for collection in ("known", "transfer", "validation", "prospective"):
        saved = read(ROOT / collection / "results.json")
        for group, suite, n, stages, log in readings(collection):
            graphs = stages["final"]
            result = score_fidelity(suite, {"predictions": graphs})
            official = saved[group]["final"]["runs"][n - 1]
            assert (
                result.prediction_revision == official["revision"]
                and summarize(result) == official["summary"]
            )
            for k, r in result.cases.items():
                assert r.status == "scored"
                labels = [group] + (
                    ["separate" if k[1] in "123" else "joint"] if group == "validation" else []
                )
                ref = suite.cases[k].reference
                graph = graphs[k]
                hidden = {key for key, c in ref.claims.items() if c.origin == "reconstructed"}
                mapping = _measure(k, "primary", ref, graph, [], {}).claims
                errors = Counter(e.kind for e in r.reading.errors)
                structural = mismatch(ref, graph)
                for name in labels:
                    data = rows[name]
                    data["graphs"].update(
                        readings=1,
                        structure=r.reading.structure_exact,
                        steps_exact=not (errors["grouping"] or errors["extra_step"]),
                        implicit_expected=len(hidden),
                        implicit_found=sum(
                            c.origin == "reconstructed" for c in graph.claims.values()
                        ),
                        implicit_aligned=len(hidden & set(mapping.values())),
                        stated_expected=len(ref.claims) - len(hidden),
                        stated_aligned=len(
                            (ref.claims.keys() - hidden) & set(mapping.values())
                        ),
                        expected_attacks=len(ref.objections),
                        matched_attacks=len(ref.objections) - errors["missed_objection"],
                        internally_consistent=log[k]["consistent"],
                    )
                    totals = Counter()
                    for t in r.trials.values():
                        trace = set(r.expected[t.before].claims) | set(
                            r.expected[t.after].claims
                        )
                        involved = hidden & trace
                        category = "inferred" if involved else "stated"
                        tally = Counter(
                            total=1,
                            paths=t.paths,
                            verdicts=t.verdicts,
                            passed=t.passed,
                            unassessed=t.unassessed,
                            wrong_path=t.verdicts and not t.paths,
                            meaning_only=t.paths and t.verdicts and not t.meaning,
                            missing=bool(involved - set(mapping.values())),
                            false_accepts=t.false_supports,
                            negatives=t.negative_endpoints,
                            decisive=t.decisive,
                            recovered=t.passed and t.decisive,
                        )
                        totals.update(tally)
                        data["traces"][category].update(tally)
                        if not t.passed:
                            reason = (
                                structural
                                if not t.verdicts or not t.paths
                                else "meaning "
                                + " + ".join(
                                    sorted(
                                        {q.split()[0] for q in t.meaning_issues}
                                        - {"different", "unassessed"}
                                    )
                                )
                            )
                            data["misses"][reason] += 1
                            data["by_case"][k][reason] += 1
                    data["passages"].append({"case": k, "run": n, **totals})
    for name, entry in rows.items():
        entry["macro"] = {
            k: mean(t[k] / t["total"] for t in entry["passages"])
            for k in ("passed", "paths", "verdicts")
        }
        entry["counts"] = dict(sum(entry["traces"].values(), Counter()))
        assert entry["counts"]["total"] - entry["counts"]["passed"] == sum(
            entry["misses"].values()
        )
        print(
            name,
            entry["graphs"]["structure"],
            entry["misses"].most_common(3),
            *(f"{v:.2%}" for v in entry["macro"].values()),
        )
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    path = ROOT / "diagnosis.json"
    output = diagnose()
    if args.check:
        if read(path) != output:
            raise SystemExit("diagnosis changed")
    else:
        path.write_text(dump(output))
