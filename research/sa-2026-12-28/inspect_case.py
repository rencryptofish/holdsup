"""Replay the multi-document forecast inspection and a separate proposed test.

Run with no arguments for a deterministic JSON summary, or --cuts to include
the wider, slower search over every live gate after both routes are granted.
No network, model calls, edits or fresh review bindings.
"""

from __future__ import annotations

import argparse
import json
import runpy
from collections import Counter
from pathlib import Path

from holdsup import (
    Analyzer,
    Argument,
    Claim,
    Review,
    SourcePack,
    compare_explanations,
    compare_readings,
    plan_checks,
)

HERE = Path(__file__).resolve().parent
CASE = runpy.run_path(str(HERE / "replay.py"))
CUTOFF = CASE["CUTOFF"]


def rival_accounts(graph, review):
    """Projection for a proposed future measurement. Do not edit the historical graph."""
    measure = "validated_speedup"
    shared = {"experiments": "present", "oversight_gap": "present"}
    proposed = Claim(
        origin="reconstructed",
        kind="proposed observation",
        proposition=(
            "With the same staffing and compute budgets, agent-assisted teams cut the "
            "median time from question to independently validated finding by at least "
            "one third on matched research projects."
        ),
    )
    projection = Argument(
        thesis=measure,
        claims={**{k: graph.claims[k] for k in shared}, measure: proposed},
    )
    subset = Review(evidence=[e for e in review.evidence if e.claim in shared])
    model = Analyzer(projection, subset, as_of=CUTOFF)
    test = compare_explanations(
        model,
        explanations={
            "end_to_end": {
                "description": "The gains extend through independent validation at this threshold.",
                "predictions": {**shared, measure: "present"},
            },
            "limited": {
                "description": "More experiments leave the validated speedup below this threshold.",
                "predictions": {**shared, measure: "absent"},
            },
        },
        tests={
            measure: {
                "question": "Do comparable projects reach a validated result in at most two thirds of the time?"
            }
        },
    )
    test.replay(model)
    return dict(
        design="Illustrative alternatives and measurement proposed by the analyst.",
        observations={key: item.state for key, item in test.observations.items()},
        status=test.status,
        compatible=test.compatible,
        shared=test.shared_observations,
        proposed_measurement=proposed.proposition,
        next_test=test.tests[0].model_dump(exclude_none=True),
    )


