import io
import json
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest

from holdsup import Argument, Report, Review, analyze, render_dot, render_text
from holdsup.cli import main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture
def invoke(capfd, monkeypatch):
    def run(*args, stdin=b"", expected=0):
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(stdin), encoding="utf-8"))
        assert main(list(map(str, args))) == expected
        stdout, stderr = capfd.readouterr()
        if expected:
            assert not stdout
            assert "Traceback" not in stderr
            return stderr
        assert not stderr
        return stdout

    return run


def test_module_entry_point_and_version(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "holdsup", "--version"],
        cwd=tmp_path,
        text=True,
        check=True,
        capture_output=True,
    )
    assert result.stdout.strip() == f"holdsup {version('holdsup')}"


@pytest.mark.parametrize("part", ["argument", "review", "report"])
def test_cli_schemas(invoke, part):
    schema = json.loads(invoke("schema", part))
    assert schema["title"] == part.title()
    assert schema["additionalProperties"] is False


def test_exported_example_round_trip(tmp_path, invoke):
    passage = invoke("example")
    review = invoke("example", "review")
    arg_path = tmp_path / "argument.json"
    review_path = tmp_path / "review.json"
    arg_path.write_text(passage, encoding="utf-8")
    review_path.write_text(review, encoding="utf-8")
    assert "6 claims and 4 steps" in invoke("validate", arg_path, "--review", review_path)
    report = invoke("demo", "--json")
    assert report == invoke(
        "analyze", "-", "--review", review_path, "--format", "json", stdin=passage.encode()
    )
    assert report == invoke(
        "analyze", arg_path, "--review", "-", "--json", stdin=review.encode()
    )
    obj = Report.from_json(report)
    assert obj.verdict == "unsupported"
    assert obj == analyze(Argument.from_json(passage), Review.from_json(review))
    assert "Missing formal translation" in invoke("analyze", arg_path, "--no-explore")


def test_cli_scenarios_and_dot(invoke):
    text = invoke("demo", "--assume", "access")
    assert text.startswith("CONDITIONAL")
    assert "Surviving steps  inclusion" in text
    assert "Possible values" in text
    assert "Assumed directly" in text
    text = invoke("demo", "--candidate", "total")
    assert "No combination" in text
    report = json.loads(
        invoke("demo", "--assume", "attribution", "--assume", "total", "--json", "--no-explore")
    )
    assert report["sensitivity"] is None
    assert report["claims"]["keep"]["supporting_steps"] == ["usage"]
    graph = invoke("demo", "--format", "dot")
    assert graph.startswith("digraph argument {")
    assert '"sundays" -> "scope"' in graph and '"scope" -> "total"' in graph


def test_debate_original_extraction_and_review(invoke):
    args = (
        "analyze",
        EXAMPLES / "debate.json",
        "--source",
        EXAMPLES / "debate.txt",
        "--review",
        EXAMPLES / "debate.review.json",
    )
    report = Report.from_json(invoke(*args, "--json"))
    assert report.verdict == "conditional"
    assert report.objections["scope"].status == "active"
    assert report.steps["expert"].status == "defeated"
    assert report.claims["focus"].supporting_steps == ["local"]
    assert set(report.sensitivity.pivotal_withdrawals) == {"decision", "pilot", "local"}
    text = invoke(*args)
    assert "Mina" in text and "Ravi" in text and "Challenged by scope" in text
    graph = invoke(*args, "--format", "dot")
    assert '"mismatch" -> "expert"' in graph and "arrowhead=tee" in graph
    assert "matching quote" in invoke(
        "validate", EXAMPLES / "debate.json", "--source", "-", stdin=b"Unrelated.", expected=2
    )


def test_cli_errors_are_distinct_from_negative_verdicts(invoke, tmp_path):
    assert "holdsup:" in invoke("analyze", tmp_path / "missing", expected=2)
    assert "only one" in invoke("validate", "-", "--review", "-", expected=2)
    assert "only one" in invoke("validate", "-", "--source", "-", expected=2)
    assert "thesis" in invoke("demo", "--assume", "keep", expected=2)
    assert "timeout_ms" in invoke("demo", "--timeout-ms", "0", expected=2)
    assert "claims" in invoke("analyze", "-", stdin=b"{}", expected=2)
    assert "holdsup:" in invoke("analyze", "-", stdin=b"{", expected=2)
    assert "duplicate JSON key" in invoke(
        "validate", "-", stdin=b'{"a":{}, "a":{}}', expected=2
    )


def test_formal_and_backing_presentation(library):
    doc, review = library
    doc["claims"]["steady"] = {
        "proposition": "Other days held steady.",
        "origin": "reconstructed",
    }
    doc["steps"]["scope"]["backing"] = ["steady"]
    review["checks"]["scope"]["premises"]["steady"] = "other_after == other_before"
    review["assessments"] = {
        "attribution": {"warrant": "fail", "reason": "Concurrent changes."}
    }
    report = analyze(doc, review)
    text = render_text(report)
    assert "Required backing  steady" in text and "reconstructed" in text
    assert "Solver core" in text and "Failed  warrant" in text
    assert 'style=dotted, label="backing"' in render_dot(report)


