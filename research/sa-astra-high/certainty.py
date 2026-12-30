"""Audit the certainty reviewer fallback without replacing any original responses."""

from __future__ import annotations

import argparse
import re
from collections import Counter

from archive import decode, responses
from cached import memoize_locations
from sources import HERE, NAMES, read, save, source

from holdsup import PassagePatch
from holdsup.literals import _MODAL, _MODALITIES


def reasons(g, cid, change):
    """Identify clause-level blockers. The package makes the final decision."""
    claim = g.claims[cid]
    text = claim.quote or ""
    reasons = []
    if claim.meaning or claim.qualifier or claim.question:
        reasons.append("existing metadata")
    matches = [m.group(0) for m in _MODAL.finditer(text)]
    if len(matches) != 1:
        reasons.append("cue count")
    elif matches[0] != change["cue"]:
        reasons.append("cue mismatch")
    if _MODALITIES.get(change["cue"].lower()) != change["modality"]:
        reasons.append("degree")
    if re.search(r"\b(?:not|never|no)\b|n['\u2019]t\b", text, re.I):
        reasons.append("negation")
    return reasons


def review(key):
    result = responses(key, "dependencies", capture=False)
    draft, reviewed = (result.readings[k] for k in ("D", "M"))
    entry = read(HERE / "readings" / f"{key}-dependencies.json")
    proposed = decode(entry["requests"]["M"]["answer"], source(key).text)
    good, failed = {}, {}
    before = draft.model_dump()
    error = next(c.error for c in result.calls if c.task == "M")
    if error:
        assert before == reviewed.model_dump()
    for cid, change in proposed.get("modalities", {}).items():
        patch = PassagePatch.model_validate({"modalities": {cid: change}})
        try:
            edited = patch.apply(draft)
        except ValueError as exc:
            failed[cid] = {
                "error": str(exc),
                "flags": reasons(draft, cid, change) or ["grounding or format"],
            }
        else:
            assert edited.claims[cid].meaning.modality == change["modality"]
            good[cid] = change
    assert draft.model_dump() == before
    # A second, explicitly separate diagnostic. Recheck the entire accepted
    # subset together, including grounding, without adding any new proposal.
    combined = PassagePatch.model_validate({"modalities": good}).apply(draft)
    changed = [cid for cid in combined.claims if combined.claims[cid] != draft.claims[cid]]
    assert set(changed) == set(good)
    assert combined.steps == draft.steps and combined.objections == draft.objections
    return {"fallback": bool(error), "isolated_pass": sorted(good), "rejected": failed}


def audit():
    out = {}
    counts = Counter()
    for key in NAMES:
        with memoize_locations():
            row = review(key)
        out[key] = row
        counts["fallbacks"] += int(row["fallback"])
        counts["passed"] += len(row["isolated_pass"])
        counts["rejected"] += len(row["rejected"])
        for record in row["rejected"].values():
            counts.update(record["flags"])
        print(key, len(row["isolated_pass"]), "pass", len(row["rejected"]), "fail", flush=True)
    print(counts)
    return {"pages": out, "counts": dict(counts)}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = audit()
    path = HERE / "certainty.json"
    if args.write:
        save(path, result)
    elif read(path) != result:
        raise ValueError("Certainty review audit changed")
