"""When does a survey of 60% establish a majority of residents?

Run from this checkout with uv run --frozen python examples/survey.py.
All sources, names and reviewer decisions below are fictional.
"""

from __future__ import annotations

import json

from holdsup import Analyzer, Argument, Review, SourcePack, bind_review, bind_sources

SAMPLE = "In June, 60% of survey respondents supported the project."
TOWN = "In June, over 50% of town residents supported the project."


def build(bridge: str) -> Analyzer:
    """Keep the words and evidence fixed, and change only the reasoning."""
    if bridge not in {"free", "hidden", "same", "ten", "under_ten"}:
        raise ValueError("unknown bridge")
    claims = {
        key: {
            "proposition": text,
            "quote": text,
            "meaning": {
                "subject": "project support",
                "relation": relation,
                "value": value,
                "unit": "%",
                "period": "June",
                "scenario": "poll",
                "population": people,
                "denominator": people,
            },
        }
        for key, text, people, value, relation in [
            ("sample", SAMPLE, "respondents", 60, "equals"),
            ("town", TOWN, "residents", 50, "greater than"),
        ]
    }
    domain = ["r >= 0", "r <= 100", "t >= 0", "t <= 100"]
    formulas = {"sample": "r == 60"}
    assessments = {}
    grants = []
    if bridge == "hidden":
        domain.append("r == t")
    elif bridge != "free":
        text, formula = {
            "same": ("The sample and town rates are equal.", "r == t"),
            "ten": (
                "The sample overstates support by at most ten percentage points.",
                "r - t <= 10",
            ),
            "under_ten": (
                "The sample overstates support by less than ten percentage points.",
                "r - t < 10",
            ),
        }[bridge]
        claims["gap"] = {"proposition": text, "origin": "reconstructed"}
        formulas["gap"] = formula
        grants.append("gap")
        assessments["infer"] = {
            "reason": "The bridge is separately named and remains hypothetical.",
            "scope_reviews": [
                {
                    "field": field,
                    "reason": "The extra premise links the rates.",
                    "basis": ["gap"],
                }
                for field in ("population", "denominator")
            ],
        }

    arg = Argument.from_extraction(
        {
            "thesis": "town",
            "claims": claims,
            "steps": {
                "infer": {
                    "force": "necessary",
                    "scheme": "GENERALIZATION",
                    "premises": list(formulas),
                    "conclusion": "town",
                }
            },
        },
        source=f"{SAMPLE} {TOWN}",
    )
    review = Review.model_validate(
        {
            "evidence": [
                {
                    "id": "count",
                    "claim": "sample",
                    "stance": "supports",
                    "source": "survey",
                    "quote": SAMPLE,
                }
            ],
            "assumptions": grants,
            "assessments": assessments,
            "checks": {
                "infer": {
                    "symbols": {"r": "real", "t": "real"},
                    "domain": domain,
                    "premises": formulas,
                    "conclusion": "t > 50",
                    "bindings": {
                        symbol: {
                            "claim": claim,
                            "unit": "%",
                            "period": "June",
                            "scenario": "poll",
                        }
                        for symbol, claim in (("r", "sample"), ("t", "town"))
                    },
                }
            },
        }
    )
    pack = SourcePack.model_validate(
        {
            "documents": {"survey": {"role": "evidence", "text": SAMPLE}},
            "findings": {"count": {"document": "survey"}},
        }
    )
    return Analyzer(
        arg,
        bind_review(arg, review),
        options={"require_bound": True},
        sources=bind_sources(arg, review, pack),
    )


def run():
    summary = {}
    for case in ("free", "hidden", "same", "ten", "under_ten"):
        result = build(case).inspect()
        proof = result.report.steps["infer"].logic
        audit = proof.domain_audit
        summary[case] = {
            "faithfulness": result.faithfulness.status,
            "proof": proof.status,
            "ordinary": result.soundness.verdict,
            "strict": result.soundness.strict_verdict,
            "evidence_links": result.soundness.verified_findings,
            "hidden": [w.formulas for w in audit.withdrawals] if audit else [],
            "counterexample": proof.counterexample or (audit.counterexample if audit else None),
        }
    return summary


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
