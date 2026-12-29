"""Evaluate relation predictions on a separate, pinned copy of Arg-Microtexts.

Cite Peldszus and Stede (2015). The original CC BY-NC-SA corpus and expert
annotations are not included. This adapter uses the English segmentation.
"""

import argparse
import hashlib
import json
from itertools import combinations
from pathlib import Path
from xml.etree import ElementTree

from holdsup import (
    FidelityCase,
    FidelityProbe,
    FidelityState,
    FidelitySuite,
    score_fidelity,
)
from holdsup._counterfactual import reference_frame
from holdsup.models import _parse_json

if __package__:
    from .microtexts import as_argument, predicted, reference, unit_symbols
else:
    from microtexts import as_argument, predicted, reference, unit_symbols

HERE = Path(__file__).resolve().parent
XML_SHA256 = "a6b28844df6baaec8a5d3d4577ec5e233df05bb169f81cfa5b4f4c18fc4117b5"
DEV = HERE / "microtexts.predictions.json"
HELD = HERE / "microtexts.held-out.json"
DEV_IDS = {
    "b001",
    "b002",
    "b003",
    "b004",
    "b005",
    "b006",
    "b008",
    "b009",
    "b012",
    "b015",
    "b016",
    "b019",
    "b020",
    "b021",
    "b022",
    "b033",
    "b039",
    "b044",
}


def corpus_paths(corpus, split):
    files = {p.stem[6:]: p for p in sorted((corpus / "corpus/en").glob("micro_*.xml"))}
    digest = hashlib.sha256(b"".join(p.read_bytes() for p in files.values())).hexdigest()
    if digest != XML_SHA256:
        raise ValueError(
            "use the 112 English XML files at revision 6707c133de713130cabe647f2f218681d65fdc15"
        )
    return {k: p for k, p in files.items() if (k in DEV_IDS) == (split == "development")}


def interventions(arg):
    """All one-leaf removals, plus minimal two-leaf losses in each context."""
    internal = {s.conclusion for s in arg.steps.values()}
    leaves = sorted(arg.claims.keys() - internal - {arg.thesis})
    states = {}
    probes = {}
    accepted = set()
    for bits in range(1 << len(leaves)):
        key = f"s{bits}"
        active = [i for i in range(len(leaves)) if bits & (1 << i)]
        state = FidelityState(grants=[leaves[i] for i in active])
        states[key] = state
        if reference_frame(arg, state).verdict == "conditional":
            accepted.add(bits)
        # A proper subset always has a smaller bit mask. Probe selection
        # depends exclusively on the reference and never on a candidate.
        for i in active:
            after = bits ^ (1 << i)
            probes[f"{key}_{after}"] = FidelityProbe(
                kind="single", before=key, after=f"s{after}"
            )
        for i, j in combinations(active, 2):
            after = bits ^ (1 << i) ^ (1 << j)
            if {bits, bits ^ (1 << i), bits ^ (1 << j)} <= accepted and after not in accepted:
                probes[f"{key}_{after}"] = FidelityProbe(
                    kind="joint_loss", before=key, after=f"s{after}"
                )
    return states, probes


def segments(root):
    return {e.get("id")[1:]: e.text for e in root.findall("edu")}


def evaluate(roots, predictions, split, baseline=None):
    if not isinstance(predictions, dict) or predictions.keys() - roots.keys():
        raise ValueError("supply predictions keyed only by passage IDs in the selected split")
    cases, guesses, invalid = {}, {}, {}
    for key, root in roots.items():
        units = unit_symbols(segments(root), key)
        thesis, moves = reference(root)
        arg = as_argument(units, thesis, moves)
        states, probes = interventions(arg)
        cases[key] = FidelityCase(
            split=split,
            genre="microtext",
            topic=key,
            rationale="Published relation annotations, linked moves require all their premises.",
            reference=arg,
            states=states,
            probes=probes,
        )
        if key in predictions and predictions[key] is not None:
            try:
                if not isinstance(predictions[key], str):
                    raise ValueError("expected a move string")
                guesses[key] = as_argument(units, *predicted(predictions[key]))
            except ValueError as exc:
                invalid[key] = str(exc).splitlines()[0]
                guesses[key] = {}
    suite = FidelitySuite(
        name="arg_microtexts_v1",
        scope="relations",
        provenance="Peldszus and Stede, English units and expert moves, 6707c133.",
        cases=cases,
    )
    result = score_fidelity(
        suite,
        None if baseline else {"predictions": guesses},
        split=split,
        baseline=baseline,
    )
    for key, message in invalid.items():
        result.cases[key].error = message
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--split", choices=["development", "held_out"], default="held_out")
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--submission", type=Path, help="replacement predictions in move notation"
    )
    action.add_argument("--export", action="store_true", help="emit numbered segments only")
    action.add_argument("--baseline", choices=["reference", "unchanged"])
    parser.add_argument(
        "--details", action="store_true", help="include the local per-probe analysis"
    )
    args = parser.parse_args()
    try:
        paths = corpus_paths(args.corpus, args.split)
        roots = {k: ElementTree.parse(p).getroot() for k, p in paths.items()}
        if args.export:
            print(
                json.dumps(
                    {k: segments(r) for k, r in roots.items()}, indent=2, ensure_ascii=False
                )
            )
            return
        source = args.submission or (HELD if args.split == "held_out" else DEV)
        raw = None if args.baseline else source.read_bytes()
        result = evaluate(
            roots, {} if raw is None else _parse_json(raw), args.split, args.baseline
        )
        output = result.model_dump(exclude=set() if args.details else {"cases"})
        # Retain the sufficient statistics for both argument-weighted scores.
        # No passage, relation graph or answer trace is needed to recompute them.
        output["per_argument"] = {
            key: {
                "passed": case.passed.count,
                "total": case.passed.total,
                "verdicts": sum(t.verdicts for t in case.trials.values()),
            }
            for key, case in result.cases.items()
        }
        output["xml_sha256"] = XML_SHA256
        if raw is not None:
            output["submission_sha256"] = hashlib.sha256(raw).hexdigest()
        print(json.dumps(output, indent=2, sort_keys=True, ensure_ascii=False))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
