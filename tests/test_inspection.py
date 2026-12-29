"""End-to-end review results, alternate readings and CLI schema contracts."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from holdsup import (
    Analyzer,
    Argument,
    Inspection,
    Review,
    SourceAudit,
    SourcePack,
    bind_review,
    bind_sources,
    compare_policies,
    compare_readings,
    compare_views,
    inspect_argument,
    render_inspection,
)
from holdsup.cli import main

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "examples" / "sources"


def inputs():
    arg = Argument.from_json((CASE / "argument.json").read_bytes())
    rev = Review.from_json((CASE / "review.json").read_bytes())
    pack = SourcePack.from_json((CASE / "pack.json").read_bytes())
    return arg, rev, pack


def test_inspection_separates_stated_meaning_from_evidence_and_robustness():
    arg, rev, pack = inputs()
    bound = bind_review(arg, rev)
    engine = Analyzer(arg, bound, sources=pack)
    draft = engine.inspect()
    assert draft.faithfulness.status == "checked"
    assert draft.faithfulness.checked_claims == ["full", "renew"]
    assert draft.faithfulness.checked_warrants == ["rule"]
    assert draft.faithfulness.omitted_passages == 1
    assert draft.soundness.verdict == "supported"
    assert draft.soundness.strict_verdict == "unsupported"
    assert draft.soundness.unverified_findings == ["count"]
    assert not draft.robustness.completions.candidates
    assert [s.on for s in draft.robustness.withdrawals.minimal] == [["full"], ["rule"]]
    sealed = bind_sources(arg, bound, pack)
    engine = Analyzer(
        arg,
        bound,
        sources=sealed.without_text(),
        options={"strict": True, "require_bound": True},
    )
    result = inspect_argument(engine)
    assert result.faithfulness.archived_documents == ["ledger", "minutes", "policy"]
    assert result.soundness.verified_findings == ["count"]
    assert result.soundness.verdict == result.soundness.strict_verdict == "supported"
    assert result.robustness.complete
    assert Inspection.from_json(result.model_dump_json()) == result
    Draft202012Validator(Inspection.model_json_schema()).validate(
        result.model_dump(mode="json")
    )
    assert "No alternate reading" in render_inspection(result)
    assert "No additional assumptions" in render_inspection(result)
    assert not engine.evaluate(explore=False).audit.sources.blocked_steps


def test_revision_of_evidence_does_not_change_faithfulness_of_essay():
    arg, rev, pack = inputs()
    changed = bind_sources(arg, rev, pack)
    old = Analyzer(arg, rev, sources=changed)
    witness = old.robust().witnesses["in"]
    changed.documents["ledger"].text = "The meeting room was empty."
    new = Analyzer(arg, rev, sources=changed)
    result = new.inspect()
    assert result.faithfulness.status == "checked"
    assert result.soundness.unverified_findings == ["count"]
    assert result.soundness.strict_verdict == "unsupported"
    assert result.report.audit.sources.status == "stale"
    assert old.inspect().soundness.strict_verdict == "supported"
    with pytest.raises(ValueError, match="changed"):
        witness.replay(new)


def test_inspection_distinguishes_no_text_unmapped_text_and_wrong_meaning():
    claim = {"proposition": "Visits increased."}
    bare = {"thesis": "t", "claims": {"t": claim}}
    engine = Analyzer(bare)
    assert engine.inspect().faithfulness.status == "unassessed"
    assert engine.audit.sources is None
    bare["source"] = {"text": "Visits increased. But costs doubled."}
    claim["quote"] = "Visits increased."
    finding = Analyzer(bare).inspect().faithfulness
    assert finding.status == "incomplete" and finding.unresolved_passages
    claim["proposition"] = "Visits decreased."
    result = Analyzer(bare).inspect()
    assert result.faithfulness.status == "conflict"
    assert result.report.audit.grounding["t"].blocked


def test_different_target_meanings_do_not_count_as_robust_acceptance():
    def reading(text, supported=True):
        return {
            "description": text,
            "argument": {"thesis": "t", "claims": {"t": {"proposition": text}}},
            "review": {"evidence": [{"claim": "t", "source": "Test", "stance": "supports"}]}
            if supported
            else {},
        }

    rise = reading("Visits rose.")
    fall = reading("Visits fell.")
    engine = Analyzer(rise["argument"], rise["review"])
    result = engine.inspect({"readings": {"other": fall}})
    comparison = result.robustness.readings
    assert comparison.stability == "different_targets"
    assert not comparison.differences[0].flipped
    assert comparison.differences[0].target_meaning.relation == "contradiction"
    assert "different targets" in render_inspection(result)
    stable = engine.inspect({"readings": {"other": rise}})
    assert stable.robustness.readings.stability == "stable_acceptance"
    changed = engine.inspect({"readings": {"other": reading("Visits rose.", supported=False)}})
    assert changed.robustness.readings.stability == "sensitive"
    assert changed.robustness.readings.differences[0].flipped
    with pytest.raises(ValueError, match="reserved"):
        engine.inspect({"readings": {"primary": rise}})


def test_views_readings_and_policy_variants_carry_their_own_document_revisions():
    arg, rev, pack = inputs()
    bound = bind_sources(arg, rev, pack)
    opts = {"strict": True}
    views = compare_views(arg, rev, sources=bound, options=opts)
    assert all(
        r.verdict == "supported"
        for r in (views.as_argued, views.with_external, views.with_repair)
    )
    policies = compare_policies(arg, rev, {"a": {}, "b": {}}, options=opts, sources=bound)
    assert all(r.verdict == "supported" for r in policies.values())
    original = {"argument": arg, "review": rev, "sources": bound, "description": "Primary"}
    other = deepcopy(original)
    other["review"].assessments["rule"].sufficiency = "fail"
    comparison = compare_readings({"x": original, "y": other}, target="renew", options=opts)
    assert comparison.differences[0].flipped
    assert not comparison.differences[0].source_revision_changed
    other["sources"].documents["ledger"].snapshot = "replacement"
    replacement = compare_readings({"x": original, "y": other}, target="renew", options=opts)
    assert replacement.differences[0].source_revision_changed


def test_non_exhaustive_results_are_reported_even_when_the_label_is_known():
    arg, rev, pack = inputs()
    audit = Analyzer(arg, rev, sources=pack).inspect({"limit": 1})
    assert audit.soundness.verdict == "supported"
    assert not audit.robustness.complete
    assert not audit.robustness.withdrawals.complete
    assert "incomplete" in render_inspection(audit)


def test_cli_can_bind_then_replay_portable_verification_and_inspect(tmp_path, capfd):
    def run(*args, expected=0):
        assert main(list(map(str, args))) == expected
        out, err = capfd.readouterr()
        if expected:
            assert not out and "Traceback" not in err
            return err
        assert not err
        return out

    base = [CASE / "argument.json", "--review", CASE / "review.json"]
    receipt = run("bind-sources", *base, "--sources", CASE / "pack.json", "--without-text")
    destination = tmp_path / "portable.json"
    destination.write_text(receipt, encoding="utf-8")
    pack = SourcePack.from_json(receipt)
    assert all(not doc.text for doc in pack.documents.values())
    common = [*base, "--sources", destination]
    result = SourceAudit.from_json(run("sources", *common))
    assert result.status == "checked"
    report = Inspection.from_json(run("inspect", *common, "--strict", "--json"))
    assert report.soundness.strict_verdict == "supported"
    assert "Faithfulness  checked" in run("inspect", *common)
    assert (
        json.loads(
            run("analyze", *common, "--require", "sources", "--require", "domain", "--json")
        )["verdict"]
        == "supported"
    )
    assert json.loads(run("views", *common, "--strict"))["as_argued"]["verdict"] == "supported"
    query = tmp_path / "query.json"
    query.write_text('{"limit":1}', encoding="utf-8")
    assert not json.loads(run("inspect", *common, "--query", query, "--json"))["robustness"][
        "complete"
    ]
    assert "one input" in run("inspect", "-", "--sources", "-", expected=2)
    assert "already bound" in run("bind-sources", *common, expected=2)


def test_disputed_speaker_never_becomes_stable_from_identical_wording():
    def reading(speaker):
        return {
            "description": speaker,
            "argument": {
                "thesis": "t",
                "source": {"text": "Alex: I approve."},
                "claims": {
                    "t": {
                        "proposition": "I approve.",
                        "quote": "I approve.",
                        "speaker": speaker,
                    }
                },
            },
            "review": {"evidence": [{"claim": "t", "stance": "supports", "source": "Fixture"}]},
        }

    result = compare_readings({"one": reading("Alex"), "two": reading("Jo")}, target="t")
    assert result.stability == "unassessed"
    assert not result.smallest_flips


def test_only_a_flip_for_an_equivalent_target_counts_in_smallest_flips():
    reads = {
        "yes": {
            "description": "Supported",
            "argument": {"claims": {"t": {"proposition": "Visits rose."}}, "thesis": "t"},
            "review": {"evidence": [{"claim": "t", "stance": "supports", "source": "Log"}]},
        },
        "no": {
            "description": "Pending",
            "argument": {"claims": {"t": {"proposition": "Visits rose."}}, "thesis": "t"},
        },
        "other": {
            "description": "Different claim",
            "argument": {"claims": {"t": {"proposition": "Visits fell."}}, "thesis": "t"},
        },
    }
    comparison = compare_readings(reads, target="t")
    assert comparison.stability == "different_targets"
    assert [(d.left, d.right) for d in comparison.smallest_flips] == [("yes", "no")]
    assert (
        comparison.smallest_flips[0].review_edits
        and not comparison.smallest_flips[0].argument_edits
    )


def test_tampered_passage_coverage_is_stale_even_when_claim_links_have_not_changed():
    arg, rev, pack = inputs()
    sealed = bind_sources(arg, rev, pack).without_text()
    sealed.binding.coverage["minutes"].coverage.complete = False
    result = Analyzer(arg, rev, sources=sealed).inspect()
    assert result.faithfulness.stale_coverage == ["minutes"]
    assert result.faithfulness.status == "stale"
    assert result.faithfulness.checked_claims == ["full", "renew"]
    assert "Stale passage inventories" in render_inspection(result)


@pytest.mark.parametrize(
    "qualifier",
    [
        "That was false.",
        "The company retracted this claim.",
        "This assumes stable exchange rates.",
        "This was disputed by the auditors.",
        "However, those are preliminary figures.",
    ],
)
def test_adjacent_qualifications_need_review_even_if_the_quote_matches(qualifier):
    quote = "Sales doubled."
    statement = {"thesis": "t", "claims": {"t": {"proposition": quote, "quote": quote}}}
    text = f"{quote} {qualifier}"
    embedded = Analyzer(Argument.from_extraction(statement, source=text))
    assert embedded.audit.grounding["t"].issues
    rev = {
        "evidence": [
            {
                "id": "sales",
                "claim": "t",
                "source": "report",
                "stance": "supports",
                "quote": quote,
            }
        ]
    }
    engine = Analyzer(
        statement,
        rev,
        sources={
            "documents": {
                "minutes": {"text": text},
                "report": {"text": text, "role": "evidence"},
            }
        },
        options={"require": ["sources"]},
    )
    assert engine.evaluate().verdict == "unsupported"
    for link in (engine.audit.sources.claims["t"], engine.audit.sources.findings["sales"]):
        assert link.location == "unique"
        assert link.context == text and link.status != "checked"


def test_survey_example_exposes_the_boundary_and_never_promotes_a_hidden_premise():
    import runpy

    survey = runpy.run_path(str(ROOT / "examples" / "survey.py"))["run"]()
    assert {v["faithfulness"] for v in survey.values()} == {"checked"}
    assert all(v["evidence_links"] == ["count"] for v in survey.values())
    assert survey["hidden"]["hidden"] == [["r == t"]]
    assert survey["hidden"]["ordinary"] == "supported"
    assert [v["strict"] for v in survey.values()] == [
        "unsupported",
        "unsupported",
        "conditional",
        "unsupported",
        "conditional",
    ]
    assert survey["ten"]["counterexample"] == {"r": "60", "t": "50"}


def test_an_author_repeating_the_same_passage_cannot_self_verify_without_review():
    quote = "The trial was effective."
    graph = {"thesis": "t", "claims": {"t": {"quote": quote, "proposition": quote}}}
    rev = {
        "evidence": [
            {
                "id": "proof",
                "claim": "t",
                "source": "essay",
                "quote": quote,
                "stance": "supports",
            }
        ]
    }
    pack = {"documents": {"essay": {"text": quote, "role": "both"}}}
    for docs in (pack, bind_sources(graph, rev, pack).without_text()):
        engine = Analyzer(graph, rev, sources=docs, options={"strict": True})
        link = engine.audit.sources.findings["proof"]
        assert link.status == "incomplete" and link.stance_check == "unassessed"
        assert "repeats" in link.issues[-1]
        assert engine.evaluate().verdict == "unsupported"
    pack["findings"] = {
        "proof": {
            "document": "essay",
            "attestation": {
                "decision": "accepted",
                "evaluator": "Fictional reviewer",
                "reviewed_on": "2026-01-01",
                "reason": "The same publication contains the original audited trial results.",
            },
        }
    }
    checked = bind_sources(graph, rev, pack)
    assert (
        Analyzer(graph, rev, sources=checked, options={"strict": True}).evaluate().verdict
        == "supported"
    )


def test_embedded_passage_gets_automatic_coverage_and_prioritizes_qualifications():
    from holdsup import render_text

    text = "The hall was full. A one-off festival brought the visitors."
    graph = Argument.from_extraction(
        {
            "thesis": "t",
            "claims": {
                "t": {"quote": "The hall was full.", "proposition": "The hall was full."}
            },
        },
        source=text,
    )
    report = Analyzer(graph).evaluate()
    assert report.audit.sources.coverage.unresolved[0].cues == ["alternative"]
    assert "festival brought" in render_text(report)


def test_forecast_saved_summary_is_reproducible_from_the_archived_sources():
    import runpy

    folder = ROOT / "research" / "sa-2026-12-28"
    case = runpy.run_path(str(folder / "inspect_case.py"))
    expected = json.loads((folder / "inspection.json").read_text(encoding="utf-8"))
    cuts = expected.pop("all_enabled_withdrawals")
    assert cuts["sizes"] == {"1": 14, "2": 20}
    assert case["summarize"]() == expected


def test_source_attestations_cannot_precede_the_publication_they_assess():
    arg, rev, pack = inputs()
    pack.findings["count"].attestation.reviewed_on = "2025-02-10"
    sealed = bind_sources(arg, rev, pack).without_text()
    engine = Analyzer(arg, rev, sources=sealed, options={"strict": True})
    result = engine.audit.sources.findings["count"]
    assert result.status == "conflict"
    assert result.stance_check == "unassessed"
    assert any("predates" in reason for reason in result.issues)
    assert engine.evaluate().verdict == "unsupported"
