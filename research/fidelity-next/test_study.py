"""Human review boundaries and extra transfer controls on invented inputs."""

from xml.etree import ElementTree

import pytest
from extended import align, evaluate, prepare, visible
from size import plan
from study import Registry, collect, freeze, packets

from holdsup import (
    Claim,
    FidelitySubmission,
    audit_fidelity,
    load_fidelity_suite,
    score_fidelity,
)


def tiny():
    suite = load_fidelity_suite()
    suite.cases = {"dev01": suite.cases["dev01"]}
    return suite


def test_label_freeze_checks_independent_endpoints_and_paths():
    suite = tiny()
    control = score_fidelity(suite, split="development", baseline="reference")
    record = {
        "author": "Author",
        "family": "room",
        "ambiguous": False,
        "rationale": "Agreement",
        "reasons": {k: e.reasons for k, e in control.cases["dev01"].expected.items()},
    }
    metadata = Registry(
        first="A",
        second="B",
        adjudicator="C",
        reviewed_on="2026-12-28",
        cases={"dev01": record},
    )
    assert freeze(suite, suite, suite, metadata)["agreement_counts"]["same_structure"] == 1
    metadata.adjudicator = "a"
    with pytest.raises(ValueError, match="independent"):
        freeze(suite, suite, suite, metadata)
    metadata.adjudicator = "C"
    metadata.cases["dev01"].reasons.pop(next(iter(record["reasons"])))
    with pytest.raises(ValueError, match="path labels"):
        freeze(suite, suite, suite, metadata)


def test_planning_draws_independent_groups_within_genre():
    suite = load_fidelity_suite()
    args = {k: v.reference for k, v in suite.select("held_out").items()}
    a = score_fidelity(suite, {"predictions": dict(list(args.items())[::2])})
    b = score_fidelity(suite, {"predictions": args})
    result = plan(a, b, None, counts=[3], draws=100)
    assert result["simulations"][0]["mean_documents"] == 9
    assert result["independent_pairs_normal_approximation"] > 0
    with pytest.raises(ValueError, match="no variation"):
        plan(a, a, None, draws=100)


def test_blinded_review_roundtrip_and_tampering():
    suite = tiny()
    good = suite.cases["dev01"].reference
    altered = good.model_copy(deep=True)
    altered.claims["extra"] = Claim(proposition="This won a prize.", origin="reconstructed")
    data = [FidelitySubmission(predictions={"dev01": a}) for a in (good, altered)]
    key, batches = packets(suite, data, "development")
    returned = []
    for i, batch in enumerate(batches):
        assert len(batch) == 1
        item = batch[0]
        assert set(item) == {"reference", "candidate", "source", "ticket", "wording_items"}
        returned.append(
            {
                "ticket": item["ticket"],
                "reviewer": str(i),
                "reviewed_on": "2026-12-28",
                "reason": "Synthetic review test",
                "unsupported": ["claim extra"]
                if "extra" in item["candidate"]["claims"]
                else [],
            }
        )
    docs = collect(suite, data, key, returned)
    for i, (submission, review) in enumerate(zip(data, docs, strict=True)):
        audit = audit_fidelity(
            suite, submission, split="development", assessments=review.assessments
        )
        assert (
            audit.automatic_fidelity == 1
            and audit.unsupported_addition_rate == i
            and audit.reviewed_for_additions == 1
        )
    with pytest.raises(ValueError, match="unknown or repeated"):
        collect(suite, data, key, [*returned, returned[0]])
    with pytest.raises(ValueError, match="unreturned"):
        collect(suite, data, key, returned[:1])
    with pytest.raises(ValueError, match="one person"):
        collect(suite, data, key, [row | {"reviewer": "same"} for row in returned])
    with pytest.raises(ValueError, match="does not exist"):
        collect(suite, data, key, [row | {"unsupported": ["claim absent"]} for row in returned])
    with pytest.raises(ValueError, match="predictions changed"):
        collect(suite, data[::-1], key, returned)
    docs[0].assessments[0].revision = "stale"
    with pytest.raises(ValueError, match="stale"):
        audit_fidelity(suite, data[0], split="development", assessments=docs[0].assessments)


def test_implicit_thesis_never_exported_and_split_spans_collected():
    doc = ElementTree.fromstring("""
    <arggraph topic_id="demo">
        <edu id="e7">The room</edu>
        <edu id="e8" implicit="true">WE SHOULD BOOK IT.</edu>
        <edu id="e9">is free.</edu>
        <adu id="a1"/><adu id="a2"/>
        <edge id="s1" src="e7" trg="a1" type="seg"/>
        <edge id="s2" src="e8" trg="a2" type="seg"/>
        <edge id="s3" src="e9" trg="a1" type="seg"/>
        <edge id="a" src="a1" trg="a2" type="sup"/>
    </arggraph>""")
    assert visible(doc) == {"1": "The room", "2": "is free."}
    roots = {"one": align(doc)}
    assert visible(roots["one"]) == {"1": "The room is free."}
    data = {"one": {"thesis_text": "Book the room.", "reading": "2 1>2"}}
    answers, review = prepare(roots, data)
    assert answers == {} and review["one"]["reference"] == "WE SHOULD BOOK IT."
    assert evaluate(roots, "implicit", answers).summary.score == 0
    decisions = {
        "one": {
            "equivalent": True,
            "reviewer": "A",
            "reviewed_on": "2026-12-28",
            "reason": "Test only",
            "revision": review["one"]["revision"],
        }
    }
    answers, _ = prepare(roots, data, decisions)
    assert evaluate(roots, "implicit", answers).summary.score == 1
    data["one"]["thesis_text"] = "Do not book the room."
    with pytest.raises(ValueError, match="stale"):
        prepare(roots, data, decisions)
