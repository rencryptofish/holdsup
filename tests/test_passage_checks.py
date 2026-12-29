"""A model's predictions about its own reading are hypothetical, never evidence."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from holdsup import (
    Analyzer,
    Argument,
    CheckedInput,
    CheckedPassage,
    extract_with_checks,
)
from holdsup.cli import main

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/checked-passage.json"


def sample():
    request = json.loads(EXAMPLE.read_text())
    return request["source"]["text"], request["responses"]["D"], request["responses"]["R"]


def test_wrong_target_can_be_repaired_and_both_readings_survive():
    source, draft, correct = sample()
    before = extract_with_checks(source, responses={"D": draft})
    initial = before.readings["D"]
    assert initial.observed == ["conditional", "defeated", "defeated", "unsupported"]
    assert len(initial.issues) == 1 and "Test 3" in initial.issues[0]
    assert not before.consistent and before.argument is initial.argument
    assert list(before.pending) == ["R"]
    assert json.loads(before.pending["R"].rsplit("\n\n", 2)[1])["issues"] == initial.issues
    done = extract_with_checks(source, responses={"D": draft, "R": correct})
    assert done.readings["D"] == initial and done.selected == "R"
    assert done.consistent and not done.pending
    assert done.argument.objections["answer"].target == "no_key"
    assert done.readings["R"].observed == [t.expected for t in initial.tests]
    assert Analyzer(done.argument).evaluate().verdict == "unsupported"
    assert CheckedPassage.from_json(done.model_dump_json()) == done


def test_callable_and_serialized_response_match():
    text, draft, correct = sample()
    calls = []

    def reader(prompt):
        calls.append(prompt)
        return json.dumps(draft if len(calls) == 1 else correct, ensure_ascii=False)

    completed = extract_with_checks(text, reader)
    assert len(calls) == 2
    assert calls[0] == extract_with_checks(text).pending["D"]
    assert calls[1] == extract_with_checks(text, responses={"D": draft}).pending["R"]
    assert json.loads(calls[0].rsplit("\n\n", 2)[1]) == {"source": {"text": text}}
    assert completed.argument == extract_with_checks(text, responses={"D": correct}).argument


@pytest.mark.parametrize(
    ("test", "problem"),
    [
        ({"grants": ["move"], "expected": "conditional"}, "non-thesis"),
        ({"grants": ["shelter"], "expected": "conditional"}, "non-thesis"),
        ({"grants": ["unknown"], "expected": "conditional"}, "non-thesis"),
        ({"grants": ["rain", "rain"], "expected": "conditional"}, "more than once"),
        ({"grants": ["no_key", "rain"], "expected": "defeated"}, "repeats"),
        ({"grants": [], "expected": "certified"}, "Invalid test plan"),
        (
            {"grants": [], "expected": "unsupported", "source": "fabricated"},
            "Invalid test plan",
        ),
    ],
)
def test_bad_tests_are_visible_and_do_not_modify_a_graph(test, problem):
    text, _, good = sample()
    original = extract_with_checks(text, responses={"D": good})
    good["tests"].append(test)
    bad = extract_with_checks(text, responses={"D": good, "R": "no"})
    assert bad.selected == "D" and not bad.consistent and not bad.pending
    assert problem in bad.readings["D"].issues[0]
    assert bad.argument == original.argument
    assert bad.calls[-1].error


def test_degenerate_grants_warn_but_an_unsupported_thesis_is_allowed():
    text, _, good = sample()
    good["tests"] = [good["tests"][0], good["tests"][2]]
    checked = extract_with_checks(text, responses={"D": good})
    assert "lacks support" in checked.readings["D"].issues[0]
    good["tests"] = [{"grants": grants, "expected": "unsupported"} for grants in [[], ["key"]]]
    checked = extract_with_checks(text, responses={"D": good})
    assert "accepted" in checked.readings["D"].issues[0]
    good["tests"].pop()
    checked = extract_with_checks(text, responses={"D": good})
    assert "at least two" in checked.readings["D"].issues[0]
    graph = good["graph"]
    graph["claims"] = {"move": graph["claims"]["move"]}
    graph["steps"] = {}
    graph["objections"] = {}
    assert extract_with_checks(text, responses={"D": good}).consistent


def test_untrusted_or_malformed_answers_cannot_insert_evidence_source_or_decisions():
    source, _, good = sample()
    for extra in [
        {"source": {"text": source}},
        {"evidence": []},
        {"review": {}},
        {"decisions": []},
    ]:
        bad = good | {"graph": good["graph"] | extra}
        result = extract_with_checks(source, responses={"D": bad, "R": bad})
        assert not result.consistent and not result.readings
        assert result.argument is None and result.selected is None
        assert not result.pending and len(result.calls) == 2
    forged = good | {"review": {"assumptions": ["rain"]}}
    assert extract_with_checks(source, responses={"D": forged}).argument is None
    fixed = extract_with_checks(source, responses={"D": '{"graph":{},"graph":{}}', "R": good})
    assert "duplicate" in fixed.calls[0].error
    assert fixed.consistent and fixed.selected == "R"


def test_failed_repair_cannot_displace_usable_draft_or_trigger_unbounded_requests():
    source, draft, repair = sample()
    repair["tests"][0]["expected"] = "defeated"
    result = extract_with_checks(source, responses={"D": draft, "R": repair})
    assert result.selected == "D" and not result.consistent
    assert result.readings["R"].issues and not result.pending
    assert len(result.calls) == 2
    result = extract_with_checks(source, responses={"D": "{}", "R": draft})
    assert not result.consistent and result.selected == "R"
    with pytest.raises(ValueError, match="unexpected"):
        extract_with_checks(source, responses={"R": repair})


def test_outage_is_not_retried_or_included_in_repair_prompt():
    def reader(_):
        raise ConnectionError("private provider message")

    result = extract_with_checks("Go home.", reader)
    assert len(result.calls) == 1 and result.calls[0].error == "ConnectionError"
    assert "private" not in result.model_dump_json()
    assert not result.pending and not result.consistent


def test_checked_cli_roundtrip_and_failure_reporting(capsys, tmp_path):
    job = CheckedInput.from_json(EXAMPLE.read_bytes())
    for name in ["checked-input", "checked-passage"]:
        assert main(["schema", name]) == 0
        schema = json.loads(capsys.readouterr().out)
        Draft202012Validator.check_schema(schema)
    assert main(["check-passage", str(EXAMPLE)]) == 0
    saved = CheckedPassage.from_json(capsys.readouterr().out)
    assert saved.consistent
    assert main(["check-passage", str(EXAMPLE), "--argument"]) == 0
    assert Argument.from_json(capsys.readouterr().out) == saved.argument
    del job.responses["R"]
    target = tmp_path / "pending.json"
    target.write_text(job.model_dump_json())
    assert main(["check-passage", str(target), "--argument"]) == 2
    assert "no consistent graph" in capsys.readouterr().err


def test_saved_selection_and_predictions_are_checked_again_on_load():
    with pytest.raises(ValueError, match="selected reading is absent"):
        CheckedPassage.model_validate({"selected": "D"})
    text, _, answer = sample()
    saved = extract_with_checks(text, responses={"D": answer})
    assert saved.consistent
    raw = saved.model_dump()
    raw["readings"]["D"]["tests"] = []
    with pytest.raises(ValueError, match="requires an interpretation and tests"):
        CheckedPassage.model_validate(raw)
    raw = saved.model_dump()
    raw["readings"]["D"]["observed"][0] = "unsupported"
    with pytest.raises(ValueError, match="saved tests disagree"):
        CheckedPassage.model_validate(raw)
    raw["readings"]["D"]["tests"][0]["expected"] = "unsupported"
    with pytest.raises(ValueError, match="saved tests disagree"):
        CheckedPassage.model_validate(raw)
    saved.readings["D"].observed.clear()
    assert not saved.consistent
    saved.readings.clear()
    assert not saved.consistent and saved.argument is None
