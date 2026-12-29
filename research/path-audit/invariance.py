"""ID sensitivity checks for frozen v1. No scorer changes or adjusted results."""

from __future__ import annotations

from behavior import correspondence

from holdsup import Argument, FidelitySuite, score_fidelity


def renamed(graph, step_ids=None):
    """All test graphs here have no secondary ID references such as depends_on."""

    def table(items, tag):
        return {key: f"{tag}{i}" for i, key in enumerate(reversed(items))}

    move = step_ids or (
        table(graph.claims, "u") | table(graph.steps, "r") | table(graph.objections, "o")
    )

    def name(key):
        return move.get(key, key)

    data = graph.model_dump(exclude_none=True)
    data["thesis"] = name(data["thesis"])
    for field in ["claims", "steps", "objections"]:
        data[field] = {name(k): v for k, v in reversed(list(data[field].items()))}
    for step in data["steps"].values():
        step["conclusion"] = name(step["conclusion"])
        for field in ["premises", "backing"]:
            step[field] = [name(k) for k in reversed(step[field])]
    for obj in data["objections"].values():
        for field in ("by", "target", "via"):
            if field in obj:
                obj[field] = name(obj[field])
    return Argument.model_validate(data)


def parallel_control():
    lines = {
        "sensor": "The sensor detected rain.",
        "gate": "The awning will close.",
        "fault": "The first relay is broken.",
    }
    ref = {
        "source": {"text": " ".join(lines.values())},
        "thesis": "gate",
        "claims": {key: {"quote": q, "proposition": q} for key, q in lines.items()},
        "steps": {
            key: {"premises": ["sensor"], "conclusion": "gate"} for key in ("left", "right")
        },
        "objections": {"broken": {"by": "fault", "kind": "undercut", "target": "left"}},
    }
    case = {
        "topic": "relay",
        "genre": "article",
        "split": "held_out",
        "rationale": "Two identical links with just one undercut.",
        "reference": ref,
        "states": {
            "full": {"grants": ["sensor"], "expected": "conditional"},
            "damage": {"grants": ["sensor", "fault"], "expected": "conditional"},
        },
        "probes": {"defense": {"kind": "challenge", "before": "full", "after": "damage"}},
    }
    example = FidelitySuite.model_validate(
        {"name": "parallel", "provenance": "Synthetic diagnostic", "cases": {"demo": case}}
    )
    altered = renamed(example.cases["demo"].reference, {"left": "z", "right": "a"})
    base = score_fidelity(example, baseline="reference")
    new = score_fidelity(example, {"predictions": {"demo": altered}})
    return {
        "original": base.summary.score,
        "renamed": new.summary.score,
        "verdicts": new.summary.verdicts.count,
        "expected": new.cases["demo"].expected["damage"].reasons,
        "observed": new.cases["demo"].observed["damage"].reasons,
    }


def check_identifiers(batch):
    def flags(report):
        return {
            (k, i): (t.verdicts, t.paths, t.passed, t.meaning, t.unassessed)
            for k, c in report.cases.items()
            for i, t in c.trials.items()
        }

    old = flags(batch.baseline)
    new = flags(batch.score({k: renamed(g) for k, g in batch.graphs.items()}))
    refs = {k: c.reference for k, c in batch.suite.cases.items()}
    reference = batch.score({k: renamed(g) for k, g in refs.items()})
    common = {}
    for k, g in batch.graphs.items():
        ids = correspondence(k, refs[k], g)[0]
        common[k] = renamed(g, {s: ids[s] for s in g.steps})
    alias = batch.score(common)
    after = flags(alias)
    return {
        "renamed_reference": reference.summary.score,
        "fresh_id_changed_trials": sum(old[i] != new[i] for i in old),
        "same_role_ids": {
            "meaning": alias.summary.source_fidelity.count,
            "unassessed": alias.summary.unassessed.count,
            "changed_verdict_path_or_pass": sum(old[i][:3] != after[i][:3] for i in old),
            "changed_meaning_or_assessment": sum(old[i][3:] != after[i][3:] for i in old),
        },
        "parallel_example": parallel_control(),
    }
