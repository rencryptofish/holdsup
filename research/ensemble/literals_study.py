"""Isolate changes to structured literal fields on previously sealed raw readings."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from blind import digest
from prose_study import METHODS, compile_batch, fixtures, make_examples
from reproduce import (
    HERE,
    PRIOR,
    compile_prose,
    formatted,
    load,
    require_same,
    score_prose,
)

from holdsup import Argument, literals


def readings(suites, group, selected=None):
    suite, split = suites[group]
    examples = make_examples(suites, "routes")
    earlier = load(PRIOR / "reader-predictions.json")
    prior = "existing-targeted" if group == "existing" else "targeted"
    if selected in (None, "local"):
        yield "local", earlier[prior]["D"]["predictions"]
    for name, arm in load(HERE / "predictions.json")["prose"][group].items():
        if selected not in (None, name):
            continue
        graphs = {}
        for key, src in suite.passages(split).items():
            cached = arm["responses"][key]
            graph = compile_prose(name, src, cached, examples).readings["D"]
            graphs[key] = (
                graph.model_dump(mode="json", exclude={"source"}, exclude_none=True)
                if graph
                else None
            )
        yield name, graphs
    other = load(HERE / "prose-predictions.json")
    for method in METHODS:
        if group == "authored" and method == "more":
            continue
        if selected in (None, method):
            yield method, compile_batch(suites, method, other[method])[group]


def apply(sources, batch):
    if batch.keys() != sources.keys():
        raise ValueError("incomplete raw submission")
    fields = Counter()
    revised = batch.copy()
    for key, data in batch.items():
        if data is None:
            continue
        arg = Argument.from_extraction(data, source=sources[key])
        before = arg.model_dump()
        update = literals.suggest_literals(arg)
        require_same(arg.model_dump(), before, "original graph changed in place")
        for cid, patch in update.suggestions.items():
            if before["claims"][cid]["meaning"] is not None:
                raise ValueError("overwrote supplied fields")
            before["claims"][cid]["meaning"] = patch.meaning.model_dump()
            fields.update(patch.cues.keys())
        require_same(update.argument.model_dump(), before, "unrelated changes in graph")
        if update.suggestions:
            revised[key] = update.argument.model_dump(
                mode="json", exclude={"source"}, exclude_none=True
            )
    return revised, dict(fields)


def submissions(group, selected=None):
    suites = fixtures()
    suite, split = suites[group]
    sources = suite.passages(split)
    data, touched = {}, {}
    for arm, batch in readings(suites, group, selected):
        raw, touched[arm] = apply(sources, batch)
        data[arm] = {"predictions": batch}
        data[arm + "_literals"] = {"predictions": raw}
    if not data:
        raise ValueError("no matching reader")
    return suite, split, data, touched


def evaluate():
    earlier = load(HERE / "results.json")
    follow_up = load(HERE / "prose-results.json")
    out = {
        "plan": digest((HERE / "literals-plan.md").read_bytes()),
        "implementation": digest(Path(literals.__file__).read_bytes()),
    }
    for group in ("existing", "authored"):
        suite, split, data, touched = submissions(group)
        report = score_prose(suite, split, data, [(k, k + "_literals") for k in touched])
        report["fields"] = touched
        for k in touched:
            source = follow_up if k in METHODS else earlier
            primary = report["readers"][k]
            require_same(primary, source[group]["readers"][k], "control drift")
            challenger = report["readers"][k + "_literals"]
            for field in (
                "false_acceptances",
                "verdict_agreement",
                "answered_negatives",
                "valid_arguments",
                "correct_verdict_wrong_path",
            ):
                require_same(
                    primary[field], challenger[field], f"changed graph outcome in {field}"
                )
        out[group] = report
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--export", metavar="READER", help="emit a v1 submission, e.g. worked")
    p.add_argument("--before", action="store_true")
    p.add_argument("--authored", action="store_true")
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    if args.export:
        if args.json:
            p.error("choose --json or --export")
        group = "authored" if args.authored else "existing"
        data = submissions(group, args.export)[2]
        print(formatted(data[args.export + ("" if args.before else "_literals")]), end="")
    else:
        if args.before or args.authored:
            p.error("--before and --authored require --export")
        result = evaluate()
        if args.json:
            print(formatted(result), end="")
        else:
            require_same(
                result, load(HERE / "literals-results.json"), "literal results changed"
            )
            print("Structured field comparisons verified")
