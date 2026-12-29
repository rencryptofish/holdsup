"""Replay saved predictions and compare source-only rule suggestions with the v1 scorer."""

from __future__ import annotations

import sys
from pathlib import Path

from roles import variant

from holdsup import extract_passage, score_fidelity

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "path-audit"))

from contrasts import FOLDER, fingerprint, jobs, make_suite  # noqa: E402
from path_inputs import HERE as AUDIT  # noqa: E402
from path_inputs import dump, inputs, read  # noqa: E402
from raw_scores import combine, summarize  # noqa: E402
from raw_study import ARMS, SEEDS, collections, unpack  # noqa: E402


def raw_groups(archive, arms=ARMS):
    suites = collections()
    drafts = unpack(suites, "D", read(archive / "drafts.json"))
    reviews = unpack(suites, "M", read(archive / "reviews.json"), drafts)
    for group, suite in suites.items():
        for arm in arms:
            rows = []
            for n in range(1, len(SEEDS) + 1):
                graphs = {}
                for k, src in suite.passages("held_out").items():
                    idx = n, arm, (group, k)
                    d = {"D": drafts[idx], "M": reviews[idx]}
                    run = extract_passage(src, reviews=["M"], responses=d)
                    graphs[k] = run.readings["M"] or run.readings["D"]
                rows.append(graphs)
            yield f"{archive.name}.{group}.{arm}", suite, "held_out", rows


def controls():
    suite = make_suite()
    manifest = read(FOLDER / "manifest.json")
    responses = read(FOLDER / "responses.json")
    packets = list(jobs(suite))
    for arm in ARMS:
        rows = []
        for n in range(1, 4):
            graphs = {}
            for name, ids, files in packets:
                if not name.startswith(str(n)) or not name.endswith(arm):
                    continue
                assert manifest[name] == fingerprint(ids, files)
                for tick, key in ids.items():
                    src = suite.cases[key].reference.source
                    raw = responses[name][tick]
                    graphs[key] = extract_passage(src, responses={"D": raw}).readings["D"]
            rows.append(graphs)
        yield f"controls.{arm}", suite, "held_out", rows


def cohorts():
    for name in ("gpt-6.3", "replay"):
        yield from raw_groups(AUDIT / name)
    yield from controls()
    for name, group in inputs().items():
        yield f"archive.{name}", group.suite, group.split, [group.graphs]


def evaluate(suite, split, rows):
    results = {}
    revisions = {}
    for label, method in (
        ("original", None),
        ("gated", variant),
        ("all", lambda g: variant(g, lambda _: True)),
    ):
        metrics = []
        changed = []
        for run, graphs in enumerate(rows, 1):
            alt = {k: method(g) if method else g for k, g in graphs.items()}
            report = score_fidelity(suite, {"predictions": alt}, split=split)
            if method is None:
                revisions[run] = report
            old = revisions[run]
            metrics.append(summarize(report))
            for k, c in report.cases.items():
                if alt[k] == graphs[k]:
                    continue
                original = old.cases[k]
                changed.append(
                    {
                        "run": run,
                        "passage": k,
                        "full_delta": c.passed.count - original.passed.count,
                        "verdict_delta": sum(t.verdicts for t in c.trials.values())
                        - sum(t.verdicts for t in original.trials.values()),
                        "path_delta": sum(t.paths for t in c.trials.values())
                        - sum(t.paths for t in original.trials.values()),
                    }
                )
        results[label] = {"summary": combine(metrics), "changed": changed}
    return results


if __name__ == "__main__":
    data = {}
    for name, suite, split, rows in cohorts():
        result = evaluate(suite, split, rows)
        data[name] = result
        print(name)
        for label, row in result.items():
            m = row["summary"]
            print(
                label,
                len(row["changed"]),
                f"full {m['macro']:.2%}, paths {m['macro_path']:.2%}, "
                f"verdict {m['macro_verdict']:.2%}, fp {m['false_accepts']}",
            )
    (HERE / "roles.json").write_text(dump(data))
