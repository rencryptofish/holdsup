"""Replay the HoldsUp 0.2 audit cases against the current implementation.

Run from the root with uv run --frozen python research/audit_02.py.
No model calls, source downloads, or writes. All changes are to in-memory copies.
Deliberately wrong inputs demonstrate what a reviewer could miss.
"""

import json
import runpy
from collections import Counter
from copy import deepcopy
from pathlib import Path

from holdsup import (
    Analyzer,
    Argument,
    ExtractionSet,
    SourcePack,
    audit_review,
    audit_sources,
    bind_review,
    check_causal,
    check_grounding,
    grade_extractions,
    plan_checks,
)

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "research" / "sa-2026-12-28"


def approved(reason):
    return dict(relevance="pass", sufficiency="pass", warrant="pass", reason=reason)


def support(claim, source, **detail):
    return dict(claim=claim, stance="supports", source=source, **detail)


def fresh(arg, review, *, require=None):
    """Issue a NEW receipt for each synthetic input, never replace a saved one."""
    bound = bind_review(arg, review)
    return Analyzer(arg, bound, options={"require_bound": True, "require": require}).evaluate(
        explore=False
    )


def grading():
    cases = ExtractionSet.from_json((ROOT / "benchmarks/extraction.json").read_bytes())
    originals = {
        k: p.readings["primary"].model_copy(deep=True)
        for k, p in cases.cases.items()
        if p.split == "held_out"
    }
    changed = deepcopy(originals)
    replacements = {
        "schedule": "With those two conditions, the Sunday series may shrink.",
        "canopy": "For these reasons we should remove the trees.",
        "rooms": "So we should decline to rent them.",
    }
    for name, sentence in replacements.items():
        arg = changed[name]
        arg.claims[arg.thesis].proposition = sentence
    missing_attack = deepcopy(originals)
    missing_attack["rooms"].objections.clear()

    def score(predictions):
        result = grade_extractions(dict(dataset=cases, predictions=predictions))
        return dict(
            exact=result.exact,
            total=result.total,
            errors=result.error_counts,
            structure=result.structure_exact,
            meaning=result.meaning_exact,
            coverage=result.coverage_exact,
            unassessed=result.meaning_unassessed,
        )

    return {
        "reference_copies": score(originals),
        "thesis_wording_changed": score(changed),
        "control_missing_attack": score(missing_attack),
        "changes": {
            k: [originals[k].claims[originals[k].thesis].proposition, v]
            for k, v in replacements.items()
        },
    }


def quoted(source, quote, proposition):
    return Argument.from_extraction(
        dict(thesis="result", claims={"result": dict(quote=quote, proposition=proposition)}),
        source=source,
    )


def grounding():
    cases = {
        "direction": ("Visits rose by 5%.", "Visits rose by 5%.", "Visits fell by 5%."),
        "unit": ("Demand hit 10 GW.", "Demand hit 10 GW.", "Demand hit 10 MW."),
        "reversed_quantifier": ("No workers left.", "No workers left.", "All workers left."),
        "equivalent_quantifier": (
            "Some members did not vote.",
            "Some members did not vote.",
            "Not all members voted.",
        ),
        "condition": (
            "The library will open on Sundays only if funding passes.",
            "The library will open on Sundays",
            "The library will open on Sundays.",
        ),
        "denied": (
            "The rumor that sales doubled was false.",
            "sales doubled",
            "Sales doubled.",
        ),
        "control_number": ("Visits rose by 5%.", "Visits rose by 5%.", "Visits rose by 9%."),
    }
    result = {}
    for name, parts in cases.items():
        candidate = quoted(*parts)
        check = check_grounding(candidate)["result"]
        try:
            bind_review(candidate, {})
            outcome = "allowed"
        except ValueError as exc:
            outcome = str(exc)
        result[name] = dict(
            location=check.location, issues=[i.field for i in check.issues], binding=outcome
        )
    source, quote, changed = cases["direction"]
    original = quoted(source, quote, quote)
    reversed_claim = quoted(source, quote, changed)
    # The finding deliberately keeps its original quote and stance.
    review = {"evidence": [support("result", "Test log", quote=source)]}
    old_receipt = bind_review(original, review)
    result["changed_after_review"] = audit_review(reversed_claim, old_receipt).status
    try:
        mistaken = fresh(reversed_claim, review)
        binding = "allowed"
    except ValueError as exc:
        if "grounding conflicts" not in str(exc):
            raise
        binding = "refused"
        mistaken = Analyzer(reversed_claim, review).evaluate(explore=False)
    result["wrong_at_first_review"] = dict(
        binding=binding,
        verdict=mistaken.verdict,
        receipt=mistaken.context.review_status,
        warnings=mistaken.warnings,
    )
    return result


