"""Generate the standalone offline argument explorer from verified outputs."""

from __future__ import annotations

import argparse
import json
from collections import Counter

from links import targets
from sources import HERE, NAMES, PRIVATE, read, save

NICKNAMES = {
    "series": "Whole series",
    "bridges": "Whole series with extra assumptions",
    "intro": "Introduction",
    "I": "The 2027 researcher",
    "II": "The research feedback loop",
    "IIIa": "Infrastructure",
    "IIIb": "Lab security",
    "IIIc": "Alignment",
    "IIId": "Geopolitics",
    "IV": "The government project",
    "V": "Closing argument",
}


def graph_data(key, preview):
    file = PRIVATE / "compiled" / f"{key}.json"
    original = "series" if key == "bridges" else key
    annotations = HERE / "annotations" / f"{original}.json"
    results = HERE / "results" / f"{original}.json"
    if preview and not (file.exists() and annotations.exists() and results.exists()):
        return None
    d = read(file)
    notes = read(annotations)["response"]
    r = read(results)["readings"]["A"]
    d["title"] = NICKNAMES[key]
    for row in d["claims"].values():
        if row["line"]:
            row["fragment"] = targets(row["page"])[row["line"]]
    d["notes"] = notes
    d["minimum"] = r["stress"].get("minimum")
    d["cuts"] = r["stress"].get("critical_across_roots", [])
    d["required"] = r["stress"].get("mandatory", {}).get("on", [])
    if key == "bridges":
        b = read(HERE / "assumptions.json")
        d["notes"]["labels"].update(
            {cid: v["proposition"] for cid, v in b["answer"]["assumptions"].items()}
        )
        d["required"] = b["targets"]["realism"]["required_extra"]
        d["cuts"] = []
        d["minimum"] = b["targets"]["realism"]["minimum"]
        d["extra"] = b["additional"]
    assert set(d["notes"]["labels"]) == set(d["claims"]), key
    return d


def metric(row):
    return {
        "counts": row["counts"],
        "thesis": row["thesis"],
        "minimum": len(row["stress"]["minimum"]) if "minimum" in row["stress"] else None,
        "blocked": len(row["withheld"]),
        "without_assumptions": row["stress"]["unreviewed"],
    }


def comparisons(graphs, preview):
    """Keep the semantic question labels separate from exact quote matches."""
    questions = read(HERE / "questions.json")
    result = {}
    for key, graph in graphs.items():
        path = HERE / "probes" / f"{key}.json"
        if key == "bridges" or (preview and not path.exists()):
            continue
        answers = read(path)
        labels = questions[key] | {"thesis": "The main conclusion of the reading"}
        rows = []
        for pair, a in answers["A"].items():
            goal, other = pair.split("/")
            entry = {
                "goal": labels[goal],
                "other": labels[other],
                "results": {
                    name: arm[pair].get("fixed", {}).get("coverage", "unmatched")
                    for name, arm in answers.items()
                },
            }
            cases = a.get("fixed", {}).get("witnesses", {})
            if cases:
                example = next(cases[k] for k in ("out", "undecided", "in") if k in cases)
                assert example["steps"] == "all"
                assert set(example["grants"]) <= set(graph["roots"])
                entry["example"] = {
                    "target": a["target"],
                    "condition": a["condition"],
                    "expected": example["condition_status"],
                    "targetStatus": example["target_status"],
                    "grants": example["grants"],
                }
            rows.append(entry)
        result[key] = rows
    return result


