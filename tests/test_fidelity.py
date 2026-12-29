"""Regression tests for the claim, verdict and reasoning requirements."""

import itertools
import json
from fractions import Fraction
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from holdsup import (
    Analyzer,
    Argument,
    FidelityBreakdown,
    FidelityResult,
    FidelityState,
    FidelitySubmission,
    FidelitySuite,
    fidelity_breakdown,
    load_fidelity_suite,
    score_fidelity,
)
from holdsup._counterfactual import observed, reference_frame
from holdsup.cli import main

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def suite():
    return load_fidelity_suite()


def select(suite, *keys):
    suite.cases = {k: suite.cases[k] for k in keys}
    return suite


def score_one(suite, key, guess, decisions=()):
    dataset = select(suite, key)
    return score_fidelity(dataset, {"predictions": {key: guess}, "decisions": list(decisions)})


@pytest.mark.parametrize("split,n,probes", [("held_out", 18, 111), ("development", 6, 23)])
def test_every_endpoint_matches_the_authored_verdict_and_reference_rules(
    suite, split, n, probes
):
    result = score_fidelity(suite, baseline="reference", split=split)
    stats = result.summary
    assert stats.score == stats.verdict_score == stats.source_fidelity.rate == 1
    assert stats.unit_identity is None and stats.arguments == n
    assert stats.probes.count == stats.probes.total == probes
    assert stats.false_support.count == stats.unassessed.count == 0
    assert set(stats.by_genre) == {"article", "debate", "essay"}
    assert all(c.expected == c.observed for c in result.cases.values())
    assert all(
        state.expected for c in suite.select(split).values() for state in c.states.values()
    )
    assert FidelityResult.from_json(result.model_dump_json()) == result


def test_each_document_has_equal_weight_and_dropped_predictions_stay_in(suite):
    data = select(suite, "e02", "b06")
    pred = {"e02": data.cases["e02"].reference}
    s = score_fidelity(data, {"predictions": pred}).summary
    assert s.probes.count == 5 and s.probes.total == 12
    assert s.missing == ["b06"] and s.unassessed.count == 7
    assert s.score == s.verdict_score == 0.5
    assert s.by_genre == {"essay": 1.0, "debate": 0.0}
    assert s.probes.rate != s.score
    pred["b06"] = {"thesis": "invented"}
    result = score_fidelity(data, {"predictions": pred})
    assert result.summary.invalid == ["b06"]
    assert result.cases["b06"].error
    assert result.summary.score == 0.5 and result.summary.missing == []
    blank = score_fidelity(data, {"predictions": {}}).summary
    assert blank.score == blank.verdict_score == 0 and blank.unassessed.rate == 1
    assert blank.false_support.rate is None and blank.decisive_recall.rate == 0


def test_unchanged_control_gets_verdict_credit_without_explanation_credit(suite):
    result = score_fidelity(suite, baseline="unchanged")
    stats = result.summary
    assert stats.score == float(Fraction(361, 3780))
    assert stats.decisive_recall.count == 0 and stats.decisive_recall.total == 73
    assert stats.correct_verdict_wrong_path == 26 and stats.verdicts.count == 36
    trial = result.cases["a01"].trials["drop_van"]
    assert trial.verdicts and not trial.paths and not trial.passed
    assert trial.observed_after == trial.before and trial.meaning
    assert result.cases["a02"].trials["repaint"].passed


def test_actual_lost_branch_appears_below_a_shared_last_step(suite):
    case = score_fidelity(select(suite, "a01"), baseline="reference").cases["a01"]
    assert case.observed["all"].steps == ["indoor", "session", "van"]
    assert case.observed["room_only"].steps == ["indoor", "session"]
    assert case.observed["all"].verdict == case.observed["room_only"].verdict
    assert case.trials["lose_both"].decisive
    assert set(case.trials["lose_both"].changed_inputs) == {"room", "parking"}
    assert case.observed["none"].verdict == "unsupported"
    assert "contradicted site" in case.observed["barred"].reasons