def objections():
    # Keep the entire passage fixed. The reviewer verifies the repainting.
    # Its bearing on attendance has no separate review.
    lines = {
        "busy": "The library was full.",
        "extend": "We should extend the Sunday pilot.",
        "paint": "The lobby was repainted.",
        "festival": "A one-off festival brought most of the visitors.",
    }
    text = " ".join(lines.values())

    def run(attack=None, *, via=False, ruling=None):
        ids = ["busy", "extend"] + ([attack] if attack else [])
        claims = {k: dict(proposition=lines[k], quote=lines[k]) for k in ids}
        steps = {
            "renew": dict(
                premises=["busy"],
                conclusion="extend",
                scheme="PRACTICAL_REASONING",
                warrant="Strong demand justifies extending the pilot at current costs.",
            )
        }
        challenges = {}
        if attack:
            challenges["exception"] = dict(by=attack, kind="undercut", target="renew")
            if via:
                claims["unusual"] = dict(
                    origin="reconstructed", proposition="The crowd was a one-time novelty."
                )
                steps["explain"] = dict(premises=[attack], conclusion="unusual")
                challenges["exception"].update(by="unusual", via="explain")
        arg = Argument.from_extraction(
            dict(thesis="extend", claims=claims, steps=steps, objections=challenges),
            source=text,
        )
        review = dict(
            evidence=[support(k, "Test log", quote=lines[k]) for k in ids if k != "extend"],
            assessments={"renew": approved("A full house justifies a further trial.")},
        )
        if ruling:
            review["objection_reviews"] = {
                "exception": dict(
                    relevance=ruling,
                    targeting="pass",
                    evaluator="Synthetic reviewer",
                    reviewed_on="2026-12-28",
                    reason=(
                        "Visitors came for a one-time event, so attendance may not persist."
                        if ruling == "pass"
                        else "Paint color alone says nothing about ongoing demand."
                    ),
                )
            }
        r = fresh(arg, review)
        strict = fresh(arg, review, require=["objections"])
        sources = audit_sources(arg, review)
        return dict(
            verdict=r.verdict,
            with_objection_review_required=strict.verdict,
            unaccounted_passages=[p.text for p in sources.coverage.unresolved],
            inference=r.steps["renew"].status,
            objections={k: o.status for k, o in r.objections.items()},
            reviews={k: o.decision.status for k, o in r.objections.items()},
            warnings=r.warnings,
            questions=[q.target for q in r.next_questions],
        )

    return {
        "omit_exception": run(),
        "festival_undercut": run("festival"),
        "paint_undercut": run("paint"),
        "paint_requires_inference": run("paint", via=True),
        "paint_reviewed": run("paint", ruling="fail"),
        "festival_reviewed": run("festival", ruling="pass"),
    }


def survey():
    """Keep the data fixed. Compare hiding a contested equality with naming it."""

    def claim(text, group, value, relation):
        return dict(
            proposition=text,
            quote=text,
            meaning=dict(
                subject="project support",
                value=value,
                relation=relation,
                unit="%",
                period="June",
                scenario="current",
                population=group,
                denominator=group,
            ),
        )

    sample = "Among respondents, 60% support the project."
    target = "Over 50% of all residents support it."
    arg = Argument.from_extraction(
        dict(
            thesis="town",
            claims=dict(
                poll=claim(sample, "respondents", 60, "equals"),
                town=claim(target, "all residents", 50, "greater than"),
            ),
            steps={
                "infer": dict(
                    premises=["poll"],
                    conclusion="town",
                    scheme="GENERALIZATION",
                    force="necessary",
                )
            },
        ),
        source=f"{sample} {target}",
    )
    results = {}
    for key in ["rates_free", "rates_equated_in_domain", "equality_as_grant"]:
        graph = arg.model_dump()
        extra = ["r == t"] if key == "rates_equated_in_domain" else []
        premises = {"poll": "r == 60"}
        grants = []
        if key == "equality_as_grant":
            graph["claims"]["same_rate"] = dict(
                origin="reconstructed",
                proposition="The share supporting the project is identical in both populations.",
            )
            graph["steps"]["infer"]["premises"].append("same_rate")
            premises["same_rate"] = "r == t"
            grants.append("same_rate")
        check = dict(
            symbols=dict(r="real", t="real"),
            domain=["r >= 0", "t >= 0", "r <= 100", "t <= 100", *extra],
            premises=premises,
            conclusion="t > 50",
            bindings={
                sym: dict(claim=k, unit="%", period="June", scenario="current")
                for sym, k in [("r", "poll"), ("t", "town")]
            },
        )
        review = dict(
            evidence=[support("poll", "Test survey", quote=sample)],
            checks={"infer": check},
            assumptions=grants,
        )
        r = fresh(graph, review)
        strict = fresh(graph, review, require=["domain"])
        logic = r.steps["infer"].logic
        results[key] = dict(
            verdict=r.verdict,
            check=logic.status,
            core=logic.core,
            with_domain_review_required=strict.verdict,
            domain=logic.domain_audit.model_dump() if logic.domain_audit else None,
            scope=[x.field for x in r.steps["infer"].inference.scope],
            warnings=r.warnings,
            without_assumptions=r.without_assumptions,
        )
    return results