def summary(keys):
    data = {}
    total = {k: Counter() for k in ("A", "B", "C", "dependencies")}
    tests = Counter()
    for key in keys:
        record = read(HERE / "results" / f"{key}.json")
        summary = {
            arm: metric(row) for arm, row in record["readings"].items() if row.get("counts")
        }
        comp = record["comparison"]
        sample = {k: v for k, v in comp["pairs"].items() if "dependencies" not in k}
        data[key] = {
            "title": NICKNAMES[key],
            "arms": summary,
            "pairs": sample,
            "alignment": comp["checked_panel"]["issues"] if comp["checked_panel"] else None,
        }
        if key == "series":
            continue
        for arm, row in record["readings"].items():
            rec = total[arm]
            rec["calls"] += len(row["calls"])
            rec["errors"] += sum(bool(c["error"]) for c in row["calls"])
            if not row.get("counts"):
                continue
            rec.update(row["counts"])
            rec.update(row["location"])
            rec["blocked"] += len(row["withheld"])
            rec["edits"] += len(row["edits"])
            rec["detached"] += len(row["detached"])
            rec["pages"] += 1
            if arm == "dependencies":
                rec["changes"] += len(row["certainty_changes"])
                # The M slot contains a copy of D on validation failure.
                rejected = any(c["task"] == "M" and c["error"] for c in row["calls"])
                rec["applied"] += int(row["selected"] == "M" and not rejected)
                rec["fallbacks"] += int(rejected)
                summary[arm]["effective"] = "D" if rejected else row["selected"]
                continue
            rec["consistent"] += int(row["consistent"])
            rec["initial_valid"] += int(bool(row["draft"]) and not row["draft"]["issues"])
            for test in row["tests"]["checks"]:
                rec["tests"] += 1
                rec["matches"] += int(test["observed"] == test["expected"])
                if test["observed"] == "conditional":
                    rec["successful"] += 1
                    rec["lost"] += int(test["without_intermediate"] != "conditional")
                rec["withdrawals"] += len(test.get("withdrawals", {}))
                rec["changed"] += sum(
                    v != test["observed"] for v in test.get("withdrawals", {}).values()
                )
    for arm, values in total.items():
        if arm != "dependencies":
            tests.update(values)
    both = {}
    for label in ("spans", "arcs", "shared_endpoints", "groups"):
        pairs = [
            v[label]
            for key, row in data.items()
            if key != "series"
            for v in row["pairs"].values()
        ]
        both[label] = {
            "common": sum(x["common"] for x in pairs),
            "union": sum(x["union"] for x in pairs),
        }
    return {"pages": data, "per_reader": total, "checked": tests, "overlap": both}


def make(preview=False, verify=False):
    graphs = {}
    for key in ("series", "bridges", *NAMES):
        g = graph_data(key, preview)
        if g:
            graphs[key] = g
    if "series" not in graphs:
        raise ValueError("Compile the whole graph first")
    table = summary([k for k in graphs if k != "bridges"])
    primary = table["per_reader"]["A"]
    if not preview:
        assert primary["pages"] == len(NAMES)
        assert len(graphs) == 11
        if verify:
            assert table == read(HERE / "summary.json")
        else:
            save(HERE / "summary.json", table)
    sensitivity = read(HERE / "sensitivity.json")
    for case in sensitivity["cases"]:
        assert set(case["grants"]) <= set(graphs["series"]["eligible"])
    evidence = {
        k: read(HERE / f"evidence-{k}.json")["response"]
        for k in ("one", "two")
        if (HERE / f"evidence-{k}.json").exists()
    }
    if not preview:
        assert len(evidence) == 2
    payload = {
        "graphs": graphs,
        "queries": comparisons(graphs, preview),
        "schedule": read(HERE / "schedule.json"),
        "certainty": read(HERE / "certainty.json")["counts"]
        if not preview or (HERE / "certainty.json").exists()
        else None,
        "rollup": table,
        "source": read(HERE / "sources.json"),
        "cases": sensitivity["cases"],
        "sources": read(HERE / "references.json"),
        "review": evidence,
    }
    template = (HERE / "template.html").read_text()
    contents = (
        template.replace("/*STYLE*/", (HERE / "report.css").read_text())
        .replace("/*DECIDE*/", (HERE / "live.js").read_text())
        .replace("/*VIEW*/", (HERE / "view.js").read_text())
    )
    # Keep data out of executable markup, including any closing-script sequence.
    serialized = (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace("&", "\\u0026")
    )
    path = (PRIVATE if preview else HERE) / "report.html"
    html = contents.replace("/*DATA*/", serialized)
    if verify:
        if html != path.read_text():
            raise ValueError("Report changed")
    else:
        path.write_text(html)
    print(
        path,
        len(graphs),
        "graphs",
        sum(g["checks"] for g in graphs.values()),
        "verified examples",
        path.stat().st_size,
        "bytes",
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true")
    mode.add_argument("--verify", action="store_true")
    make(**vars(cli.parse_args()))
