"""Build held-out synthetic arguments from blind authors' ordered sentence records."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from holdsup import FidelitySuite, score_fidelity


def unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate keys")
    return data


def make_case(raw):
    lines = raw["lines"]
    steps = {k: dict(v) for k, v in raw["steps"].items()}
    skip = set(raw.get("background", []))
    uses = set()
    for step in steps.values():
        if "warrant" in step:
            key = step.pop("warrant")
            uses.add(key)
            text = lines[key]
            if raw["genre"] == "debate":
                text = text.split(": ", 1)[1]
            step.update(warrant=text, warrant_quote=text, warrant_origin="stated")
    assert not skip.intersection(uses)
    assert skip <= lines.keys()
    claims = {}
    for k, text in lines.items():
        if k in skip or k in uses:
            continue
        c = {}
        if raw["genre"] == "debate":
            c["speaker"], text = text.split(": ", 1)
        c.update(quote=text, proposition=text)
        claims[k] = c
    for k, v in raw.get("implicit", {}).items():
        assert k not in lines
        claims[k] = {"origin": "reconstructed", "proposition": v}
    for k, v in raw.get("modality", {}).items():
        claims[k]["meaning"] = {"modality": v}
    text = ("\n" if raw["genre"] == "debate" else " ").join(lines.values())
    expected = raw["states"]
    effects = {
        (expected[a]["expected"] == "conditional") != (expected[b]["expected"] == "conditional")
        for a, b in raw["probes"]
    }
    if len(effects) != 2 or not 4 <= len(raw["probes"]) <= 7:
        raise ValueError("include 4 to 7 probes with stable and changed acceptance")
    graph = {
        "claims": claims,
        "steps": steps,
        "objections": raw["objections"],
        "source": {"text": text},
        "thesis": raw["thesis"],
    }
    probes = {
        f"p{i}": {"before": a, "after": b, "kind": "scenario"}
        for i, (a, b) in enumerate(raw["probes"], 1)
    }
    return {
        "split": "held_out",
        "topic": raw["topic"],
        "genre": raw["genre"],
        "rationale": raw["rationale"],
        "reference": graph,
        "states": expected,
        "probes": probes,
    }


def build(paths, *, name="transfer", prefix="t"):
    cases = {}
    for idx, path in enumerate(paths, 1):
        data = json.loads(path.read_bytes(), object_pairs_hook=unique)
        if len(data) != 7:
            raise ValueError(f"{path} expected seven cases")
        for n, raw in enumerate(data, 1):
            key = f"{prefix}{idx}_{n}"
            try:
                cases[key] = make_case(raw)
            except Exception as e:
                raise ValueError(f"{path} item {n} {raw.get('topic')}: {e}") from e
    if len(set(c["topic"] for c in cases.values())) != len(cases):
        raise ValueError("duplicate topic")
    suite = FidelitySuite.model_validate(
        {
            "name": name,
            "provenance": "Fresh synthetic passages, graphs and expected verdicts supplied by isolated assistant authors. No independent human adjudication.",
            "cases": cases,
        }
    )
    report = score_fidelity(suite, baseline="reference")
    if report.summary.score != 1:
        raise ValueError(
            f"self-check failed on {[k for k, v in report.cases.items() if v.passed.rate != 1]}"
        )
    print(f"Verified {len(cases)} cases and {report.summary.probes.total} interventions.")
    return suite


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent
    if len(sys.argv) == 2:
        build([Path(sys.argv[1])])
    else:
        suite = build([folder / f"author{i}.json" for i in range(1, 7)])
        (folder.parent / "transfer.json").write_text(
            suite.model_dump_json(indent=2, exclude_none=True, exclude_defaults=True) + "\n"
        )
