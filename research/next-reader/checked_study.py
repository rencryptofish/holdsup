"""Generate source-only batches for extract_with_checks and replay the returned graphs."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from reader_study import (
    BASE,
    PROTOCOL,
    SEEDS,
    combine,
    comparison,
    digest,
    dump,
    fingerprint,
    packets,
    pools,
    read,
    summarize,
    unique,
)

from holdsup import FidelitySubmission, extract_with_checks, score_fidelity

ROOT = BASE / "self-check"


def settings(collection):
    return {
        k: PROTOCOL[k] for k in ("model_override", "reasoning_effort", "fork_turns", "runner")
    } | {
        "collection": collection,
        "seeds": list(SEEDS),
        "examples": 0,
        "batch_message": PROTOCOL["batch_message"].replace(
            "all 21 tickets", "all assigned tickets"
        ),
    }


def calls(collection, stage, first=None):
    suites = pools(collection)
    passages = {(g, k): t for g, s in suites.items() for k, t in s.passages().items()}
    for i, (run, part, keys, _) in enumerate(packets(suites, "roles", "D"), 1):
        assert len(keys) == 21
        contents = []
        tickets = {}
        intro = tail = ""
        for tick, key in keys.items():
            supplied = {}
            if stage == "R":
                answer = first.get((run, key))
                if answer is None:
                    continue
                supplied["D"] = answer
            result = extract_with_checks(passages[key], responses=supplied)
            if stage not in result.pending:
                continue
            a, b, c = result.pending[stage].rsplit("\n\n", 2)
            assert not intro or (intro, tail) == (a, c)
            intro, tail = a, c
            tickets[tick] = key
            contents.append(json.dumps([tick, json.loads(b)], ensure_ascii=False))
        if tickets:
            yield (
                i,
                run,
                f"{stage}{run}{part}",
                tickets,
                {
                    "instructions.txt": intro + "\n",
                    "passages.jsonl": "\n".join(contents) + "\n",
                    "suffix.txt": tail + "\n",
                },
            )


def without_tests(instructions):
    """Drop only the request for tests, keeping the source and graph task."""
    prefix, separator, _ = instructions.partition('\n\n"tests" is an array')
    assert separator and prefix.count('"tests"') == 1
    return (
        prefix.replace('"interpretation", "graph", "tests"', '"interpretation", "graph"') + "\n"
    )


def answers(collection, stage, folder=None, *, prepare=False, ablation=False, blend=False):
    if (ablation or blend) and stage != "D":
        raise ValueError("single draft only in the ablation")
    store = (BASE / "ablation" if ablation else BASE / "blend" if blend else ROOT) / collection
    if prepare and stage == "D":
        store.mkdir(parents=True, exist_ok=True)
        with (store / "settings.json").open("x") as out:
            out.write(dump(settings(collection)))
    if read(store / "settings.json") != settings(collection):
        raise ValueError("settings changed")
    first = answers(collection, "D") if stage == "R" else None
    path = store / ("drafts.json" if stage == "D" else "corrections.json")
    saved = {} if folder else read(path)
    expected = set()
    results = {}
    for i, n, name, keys, files in calls(collection, stage, first):
        if ablation:
            files["instructions.txt"] = without_tests(files["instructions.txt"])
        if blend:
            extra = (BASE / "blend" / "extra.txt").read_text().strip()
            files["instructions.txt"] = files["instructions.txt"].replace(
                '\n\n"tests" is an array', "\n\n" + extra + '\n\n"tests" is an array'
            )
            assert extra in files["instructions.txt"]
        expected.add(name)
        if folder:
            root = folder / str(i)
            if prepare:
                root.mkdir(parents=True, mode=0o700)
                for k, v in files.items():
                    (root / k).write_text(v)
                print(i, len(keys), flush=True)
                continue
            if any((root / k).read_text() != v for k, v in files.items()):
                raise ValueError(f"altered packet {name}")
            submitted = json.loads(
                (root / "answers.json").read_bytes(), object_pairs_hook=unique
            )
            saved[name] = {"hashes": fingerprint(keys, files), "outputs": submitted}
        record = saved[name]
        if (
            record["hashes"] != fingerprint(keys, files)
            or record["outputs"].keys() - keys.keys()
        ):
            raise ValueError(f"mismatched {name}")
        for tick, key in keys.items():
            results[n, key] = record["outputs"].get(tick)
    if not prepare and saved.keys() != expected:
        raise ValueError("missing or extra batch")
    if folder and not prepare:
        with path.open("x") as out:
            out.write(dump(saved))
    return results


def readings(collection):
    drafts = answers(collection, "D")
    repairs = answers(collection, "R")
    for g, s in pools(collection).items():
        for n in range(1, len(SEEDS) + 1):
            stages = {"D": {}, "final": {}}
            log = {}
            for k, t in s.passages().items():
                idx = n, (g, k)
                submitted = {
                    stage: lookup[idx]
                    for stage, lookup in (("D", drafts), ("R", repairs))
                    if lookup.get(idx) is not None
                }
                run = extract_with_checks(t, responses=submitted)
                draft = run.readings.get("D")
                stages["D"][k] = draft.argument if draft else None
                stages["final"][k] = run.argument
                log[k] = {
                    "selected": run.selected,
                    "consistent": run.consistent,
                    "sought_repair": idx in repairs,
                    "changed_graph": stages["D"][k] != run.argument,
                    "calls": {
                        c.task: {
                            "error": c.error,
                            "issues": run.readings[c.task].issues
                            if c.task in run.readings
                            else [],
                            "tests": len(run.readings[c.task].tests)
                            if c.task in run.readings
                            else 0,
                            "chars": len(c.completion.text) if c.completion else 0,
                        }
                        for c in run.calls
                    },
                }
            yield g, s, n, stages, log


def compare(collection, export=None):
    root = ROOT / collection
    out = {
        "hashes": {
            k: digest((root / k).read_bytes())
            for k in ("settings.json", "drafts.json", "corrections.json")
        }
    }
    control = read(
        (BASE / ("prospective" if collection == "prospective" else "")) / "suggestions.json"
    )
    for g, s, n, stages, log in readings(collection):
        if export is not None:
            export.mkdir(exist_ok=True, parents=True)
            submission = FidelitySubmission(
                predictions={k: v for k, v in stages["final"].items() if v is not None}
            )
            with (export / f"{g}-{n}-checked.json").open("x") as stream:
                stream.write(submission.model_dump_json(exclude_none=True))
        row = out.setdefault(g, {a: {"runs": []} for a in stages} | {"checks": []})
        row["checks"].append(log)
        for stage, graphs in stages.items():
            report = score_fidelity(
                s, {"predictions": {k: v for k, v in graphs.items() if v is not None}}
            )
            row["suite"] = report.suite_revision
            assert n == len(row[stage]["runs"]) + 1
            row[stage]["runs"].append(
                {
                    "summary": summarize(report),
                    "revision": report.prediction_revision,
                    "passages": {
                        k: {
                            "passed": c.passed.count,
                            "total": c.passed.total,
                            "paths": sum(t.paths for t in c.trials.values()),
                            "verdicts": sum(t.verdicts for t in c.trials.values()),
                            "structure": bool(c.reading and c.reading.structure_exact),
                            "status": c.status,
                        }
                        for k, c in report.cases.items()
                    },
                }
            )
        if n == len(SEEDS):
            ref = control if collection == "prospective" else control["roles"][g]
            assert ref["suite"] == row["suite"]
            totals = Counter()
            for run in row["checks"]:
                for c in run.values():
                    totals.update(
                        passages=1,
                        consistent=int(c["consistent"]),
                        sought_repair=int(c["sought_repair"]),
                        invalid=int(c["selected"] is None),
                        changed_graph=int(c["changed_graph"]),
                        accepted_repair=int(c["selected"] == "R"),
                    )
                    for call in c["calls"].values():
                        totals.update(tests=call["tests"], answer_chars=call["chars"], calls=1)
            row["totals"] = dict(totals)
            print(g, row["totals"])
            for stage in stages:
                data = row[stage]
                a = data["aggregate"] = combine([r["summary"] for r in data["runs"]])
                print(
                    stage,
                    f"{a['macro']:.2%} / {a['macro_path']:.2%} / {a['macro_verdict']:.2%}",
                    a["false_accepts"],
                    a["decisive_correct"],
                )
            for label, baseline in (ref["options"] | {"draft": row["D"]}).items():
                deltas = row.setdefault("paired", {})[label] = {
                    m: comparison({g: baseline}, {g: row["final"]}, g, m)
                    for m in ("passed", "paths", "verdicts")
                }
                print(
                    label, f"{deltas['passed']['mean']:+.2%}", deltas["passed"]["won_tied_lost"]
                )
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("prepare", "seal", "score", "check"))
    cli.add_argument("collection", choices=("prospective", "validation", "known", "transfer"))
    cli.add_argument("stage", nargs="?", choices=("D", "R"))
    cli.add_argument("folder", nargs="?", type=Path)
    cli.add_argument("--export", type=Path)
    opts = cli.parse_args()
    if opts.command in ("prepare", "seal"):
        if not opts.stage or not opts.folder:
            cli.error("stage and folder required")
        answers(opts.collection, opts.stage, opts.folder, prepare=opts.command == "prepare")
    else:
        target = ROOT / opts.collection / "results.json"
        result = compare(opts.collection, opts.export)
        if opts.command == "check":
            if result != read(target):
                raise SystemExit("different checked-reading results")
        else:
            target.write_text(dump(result))
