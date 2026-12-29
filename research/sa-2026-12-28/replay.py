"""Compare two possible timelines in Situational Awareness, using the local library.

Run without network for analysis. --verify-anchors checks the three extra Essay II spans.
--emit argument and --emit review return complete inputs usable by the CLI.
"""

import argparse
import json
import runpy
from collections import Counter
from fractions import Fraction
from pathlib import Path
from urllib.request import urlopen

from holdsup import Analyzer, Argument, Review, ReviewBinding, bounds

HERE = Path(__file__).parent.resolve()
BASE = HERE.parents[1] / "examples" / "situational-awareness"
CUTOFF = "2026-12-28"
LATER = ["start", "expand", "triple", "finish"]
DIRECT = ["transfer", "autonomy"]
CORE = ["sustain", "deploy", "compress", "leap"]
BLOCKERS = ["data_wall", "serial_limit"]
KEYS = CORE + DIRECT + LATER + BLOCKERS
TARGETS = ["early", "agi_2027", "near", "three", "ready", "fleet", "fast", "super_2030"]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verified_quotes(extension):
    """Leave the published essays outside the distributable reconstruction."""
    url = extension["source"]
    if url != "https://situational-awareness.ai/from-agi-to-superintelligence/":
        raise ValueError("Expected the second essay.")
    parser = runpy.run_path(str(BASE / "run.py"))["ArticleText"]()
    with urlopen(url, timeout=25) as response:
        article = parser.extract(response.read().decode("utf-8"))
    for key, value in extension["claims"].items():
        if "quote" in value and article.count(value["quote"]) != 1:
            raise ValueError(f"Recheck the anchor for {key}")


def inputs(extension, *, generous=False):
    arg = read(BASE / "trajectory.json")
    rev = read(BASE / "trajectory.review.json")
    arg["claims"].update(extension["claims"])
    arg["steps"].update(extension["steps"])
    # Evaluate the forecast itself, as distinct from its attribution.
    arg["claims"]["super_2030"]["proposition"] = (
        "By the end of the decade AI systems will greatly surpass humans across many fields."
    )
    arg["steps"]["deploy"]["premises"] = ["ready", "slots"]
    rev["assessments"]["ahead"] = {
        "relevance": "pass",
        "sufficiency": "pass",
        "warrant": "pass",
        "reason": "For the same level of credibility, an earlier deadline satisfies a later one.",
    }
    for key in LATER:
        rev["assessments"][key] = {
            "relevance": "pass",
            "sufficiency": "open",
            "warrant": "open",
            "reason": extension["steps"][key]["question"],
        }
    for key, record in extension["observations"].items():
        arg["claims"][key] = {
            "origin": "reconstructed",
            "layer": "external",
            "kind": "later observation",
            "available_on": record["available_on"],
            "proposition": record["proposition"],
        }
        rev["evidence"].append(
            {
                "id": "report_" + key,
                "claim": key,
                "stance": "supports",
                "layer": "external",
                **{k: v for k, v in record.items() if k != "proposition"},
            }
        )
    arg["objections"]["level_mismatch"] = {
        "kind": "undercut",
        "by": "oversight_gap",
        "target": "proxy",
        "layer": "external",
        "available_on": "2026-12-21",
        "reason": "A task-level result does not by itself demonstrate whole-role autonomy.",
    }
    # Keep the alternative evidence standard distinct from the author's own case.
    rev["assessments"]["read_across"] = {
        "layer": "external",
        "available_on": "2026-12-23",
        "relevance": "pass",
        "sufficiency": "pass" if generous else "fail",
        "warrant": "pass" if generous else "open",
        "reason": (
            "For sensitivity only, accept the early milestone from indirect indicators."
            if generous
            else "Automation categories, experiment counts and benchmark slopes have different denominators. None identifies the gain in comparable research output per unit time."
        ),
    }
    return Argument.model_validate(arg), Review.model_validate(rev)


def checked_inputs(extension):
    """Apply the dated receipt without silently renewing any prior decision."""
    graph, review = inputs(extension)
    review.binding = ReviewBinding.from_json((HERE / "review.binding.json").read_bytes())
    return graph, review


def summarize(engine, switches, *, target="super_2030", withdraw=()):
    result = engine.robust(target=target, candidates=switches, withdraw=list(withdraw))
    if not result.complete:
        raise RuntimeError(result.partial)
    for witness in [*result.witnesses.values(), *(result.minimal or [])]:
        witness.replay(engine)
    return {
        "baseline": engine.evaluate(explore=False, withdraw=list(withdraw))
        .claims[target]
        .status,
        "coverage": result.coverage,
        "mandatory": result.mandatory.model_dump() if result.mandatory else None,
        "conditions": [item.model_dump() for item in result.conditions or []],
    }


