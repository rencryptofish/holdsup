"""Replay one assistant's frozen, retrospective source reviews, without editing v1."""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "benchmarks"))
from pilot import generate
from score import score_run

from holdsup import ReaderOptions, extract_relations, parse_relations

HERE = Path(__file__).parent
DATA = HERE.parents[1] / "benchmarks"


def replay(source, out):
    raw = (DATA / "microtexts.held-out.json").read_bytes()
    patch = (HERE / "assisted-edits.json").read_bytes()
    plan = json.loads(patch)
    if hashlib.sha256(raw).hexdigest() != plan["initial_sha256"]:
        raise ValueError("different initial predictions")
    batch = json.loads(raw)
    units = json.loads(source.read_bytes())
    if units.keys() != batch.keys() or plan["edits"].keys() - batch.keys():
        raise ValueError("different input roster")
    options = ReaderOptions(arms=["T", "G"])

    def responses():
        for key, passage in units.items():
            direct = parse_relations(passage, batch[key]).code()
            original = {"reading": direct, "cue": "implicit"}
            values = dict.fromkeys(["D", "T", "G"], original)
            change = plan["edits"].get(key)
            if change:
                text = passage[change["unit"]]
                cue = text[change["start"] : change["end"]]
                values[change["arm"]] = {"reading": change["reading"], "cue": cue}
            check = extract_relations(passage, options=options, responses=values)
            if any(c.error for c in check.calls):
                raise ValueError("invalid recorded edit")
            for arm in ["D", "T", "G"]:
                yield json.dumps(values[arm])

    answers = responses()
    generate(
        source,
        out,
        lambda prompt: next(answers),
        options=options,
        model={
            "reader": "offline replay of a single assistant review",
            "edits_sha256": hashlib.sha256(patch).hexdigest(),
        },
    )


if __name__ == "__main__":
    from xml.etree import ElementTree

    from score import corpus_paths, evaluate, outcomes, paired

    source, out, corpus = map(Path, sys.argv[1:])
    replay(source, out)
    score = score_run(out, corpus, "held_out")
    direct, targets, groups = [
        json.loads((out / f"{arm}.json").read_bytes()) for arm in ["D", "T", "G"]
    ]
    combined = {}
    for k, v in direct.items():
        if targets[k] != v and groups[k] != v:
            raise ValueError("at most one change per case")
        combined[k] = targets[k] if targets[k] != v else groups[k]
    roots = {
        k: ElementTree.parse(p).getroot() for k, p in corpus_paths(corpus, "held_out").items()
    }
    a, b = (evaluate(roots, x, "held_out") for x in (direct, combined))
    print(
        json.dumps(
            {
                "scope": "Retrospective assistant review. Playback costs are omitted.",
                "input_sha256": score["config"]["input_sha256"],
                "review_sha256": score["config"]["model"]["edits_sha256"],
                "suite_revision": a.suite_revision,
                "initial": outcomes(a),
                "target_only_menu": score["arms"]["T"]["vs_direct"],
                "group_only_menu": score["arms"]["G"]["vs_direct"],
                "combined": outcomes(b),
                "paired": paired(a, b, None),
            },
            indent=2,
            sort_keys=True,
        )
    )
