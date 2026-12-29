"""Weight every passage once, without choosing the better reader for each collection."""

from __future__ import annotations

import argparse
from collections import Counter

from reader_study import BASE, combine, comparison, dump, read

CHECKED = BASE / "self-check"
GROUPS = {"natural": 24, "existing": 18, "transfer": 42, "validation": 42, "prospective": 42}


def joined(batches):
    runs = []
    for index in range(3):
        passages = {}
        for name, rows in batches.items():
            batch = rows[index]
            assert len(batch["passages"]) == GROUPS[name]
            passages.update({f"{name}-{k}": v for k, v in batch["passages"].items()})
        runs.append({"passages": passages})
    return {"all": {"runs": runs}}


def rollup():
    baseline = read(BASE / "suggestions.json")["roles"]
    baseline["prospective"] = read(BASE / "prospective/suggestions.json")
    controls = {}
    exams = {}
    for group in GROUPS:
        source = "known" if group in ("natural", "existing") else group
        checked = read(CHECKED / source / "results.json")[group]
        assert baseline[group]["suite"] == checked["suite"]
        controls[group] = baseline[group]["options"]["original"]["runs"]
        exams[group] = checked["final"]["runs"]
    a, b = joined(controls), joined(exams)
    result = {
        "groups": GROUPS,
        "paired": {m: comparison(a, b, "all", m) for m in ("passed", "paths", "verdicts")},
    }
    for title, rows in [("roles", controls), ("checked", exams)]:
        w = Counter()
        for name, runs in rows.items():
            per = combine([r["summary"] for r in runs])
            w.update(
                {
                    k: v * GROUPS[name] / sum(GROUPS.values()) if k.startswith("macro") else v
                    for k, v in per.items()
                }
            )
        result[title] = dict(w)
        print(
            title,
            *(f"{w[k]:.2%}" for k in ("macro", "macro_path", "macro_verdict")),
            w["passed"],
            w["probes"],
            w["false_accepts"],
            w["negatives"],
        )
    for m, k in (("passed", "macro"), ("paths", "macro_path"), ("verdicts", "macro_verdict")):
        paired = result["paired"][m]
        assert abs(result["checked"][k] - result["roles"][k] - paired["mean"]) < 1e-12
        print(
            m,
            f"{paired['mean']:+.2%}",
            [f"{x:+.2%}" for x in paired["passage_resampling"]],
            paired["won_tied_lost"],
        )
    counts = Counter()
    for stage in ("drafts", "reviews", "corrections"):
        for path in sorted(BASE.rglob(stage + ".json")):
            # Keep the later independent control out of this historical count.
            if path.parent.name == "__pycache__" or path.is_relative_to(BASE / "routing"):
                continue
            raw = read(path)
            counts["contexts"] += len(raw)
            counts[stage] += sum(len(v["outputs"]) for v in raw.values())
    result["new_generation"] = dict(counts)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    output = CHECKED / "all.json"
    result = rollup()
    if p.parse_args().check:
        if read(output) != result:
            raise SystemExit("rollup changed")
    else:
        output.write_text(dump(result))