def exhaustive(engine, summaries):
    """Compare both directions of every returned sufficient-condition list to grounded labels."""
    counts = Counter()
    for mask in range(1 << len(KEYS)):
        choices = {k for index, k in enumerate(KEYS) if (mask >> index) & 1}
        result = engine.evaluate(assume=choices, explore=False)
        for claim, summary in summaries.items():
            label = result.claims[claim].label
            counts[claim] += int(label == "in")
            matched = any(
                set(c["on"]) <= choices and not choices.intersection(c["off"])
                for c in summary["conditions"]
            )
            if matched != (label == "in"):
                raise AssertionError((claim, choices, label))
    return {"completions": 1 << len(KEYS), "accepted": dict(counts)}


def serial_limits():
    """Solve 10*(f+(1-f)/k) <= 1 year separately for fixed finite speedups k."""
    result = {}
    for k in (10, 20, 100):
        check = {
            "symbols": {"f": "real", "years": "real"},
            "domain": ["0 <= f and f <= 1"],
            "premises": {"elapsed": f"years == 10 * (f + (1 - f) / {k})"},
            "conclusion": "years <= 1",
        }
        limit = bounds(check, "f", require_conclusion=True)
        example = bounds(check, "years", given=["f == 0.10"])
        if limit.status != "bounded" or example.status != "bounded":
            raise RuntimeError("incomplete schedule query")
        if Fraction(limit.maximum.value) != Fraction(k - 10, 10 * (k - 1)):
            raise AssertionError(limit)
        result[str(k)] = {
            "maximum_unimproved_fraction": limit.maximum.value,
            "years_at_10_percent_unimproved": example.minimum.value,
        }
    return result


def analyze(extension):
    original = Analyzer(read(BASE / "trajectory.json"), read(BASE / "trajectory.review.json"))
    engine = Analyzer(*checked_inputs(extension), as_of=CUTOFF, options={"require_bound": True})
    # Counterfactual readings use only their own inputs, never the dated receipt.
    historical = Analyzer(
        *inputs(extension), options={"view": "as_argued", "as_of": "2024-06-30"}
    )
    generous = Analyzer(*inputs(extension, generous=True), as_of=CUTOFF)
    summaries = {claim: summarize(engine, KEYS, target=claim) for claim in TARGETS}
    staged = engine.evaluate(assume=CORE + LATER, withdraw=["substitution"], explore=False)
    if not (
        staged.claims["agi_2027"].label == "out" and staged.claims["super_2030"].label == "in"
    ):
        raise AssertionError("No staged route found")
    if not all(
        engine.evaluate(assume=CORE + DIRECT + LATER + [block], explore=False).verdict
        == "unsupported"
        for block in BLOCKERS
    ):
        raise AssertionError("Recheck shared objections")
    if summarize(historical, KEYS)["conditions"] != summaries["super_2030"]["conditions"]:
        raise AssertionError("Recheck the historical comparison")
    strict = engine.evaluate(explore=False)
    loose = generous.evaluate(explore=False)
    if strict.context.incomplete_checks or loose.context.incomplete_checks:
        raise RuntimeError("Incomplete formal checks")
    granted = CORE + DIRECT + LATER
    cuts = engine.withdrawals(assume=granted, candidates=granted)
    if not cuts.complete or not cuts.minimal:
        raise RuntimeError("Incomplete withdrawal search")
    for case in cuts.minimal:
        if case.replay(engine).claims["super_2030"].label == "in":
            raise AssertionError("A claimed withdrawal did not work")
    return {
        "evidence_cutoff": CUTOFF,
        "review": strict.audit.revisions.status,
        "input_revision": strict.context.input_revision,
        "size": {
            "claims": len(strict.claims),
            "steps": len(strict.steps),
            "objections": len(strict.objections),
        },
        "withdrawals_when_both_routes_granted": [case.on for case in cuts.minimal],
        "historical_as_argued": summarize(historical, KEYS),
        "later_observations": {
            key: strict.claims[key].status for key in extension["observations"]
        },
        "direct_only": summarize(original, CORE + DIRECT + BLOCKERS),
        "both_routes": summaries,
        "scenario_check": exhaustive(engine, summaries),
        "with_2027_inference_withdrawn": summarize(engine, KEYS, withdraw=["substitution"]),
        "with_early_progress_credited": summarize(generous, KEYS),
        "evidence_sensitivity": {
            key: [strict.claims[key].status, loose.claims[key].status] for key in TARGETS
        },
        "staged_example": {
            "assume": staged.assumptions,
            "withdraw": staged.withdrawn,
            "verdict": {claim: staged.claims[claim].status for claim in TARGETS},
        },
        "fixed_schedule": serial_limits(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-anchors", action="store_true")
    parser.add_argument("--emit", choices=("argument", "review", "results"), default="results")
    args = parser.parse_args()
    extension = read(HERE / "extension.json")
    if args.verify_anchors:
        verified_quotes(extension)
    if args.emit == "results":
        print(json.dumps(analyze(extension), indent=2, sort_keys=True))
    else:
        item = checked_inputs(extension)[int(args.emit == "review")]
        print(item.model_dump_json(indent=2, exclude_none=True))
