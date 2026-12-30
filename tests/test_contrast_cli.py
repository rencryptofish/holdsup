"""Offline CLI round trips using scripted examples, without model or human calls."""

import io
import json
import sys
from pathlib import Path

import pytest

from holdsup import Argument, ContrastInput
from holdsup.cli import main

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "contrasts"
BENCH = ROOT / "benchmarks" / "contrast"


@pytest.fixture
def invoke(capfd, monkeypatch):
    def run(*args, stdin=None, expected=0):
        raw = json.dumps(stdin).encode() if stdin is not None else b""
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8"))
        assert main(list(map(str, args))) == expected
        stdout, stderr = capfd.readouterr()
        if expected:
            assert not stdout
            assert "holdsup:" in stderr and "Traceback" not in stderr
            return stderr
        assert not stderr
        return stdout

    return run


@pytest.fixture
def panel(invoke):
    result = json.loads(invoke("extract-contrasts", EXAMPLES / "extraction.json", "--panel"))
    workflow = json.loads((EXAMPLES / "workflow.json").read_text())
    assert ContrastInput.model_validate(result) == ContrastInput.model_validate(
        workflow["panel"]
    )
    return result


def test_queue_uses_private_plans_without_returning_source_or_predictions(invoke, panel):
    plan = json.loads(invoke("contrast", "-", "--plan", stdin=panel))
    raw = invoke("contrast-queue", "-", stdin={"plans": {"page": plan}})
    assert "caretaker" not in raw and "reading_1" not in raw
    assert json.loads(raw)["questioned"] == ["page"]


def test_pending_jobs_expose_only_prompts_and_refuse_graph_export(invoke, panel):
    source = panel["readings"]["reading_1"]["source"]
    job = {"source": source}
    prompts = json.loads(invoke("extract-contrasts", "-", "--prompts", stdin=job))
    assert set(prompts) == {"inventory"} and source["text"] in prompts["inventory"]
    assert "not ready" in invoke("extract-contrasts", "-", "--panel", stdin=job, expected=2)
    prompts = json.loads(invoke("contrast-workflow", "-", "--prompts", stdin={"panel": panel}))
    assert set(prompts) == {"r1.review_1", "r1.review_2"}
    for role, prompt in prompts.items():
        assert role.split(".")[1] in prompt
        assert source["text"] in prompt and "reading_1" not in prompt
    assert "no unique" in invoke(
        "contrast-workflow", "-", "--argument", stdin={"panel": panel}, expected=2
    )


def test_comparison_separates_blind_packet_from_plan(invoke, panel):
    report = json.loads(invoke("contrast", "-", stdin=panel))
    assert report["complete"] and len(report["pairs"]) == 3
    args = ("contrast", "-", "--limit", 1)
    plan = json.loads(invoke(*args, "--plan", stdin=panel))
    packet = json.loads(invoke(*args, "--packet", stdin=panel))
    assert plan["comparison_revision"] == report["revision"]
    assert plan["packet"] == packet and plan["omitted"] == 1
    assert plan["predictions"].keys() == packet["questions"].keys()
    assert set(packet) == {"source", "revision", "questions"}
    prompt = invoke(*args, "--prompt", stdin=panel)
    assert packet["revision"] in prompt and packet["source"]["text"] in prompt
    assert plan["revision"] not in prompt and "reading_1" not in prompt


def test_standalone_form_uses_only_public_packet(invoke, panel):
    args = ("contrast", "-", "--limit", 1)
    packet = json.loads(invoke(*args, "--packet", stdin=panel))
    html = invoke(*args, "--form", stdin=panel)
    assert html == invoke("contrast-form", "-", stdin=packet)
    assert "<!doctype html>" in html.lower()
    assert packet["revision"] in html and packet["source"]["text"] in html
    assert "reading_1" not in html and '"predictions"' not in html
    invoke("contrast", "-", "--limit", 0, "--form", stdin=panel, expected=2)
    plan = json.loads(invoke(*args, "--plan", stdin=panel))
    invoke("contrast-form", "-", stdin=plan, expected=2)


def test_blind_votes_replay_to_same_graph_and_predict_its_surviving_reasons(
    invoke, panel, tmp_path
):
    workflow = EXAMPLES / "workflow.json"
    result = json.loads(invoke("contrast-workflow", workflow))
    assert result["status"] == "selected" and result["selected"] == "reading_2"
    selected = invoke("contrast-workflow", workflow, "--argument")
    assert (
        Argument.from_json(selected)
        == ContrastInput.model_validate(panel).readings["reading_2"]
    )
    plan = json.loads(invoke("contrast", "-", "--plan", "--limit", 1, stdin=panel))
    ballots = list(json.loads(workflow.read_text())["responses"].values())
    request = {"request": panel, "plan": plan, "ballots": ballots}
    decision = json.loads(invoke("contrast-review", "-", stdin=request))
    assert decision == result["rounds"][0]["decision"]
    path = tmp_path / "packet.json"
    path.write_text(json.dumps(plan["packet"]))
    observed = json.loads(
        invoke("contrast-predict", "-", "--packet", path, stdin=json.loads(selected))
    )
    assert observed["revision"] == plan["packet"]["revision"] and not observed["unanswered"]
    (answer,) = observed["answers"].values()
    assert answer["before"]["reasons"] == [["f1", "f2"], ["f1", "f3"]]
    assert answer["after"]["reasons"] == [["f1", "f3"]]

    revised = json.loads(invoke("contrast-revise", "-", stdin={"review": request}))
    assert revised["status"] == "unchanged" and revised["base"] == "reading_2"
    forced = {"review": request, "base": "reading_1"}
    prompts = json.loads(invoke("contrast-revise", "-", "--prompts", stdin=forced))
    assert set(prompts) == {"revise"}
    for hidden in ("fixture_1", "reading_2", plan["revision"]):
        assert hidden not in prompts["revise"]
    guard = json.loads(
        invoke("guard-paths", "-", stdin={"review": request, "baseline": "reading_1"})
    )
    assert not guard["changed"] and guard["issues"] and guard["reading"] == "reading_1"
    ballots[0]["revision"] = "stale"
    invoke("contrast-review", "-", stdin=request, expected=2)


