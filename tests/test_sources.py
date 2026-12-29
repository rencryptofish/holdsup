"""Source-fidelity regressions, independent of the graph's acceptance semantics."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from pydantic import ValidationError

from holdsup import Analyzer, Argument, Review
from holdsup.models import Evidence
from holdsup.provenance import finding_ids
from holdsup.sources import (
    PassageDecision,
    SourceAttestation,
    SourceDocument,
    SourcePack,
    SourceRef,
    audit_sources,
    bind_sources,
)

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "sources"
REQUIRE = {"require": ["sources"]}
ACCEPT = {
    "decision": "accepted",
    "evaluator": "R",
    "reviewed_on": "2026-01-02",
    "reason": "Checked the scope and direction of the comparison.",
}


@pytest.fixture
def example():
    return (
        Argument.from_json((EXAMPLE / "argument.json").read_text()),
        Review.from_json((EXAMPLE / "review.json").read_text()),
        SourcePack.from_json((EXAMPLE / "pack.json").read_text()),
    )


def one(quote="Visits rose by 5%.", proposition=None, source=None):
    claim = {"quote": quote, "proposition": proposition or quote}
    arg = {"thesis": "p", "claims": {"p": claim}}
    if source:
        arg["source"] = {"text": source}
    return arg


def checked_status(a, r, pack):
    return (
        Analyzer(a, r, options=REQUIRE, sources=pack)
        .evaluate(explore=False)
        .claims[a.thesis]
        .status
    )


def test_example_requires_a_separate_review_for_a_paraphrased_finding(example):
    a, r, p = example
    first = audit_sources(a, r, p)
    assert first.blocked_findings == ["count"]
    assert first.findings["count"].location == "unique"
    assert first.findings["count"].stance_check == "unassessed"
    assert first.coverage.complete and first.coverage.omitted[0].text == "Meeting notes"
    assert first.claims["full"].speaker == "Ada"
    assert first.warrants["rule"].meaning == "verbatim"
    assert checked_status(a, r, p) == "unsupported"
    # Inspecting sources alone does not change legacy review policy.
    assert (
        Analyzer(a, r, sources=p).evaluate(explore=False).claims["renew"].status == "supported"
    )

    bound = bind_sources(a, r, p)
    result = audit_sources(a, r, bound)
    assert result.status == "checked"
    assert result.findings["count"].stance_check == "reviewed"
    assert result.findings["count"].attestation.evaluator == "Sam"
    assert checked_status(a, r, bound) == "supported"
    assert p.binding is None
    assert result.input_revision != first.input_revision
    with pytest.raises(ValueError, match="already bound"):
        bind_sources(a, r, bound)
    with pytest.raises(ValueError, match="bind sources"):
        p.without_text()


def test_historical_receipts_replay_without_articles_and_detect_edits(example):
    a, r, p = example
    raw = p.documents["minutes"].text
    bound = bind_sources(a, r, p)
    encoded = bound.without_text().model_dump_json(exclude_none=True, exclude_defaults=True)
    assert "The hall filled twice." not in encoded
    assert "reached capacity on two evenings" not in encoded
    archive = SourcePack.from_json(encoded)
    result = audit_sources(a, r, archive)
    assert result.status == "checked"
    assert result.documents["minutes"].status == "archived"
    assert result.documents["minutes"].revision == hashlib.sha256(raw.encode()).hexdigest()
    assert result.claims["full"].archived and result.claims["full"].context is None
    assert result.findings["count"].archived and result.findings["count"].start == 0
    assert result.warrants["rule"].archived
    assert result.coverage.complete and all(p.text is None for p in result.coverage.mapped)
    assert checked_status(a, r, archive) == "supported"
    assert bound.documents["minutes"].text == raw
    with pytest.raises(ValueError, match="requires current source text"):
        bind_sources(a, r, archive, replace=True)

    # Replay the archived positions on exactly matching live bytes.
    archive.documents["minutes"].text = raw
    assert not audit_sources(a, r, archive).claims["full"].archived
    archive.documents["minutes"].text += "\n"
    changed = audit_sources(a, r, archive)
    assert changed.status == "stale" and changed.blocked_claims == ["full"]
    assert not changed.blocked_findings and not changed.blocked_steps
    assert not changed.coverage.complete
    assert checked_status(a, r, archive) != "supported"
    with pytest.raises(ValueError, match="changed after inspection"):
        archive.without_text()


@pytest.mark.parametrize("archived", [True, False])
def test_binding_covers_reference_review_snapshot_target_and_warrant_inputs(example, archived):
    a, r, p = example
    packed = bind_sources(a, r, p)
    if archived:
        packed = packed.without_text()
    for change in ("stance", "locator", "attestation", "metadata", "receipt"):
        edited = packed.model_copy(deep=True)
        review = r.model_copy(deep=True)
        if change == "stance":
            review.evidence[0].stance = "contradicts"
        elif change == "locator":
            edited.findings["count"].start = 0
            edited.findings["count"].end = 4
        elif change == "attestation":
            edited.findings["count"].attestation.evaluator = "Other reviewer"
        elif change == "metadata":
            edited.documents["ledger"].snapshot = "trial-2"
        else:
            edited.binding.links["findings:count"].check.start = 2
        result = audit_sources(a, review, edited)
        assert result.findings["count"].status == "stale", change
        assert result.status == "stale"
        assert result.blocked_findings == ["count"]
        assert result.blocked_claims == result.blocked_steps == []
        assert result.coverage.complete
        assert not result.stale_coverage

    # Editing the fact changes the claim, the rule's endpoint and the finding's target.
    a.claims["full"].proposition = "The hall was empty."
    result = audit_sources(a, r, packed)
    assert result.blocked_claims == ["full"]
    assert result.blocked_steps == ["rule"]
    assert result.blocked_findings == ["count"]
    assert result.claims["renew"].status == "checked"
    assert result.stale_coverage == ["minutes", "policy"]


def test_a_changed_stated_warrant_blocks_the_rule_without_rejecting_the_observation(example):
    a, r, p = example
    packed = bind_sources(a, r, p)
    a.steps["rule"].warrant = "If the hall reaches capacity twice, end the trial."
    result = audit_sources(a, r, packed)
    assert result.blocked_steps == ["rule"]
    assert result.blocked_claims == result.blocked_findings == []
    report = Analyzer(a, r, sources=packed, options=REQUIRE).evaluate(explore=False)
    assert report.claims["full"].status == "supported"
    assert report.claims["renew"].status != "supported"


def test_a_bad_link_cannot_veto_an_independently_verified_route(example):
    a, r, p = example
    text = a.claims["full"].quote
    r.evidence.append(
        Evidence(id="veto", claim="full", source="wrong", stance="contradicts", quote=text)
    )
    p.documents["wrong"] = SourceDocument(role="evidence", text=text)
    p.findings["veto"] = SourceRef(
        document="wrong", attestation=SourceAttestation.model_validate(ACCEPT)
    )
    bound = bind_sources(a, r, p)
    result = audit_sources(a, r, bound)
    assert result.blocked_claims == [] and result.blocked_findings == ["veto"]
    assert result.findings["veto"].status == "conflict"
    assert result.findings["veto"].stance_check == "conflict"
    assert result.findings["count"].status == "checked"
    assert result.status == "conflict"
    assert checked_status(a, r, bound) == "supported"


@pytest.mark.parametrize(
    ("quote", "proposition", "field"),
    [
        ("Visits rose by 5%.", "Visits fell by 5%.", "direction"),
        ("Demand hit 10 GW.", "Demand hit 10 MW.", "unit"),
        ("No workers left.", "All workers left.", "quantifier"),
    ],
)
def test_detect_bad_first_interpretation_and_supporting_stance(quote, proposition, field):
    a = one(quote, proposition)
    r = {
        "evidence": [
            {"id": "e", "claim": "p", "source": "log", "stance": "supports", "quote": quote}
        ]
    }
    ref = {"document": "log", "attestation": ACCEPT}
    p = {
        "documents": {"log": {"role": "both", "text": quote}},
        "claims": {"p": ref},
        "findings": {"e": ref},
    }
    for pack in [p, bind_sources(a, r, p), bind_sources(a, r, p).without_text()]:
        result = audit_sources(a, r, pack)
        assert result.status == "conflict"
        assert result.claims["p"].meaning == "conflict"
        assert result.findings["e"].stance_check == "conflict"
        assert any(field in message for message in result.findings["e"].issues)
    # Even without the underlying file the declared quote can expose a mismatch.
    check = audit_sources(a, r).findings["e"]
    assert check.location == "no_source" and check.status == "conflict"


def test_evidence_stance_requires_context_even_when_opposition_is_plausible():
    a = one()
    text = "Visits fell by 5%."
    r = Review(
        evidence=[Evidence(claim="p", source="records", stance="contradicts", quote=text)]
    )
    (fid,) = finding_ids(r)
    assert fid.startswith("@")
    p = {
        "documents": {"records": {"role": "evidence", "text": text}},
        "findings": {fid: {"document": "records", "attestation": ACCEPT}},
    }
    assert audit_sources(a, r, p).findings[fid].status == "incomplete"
    bound = bind_sources(a, r, p)
    check = audit_sources(a, r, bound).findings[fid]
    assert check.declared_stance == "contradicts" and check.stance_check == "reviewed"
    assert check.status == "checked"
    r.evidence[0].note = "Changed"
    result = audit_sources(a, r, bound.without_text())
    assert result.status == "stale" and result.blocked_findings == finding_ids(r)


def test_evidence_url_and_snapshot_are_checked():
    a = one()
    text = "Visits rose by 5%."
    r = Review(
        evidence=[
            Evidence(
                id="e",
                claim="p",
                stance="supports",
                source="https://example.org/ledger#visits",
                quote=text,
                snapshot="log-1",
            )
        ]
    )
    p = SourcePack(
        documents={
            "records": SourceDocument(
                role="evidence", text=text, url="https://example.org/ledger", snapshot="log-1"
            )
        }
    )
    assert audit_sources(a, r, p).findings["e"].stance_check == "consistent"
    r.evidence[0].snapshot = "other"
    assert audit_sources(a, r, p).findings["e"].status == "stale"
    r.evidence[0].snapshot = None
    p.findings["e"] = SourceRef(document="records")
    p.documents["records"].url = "https://example.org/other"
    assert audit_sources(a, r, p).findings["e"].status == "conflict"
    p.documents["records"].url = r.evidence[0].source
    p.findings["e"].quote = "Different quote"
    assert audit_sources(a, r, p).findings["e"].location == "missing"


def test_locators_agree_with_original_unicode_text_and_speaker():
    text = "Renée: Demand fell.\nAda: Demand  fell."
    a = one("Demand fell.")
    a["claims"]["p"]["speaker"] = "Ada"
    p = {"documents": {"minutes": {"text": text}}}
    assert audit_sources(a, pack=p).claims["p"].location == "ambiguous"
    start = text.index("Demand  fell.")
    p["claims"] = {"p": {"document": "minutes", "start": start, "end": len(text)}}
    result = audit_sources(a, pack=p).claims["p"]
    assert (result.start, result.end) == (start, len(text))
    assert result.speaker == "Ada" and result.meaning == "verbatim"
    a["claims"]["p"]["selector"] = {"prefix": "Renée: "}
    assert audit_sources(a, pack=p).claims["p"].location == "missing"
    del p["claims"]
    assert audit_sources(a, pack=p).claims["p"].status == "conflict"


def test_no_silent_substitution_for_missing_text_or_claim():
    a = one()
    assert audit_sources(a).claims["p"].location == "no_source"
    p = {"documents": {"x": {"revision": "1" * 64}}}
    result = audit_sources(a, pack=p)
    assert result.claims["p"].location == "unavailable"
    assert result.coverage.unavailable == ["x"]
    p["documents"]["x"]["text"] = "Visits rose by 5%."
    assert audit_sources(a, pack=p).status == "stale"
    p = {"documents": {"x": {"text": "Visits rose by 5%.", "scope": "excerpt"}}}
    result = audit_sources(a, pack=p)
    assert result.claims["p"].meaning == "unassessed"
    assert result.coverage.excerpts == ["x"] and not result.coverage.complete
    a["claims"]["p"] = {"origin": "reconstructed", "proposition": "Visits rose."}
    p["claims"] = {"p": {"document": "x"}}
    assert audit_sources(a, pack=p).claims == {}
    with pytest.raises(ValueError, match="without a stated item"):
        bind_sources(a, pack=p)


def test_as_of_does_not_reuse_future_review_or_source(example):
    a, r, p = example
    packed = bind_sources(a, r, p)
    for pack in [packed, packed.without_text()]:
        before = audit_sources(a, r, pack, as_of="2026-09-03")
        assert before.documents["ledger"].status == "future"
        assert before.blocked_findings == ["count"]
        before_review = audit_sources(a, r, pack, as_of="2026-09-04")
        assert before_review.findings["count"].stance_check == "unassessed"
        assert before_review.blocked_findings == ["count"]
        assert audit_sources(a, r, pack, as_of="2026-09-05").status == "checked"
    with pytest.raises(ValidationError):
        audit_sources(a, r, packed, as_of="2026-02-30")


@pytest.mark.parametrize("decision", ["open", "rejected"])
def test_open_and_negative_attestations_cannot_be_promoted(example, decision):
    a, r, p = example
    p.findings["count"].attestation.decision = decision
    result = audit_sources(a, r, bind_sources(a, r, p))
    assert result.findings["count"].status == (
        "conflict" if decision == "rejected" else "incomplete"
    )


def test_strict_sidecar_schema_and_references():
    with pytest.raises(ValidationError):
        SourceRef(document="a", start=1)
    with pytest.raises(ValidationError):
        SourceRef(document="a", start=1, end=1)
    with pytest.raises(ValidationError):
        PassageDecision(document="a", disposition="omitted", quote="Title")
    with pytest.raises(ValidationError):
        PassageDecision(document="a", disposition="mapped", quote="Title")
    with pytest.raises(ValidationError):
        SourcePack.model_validate({"documents": {"d": {"texte": "misspelled"}}})
    with pytest.raises(ValueError, match="duplicate JSON key"):
        SourcePack.from_json('{"claims": {}, "claims": {}}')
    with pytest.raises(ValueError, match="reserved"):
        audit_sources(one(source="Visits rose by 5%."), pack={"documents": {"source": {}}})


def test_transcriptions_require_attribution_and_independent_assessment():
    text = "Visits rose by 5%."
    a = one()
    r = {
        "evidence": [
            {"id": "e", "claim": "p", "source": "chart", "stance": "supports", "quote": text}
        ]
    }
    with pytest.raises(ValidationError, match="snapshot"):
        SourceDocument(medium="transcription", text=text)
    p = SourcePack(
        documents={
            "chart": SourceDocument(
                medium="transcription",
                text=text,
                role="evidence",
                snapshot="chart-v1",
                context="AI transcription of the left column.",
            )
        }
    )
    result = audit_sources(a, r, bind_sources(a, r, p).without_text())
    assert result.findings["e"].location == "unique"
    assert result.findings["e"].meaning == "unassessed"
    assert result.findings["e"].stance_check == "unassessed"
    assert result.blocked_findings == ["e"]
    p.findings["e"] = SourceRef(
        document="chart", attestation=SourceAttestation.model_validate(ACCEPT)
    )
    approved = bind_sources(a, r, p).without_text()
    assert not audit_sources(a, r, approved).blocked_findings
    approved.documents["chart"].snapshot = "chart-v2"
    assert audit_sources(a, r, approved).findings["e"].status == "stale"


def test_known_unavailable_sources_preserve_the_reason():
    p = {"documents": {"chart": {"role": "evidence", "unavailable_reason": "Missing image."}}}
    r = {"evidence": [{"claim": "p", "id": "e", "source": "chart", "stance": "supports"}]}
    bound = bind_sources(one(), r, p).without_text()
    check = audit_sources(one(), r, bound).findings["e"]
    assert check.location == "unavailable" and check.status == "incomplete"
    assert "Missing image." in check.issues
    with pytest.raises(ValidationError):
        SourceDocument(text="A supplied document", unavailable_reason="Missing")


@pytest.mark.parametrize("change", ["lost", "edited", "removed", "retargeted"])
def test_argument_coverage_is_stale_on_edits_removal_or_missing_receipts(example, change):
    a, r, p = example
    archived = bind_sources(a, r, p).without_text()
    if change == "lost":
        del archived.binding.coverage["minutes"]
    elif change == "edited":
        archived.binding.coverage["minutes"].coverage.mapped[0].start += 1
    elif change == "removed":
        del archived.documents["minutes"]
    else:
        archived.passages[0].reason = "New reason"
    audit = audit_sources(a, r, archived)
    assert audit.status == "stale" and not audit.coverage.complete
    assert audit.stale_coverage == ["minutes"]
    assert audit.coverage.unavailable == ["minutes"]


def test_a_sidecar_cannot_redirect_an_explicit_document_id(example):
    a, r, p = example
    p.documents["other"] = p.documents["ledger"].model_copy(deep=True)
    p.findings["count"].document = "other"
    for packed in [p, bind_sources(a, r, p).without_text()]:
        result = audit_sources(a, r, packed)
        assert result.findings["count"].status == "conflict"
        assert result.blocked_findings == ["count"]
        assert not result.stale_coverage


def test_abstract_heading_is_not_a_speaker():
    text = "Abstract:We found no change."
    check = audit_sources(one(text), pack={"documents": {"abstract": {"text": text}}}).claims[
        "p"
    ]
    assert check.speaker is None
