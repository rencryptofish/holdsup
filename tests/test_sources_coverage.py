"""Every visible argument span needs a destination, an omission or review."""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest

from holdsup.sources import SourcePack, audit_sources, bind_sources


def embedded(text, quote="The hall filled."):
    return {
        "source": {
            "text": text,
            "speaker": "Ada",
            "context": "A hearing on the trial.",
            "snapshot": "minutes",
            "published_on": "2026-09-02",
        },
        "thesis": "full",
        "claims": {"full": {"proposition": quote, "quote": quote}},
    }


def test_embedded_context_and_dated_source_are_bound():
    a = embedded("The hall filled.")
    p = bind_sources(a)
    audit = audit_sources(a, pack=p)
    assert audit.status == "checked" and audit.coverage.complete
    assert audit.claims["full"].speaker == "Ada"
    assert audit.claims["full"].document == "source"
    assert audit.documents["source"].snapshot == "minutes"
    early = audit_sources(a, pack=p, as_of="2026-09-01")
    assert early.coverage.unavailable == ["source"]
    assert early.blocked_claims == ["full"]
    a["source"]["context"] = "An unrelated hearing."
    assert audit_sources(a, pack=p).claims["full"].status == "stale"


def test_cues_highlight_unrepresented_exceptions_qualifications_and_alternatives():
    source = (
        "Minutes\nThe hall filled. Except on Friday. However, this was a holiday. "
        "Another explanation is the festival. Tickets sold because the play was popular."
    )
    audit = audit_sources(embedded(source))
    assert audit.coverage.complete is False
    assert audit.claims["full"].location == "unique"
    assert "Except on Friday." in audit.claims["full"].context
    assert [p.targets for p in audit.coverage.mapped] == [["full"]]
    items = audit.coverage.unresolved
    assert "exception" in items[0].cues
    assert "alternative" in items[1].cues
    assert "qualification" in items[2].cues
    assert "reason" in items[3].cues
    assert items[-2].text == "Minutes"
    for item in items + audit.coverage.mapped:
        assert item.text == source[item.start : item.end]


def test_partial_quotes_do_not_cover_the_surrounding_condition():
    a = embedded(
        "The library will open on Sundays only if funding passes.",
        quote="The library will open on Sundays",
    )
    audit = audit_sources(a)
    assert audit.claims["full"].status == "conflict"
    assert [span.text for span in audit.coverage.unresolved] == ["only if funding passes."]
    assert audit.coverage.unresolved[0].cues == ["qualification"]
    assert not audit.coverage.complete


def test_explicit_mapping_and_reasoned_omission_do_not_change_evidence():
    text = "Minutes\nThe hall filled. The fire inspector agreed."
    a = embedded(text)
    p = {
        "passages": [
            {
                "document": "source",
                "quote": "Minutes",
                "disposition": "omitted",
                "reason": "Heading",
            },
            {
                "document": "source",
                "start": text.index("The fire"),
                "end": len(text),
                "disposition": "mapped",
                "targets": ["full"],
                "reason": "Corroborating assertion",
            },
        ]
    }
    bound = bind_sources(a, pack=p)
    result = audit_sources(a, pack=bound)
    assert result.coverage.complete
    assert result.coverage.omitted[0].reason == "Heading"
    assert result.coverage.mapped[1].reason == "Corroborating assertion"
    assert not result.findings
    bound.passages[0].reason = "Changed"
    changed = audit_sources(a, pack=bound)
    assert changed.status == "stale"
    assert changed.claims["full"].status == "checked"
    assert not changed.coverage.complete and not changed.coverage.omitted


def test_disagreeing_decisions_are_visible_even_after_a_binding():
    a = embedded("The hall filled. The hall reopened.")
    p = {
        "passages": [
            {
                "document": "source",
                "quote": "The hall filled.",
                "disposition": "omitted",
                "reason": "An error",
            },
            {
                "document": "source",
                "quote": "The hall reopened.",
                "disposition": "unresolved",
                "reason": "Who reopened it?",
            },
        ]
    }
    result = audit_sources(a, pack=bind_sources(a, pack=p))
    first, second = result.coverage.unresolved
    assert first.targets == ["full"]
    assert "disagree" in first.reason
    assert second.reason == "Who reopened it?"
    assert not result.coverage.complete and not result.coverage.omitted


