"""Run under both pytest and strict mypy as a typed library consumer."""

from typing import assert_type

from holdsup import (
    Analyzer,
    Argument,
    Claim,
    Evidence,
    FidelityResult,
    FidelitySuite,
    IdentityQuery,
    IdentityResult,
    Inspection,
    Objection,
    Reading,
    Report,
    Review,
    ReviewOptions,
    ScenarioQuery,
    ScenarioResult,
    SourceAudit,
    Step,
    audit_sources,
    bind_review,
    compare_identity,
    compare_readings,
    load_fidelity_suite,
    score_fidelity,
)


def test_typed_api() -> None:
    passage = Argument(
        thesis="t",
        claims={
            "t": Claim(proposition="The proposal passes."),
            "b": Claim(proposition="It has a majority."),
            "no": Claim(proposition="The vote may be invalid."),
        },
        steps={"s": Step(premises=["b"], conclusion="t")},
        objections={"o": Objection(by="no", target="s", kind="undercut")},
    )
    review = Review(evidence=[Evidence(claim="b", stance="supports", source="Mock count")])
    bound = bind_review(passage, review)
    engine = Analyzer(passage, bound, options=ReviewOptions(require_bound=True))
    assert_type(engine.evaluate(), Report)
    assert_type(engine.inspect(), Inspection)
    assert_type(audit_sources(passage, bound), SourceAudit)
    query = IdentityQuery(documents={"article": passage, "debate": passage})
    assert_type(compare_identity(query), IdentityResult)
    suite = assert_type(load_fidelity_suite(), FidelitySuite)
    assert_type(score_fidelity(suite, {"predictions": {}}), FidelityResult)
    result = engine.robust(ScenarioQuery(candidates=["s", "no"]))
    assert_type(result, ScenarioResult)
    assert result.minimum_cost is not None
    assert result.minimum_cost.replay(engine).verdict == "conditional"
    readings = {
        name: Reading(description=name, argument=passage, review=bound) for name in ("a", "b")
    }
    assert not compare_readings(readings, target="t").smallest_flips


def test_typed_review_api() -> None:
    from holdsup import (
        EnsembleRequest,
        EnsembleResult,
        LiteralReport,
        Outline,
        PassageResult,
        RelationConsensus,
        consensus_relations,
        extract_ensemble,
        extract_outline,
        suggest_literals,
    )

    units = {"1": "The club will probably qualify.", "2": "The club has paid."}
    draft = "1 2>1"
    request = EnsembleRequest(units=units, draft=draft, skip_decided=True)
    run = assert_type(extract_ensemble(request, reader=lambda prompt: draft), EnsembleResult)
    assert run.selected == draft
    assert_type(consensus_relations(units, [draft]), RelationConsensus)
    text = " ".join(units.values())
    assert_type(extract_outline(text), PassageResult)
    graph = assert_type(Outline(outline=draft).argument(text), Argument)
    annotated = assert_type(suggest_literals(graph), LiteralReport)
    assert annotated.suggestions["c1"].meaning.modality == "likely"
