"""Turn scored traces into a standalone HTML inspection tool with no outbound calls."""

from __future__ import annotations

import json

from behavior import correspondence
from path_inputs import HERE


def trace_data(batch, replays, notes, attribution):
    cases = {}
    for key, g in batch.graphs.items():
        case = batch.suite.cases[key]
        ref = case.reference
        ids, _, _ = correspondence(key, ref, g)
        record = notes[key]
        snapshots = []
        modes = {}
        for name, rep in replays.items():
            row = rep.cases[key]
            value = {
                "passed": row.passed.count,
                "states": {
                    i: [state.verdict, state.reasons] for i, state in row.observed.items()
                },
                "trials": {
                    i: [t.verdicts, t.paths, t.meaning, t.meaning_issues]
                    for i, t in row.trials.items()
                },
            }
            if value not in snapshots:
                snapshots.append(value)
            modes[name or "original"] = snapshots.index(value)
        base = batch.baseline.cases[key]
        cases[key] = {
            "title": case.topic.replace("_", " ").capitalize(),
            "text": ref.source.text,
            "genre": case.genre,
            "claims": {i: c.proposition for i, c in ref.claims.items()},
            "thesis": ref.thesis,
            "note": record["explanation"],
            "technical": record["reason"],
            "caveat": record["ambiguity_or_caveat"],
            "keys": {i: v for i, v in ids.items() if v in ref.claims or v in ref.steps},
            "different": {
                ids[i]: {
                    "draft": g.claims[i].proposition,
                    "meaning": g.claims[i].meaning.model_dump(exclude_defaults=True)
                    if g.claims[i].meaning
                    else {},
                    "reference": ref.claims[ids[i]].meaning.model_dump(exclude_defaults=True)
                    if ref.claims[ids[i]].meaning
                    else {},
                }
                for i in g.claims
                if ids[i] in ref.claims and g.claims[i] != ref.claims[ids[i]]
            },
            "trials": {
                i: {
                    "from": t.before,
                    "to": t.after,
                    "changed": t.changed_inputs,
                    **attribution[key][i],
                }
                for i, t in base.trials.items()
            },
            "expected": {
                i: [state.verdict, state.reasons] for i, state in base.expected.items()
            },
            "states": {
                i: {"grants": state.grants, "denials": state.contradicts}
                for i, state in case.states.items()
            },
            "snapshots": snapshots,
            "modes": modes,
        }
    return cases


def html(results, batch, replays, notes, contrasts=None, reread=None):
    data = {
        "suites": results["suites"],
        "cases": trace_data(batch, replays, notes, results["attribution"]["cases"]),
        "contrasts": contrasts["aggregate"] if contrasts else None,
        "by_role": results["panel_roles"],
        "reread": {g: reread[g]["aggregate"] for g in ("natural", "existing")}
        if reread
        else None,
    }
    payload = json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).replace("<", "\\u003c")
    template = (HERE / "explorer.html.in").read_text()
    assert template.count("PAYLOAD_JSON") == 1
    return template.replace("PAYLOAD_JSON", payload)