@pytest.mark.parametrize(
    "decision",
    [
        {"document": "missing", "quote": "Minutes", "disposition": "unresolved"},
        {
            "document": "source",
            "quote": "Minutes",
            "disposition": "mapped",
            "targets": ["unknown"],
        },
        {"document": "source", "quote": "wrong", "disposition": "omitted", "reason": "Header"},
    ],
)
def test_bad_manual_dispositions_never_hide_a_source_gap(decision):
    a = embedded("Minutes\nThe hall filled.")
    p = {"passages": [decision]}
    result = audit_sources(a, pack=p)
    assert not result.coverage.complete
    assert result.coverage.issues
    assert result.coverage.unresolved[0].text == "Minutes"
    with pytest.raises(ValueError):
        bind_sources(a, pack=p)


def test_offset_only_locator_is_bound_and_out_of_range_is_rejected():
    a = {"thesis": "full", "claims": {"full": {"proposition": "The hall filled."}}}
    text = "Ada: The hall filled."
    p = {
        "documents": {"minutes": {"text": text}},
        "claims": {"full": {"document": "minutes", "start": 5, "end": len(text)}},
    }
    result = audit_sources(a, pack=bind_sources(a, pack=p).without_text())
    assert result.status == "checked" and result.claims["full"].start == 5
    p["claims"]["full"]["end"] += 1
    assert audit_sources(a, pack=p).claims["full"].location == "missing"


def test_archived_coverage_cannot_be_edited_into_completeness():
    a = {"thesis": "p", "claims": {"p": {"proposition": "Yes.", "quote": "Yes."}}}
    p = bind_sources(a, pack={"documents": {"minutes": {"text": "Yes. No."}}}).without_text()
    p.binding.coverage["minutes"].coverage.complete = True
    p.binding.coverage["minutes"].coverage.unresolved = []
    result = audit_sources(a, pack=p)
    assert result.status == "stale"
    assert not result.coverage.complete and result.coverage.unavailable == ["minutes"]
    assert result.claims["p"].status == "checked"


def test_situational_awareness_offline_receipt():
    path = Path(__file__).resolve().parents[1] / "research" / "sa-2026-12-28"
    if not path.exists():
        pytest.skip("Research data is outside the packaged library")
    replay = runpy.run_path(str(path / "source_pack.py"))
    audit = replay["audit_timeline"]()
    assert len(audit.claims) == 15 and len(audit.findings) == 15
    assert sum(d.status == "archived" for d in audit.documents.values()) == 13
    chart = audit.documents["chart"]
    assert chart.medium == "transcription" and chart.scope == "excerpt"
    assert chart.snapshot == replay["IMAGE_HASH"] and "AI model" in chart.context
    assert "x=130-905" in chart.context
    assert all(c.archived and c.location == "unique" for c in audit.claims.values())
    assert (
        sum(c.location == "unique" and c.medium == "text" for c in audit.findings.values())
        == 14
    )
    (transcribed,) = (c for c in audit.findings.values() if c.medium == "transcription")
    assert transcribed.revision != chart.snapshot
    assert transcribed.location == "unique" and transcribed.archived
    assert transcribed.attestation is None and transcribed.status == "incomplete"
    assert all(c.stance_check == "unassessed" for c in audit.findings.values())
    assert not audit.coverage.complete and audit.coverage.unresolved
    assert all(p.text is None for p in audit.coverage.unresolved + audit.coverage.mapped)
    pack = SourcePack.from_json((path / "timeline.sources.json").read_bytes())
    assert all(doc.text is None for doc in pack.documents.values())


def test_mapping_to_an_objection_depends_on_target_step_and_claim_reading():
    a = {
        "thesis": "renew",
        "claims": {
            key: {"proposition": text, "origin": "reconstructed"}
            for key, text in {
                "full": "The hall filled.",
                "renew": "Renew the trial.",
                "f": "A festival drew visitors.",
            }.items()
        },
        "steps": {"rule": {"premises": ["full"], "conclusion": "renew"}},
        "objections": {"crowd": {"kind": "undercut", "by": "f", "target": "rule"}},
    }
    text = "The audience was unusually large because of the festival."
    p = {
        "documents": {"minutes": {"text": text}},
        "passages": [
            {
                "document": "minutes",
                "quote": text,
                "disposition": "mapped",
                "targets": ["crowd"],
            }
        ],
    }
    receipt = bind_sources(a, pack=p).without_text()
    assert audit_sources(a, pack=receipt).coverage.complete
    a["claims"]["full"]["proposition"] = "The hall sold out every week."
    changed = audit_sources(a, pack=receipt)
    assert changed.stale_coverage == ["minutes"]
    assert changed.coverage.unavailable == ["minutes"]
