"""Local relation transfer experiment on the explicit, 1:1 slice of Part 2.

Obtain the pinned corpus separately for permitted uses. See evaluation.md
for Skeppstedt, Peldszus & Stede (2018) and the CC BY-NC-SA 4.0 license.
Only --export emits passage text. Never share --details with a predictor.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from xml.etree import ElementTree

from holdsup import FidelityCase, FidelitySuite, score_fidelity
from holdsup.models import _parse_json

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "benchmarks"))
from fidelity_microtexts import interventions, segments
from microtexts import as_argument, predicted, reference, unit_symbols

REV = "99b652352212d69b76200f7ad85660b5b597c42a"
XML_SHA256 = "9ff26d466a161fb298dcdaa0fecbb9b990d074fc0d2e022fa460e9132b8461df"


def compatible(root):
    """Exclude inserted thesis text and anything requiring resegmentation."""
    edus = {e.get("id") for e in root.findall("edu")}
    adus = {e.get("id") for e in root.findall("adu")}
    seg = [e for e in root.findall("edge") if e.get("type") == "seg"]
    return (
        root.find("edu[@implicit='true']") is None
        and len(seg) == len(edus) == len(adus)
        and {e.get("src") for e in seg} == edus
        and {e.get("trg") for e in seg} == adus
    )


def corpus_all(corpus):
    paths = sorted((corpus / "corpus").glob("*.xml"))
    raw = [path.read_bytes() for path in paths]
    if hashlib.sha256(b"".join(raw)).hexdigest() != XML_SHA256:
        raise ValueError(f"use the 171 Arg-Microtexts Part 2 XML files at {REV}")
    # Stable opaque keys keep file names and corpus ordering out of the export.
    ids = [hashlib.sha256(p.name.encode()).hexdigest()[:16] for p in paths]
    return {k: g for k, g in sorted(zip(ids, map(ElementTree.fromstring, raw), strict=True))}


def corpus_slice(corpus):
    roots = {k: g for k, g in corpus_all(corpus).items() if compatible(g)}
    if len(roots) != 114 or len({g.attrib["topic_id"] for g in roots.values()}) != 34:
        raise ValueError("unexpected transfer slice")
    return roots


def run(
    roots,
    submission=None,
    *,
    name="microtexts_part2_explicit_bijective_v1",
    rationale="Explicit thesis with one English segment for each argument unit.",
):
    """Give this experiment its own revision, topic groups and provenance."""
    if submission is not None and (
        not isinstance(submission, dict) or submission.keys() - roots.keys()
    ):
        raise ValueError("supply only a mapping from exported IDs to readings")
    cases, guesses = {}, {}
    for key, root in roots.items():
        units = unit_symbols(segments(root), key)
        arg = as_argument(units, *reference(root))
        states, probes = interventions(arg)
        cases[key] = FidelityCase(
            split="held_out",
            genre="microtext",
            topic=root.attrib["topic_id"],
            rationale=rationale,
            reference=arg,
            states=states,
            probes=probes,
        )
        if submission is not None and submission.get(key) is not None:
            try:
                if not isinstance(submission[key], str):
                    raise ValueError("expected a numbered reading")
                guesses[key] = as_argument(units, *predicted(submission[key]))
            except ValueError:
                guesses[key] = {}  # mark invalid, retain all its probes
    suite = FidelitySuite(
        name=name,
        scope="relations",
        provenance=f"Skeppstedt, Peldszus & Stede (2018). Arg-Microtexts Part 2, {REV}.",
        cases=cases,
    )
    if submission is None:
        return score_fidelity(suite, baseline="reference")
    return score_fidelity(suite, {"predictions": guesses})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--export", action="store_true", help="emit visible numbered text only")
    action.add_argument("--reference", action="store_true", help="check the converter")
    action.add_argument("--submission", type=Path, help="sealed ID-to-reading map")
    parser.add_argument("--details", action="store_true", help="include local traces")
    args = parser.parse_args()
    try:
        roots = corpus_slice(args.corpus)
        if args.export:
            output = {k: segments(g) for k, g in roots.items()}
        else:
            raw = args.submission.read_bytes() if args.submission else None
            data = _parse_json(raw) if raw is not None else None
            if args.submission and not isinstance(data, dict):
                raise ValueError("submission must be a JSON object")
            result = run(roots, data)
            output = result.model_dump(exclude=set() if args.details else {"cases"})
            output["xml_sha256"] = XML_SHA256
            output["clusters"] = {k: g.attrib["topic_id"] for k, g in roots.items()}
            if raw is not None:
                output["submission_sha256"] = hashlib.sha256(raw).hexdigest()
        print(json.dumps(output, indent=2, ensure_ascii=False, sort_keys=True))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