def summarize(*, cuts=False):
    extension = CASE["read"](HERE / "extension.json")
    graph, review = CASE["checked_inputs"](extension)
    pack = SourcePack.from_json((HERE / "timeline.sources.json").read_bytes())
    settings = {"require_bound": True, "as_of": CUTOFF}
    engine = Analyzer(graph, review, sources=pack, options=settings, timeout_ms=20000)
    inspection = engine.inspect()
    report = inspection.report
    sources = report.audit.sources
    if not sources or sources.status == "stale":
        raise ValueError("The source receipt must match the current graph and findings.")
    plan = plan_checks(engine)
    if not plan.complete or not inspection.robustness.complete:
        raise RuntimeError("An inspection or planning query did not finish.")
    conditions = inspection.robustness.completions.conditions
    required = set(plan.required_on + plan.required_off)
    shared_checks = [item.id for item in plan.checks[: len(required)]]
    if set(shared_checks) != required:
        raise AssertionError("The all-route requirements moved down the review queue.")
    for witness in inspection.robustness.completions.witnesses.values():
        witness.replay(engine)
    by_key = {entry.id: entry for entry in plan.checks}
    assumptions = CASE["CORE"] + CASE["DIRECT"] + CASE["LATER"]
    before = engine.evaluate(assume=assumptions, explore=False)
    after = engine.evaluate(assume=assumptions, withdraw=["substitution"], explore=False)
    strict = Analyzer(
        graph, review, sources=pack, options={**settings, "strict": True}, timeout_ms=20000
    )
    strict_outcome = strict.robust(explain=False)
    if not strict_outcome.complete:
        raise RuntimeError(strict_outcome.partial)

    # The second interpretation deliberately grants indirect indicators a
    # stronger bearing. It has no review receipt and is a sensitivity test.
    alternative, generous = CASE["inputs"](extension, generous=True)
    readings = {
        "original": {
            "description": "Bound review",
            "argument": graph,
            "review": review,
            "sources": pack,
        },
        "generous": {
            "description": "Treat the indirect indicators as enough for the early gain.",
            "argument": alternative,
            "review": generous,
            "sources": pack,
        },
    }
    comparison = {}
    for target in ("early", graph.thesis):
        paired = compare_readings(
            readings, target=target, options={"as_of": CUTOFF}, timeout_ms=10000
        )
        comparison[target] = {
            "stability": paired.stability,
            "verdicts": {k: r.verdict for k, r in paired.reports.items()},
            "changed_labels": paired.differences[0].changed_labels,
            "target_relation": paired.differences[0].target_meaning.relation,
        }

    result = {
        "cutoff": CUTOFF,
        "review": report.context.review_status,
        "graph": {
            "claims": len(graph.claims),
            "steps": len(graph.steps),
            "objections": len(graph.objections),
        },
        "source_receipt": {
            "revision": sources.input_revision,
            "archived_documents": len(inspection.faithfulness.archived_documents),
            "status": inspection.faithfulness.status,
            "stated_claims_located": len(inspection.faithfulness.located_claims),
            "reconstructed_claims": len(inspection.faithfulness.reconstructed_claims),
            "claim_readings": dict(Counter(c.meaning for c in sources.claims.values())),
            "finding_locations": dict(
                Counter(
                    c.medium if c.location == "unique" else c.location
                    for c in sources.findings.values()
                )
            ),
            "finding_stances": dict(Counter(c.stance_check for c in sources.findings.values())),
            "unresolved_segments": inspection.faithfulness.unresolved_passages,
            "coverage_complete": inspection.faithfulness.coverage_complete,
        },
        "support": {
            "ordinary": report.verdict,
            "strict": inspection.soundness.strict_verdict,
            "strict_withheld_steps": inspection.soundness.strict_withheld_steps,
            "unreviewed_objections": inspection.soundness.unreviewed_objections,
        },
        "robustness": {
            "ordinary_grants": inspection.robustness.completions.coverage,
            "strict_grants": strict_outcome.coverage,
            "strict_candidates": strict_outcome.candidates,
            "pending_attacks_only": inspection.robustness.objections.coverage,
            "conditions": [c.model_dump() for c in conditions],
            "alternative_review": comparison,
        },
        "investigation": {
            "checks": len(plan.checks),
            "immediate_flips": sum(c.changes_target for c in plan.checks),
            "first": shared_checks,
            "required_on": plan.required_on,
            "required_off": plan.required_off,
            "after_negative_answer": {
                name: {
                    "coverage": by_key[name].outcomes["unfavorable"].coverage,
                    "remaining_questions_no_longer_decisive": by_key[name]
                    .outcomes["unfavorable"]
                    .unnecessary,
                }
                for name in ["compress", "transfer", "finish"]
            },
            "withdraw_substitution_after_granting_both": {
                "ready_before": before.claims["ready"].supporting_steps,
                "ready_after": after.claims["ready"].supporting_steps,
                "before": before.verdict,
                "after": after.verdict,
            },
        },
        "rival_accounts": rival_accounts(graph, review),
    }
    if cuts:
        losses = engine.withdrawals(assume=assumptions, limit=128, timeout_ms=60000)
        if not losses.complete:
            raise RuntimeError(losses.partial)
        for loss in losses.minimal:
            if loss.replay(engine).claims[graph.thesis].label == "in":
                raise AssertionError("Withdrawal failed grounded replay")
        result["all_enabled_withdrawals"] = {
            "candidates": losses.candidates,
            "sizes": dict(Counter(str(len(row.on)) for row in losses.minimal)),
            "minimal": [row.on for row in losses.minimal],
            "signed_conditions": len(losses.conditions),
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cuts", action="store_true", help="also check losses of all live gates"
    )
    print(json.dumps(summarize(cuts=parser.parse_args().cuts), indent=2, sort_keys=True))