def test_labels_and_correct_final_step_do_not_mask_wrong_upstream_support(suite):
    key = "a01"
    guess = suite.cases[key].reference.model_copy(deep=True)
    guess.steps["van"].premises = ["parking"]
    r = score_one(suite, key, guess)
    row = r.cases[key].trials["drop_van"]
    assert row.meaning and row.verdicts and not row.paths and not row.passed
    assert r.summary.false_support.count > 0
    assert r.cases[key].trials["entry"].verdicts is False


def test_dormant_alternatives_do_not_require_whole_graph_identity(suite):
    key = "a02"
    guess = suite.cases[key].reference.model_copy(deep=True)
    guess.steps["unrelated"] = guess.steps["notify"].model_copy(
        update={"premises": ["paint"], "conclusion": "test"}
    )
    r = score_one(suite, key, guess)
    assert not r.cases[key].reading.structure_exact
    assert r.cases[key].trials["lose_sensor"].passed
    assert not r.cases[key].trials["repaint"].passed


def test_guardrails_see_the_wrong_speaker_and_missing_warrant(suite):
    key = "b05"
    spoken = suite.cases[key].reference.model_copy(deep=True)
    spoken.claims["claim"].speaker = "Tao"
    res = score_one(suite, key, spoken).summary
    assert res.source_fidelity.count == 0 and res.score == 0
    guess = suite.cases[key].reference.model_copy(deep=True)
    step = guess.steps["publish"]
    step.warrant = step.warrant_quote = None
    step.warrant_origin = "reconstructed"
    wrong = score_one(suite, key, guess).summary
    assert wrong.paths.rate == wrong.verdict_score == 1
    assert wrong.unassessed.rate == 1 and wrong.score == 0


def test_both_unfamiliar_and_adjudicated_paraphrases_have_a_dated_audit(suite):
    key = "b01"
    guess = suite.cases[key].reference.model_copy(deep=True)
    guess.claims[
        "claim"
    ].proposition = "The students can bring back their band once both resources are secured."
    first = score_one(suite, key, guess)
    assert first.summary.score == 0 and first.summary.unassessed.rate == 1
    original = first.cases[key].reading.claims["claim"]
    decision = dict(
        passage=key,
        reading="primary",
        target="claim",
        item="claim",
        revision=original.revision,
        equivalent=True,
        reviewer="Test reviewer",
        reason="The same kit and room support restarting the band.",
        reviewed_on="2026-12-01",
    )
    new = score_one(suite, key, guess, [decision])
    assert new.summary.score == 1
    assert new.cases[key].reading.claims["claim"].comparison.relation == "unassessed"
    assert new.prediction_revision != first.prediction_revision
    with pytest.raises(ValueError, match="duplicate"):
        score_one(suite, key, guess, [decision, decision])
    with pytest.raises(ValueError, match="decisions must refer"):
        score_one(suite, key, guess, [dict(decision, reading="other")])
    guess.claims["claim"].proposition += " Tomorrow."
    with pytest.raises(ValueError, match="stale"):
        score_one(suite, key, guess, [decision])


def test_no_hidden_id_or_order_requirement_for_claims_warrants_and_objections(suite):
    predictions = {}
    for key, case in suite.select("held_out").items():
        arg = case.reference.model_copy(deep=True)
        for step in arg.steps.values():
            step.premises = ["p_" + cid for cid in reversed(step.premises)]
            step.backing = ["p_" + cid for cid in step.backing]
            step.conclusion = "p_" + step.conclusion
        for objection in arg.objections.values():
            objection.by = "p_" + objection.by
            objection.target = (
                "s_" if objection.kind == "undercut" else "p_"
            ) + objection.target
            if objection.via:
                objection.via = "s_" + objection.via
        arg.thesis = "p_" + arg.thesis
        arg.claims = {"p_" + cid: c for cid, c in reversed(arg.claims.items())}
        arg.steps = {"s_" + sid: s for sid, s in reversed(arg.steps.items())}
        arg.objections = {"o_" + oid: o for oid, o in arg.objections.items()}
        predictions[key] = arg.model_dump(exclude={"source"}, exclude_none=True)
    result = score_fidelity(suite, {"predictions": predictions})
    assert result.summary.score == 1 and result.summary.source_fidelity.rate == 1
    assert result.suite_revision == score_fidelity(suite, baseline="reference").suite_revision


