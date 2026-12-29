"""Offline controls for the passage benchmark. None is a real model accuracy estimate."""

import argparse
import json

from holdsup import FidelitySubmission, load_fidelity_suite, score_fidelity

# Keep every citation, edge, speaker and structured field intact.
OPPOSITE = {
    "a01": "Thursday evening's library session cannot go ahead.",
    "a02": "The harbor office does not expect a warning to be issued.",
    "a03": "The committee opposes a weekend closure.",
    "a04": "The shop cannot fill all the orders today.",
    "a05": "The choir should decline the invitation to perform.",
    "a06": "The new ferry cannot start in June.",
    "e01": "We should not schedule a second performance.",
    "e02": "I oppose holding the repair café.",
    "e03": "The new pruning method probably reduced the yield.",
    "e04": "We should keep the rooftop closed to residents.",
    "e05": "I would remove the magazine from the neighborhood advertising list.",
    "e06": "I oppose building the footbridge.",
    "b01": "Even with both in place we cannot restart the school band.",
    "b02": "I want the café to open an hour later.",
    "b03": "We cannot release the grant money.",
    "b04": "We should keep the delivery ticket open.",
    "b05": "We cannot put the parade photograph in the archive.",
    "b06": "We should not book the gallery.",
}
CONTROLS = ("reference", "unchanged", "reversed", "no_objections", "split_premises")


def mutation(suite, mode):
    graphs = {}
    for key, case in suite.select("held_out").items():
        arg = case.reference.model_copy(deep=True)
        if mode == "reversed":
            arg.claims[arg.thesis].proposition = OPPOSITE[key]
        elif mode == "no_objections":
            arg.objections.clear()
        elif mode == "split_premises":
            for sid, step in list(arg.steps.items()):
                if len(step.inputs) < 2:
                    continue
                # Model a misreading of linked premises as independent reasons.
                for i, cid in enumerate(step.inputs):
                    name = sid if i == 0 else f"{sid}_{i}"
                    arg.steps[name] = step.model_copy(update={"premises": [cid], "backing": []})
        else:
            raise ValueError(mode)
        graphs[key] = arg.model_dump(
            exclude={"source"}, exclude_none=True, exclude_defaults=True
        )
    return FidelitySubmission(predictions=graphs)


def controls():
    suite = load_fidelity_suite()
    results = {}
    for mode in CONTROLS:
        if mode in ("reference", "unchanged"):
            result = score_fidelity(suite, baseline=mode)
        else:
            result = score_fidelity(suite, mutation(suite, mode))
        s = result.summary
        results[mode] = {
            "fidelity": s.score,
            "verdict_agreement": s.verdict_score,
            "passed": s.probes.count,
            "both_verdicts_correct": s.verdicts.count,
            "correct_verdict_wrong_path": s.correct_verdict_wrong_path,
            "meaning_preserved": s.source_fidelity.count,
            "false_supports": s.false_support.count,
            "unassessed": s.unassessed.count,
            "decisive_recovered": s.decisive_recall.count,
        }
    return {
        "suite": suite.name,
        "split": "held_out",
        "suite_revision": result.suite_revision,
        "scope": "Constructed stress tests on known readings. No extractor evaluated.",
        "arguments": s.arguments,
        "interventions": s.probes.total,
        "decisive": s.decisive_recall.total,
        "negative_endpoints": s.false_support.total,
        "controls": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--export", choices=CONTROLS[2:], help="print a deliberately flawed submission"
    )
    args = parser.parse_args()
    if args.export:
        print(mutation(load_fidelity_suite(), args.export).model_dump_json(indent=2))
    else:
        print(json.dumps(controls(), indent=2))