def test_render_unsafe_text_escapes_controls_and_graphviz_strings():
    doc = {"thesis": "t", "claims": {"t": {"proposition": 'Five "tests" \\ ☀ \x1b[2J'}}}
    review = {"evidence": [{"claim": "t", "source": "report", "stance": "supports"}] * 2}
    report = analyze(doc, review)
    graph = render_dot(report)
    assert '\\"tests\\"' in graph and "☀" in graph
    text = render_text(report)
    assert "\x1b" not in text and r"\x1b" in text
    assert "Direct evidence" in text and "underlying source" in text


def test_bind_audit_and_stale_replay_cli(invoke, tmp_path, library):
    doc, review = library
    source = tmp_path / "argument.json"
    source.write_text(json.dumps(doc))
    bound = invoke(
        "bind",
        source,
        "--review",
        "-",
        "--reviewed-on",
        "2026-03-05",
        stdin=json.dumps(review).encode(),
    )
    assert "binding" in json.loads(bound)
    out = invoke("audit", source, "--review", "-", "--require-bound", stdin=bound.encode())
    assert json.loads(out)["revisions"]["status"] == "current"
    assert "already bound" in invoke(
        "bind", source, "--review", "-", stdin=bound.encode(), expected=2
    )
    doc["claims"]["sundays"]["proposition"] = "A weekend claim."
    source.write_text(json.dumps(doc))
    assert "Stale" in invoke("analyze", source, "--review", "-", stdin=bound.encode())
    assert "stale" in invoke(
        "validate", source, "--review", "-", "--require-bound", stdin=bound.encode(), expected=2
    )
    assert "unbound" in invoke("demo")


def test_cli_query_interfaces_and_schemas(invoke):
    from jsonschema import Draft202012Validator

    from holdsup.cli import _SCHEMAS

    for model in _SCHEMAS.values():
        Draft202012Validator.check_schema(model.model_json_schema())
    queries = EXAMPLES / "queries"
    sa = EXAMPLES / "situational-awareness"
    trajectory = (sa / "trajectory.json", "--review", sa / "trajectory.review.json")
    r = json.loads(
        invoke(
            "robust", *trajectory, "--query", queries / "robust.json", "--target", "agi_2027"
        )
    )
    assert r["conditions"] == [
        {"on": ["autonomy", "sustain", "transfer"], "off": ["data_wall"]}
    ]
    assert r["context"]["review_status"] == "unbound"
    Draft202012Validator(_SCHEMAS["scenarios"].model_json_schema()).validate(r)
    r = json.loads(
        invoke(
            "robust",
            *trajectory,
            "--decision-only",
            "--candidate",
            "fast",
            "--candidate",
            "leap",
            "--limit",
            "1",
        )
    )
    assert r["coverage"] == "some" and r["minimal"] is None
    x = json.loads(invoke("plan", *trajectory, "--query", queries / "serial.json"))
    assert x["checks"][0]["changes_target"]
    x = json.loads(invoke("probability", *trajectory, "--query", queries / "population.json"))
    assert x["upper"] == "4/5"
    Draft202012Validator(_SCHEMAS["distribution"].model_json_schema()).validate(x)
    y = json.loads(invoke("views", *trajectory))
    assert "tasks" not in y["as_argued"]["claims"]
    z = json.loads(
        invoke(
            "withdrawals",
            sa / "institutions.json",
            "--review",
            sa / "institutions.review.json",
            "--target",
            "engagement",
        )
    )
    assert len(z["minimal"]) == 4
    assert "Evidence cutoff" in invoke(
        "analyze", *trajectory, "--as-of", "2024-06-30", "--view", "as_argued"
    )
    assert "withdrawn" in invoke("analyze", *trajectory, "--withdraw-family", "metr_2026")
    assert json.loads(invoke("bounds", queries / "bounds.json"))["minimum"]["value"] == "2"
    assert json.loads(invoke("decision", queries / "decision.json"))["worthwhile"] == ["survey"]
    assert (
        json.loads(invoke("forecasts", queries / "forecasts.json"))["baseline"]["brier"] == 0.25
    )
    assert invoke("forecasts", queries / "forecasts.json", "--svg").startswith("<svg")


def test_cli_independent_input_validation(invoke, case, simple):
    def one(name, spec):
        return json.loads(invoke(name, "-", stdin=json.dumps(spec).encode()))

    _, review = case("power")
    check = review["checks"]["compare_washington"]
    assert one("check", check)["feasibility"] == "required"
    assert not one(
        "precision",
        dict(
            check=check,
            premise="washington",
            readings={"rounded": "state == 92", "full": "state == 92.3"},
        ),
    )["sensitive"]
    assert one("causal", {"treatment": "x", "outcome": "y"})["status"] == "open"
    group = {"definition": "week", "events": 2, "observations": 4, "families": ["survey"]}
    assert (
        one("rates", dict(outcome="attend", period="June", baseline=group, comparison=group))[
            "rate_difference"
        ]
        == "0"
    )
    reading = {"description": "Example", "argument": simple}
    assert not one("compare", dict(target="t", readings={"a": reading, "b": reading}))[
        "smallest_flips"
    ]
    assert "only one" in invoke("robust", "-", "--query", "-", expected=2)