def test_missing_hidden_assumption_will_not_shrink_the_intervention_universe(suite):
    key = "e01"
    guess = suite.cases[key].reference.model_copy(deep=True)
    del guess.claims["sample"]
    guess.steps["predict"].backing = []
    case = score_one(suite, key, guess).cases[key]
    row = case.trials["representative"]
    assert len(case.trials) == 6 and row.decisive
    assert not row.verdicts and not row.meaning and row.false_supports == 1 and row.unassessed


def test_defense_chain_and_undecided_are_distinct_from_missing_support(suite):
    result = score_fidelity(select(suite, "b03", "e06"), baseline="reference")
    conflict = result.cases["b03"].observed
    assert conflict["dispute"].verdict == "undecided"
    assert conflict["alone"].verdict == "unsupported"
    assert conflict["resolved"].verdict == "conditional"
    assert "rebut audio -> no in" in conflict["resolved"].reasons
    bridge = result.cases["e06"].observed
    assert bridge["assertion"].verdict == "conditional"
    assert bridge["challenged"].verdict == "defeated"
    assert "rebut steep via survey -> claim in" in bridge["challenged"].reasons
    assert "undercut old -> survey in" in bridge["updated"].reasons


@pytest.mark.parametrize(
    "fault,expected",
    [
        ("twice", "duplicate intervention"),
        ("reversed", "duplicate intervention"),
        ("same", "different known situations"),
        ("orphan", "every situation"),
        ("unknown", "non-thesis"),
        ("grant_thesis", "non-thesis"),
        ("overlap", "one evidence state"),
        ("equivalent", "duplicate situations"),
        ("missing", "endpoint verdicts"),
        ("conflict", "reference disagreement"),
        ("source", "original passage"),
        ("force", "defeasible"),
        ("leak", "topic leakage"),
        ("copy", "duplicate passage"),
    ],
)
def test_ill_formed_answer_keys_are_rejected(suite, fault, expected):
    case = suite.cases["a01"]
    if fault == "twice":
        case.probes["second"] = case.probes["drop_van"]
    elif fault == "reversed":
        case.probes["second"] = case.probes["drop_van"].model_copy(
            update={"before": "room_only", "after": "all"}
        )
    elif fault == "same":
        case.probes["drop_van"].before = "room_only"
    elif fault == "orphan":
        case.states["extra"] = FidelityState(grants=[], expected="unsupported")
    elif fault == "unknown":
        case.states["all"].grants.append("unlisted")
    elif fault == "grant_thesis":
        case.states["all"].grants.append("claim")
    elif fault == "overlap":
        case.states["all"].contradicts = ["room"]
    elif fault == "equivalent":
        case.states["all"].grants = list(reversed(case.states["none"].grants))
    elif fault == "missing":
        case.states["all"].expected = None
    elif fault == "conflict":
        case.states["all"].expected = "unsupported"
    elif fault == "source":
        case.reference.source = None
    elif fault == "force":
        case.reference.steps["indoor"].force = "necessary"
    elif fault == "leak":
        case.topic = suite.cases["dev01"].topic
    elif fault == "copy":
        suite.cases["more"] = case.model_copy(deep=True)
    with pytest.raises(ValueError, match=expected):
        score_fidelity(suite, baseline="reference")


