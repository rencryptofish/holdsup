"""Record the choice made on known data before the new comparison."""

from __future__ import annotations

from reader_study import AUDIT, BASE, digest, dump, read

PROFILES = ("evidence", "trace", "dependencies", "focused")
SIZES = {"natural": 24, "existing": 18}


def choose():
    prior = read(AUDIT / "gpt-6.3" / "results.json")
    table = {}
    for name in PROFILES:
        record = read(BASE / name / "results.json")
        values = {key: record[key]["aggregate"]["M"] for key in SIZES}
        eligible = all(
            values[key][field] > prior[key]["aggregate"]["roles"]["M"][field]
            for key in values
            for field in ("macro", "macro_path")
        )
        overall = {
            field: sum(values[key][field] * size for key, size in SIZES.items())
            / sum(SIZES.values())
            for field in ("macro", "macro_path", "macro_verdict")
        }
        table[name] = {**overall, "eligible": eligible}
    chosen = max(
        (k for k in table if table[k]["eligible"]),
        key=lambda k: (table[k]["macro"], table[k]["macro_path"]),
    )
    return {
        "profile": chosen,
        "table": table,
        "sha256": {
            filename: digest((BASE / filename).read_bytes())
            for filename in (
                "transfer.json",
                "plan.md",
                "selection.md",
                "transfer/authors.md",
                f"prompts/{chosen}.txt",
                "../path-audit/contrasts/roles.txt",
                "../path-audit/gpt-6.3/results.json",
                *(k + "/results.json" for k in PROFILES),
            )
        },
    }


if __name__ == "__main__":
    data = choose()
    print(data["profile"], data["table"])
    with (BASE / "selection.json").open("x") as output:
        output.write(dump(data))
