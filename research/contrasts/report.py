"""Rebuild the offline explorer from frozen scores and both complete prose replays."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from prepare import HERE, WORK, read
from prose_batch import roster, suite

from holdsup import extract_contrasts, score_fidelity


def reading(study, benchmark):
    answers = read(HERE / f"{study}.responses.json")
    choices = read(HERE / f"{study}.choices.json")
    frozen = read(HERE / f"{study}.scores.json")["readers"]["review"]
    predictions = {}
    for ticket, (key, source) in roster().items():
        role = choices[ticket]["review"]
        run = extract_contrasts(
            {
                "source": source,
                "strategy": "dependencies" if study == "anchor" else "inventory",
                "responses": answers[ticket]["responses"],
            }
        )
        graph = run.panel().readings[role]
        predictions[key] = graph.model_dump(mode="json", exclude={"source"}, exclude_none=True)
    scored = score_fidelity(benchmark, {"predictions": predictions}, split="held_out")
    if (
        scored.prediction_revision != frozen["prediction_revision"]
        or scored.summary.score != frozen["macro_fidelity"]
        or scored.summary.probes.count != frozen["passed"]
        or scored.summary.correct_verdict_wrong_path != frozen["correct_verdict_wrong_path"]
    ):
        raise ValueError(f"could not reproduce {study}")
    return scored


def snapshots(states):
    return {k: v.model_dump(include={"verdict", "reasons"}) for k, v in states.items()}


def prose():
    benchmark = suite()
    reports = {k: reading(k, benchmark) for k in ("anchor", "prose")}
    cases = {}
    for key, case in benchmark.cases.items():
        ref = case.reference
        expected = reports["anchor"].cases[key].expected
        result = cases[key] = {
            "title": case.topic.replace("_", " ").title(),
            "genre": case.genre,
            "source": ref.source.text,
            "rationale": case.rationale,
            "thesis": ref.thesis,
            "claims": {k: v.proposition for k, v in ref.claims.items()},
            "states": {
                k: v.model_dump(include={"grants", "contradicts"})
                for k, v in case.states.items()
            },
            "expected": snapshots(expected),
        }
        for method, report in reports.items():
            row = report.cases[key]
            assert expected == row.expected and row.passed.total == len(row.trials)
            assert all(t.after == t.observed_after for t in row.trials.values())
            result[method] = {
                "passed": row.passed.count,
                "observed": snapshots(row.observed),
                "trials": {k: v.model_dump() for k, v in row.trials.items()},
            }
    counts = {}
    for k, run in reports.items():
        s = run.summary
        counts[k] = {
            "macro": s.score,
            "passed": s.probes.count,
            "total": s.probes.total,
            "verdicts": s.verdicts.count,
            "wrong": s.correct_verdict_wrong_path,
            "meaning": s.verdicts.count - s.correct_verdict_wrong_path - s.probes.count,
        }
    return {"cases": cases, "counts": counts}


def essays():
    rows = read(HERE / "essays.review.json")["rows"]
    rows["anchor"] = read(HERE / "intro-anchor.review.json")["rows"]["intro"]
    return [
        {
            "name": k,
            "withdrawals": rows[k]["cases"]["single_withdrawal"],
            "comparisons": sum(rows[k]["cases"].values()),
            **{
                f: rows[k][f]
                for f in ("agreed", "questions", "determinate", "selected", "status")
            },
        }
        for k in (
            "intro",
            "I",
            "II",
            "IIIa",
            "IIIb",
            "IIIc",
            "IIId",
            "IV",
            "V",
            "fresh",
            "anchor",
        )
    ]


def render(work):
    triage = read(HERE / "triage.json")
    strong = read(HERE / "strong.scores.json")
    assert strong["choices_sha256"] == triage["choices_sha256"]
    outcomes = {
        k: {policy: row[policy]["summary"] for policy in ("checked", "review")}
        for k, row in strong["table"].items()
    }
    assert outcomes.keys() == triage["table"].keys()
    data = {
        **prose(),
        "triage": triage["table"],
        "outcomes": outcomes,
        "essays": essays(),
    }
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    template = (HERE / "report.template.html").read_text()
    assert template.count("__DATA__") == 1
    work.mkdir(exist_ok=True, parents=True)
    (work / "report.html").write_text(template.replace("__DATA__", payload))
    print("Rebuilt report for", len(data["cases"]), "passages and both reviewed runs.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=WORK)
    render(parser.parse_args().work)
