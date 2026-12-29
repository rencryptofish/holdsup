"""Deterministic choice from complete development runs, before second evaluation."""

from __future__ import annotations

from reader_study import AUDIT, BASE, digest, dump, read

COUNTS = {"natural": 24, "existing": 18, "transfer": 42}
READERS = ("roles", "focused", "scope", "grounded")
MEASURES = ("macro", "macro_path", "macro_verdict")


def inputs(name):
    first = AUDIT / "gpt-6.3" if name == "roles" else BASE / name
    return first / "results.json", BASE / "transfer" / name / "results.json"


def metrics(name):
    known, fresh = map(read, inputs(name))
    table = {}
    for group in COUNTS:
        results = (fresh if group == "transfer" else known)[group]
        if len(results["runs"]) != 3:
            raise ValueError("missing run")
        scores = results["aggregate"]
        if name == "roles" and group != "transfer":
            scores = scores[name]
        table[group] = {key: scores["M"][key] for key in MEASURES}
    table["mean"] = {
        key: sum(table[g][key] * n for g, n in COUNTS.items()) / sum(COUNTS.values())
        for key in MEASURES
    }
    return table


def rank(base, candidate):
    worst = min(candidate[g]["macro"] - base[g]["macro"] for g in COUNTS)
    gate = worst > 0 and all(
        candidate["mean"][m] >= base["mean"][m] for m in ("macro_path", "macro_verdict")
    )
    paths = all(candidate[g]["macro_path"] > base[g]["macro_path"] for g in COUNTS)
    return (
        gate,
        paths if gate else worst,
        candidate["mean"]["macro"],
        candidate["mean"]["macro_path"],
    )


def select():
    table = {name: metrics(name) for name in READERS}
    ranks = {name: rank(table["roles"], table[name]) for name in READERS[1:]}
    chosen = max(ranks, key=ranks.__getitem__)
    locked = [
        "round2.md",
        "round2-selection.md",
        "selection.json",
        "transfer.json",
        "validation.json",
        "validation/design.md",
        "validation/writer.md",
        "validation/annotation.md",
        "transfer/assignment.md",
        "../path-audit/contrasts/roles.txt",
        "../path-audit/gpt-6.3/results.json",
        *(f"prompts/{name}.txt" for name in READERS[1:]),
        *(f"{name}/results.json" for name in READERS[1:]),
        *(f"transfer/{name}/results.json" for name in READERS),
    ]
    return {
        "profile": chosen,
        "sha256": {file: digest((BASE / file).read_bytes()) for file in locked},
        "table": table,
        "ranks": {key: list(value) for key, value in ranks.items()},
    }


if __name__ == "__main__":
    selection = select()
    print(selection["ranks"], selection["profile"])
    with (BASE / "final-selection.json").open("x") as out:
        out.write(dump(selection))
