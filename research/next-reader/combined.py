"""Quantify interactions of three retrospective suggestions, with no reference access during edits."""

from __future__ import annotations

from collections import defaultdict
from itertools import chain

from attacks.archive import Trial, authored_trials, controlled_trials, raw_trials
from attacks.scopes import propose as attacks
from meaning.metadata import propose as metadata
from path_inputs import dump
from raw_scores import combine, summarize
from reader_study import BASE, graph_runs
from structure.roles import variant


def adjust(arg, changes="RAM"):
    if arg is None:
        return None
    if "R" in changes:
        arg = variant(arg)
    if "A" in changes:
        arg = attacks(arg, frozenset(("testimony", "dispute", "source")))[0]
    if "V" in changes:
        arg = attacks(arg, frozenset(("measurement",)))[0]
    if "M" in changes:
        arg = metadata(arg).reading
    return arg


def trials():
    yield from chain(raw_trials(), raw_trials("replay"), controlled_trials(), authored_trials())
    for name in (
        "evidence",
        "trace",
        "dependencies",
        "focused",
        "transfer/roles",
        "transfer/focused",
    ):
        root = BASE / name
        if (root / "results.json").exists():
            for group, suite, n, readings, _ in graph_runs(root):
                yield Trial(name + "-" + group, n, suite, readings["M"])


def run():
    data = defaultdict(lambda: defaultdict(list))
    for item in trials():
        initial = item.score(item.graphs)
        outcomes = {(k, t): v for k, c in initial.cases.items() for t, v in c.trials.items()}
        for profile in (
            ["R", "A", "M", "RA", "RM", "AM"] if item.label.startswith("gpt-6.3") else []
        ) + ["", "RAM", "RAMV"]:
            result = (
                item.score({k: adjust(g, profile) for k, g in item.graphs.items()})
                if profile
                else initial
            )
            row = summarize(result)
            transitions = [
                (outcomes[k, t], v)
                for k, c in result.cases.items()
                for t, v in c.trials.items()
            ]
            for attr in ("passed", "paths", "verdicts"):
                row[attr + "_gains"] = sum(
                    not getattr(a, attr) and getattr(b, attr) for a, b in transitions
                )
                row[attr + "_losses"] = sum(
                    getattr(a, attr) and not getattr(b, attr) for a, b in transitions
                )
            data[item.label][profile or "baseline"].append(row)
    out = {
        k: {p: combine(rows) for p, rows in profiles.items()} for k, profiles in data.items()
    }
    for label, profiles in out.items():
        for choice, row in profiles.items():
            print(
                label,
                choice,
                *(f"{row[k]:.2%}" for k in ("macro_verdict", "macro_path", "macro")),
                row["false_accepts"],
                row["passed_gains"],
                row["passed_losses"],
            )
    return out


if __name__ == "__main__":
    (BASE / "combined.json").write_text(dump(run()))