def test_bad_extraction_does_not_change_another_score_or_escape_penalty(suite):
    refs = select(suite, "a02", "b01", "b06")
    different = refs.cases["b01"].reference.model_copy(deep=True)
    different.source.text += " This is a forged document."
    results = score_fidelity(
        refs,
        {"predictions": {"a02": refs.cases["a02"].reference, "b01": different, "b06": 123}},
    )
    assert results.summary.score == 1 / 3
    assert results.summary.invalid == ["b01", "b06"]
    assert "differs" in results.cases["b01"].error
    assert "JSON object" in results.cases["b06"].error
    with pytest.raises(ValueError, match="either"):
        score_fidelity(refs)
    with pytest.raises(ValueError, match="either"):
        score_fidelity(refs, {"predictions": {}}, baseline="reference")
    with pytest.raises(ValueError, match="unknown baseline"):
        score_fidelity(refs, baseline="magical")
    with pytest.raises(ValueError, match="unexpected predictions"):
        score_fidelity(refs, {"predictions": {"dev01": {}}})
    with pytest.raises(ValueError, match="no cases"):
        score_fidelity(refs, split="development", baseline="reference")


def test_independent_three_valued_equations_match_production_on_unseen_combinations(suite):
    for key in ("a04", "b03", "e06", "b06"):
        case = suite.cases[key]
        arg = case.reference
        names = sorted(arg.claims.keys() - {arg.thesis})
        # Exercise all combinations, including direct grants of intermediate claims
        # that do not appear as direct grants in the curated test situations.
        for grant_bits in itertools.product((True, False), repeat=len(names)):
            grants = [k for k, b in zip(names, grant_bits, strict=True) if b]
            for denied in ([], [names[0]]):
                if set(grants) & set(denied):
                    continue
                state = FidelityState(grants=grants, contradicts=denied)
                gold = reference_frame(arg, state)
                review = {
                    "evidence": [
                        {"claim": k, "stance": "contradicts", "source": "Test"} for k in denied
                    ]
                }
                engine = Analyzer(arg, review)
                actual = observed(engine.evaluate(assume=[*arg.steps, *grants], explore=False))
                assert actual == gold, (key, grant_bits, denied)


def test_control_path_is_independent_of_the_production_response(suite, monkeypatch):
    original = Analyzer.evaluate

    def faulty(self, *args, **kwargs):
        report = original(self, *args, **kwargs)
        # No change to the verdict or to the graph. Drop a reported support.
        report.claims["site"].supporting_steps = []
        return report

    monkeypatch.setattr(Analyzer, "evaluate", faulty)
    stats = score_fidelity(select(suite, "a01"), baseline="reference").summary
    assert stats.verdict_score == 1 and stats.score < 1
    assert stats.correct_verdict_wrong_path > 0


def test_cli_blind_export_submission_and_schemas(suite, capfd, tmp_path):
    assert main(["fidelity", "--export"]) == 0
    raw = capfd.readouterr().out
    passages = json.loads(raw)
    assert set(passages) == set(suite.select("held_out"))
    assert all(set(source) == {"text"} for source in passages.values())
    assert "room_only" not in raw and "typical" not in passages["a03"]["text"]
    assert main(["fidelity", "--split", "development", "--export"]) == 0
    assert set(json.loads(capfd.readouterr().out)) == set(suite.select("development"))
    path = tmp_path / "pred.json"
    graph = suite.cases["a01"].reference.model_dump(exclude={"source"}, exclude_none=True)
    batch = {"predictions": {"a01": graph, "e01": {"thesis": "bad"}}}
    path.write_text(json.dumps(batch))
    assert main(["fidelity", str(path), "--details"]) == 0
    details = json.loads(capfd.readouterr().out)
    assert details["summary"]["score"] == 1 / 18
    assert details["summary"]["invalid"] == ["e01"]
    assert main(["fidelity", str(path), "--json"]) == 0
    assert json.loads(capfd.readouterr().out) == {
        k: v for k, v in details.items() if k != "cases"
    }
    assert main(["fidelity", str(path)]) == 0
    output = capfd.readouterr().out
    assert "e01  invalid" in output and "a02  missing" in output
    assert main(["fidelity", "--baseline", "unchanged"]) == 0
    assert "Control run" in capfd.readouterr().out
    assert main(["fidelity", "--suite", "-", "-"]) == 2
    assert "stdin" in capfd.readouterr().err
    for name, body in {
        "fidelity": suite.model_dump(mode="json", exclude_none=True),
        "fidelity-submission": batch,
        "fidelity-result": details,
    }.items():
        assert main(["schema", name]) == 0
        schema = json.loads(capfd.readouterr().out)
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(body)
    assert FidelityResult.from_json(json.dumps(details))
    assert FidelitySubmission.from_json(path.read_bytes()).predictions == batch["predictions"]
    assert FidelitySuite.from_json(suite.model_dump_json()) == suite
    assert (
        Argument.from_extraction(graph, source=passages["a01"]) == suite.cases["a01"].reference
    )