def test_freeze_export_and_score_separate_private_labels_from_sources(invoke):
    study = BENCH / "study.json"
    suite = BENCH / "frozen.json"
    frozen = json.loads(invoke("contrast-freeze", study))
    assert frozen == json.loads(suite.read_text())
    score = ("contrast-score", "--suite", suite)
    passages = json.loads(invoke(*score, "--export"))
    assert passages == {
        k: case["packet"]["source"]
        for k, case in json.loads(study.read_text())["cases"].items()
    }
    perfect = json.loads(invoke(*score, BENCH / "submission.json"))
    assert perfect["synthetic"] and perfect["split"] == "held_out"
    assert perfect["suite_revision"] == frozen["revision"] and perfect["summary"]["score"] == 1
    shortcut = json.loads(invoke(*score, BENCH / "shortcut.json"))["summary"]
    assert shortcut["verdict_score"] == shortcut["grounds"]["rate"] == 1
    assert shortcut["score"] == pytest.approx(2 / 3)
    assert "no cases" in invoke(*score, "--export", "--split", "development", expected=2)


def test_cli_errors_are_reported_without_partial_output(invoke, panel):
    assert "--limit" in invoke("contrast", "-", "--limit", 1, stdin=panel, expected=2)
    assert "nonnegative" in invoke(
        "contrast", "-", "--plan", "--limit", -1, stdin=panel, expected=2
    )
    assert "only one" in invoke("contrast-predict", "-", "--packet", "-", expected=2)
    assert "only one" in invoke("contrast-score", "-", "--suite", "-", expected=2)
    assert "submission" in invoke("contrast-score", "--suite", "-", expected=2)
    assert "submission" in invoke(
        "contrast-score", "graph", "--suite", "-", "--export", expected=2
    )


@pytest.mark.parametrize(
    ("name", "title"),
    [
        ("contrast", "ContrastInput"),
        ("contrast-packet", "ContrastPacket"),
        ("contrast-review", "ContrastReviewInput"),
        ("contrast-workflow-result", "ContrastWorkflow"),
        ("contrast-benchmark", "ContrastBenchmark"),
        ("path-guard", "PathGuardInput"),
    ],
)
def test_schema_names(invoke, name, title):
    schema = json.loads(invoke("schema", name))
    assert schema["title"] == title and schema["additionalProperties"] is False


def test_disputed_form_hides_undisputed_questions_and_round_trips(invoke, panel, tmp_path):
    plan = json.loads(invoke("contrast", "-", "--plan", stdin=panel))
    packet = plan["packet"]
    one, two = packet["questions"]

    def ballot(name):
        return {
            "revision": packet["revision"],
            "reviewer": name,
            "kind": "model",
            "answers": {
                ticket: {
                    "before": {"support": "yes"},
                    "after": {"support": "no"},
                    "rationale": "Private note",
                }
                for ticket in packet["questions"]
            },
        }

    a, b = ballot("a"), ballot("b")
    b["answers"][one]["after"]["support"] = "yes"
    first, second = tmp_path / "first.json", tmp_path / "second.json"
    first.write_text(json.dumps(a))
    second.write_text(json.dumps(b))
    args = ("contrast-disputes", "-", first, second)
    public = json.loads(invoke(*args, stdin=packet))
    assert list(public["questions"]) == [one] and public["revision"] != packet["revision"]
    for view in ("--form", "--prompt"):
        output = invoke(*args, view, stdin=packet)
        assert one in output and two not in output and "Private note" not in output
        assert public["revision"] in output
    third = ballot("c")
    del third["answers"][two]
    third["revision"] = public["revision"]
    review = {"request": panel, "plan": plan, "ballots": [a, b], "adjudicator": third}
    result = json.loads(invoke("contrast-review", "-", stdin=review))
    assert result["resolution"]["adjudicated"] == [one]
    assert result["resolution"]["adjudicator"]["revision"] == public["revision"]
    third["revision"] = "stale"
    invoke("contrast-review", "-", stdin=review, expected=2)
    invoke("contrast-disputes", "-", "-", second, stdin=packet, expected=2)