def causal():
    data = "Attendance increased in April. The city introduced the program in May."
    result = "The May program caused the April increase."
    arg = Argument.from_extraction(
        dict(
            thesis="effect",
            claims=dict(
                timing=dict(proposition=data, quote=data),
                effect=dict(kind="causal", proposition=result, quote=result),
            ),
            steps={
                "cause": dict(
                    premises=["timing"], conclusion="effect", scheme="CORRELATION_TO_CAUSE"
                )
            },
        ),
        source=f"{data} {result}",
    )
    review = dict(
        evidence=[support("timing", "Test records", quote=data)],
        assessments={"cause": approved("Reviewer accepted attribution.")},
    )
    r = fresh(arg, review)
    strict = fresh(arg, review, require=["causal"])
    separate = check_causal(
        dict(treatment="program", outcome="attendance", temporal_order="reversed")
    )
    review["causal_checks"] = {
        "cause": dict(
            result=separate,
            evaluator="Synthetic reviewer",
            reviewed_on="2026-12-28",
            reason="May follows April. The proposed cause came too late.",
        )
    }
    linked = fresh(arg, review)
    return dict(
        standalone=separate.status,
        graph=r.verdict,
        unperformed=r.steps["cause"].inference.causal_status,
        required_without_result=strict.verdict,
        linked=linked.verdict,
        linked_status=linked.steps["cause"].inference.causal_status,
        warnings=linked.warnings,
    )


def forecast():
    data = runpy.run_path(str(STUDY / "replay.py"))
    graph, review = data["checked_inputs"](data["read"](STUDY / "extension.json"))
    engine = Analyzer(
        graph, review, options={"require_bound": True}, as_of=data["CUTOFF"], timeout_ms=10000
    )
    base = engine.evaluate(explore=False)
    pack = SourcePack.from_json((STUDY / "timeline.sources.json").read_bytes())
    sources = audit_sources(graph, review, pack, as_of=data["CUTOFF"])
    plan = plan_checks(engine)
    robust = plan.possibilities
    if not robust.complete or robust.mandatory is None:
        raise RuntimeError("Could not complete the forecast comparison.")
    ranks = {check.id: i for i, check in enumerate(plan.checks, 1)}
    # Hold the switch universe fixed, except for the inference being withheld.
    losses = {}
    for key in ["compress", "transfer", "finish"]:
        after = engine.robust(
            withdraw=[key], candidates=[k for k in robust.candidates if k != key]
        )
        if not after.complete:
            raise RuntimeError(f"Unfinished withdrawal probe for {key}")
        losses[key] = dict(coverage=after.coverage, conditions=len(after.conditions or []))
    granted = data["CORE"] + data["DIRECT"] + data["LATER"]
    both = engine.evaluate(assume=granted, explore=False)
    staged = engine.evaluate(assume=granted, withdraw=["substitution"], explore=False)
    optimistic = plan_checks(engine, assume=granted)
    cut = next(x for x in optimistic.checks if x.id == "substitution")
    return dict(
        receipt=base.context.review_status,
        verdict=base.verdict,
        claims=len(base.claims),
        typed=sum(c.meaning is not None for c in base.claims.values()),
        grounding=dict(Counter(g.location for g in base.audit.grounding.values())),
        evidence=len(review.evidence),
        evidence_snapshots=sum(bool(e.snapshot) for e in review.evidence),
        source_receipt=dict(
            status=sources.status,
            claims=dict(Counter(c.location for c in sources.claims.values())),
            readings=dict(Counter(c.meaning for c in sources.claims.values())),
            findings=dict(
                Counter(
                    c.medium if c.location == "unique" else c.location
                    for c in sources.findings.values()
                )
            ),
            stances=dict(Counter(c.stance_check for c in sources.findings.values())),
            coverage_complete=sources.coverage.complete,
        ),
        warnings=base.warnings,
        planned=len(plan.checks),
        immediate_changes=sum(c.changes_target for c in plan.checks),
        grants_required={k: ranks[k] for k in robust.mandatory.on},
        highest_priority=[
            c.id for c in plan.checks[: len(robust.mandatory.on + robust.mandatory.off)]
        ],
        required_answers={c.id: c.required_answer for c in plan.checks if c.required_answer},
        blockers_must_stay_off=robust.mandatory.off,
        conditions=[c.model_dump() for c in robust.conditions or []],
        after_withholding=losses,
        with_both_routes_granted=dict(
            ready_before=both.claims["ready"].supporting_steps,
            ready_after=staged.claims["ready"].supporting_steps,
            forecast_before=both.verdict,
            forecast_after=staged.verdict,
            planner_distinguishes_routes=cut.distinguishes_routes,
        ),
    )


if __name__ == "__main__":
    print(
        json.dumps(
            dict(
                grading=grading(),
                grounding=grounding(),
                objections=objections(),
                survey=survey(),
                causal=causal(),
                forecast=forecast(),
            ),
            indent=2,
        )
    )