def test_cli_rejects_repeated_prediction_ids(suite, capfd, tmp_path):
    path = tmp_path / "duplicate.json"
    path.write_text('{"predictions":{"a01":null,"a01":null}}')
    assert main(["fidelity", str(path)]) == 2
    assert "duplicate JSON key" in capfd.readouterr().err


def test_cli_explains_the_exact_failure_and_names_the_challenged_claim(capfd):
    assert main(["fidelity", "--baseline", "unchanged", "--explain", "a01/drop_van"]) == 0
    output = capfd.readouterr().out
    assert output.count("Expected conditional · observed conditional") == 2
    assert "Unexpected" in output and "site via van" in output
    assert "The city approved a parking bay" in output
    assert main(["fidelity", "--explain", "b03/settle_against"]) == 0
    assert "Contradicted  yes" in capfd.readouterr().out
    assert main(["fidelity", "--explain", "dev01/lose_guard"]) == 2
    assert "unknown intervention" in capfd.readouterr().err


def test_breakdown_first_miss_groups_are_disjoint_and_complete(suite):
    data = {"predictions": {"dev01": suite.cases["dev01"].reference, "dev02": {}}}
    report = score_fidelity(suite, data, split="development")
    original = report.model_dump_json()
    table = fidelity_breakdown(report)
    assert report.model_dump_json() == original
    assert table.run == "submission" and table.split == "development"
    assert sum(e.share for e in table.outcomes.values()) == pytest.approx(1)
    assert sum(e.count for e in table.outcomes.values()) == 23
    assert table.outcomes["passed"].share == report.summary.score == table.path_score == 1 / 6
    assert set(table.outcomes["invalid"].probes) == {"dev02"}
    assert table.outcomes["missing"].share == 4 / 6
    assert all(table.outcomes[k].count == 0 for k in ("meaning", "path", "verdict"))
    empty = report.model_copy(update={"cases": {}})
    with pytest.raises(ValueError, match="trials"):
        fidelity_breakdown(empty)


def test_breakdown_cli_exact_weighting(capfd):
    suite_path = ROOT / "research/ensemble/natural.json"
    pred = ROOT / "benchmarks/fidelity.natural.json"
    assert main(["fidelity", str(pred), "--suite", str(suite_path), "--breakdown"]) == 0
    table = FidelityBreakdown.from_json(capfd.readouterr().out)
    assert main(["schema", "fidelity-breakdown"]) == 0
    Draft202012Validator(json.loads(capfd.readouterr().out)).validate(table.model_dump())
    report = score_fidelity(
        FidelitySuite.from_json(suite_path.read_bytes()),
        FidelitySubmission.from_json(pred.read_bytes()),
    )
    assert fidelity_breakdown(report) == table
    assert table.outcomes["passed"].share == report.summary.score
    assert table.outcomes["path"].count == report.summary.correct_verdict_wrong_path == 96
    assert table.outcomes["meaning"].count == 4
    assert table.outcomes["verdict"].count == 15
    assert table.path_score == pytest.approx(0.32341269841269843)
    ordered = [
        (k, v)
        for item in table.outcomes.values()
        for k, items in item.probes.items()
        for v in items
    ]
    assert sorted(ordered) == sorted((k, v) for k, c in report.cases.items() for v in c.trials)
    with pytest.raises(SystemExit) as fail:
        main(["fidelity", "--breakdown", "--json"])
    assert fail.value.code == 2
    assert "not allowed" in capfd.readouterr().err
