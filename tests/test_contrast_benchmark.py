"""All answer keys in this test are synthetic. No person reviewed these examples."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from holdsup.contrast_benchmark import (
    ContrastBenchmark,
    ContrastPrediction,
    ContrastScore,
    ContrastStudy,
    ContrastSubmission,
    freeze_contrast_benchmark,
    predict_contrasts,
    prepare_contrast_packet,
    score_contrast_benchmark,
)
from holdsup.contrast_review import make_packet

_DIR = Path(__file__).parents[1] / "benchmarks" / "contrast"


def _load(name: str) -> dict[str, Any]:
    data = json.loads((_DIR / f"{name}.json").read_text())
    assert isinstance(data, dict)
    return data


def _freeze() -> ContrastBenchmark:
    return freeze_contrast_benchmark(_load("study"))


def _refresh(case: dict[str, Any]) -> None:
    raw = case["packet"]
    packet = make_packet(raw["source"], raw["questions"])
    case["packet"] = packet.model_dump()
    for ballot in case["ballots"] + ([case["adjudicator"]] if "adjudicator" in case else []):
        ballot["revision"] = packet.revision


def test_mix_independent_and_agreement_controls_without_disclosing_their_origin() -> None:
    gallery = _freeze().cases["gallery"]
    source = gallery.packet.source
    questions = gallery.packet.questions
    solver = make_packet(source, {"private_solver_ticket": questions["q1"]})
    independent = make_packet(source, {"independent": questions["q2"]})
    raw = questions["q3"].model_dump()
    raw["facts"]["hint"] = raw["facts"].pop("f1")
    raw.update(before=["f2", "hint"], after=["hint"])
    audit = make_packet(source, {"agreement_check": raw})
    panel = {
        "readings": {
            name: {**_load(name)["predictions"]["gallery"], "source": source}
            for name in ("submission", "shortcut")
        }
    }
    packet, kinds = prepare_contrast_packet(
        solver=solver, independent=independent, audit=audit, panel=panel
    )
    assert set(kinds.values()) == {"solver", "independent", "audit"}
    assert packet.questions.keys() == kinds.keys() == {"q1", "q2", "q3"}
    assert all(
        word not in packet.model_dump_json() for word in ("solver", "audit", "hint", "shortcut")
    )
    assert all(packet.questions[k] in questions.values() for k in kinds)
    with pytest.raises(ValueError, match="discovery panel"):
        prepare_contrast_packet(audit=audit)
    with pytest.raises(ValueError, match="duplicate intervention"):
        prepare_contrast_packet(solver=solver, independent=solver)
    panel["readings"]["shortcut"]["steps"].pop("via_east")
    with pytest.raises(ValueError, match="disagree"):
        prepare_contrast_packet(audit=audit, panel=panel)


def test_synthetic_roundtrip_and_control_breakdown() -> None:
    study = ContrastStudy.from_json((_DIR / "study.json").read_bytes())
    suite = ContrastBenchmark.from_json((_DIR / "frozen.json").read_bytes())
    assert suite == freeze_contrast_benchmark(study)
    assert suite == ContrastBenchmark.from_json(suite.model_dump_json())
    bundle = ContrastSubmission.from_json((_DIR / "submission.json").read_bytes())
    result = score_contrast_benchmark(suite, bundle)
    assert result == ContrastScore.from_json(result.model_dump_json())
    assert result.synthetic and result.suite_revision == suite.revision
    assert result.summary.score == result.summary.verdict_score == 1.0
    assert result.summary.routes.count == 3
    assert result.summary.probes.count == 5
    assert {k: v.count for k, v in result.summary.by_kind.items()} == {
        "solver": 2,
        "independent": 2,
        "audit": 1,
    }
    assert result.summary.agreement.rate == 4 / 5
    assert result.cases["gallery"].adjudicated == ["q2"]
    assert result.cases["market"].ambiguous == ["q1", "q2"]
    assert (
        result.summary.ambiguity_precision.rate == result.summary.ambiguity_recall.rate == 1.0
    )
    assert result.summary.ambiguity_recall.total == 1  # distinct target, not two question votes
    sources = suite.passages()
    assert set(sources) == {"gallery", "market"}
    assert set(sources["market"].model_dump(exclude_none=True)) == {"text"}
    sources["gallery"].text = "changed"
    assert suite.passages()["gallery"].text != "changed"


def test_shortcut_preserves_every_verdict_and_root_group_but_bypasses_a_reason() -> None:
    result = score_contrast_benchmark(_freeze(), _load("shortcut"))
    assert result.summary.verdict_score == result.summary.grounds.rate == 1.0
    assert result.summary.routes.rate == 1 / 3
    assert result.summary.probes.rate == 3 / 5
    assert result.summary.score == 2 / 3  # equal passage weights
    trials = result.cases["gallery"].trials
    assert trials["q3"].passed  # probe of a derived target below the original thesis
    assert trials["q1"].route is not None and not trials["q1"].route.paths


def test_verdict_agreement_does_not_excuse_a_missing_sufficient_group() -> None:
    suite, bundle = _freeze(), _load("submission")
    graph = bundle["predictions"]["gallery"]
    del graph["steps"]["via_east"]
    result = score_contrast_benchmark(suite, bundle)
    trial = result.cases["gallery"].trials["q1"]
    assert trial.verdicts and not trial.grounds and not trial.passed
    assert trial.observed and trial.observed.before and trial.expected.before
    assert trial.observed.before.reasons == [["f2", "f3"]]
    assert len(trial.expected.before.reasons or []) == 2
    assert trial.observed.after == trial.expected.after


def test_replay_requires_an_exact_binding_even_for_an_irrelevant_fact() -> None:
    suite, bundle = _freeze(), _load("submission")
    packet = suite.cases["gallery"].packet
    graph = bundle["predictions"]["gallery"]
    prediction = predict_contrasts(packet, graph)
    assert ContrastPrediction.from_json(prediction.model_dump_json()) == prediction
    assert prediction.revision == packet.revision and not prediction.unanswered
    graph["claims"]["lift"]["qualifier"] = "possibly"
    prediction = predict_contrasts(packet, graph)
    assert set(prediction.unanswered) == {"q1", "q2", "q3"}
    assert not prediction.answers
    result = score_contrast_benchmark(suite, bundle)
    assert result.summary.coverage.rate == 2 / 5
    assert result.summary.score == 0.5
    assert result.summary.routes.rate == 0.0


def test_false_support_and_unknown_uncertainty_targets() -> None:
    suite, bundle = _freeze(), _load("submission")
    graph = bundle["predictions"]["gallery"]
    graph["steps"]["reopen"]["premises"] = ["court"]
    bundle["uncertain"]["gallery"] = ["gallery"]
    result = score_contrast_benchmark(suite, bundle)
    assert result.summary.false_support.rate == 1 / 3
    assert result.cases["gallery"].trials["q2"].false_supports == 1
    assert result.summary.ambiguity_precision.rate == 1 / 2
    bundle["uncertain"]["gallery"] = ["invented"]
    assert score_contrast_benchmark(suite, bundle).summary.invalid == ["gallery"]


def test_one_whole_reading_must_explain_all_questions_even_when_tied() -> None:
    suite, bundle = _freeze(), _load("submission")
    graph = bundle["predictions"]["market"]
    del graph["steps"]["elm_path"]  # "either" matches q1, "joint" matches q2
    result = score_contrast_benchmark(suite, bundle)
    trial = result.cases["market"]
    assert trial.interpretation == "either"
    assert {k: v.rate for k, v in trial.alternatives.items()} == {"either": 0.5, "joint": 0.5}
    assert trial.trials["q1"].passed and not trial.trials["q2"].passed
    assert result.summary.score == 0.75
    graph["steps"]["river_path"]["premises"] = ["river", "elm"]
    result = score_contrast_benchmark(suite, bundle)
    assert result.cases["market"].interpretation == "joint"
    assert result.summary.score == 1


def test_cannot_choose_a_different_interpretation_at_each_endpoint() -> None:
    study = _load("study")
    market = study["cases"]["market"]
    q = market["packet"]["questions"]
    q["q1"]["facts"]["f2"] = q.pop("q2")["facts"]["f1"]
    q["q1"]["after"] = ["f2"]
    del market["kinds"]["q2"]
    for ballot in market["ballots"]:
        del ballot["answers"]["q2"]
        ballot["answers"]["q1"]["after"] = {"support": "ambiguous"}
    readings = market["alternatives"]
    for option in readings.values():
        del option["answers"]["q2"]
    readings["joint"]["answers"]["q1"]["after"] = {"support": "yes", "reasons": [["f2"]]}
    _refresh(market)
    result = score_contrast_benchmark(
        freeze_contrast_benchmark(study), {"predictions": _load("submission")["predictions"]}
    )
    assert all(r.rate == 0 for r in result.cases["market"].alternatives.values())
    assert result.summary.score == 0.5


def test_omissions_abstentions_and_invalid_graphs_count_as_failures() -> None:
    suite = _freeze()
    for bundle in (
        {},
        {"abstentions": ["gallery"], "predictions": {"market": {"thesis": "invalid"}}},
    ):
        summary = score_contrast_benchmark(suite, bundle).summary
        assert summary.score == summary.coverage.rate == summary.routes.rate == 0.0
        assert summary.probes.total == 5
        assert summary.false_support.rate is None  # no observed support judgments
        assert summary.ambiguity_recall.rate == 0.0
        if bundle:
            assert summary.abstained == ["gallery"] and summary.invalid == ["market"]
        else:
            assert summary.missing == ["gallery", "market"]
    with pytest.raises(ValueError, match="unexpected"):
        score_contrast_benchmark(suite, {"predictions": {"extra": {}}})
    with pytest.raises(ValueError, match="abstain"):
        score_contrast_benchmark(
            suite, {"predictions": {"market": {}}, "abstentions": ["market"]}
        )


def test_partial_questions_report_reference_coverage_without_forcing_a_threshold() -> None:
    study = _load("study")
    answer = study["cases"]["gallery"]["adjudicator"]["answers"]["q2"]
    answer["after"] = {"support": "cumulative"}
    result = score_contrast_benchmark(
        freeze_contrast_benchmark(study), {"predictions": _load("submission")["predictions"]}
    )
    assert result.summary.label_coverage.rate == 4 / 5
    assert result.summary.score == 1.0 and result.summary.probes.total == 4
    assert result.cases["gallery"].ambiguous == ["q2"]
    assert not result.cases["gallery"].trials["q2"].graded
    assert result.summary.by_kind["independent"].total == 1


def test_revisions_cover_source_ballots_and_benchmark_split() -> None:
    study = _load("study")
    study["cases"]["gallery"]["packet"]["source"]["text"] += " "
    with pytest.raises(ValueError, match="packet revision"):
        freeze_contrast_benchmark(study)
    suite = _freeze()
    suite.cases["market"].split = "development"
    with pytest.raises(ValueError, match="benchmark revision"):
        score_contrast_benchmark(suite, {})
    study = _load("study")
    study["cases"]["market"]["split"] = "development"
    suite = freeze_contrast_benchmark(study)
    assert set(suite.passages("development")) == {"market"}
    assert set(suite.passages()) == {"gallery"}
    with pytest.raises(ValueError, match="different benchmark revision"):
        score_contrast_benchmark(suite, _load("submission"))
    with pytest.raises(ValueError, match="unexpected"):
        score_contrast_benchmark(suite, {"predictions": {"market": {}}})


@pytest.mark.parametrize("field", ["article", "author"])
def test_leakage_and_duplicate_passages_rejected(field: str) -> None:
    study = _load("study")
    cases = study["cases"]
    cases["market"]["split"] = "development"
    cases["market"][field] = "  " + cases["gallery"][field].upper()
    with pytest.raises(ValueError, match="leakage"):
        freeze_contrast_benchmark(study)
    cases["market"] = deepcopy(cases["gallery"])
    with pytest.raises(ValueError, match="duplicate passage"):
        freeze_contrast_benchmark(study)


def test_review_provenance_disputes_and_independence() -> None:
    study = _load("study")
    study["synthetic"] = False
    with pytest.raises(ValueError, match="synthetic"):
        freeze_contrast_benchmark(study)
    study["synthetic"] = True
    gallery = study["cases"]["gallery"]
    del gallery["adjudicator"]
    with pytest.raises(ValueError, match="unresolved"):
        freeze_contrast_benchmark(study)
    gallery["ballots"][0]["reviewer"] = "   SYNTHETIC_b "
    with pytest.raises(ValueError, match="distinct"):
        freeze_contrast_benchmark(study)
    gallery["ballots"][0]["reviewer"] = "synthetic_new"
    del gallery["ballots"][0]["answers"]["q2"]
    with pytest.raises(ValueError, match="complete independent"):
        freeze_contrast_benchmark(study)


def test_ungraded_empty_or_duplicate_questions_never_inflate_scores() -> None:
    study = _load("study")
    market = study["cases"]["market"]
    del market["alternatives"]
    with pytest.raises(ValueError, match="scorable pair"):
        freeze_contrast_benchmark(study)
    questions = market["packet"]["questions"]
    questions["q2"]["facts"] = {"x": questions["q1"]["facts"]["f1"]}
    questions["q2"].update(before=[], after=["x"])
    _refresh(market)
    with pytest.raises(ValueError, match="duplicate intervention"):
        freeze_contrast_benchmark(study)
    questions = market["packet"]["questions"]
    questions["q2"]["before"] = None
    _refresh(market)
    with pytest.raises(ValueError, match="must pair"):
        freeze_contrast_benchmark(study)


def test_alternatives_cannot_change_consensus_or_hide_a_difficult_pair() -> None:
    study = _load("study")
    alt = study["cases"]["market"]["alternatives"]["joint"]["answers"]
    alt["q1"]["after"] = {"support": "ambiguous"}
    with pytest.raises(ValueError, match="only fill"):
        freeze_contrast_benchmark(study)
    alt["q1"]["after"] = {"support": "no"}
    alt["q1"]["before"] = {"support": "cumulative"}
    with pytest.raises(ValueError, match="same questions"):
        freeze_contrast_benchmark(study)
    del alt["q2"]
    with pytest.raises(ValueError, match="entire packet"):
        freeze_contrast_benchmark(study)


def test_no_conflicting_minimal_reasons_or_unverified_graph() -> None:
    study = _load("study")
    gallery = study["cases"]["gallery"]
    gallery["adjudicator"]["answers"]["q2"]["before"]["reasons"] = [["f2", "f3"]]
    with pytest.raises(ValueError, match="inconsistent reasons"):
        freeze_contrast_benchmark(study)
    study = _load("study")
    graph = study["cases"]["gallery"]["reference"]
    graph["steps"]["reopen"]["premises"] = ["court"]
    with pytest.raises(ValueError, match="contradicts"):
        freeze_contrast_benchmark(study)


def test_budget_exhaustion_never_masquerades_as_an_empty_reason_list() -> None:
    study = _load("study")
    case = study["cases"]["gallery"]
    observation = predict_contrasts(case["packet"], case["reference"], max_subsets=4)
    before = observation.answers["q1"].before
    assert before and before.support == "yes" and before.reasons is None
    assert set(observation.unanswered) == {"q1", "q2"}
    study["max_subsets"] = 4
    with pytest.raises(ValueError, match="max_subsets"):
        freeze_contrast_benchmark(study)


def test_same_occurrence_cannot_be_graded_as_both_a_root_and_a_target() -> None:
    data = _load("study")
    case = data["cases"]["market"]
    questions = case["packet"]["questions"]
    questions["q2"]["target"] = questions["q1"]["facts"]["f1"]
    _refresh(case)
    with pytest.raises(ValueError, match="target cannot also be a starting fact"):
        freeze_contrast_benchmark(data)
