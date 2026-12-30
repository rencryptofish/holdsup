"""Produce private plans and source-only packets for the predeclared comparisons."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / ".holdsup-runs" / "contrast-study"
sys.path.insert(0, str(ROOT))

from benchmarks.fidelity_microtexts import corpus_paths, segments  # noqa: E402
from benchmarks.microtexts import as_argument, predicted, signature  # noqa: E402
from holdsup.contrast import ContrastInput, ContrastSession  # noqa: E402
from holdsup.contrast_review import contrast_plan, contrast_prompt  # noqa: E402
from holdsup.passage_reader import _read  # noqa: E402


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def proposals():
    return {
        "ensemble": read(ROOT / "benchmarks/microtexts.ensemble.json"),
        "draft": read(ROOT / "benchmarks/microtexts.held-out.json"),
        "independent": read(ROOT / "research/ensemble/replication-predictions.json")["answers"][
            "old"
        ]["independent"],
    }


def unique_graphs(items, key):
    distinct, seen = {}, set()
    for reader, archive in items.items():
        thesis, moves = predicted(archive[key])
        shape = thesis, frozenset(signature(moves))
        if shape not in seen:
            distinct[reader] = (thesis, moves)
            seen.add(shape)
    return distinct


def microtexts(corpus):
    items = proposals()
    files = corpus_paths(corpus, "held_out")
    assert len(files) == 94 and all(files.keys() == v.keys() for v in items.values())
    for key, path in files.items():
        # Never read the edge annotations during review.
        units = segments(ElementTree.parse(path).getroot())
        models = unique_graphs(items, key)
        yield key, {r: as_argument(units, *graph) for r, graph in models.items()}


def essays():
    # This optional adapter uses an existing source-pinned local study checkout.
    sys.path.insert(0, str(HERE.parent / "sa-astra-high"))
    from archive import decode
    from sources import NAMES, digest, source

    for name in NAMES:
        page = source(name)
        group = {}
        for arm in "ABC":
            data = read(HERE.parent / "sa-astra-high" / "readings" / f"{name}-{arm}.json")
            assert digest(page.text) == data["source_sha256"]
            graph = decode(data["requests"]["D"]["answer"]["graph"], page.text)
            group[arm] = _read(page, json.dumps(graph, ensure_ascii=False))
        yield name, group


def prepare(folder, name, group, *, targets=None, both=False):
    if len(group) == 1:
        return {"readings": list(group), "questions": 0}
    request = ContrastInput(
        readings=group, targets=targets, timeout_ms=60000, both_directions=both
    )
    session = ContrastSession(request)
    report = session.compare()
    plan = contrast_plan(session, report, limit=3)
    prompt = contrast_prompt(plan.packet)
    save(
        folder / "private" / f"{name}.json",
        {
            "request": request.model_dump(),
            "plan": plan.model_dump(),
            "report": report.model_dump(),
        },
    )
    if plan.packet.questions:
        blind = folder / "blind"
        blind.mkdir(exist_ok=True)
        (blind / f"{name}.txt").write_text(prompt)
    return {
        "readings": list(group),
        "complete": report.complete,
        "aligned": sum(len(c.ids) > 1 for c in report.claims.values()),
        "diagnostics": dict(Counter(i.code for i in report.issues)),
        "cases": dict(Counter(c.status for c in report.cases)),
        "with_witnesses": sum(c.witness is not None for c in report.cases),
        "available": plan.candidate_count,
        "questions": len(plan.packet.questions),
        "targets": [[q.target.start, q.target.end] for q in plan.packet.questions.values()],
        "comparison": report.revision,
        "packet": plan.packet.revision,
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=("micro", "essays"))
    parser.add_argument("--corpus", type=Path, default=WORK / "arg-microtexts")
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument(
        "--fresh", type=Path, help="Optional shared inventory panel for the introduction"
    )
    args = parser.parse_args()
    folder = args.work / args.study
    rows = {}
    for key, graphs in microtexts(args.corpus) if args.study == "micro" else essays():
        row = rows[key] = prepare(folder, key, graphs)
        print(key, len(graphs), row.get("cases"), row["questions"], flush=True)
        if key == "intro":
            target = graphs["A"].claims["mobilization"].quote
            start = graphs["A"].source.text.index(target)
            if [start, start + len(target)] not in row["targets"]:
                rows["example"] = prepare(
                    folder, "example", graphs, targets={"A": ["mobilization"]}
                )
    if args.fresh is not None:
        if args.study != "essays":
            raise ValueError("fresh panel belongs to essays")
        fresh = ContrastInput.from_json(args.fresh.read_bytes())
        rows["fresh"] = prepare(folder, "fresh", fresh.readings)
    save(folder / "prepared.json", rows)
    print(
        "passages (including any separate example)",
        len(rows),
        "with questions",
        sum(r["questions"] > 0 for r in rows.values()),
        "questions",
        sum(r["questions"] for r in rows.values()),
    )


if __name__ == "__main__":
    main()
