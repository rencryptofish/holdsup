"""Compare meaning proposals on frozen passages. No model calls or adjudication."""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from metadata import propose

from holdsup import extract_passage, score_fidelity

HERE = Path(__file__).resolve().parent
PARENT = HERE.parents[1] / "path-audit"
sys.path.insert(0, str(PARENT))
from contrasts import FOLDER, fingerprint, jobs, make_suite  # noqa: E402
from path_inputs import digest, dump, inputs, read  # noqa: E402
from raw_study import ARMS, SEEDS, collections, unpack  # noqa: E402

PARTS = {
    "as_read": (False, False),
    "speaker": (True, False),
    "conjecture": (False, True),
    "both": (True, True),
}


def batches():
    suites = collections()
    for arch in ("gpt-6.3", "replay"):
        folder = PARENT / arch
        rs = read(folder / "results.json")
        for filename, expected in rs["checksums"].items():
            assert digest((folder / filename).read_bytes()) == expected
        drafts = unpack(suites, "D", read(folder / "drafts.json"))
        reviews = unpack(suites, "M", read(folder / "reviews.json"), drafts)
        for group, suite in suites.items():
            for n in range(1, len(SEEDS) + 1):
                for arm in ARMS:
                    stages = {"D": {}, "M": {}}
                    for k, src in suite.passages("held_out").items():
                        key = n, arm, (group, k)
                        raw = {"D": drafts[key]}
                        if reviews.get(key) is not None:
                            raw["M"] = reviews[key]
                        r = extract_passage(src, reviews=["M"], responses=raw)
                        stages["D"][k] = r.readings["D"]
                        stages["M"][k] = r.readings["M"] or r.readings["D"]
                    for stage, graphs in stages.items():
                        assert all(graphs.values())
                        baseline = score_fidelity(suite, {"predictions": graphs})
                        assert (
                            rs[group]["runs"][n - 1][arm][stage + "_revision"]
                            == baseline.prediction_revision
                        )
                        yield f"{arch}/{group}/{arm}/{stage}", suite, graphs, baseline
    for name, batch in inputs().items():
        yield f"historical/{name}", batch.suite, batch.graphs, batch.baseline

    suite = make_suite()
    archive = read(FOLDER / "responses.json")
    manifest = read(FOLDER / "manifest.json")
    collected = defaultdict(dict)
    for name, ids, files in jobs(suite):
        assert manifest[name] == fingerprint(ids, files)
        for ticket, k in ids.items():
            src = suite.cases[k].reference.source
            d = archive[name][ticket]
            collected[name[0], name[2:]][k] = extract_passage(src, responses={"D": d}).readings[
                "D"
            ]
    for (_, arm), graphs in sorted(collected.items()):
        for label, delete in (("pairs", False), ("deletion", True)):
            keys = {k for k in suite.cases if k.startswith("D") == delete}
            tests = suite.model_copy(
                update={"cases": {k: c for k, c in suite.cases.items() if k in keys}}
            )
            selected = {k: v for k, v in graphs.items() if k in keys}
            yield (
                f"contrasts/{label}/{arm}",
                tests,
                selected,
                score_fidelity(tests, {"predictions": selected}),
            )


def diagnostics(row):
    loss = Counter()
    for t in row.trials.values():
        if not t.paths or not t.verdicts or t.passed:
            continue
        names = {i.split()[0] for i in t.meaning_issues}
        group = names & {"attribution", "modality", "unassessed", "anchor"}
        loss["+".join(sorted(group)) or "other"] += 1
    return loss


def changes(graphs):
    projected = {k: propose(g) for k, g in graphs.items()}
    return {
        "speaker": sum(len(p.attributed_sources) for p in projected.values()),
        "conjecture": sum(len(p.conjectures) for p in projected.values()),
    }


def outcomes(suite, graphs, baseline, reporting, conjecture):
    if reporting or conjecture:
        new = {
            k: propose(g, reporting=reporting, conjecture=conjecture).reading
            for k, g in graphs.items()
        }
        if new != graphs:
            result = score_fidelity(suite, {"predictions": new}, split=baseline.split)
        else:
            result = baseline
    else:
        result = baseline
    assert not (result.summary.invalid or result.summary.missing)
    stats = Counter()
    losses = Counter()
    for key, read_case in baseline.cases.items():
        case = result.cases[key]
        assert case.observed == read_case.observed
        losses.update(diagnostics(case))
        for name, t in case.trials.items():
            original = read_case.trials[name]
            assert (t.paths, t.verdicts) == (original.paths, original.verdicts)
            stats.update(
                passed=t.passed,
                total=1,
                gained=t.passed and not original.passed,
                lost=original.passed and not t.passed,
                meaning=t.meaning,
                unresolved=t.unassessed,
            )
    return {
        "counts": dict(stats),
        "losses": dict(losses),
        "macro": result.summary.score,
    }


def evaluate():
    out = {}
    for label, suite, graphs, base in batches():
        run = {name: outcomes(suite, graphs, base, *flags) for name, flags in PARTS.items()}
        col = out.setdefault(label, {"runs": [], "edited": Counter()})
        col["edited"].update(changes(graphs))
        col["runs"].append(run)
    for row in out.values():
        row["aggregate"] = {}
        for name in PARTS:
            scenarios = [r[name] for r in row["runs"]]
            total = {f: Counter() for f in ("counts", "losses")}
            for s in scenarios:
                for f in total:
                    total[f].update(s[f])
            row["aggregate"][name] = {**total, "macro": mean(s["macro"] for s in scenarios)}
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    result = evaluate()
    path = HERE / "results.json"
    if args.check:
        assert dump(result) == path.read_text()
    else:
        path.write_text(dump(result))
    for name, s in result.items():
        a = s["aggregate"]
        print(
            name,
            *[f"{v['macro']:.2%}" for v in a.values()],
            dict(s["edited"]),
            dict(a["as_read"]["losses"]),
            dict(a["both"]["losses"]),
            a["both"]["counts"]["lost"],
        )
