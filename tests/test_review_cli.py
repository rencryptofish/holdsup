"""Offline CLI examples should produce round-trippable arguments and diagnostics."""

import json
from pathlib import Path

from holdsup import Argument, EnsembleResult, LiteralReport, extract_ensemble, suggest_literals
from holdsup.cli import main

EXAMPLES = Path(__file__).parents[1] / "examples"


def test_literal_suggestions_cli(capfd):
    path = EXAMPLES / "literals.json"
    original = Argument.from_json(path.read_bytes())
    assert main(["literals", str(path)]) == 0
    result = LiteralReport.from_json(capfd.readouterr().out)
    assert result == suggest_literals(original)
    assert result.suggestions["count"].meaning.value == 120
    assert result.suggestions["forecast"].cues["modality"].text == "probably"
    assert main(["literals", str(path), "--argument"]) == 0
    assert Argument.from_json(capfd.readouterr().out) == result.argument
    assert main(["schema", "literal-report"]) == 0
    assert json.loads(capfd.readouterr().out)["title"] == "LiteralReport"


def test_shortened_second_panel_example(capfd):
    path = EXAMPLES / "ensemble-review.json"
    assert main(["ensemble", str(path)]) == 0
    result = EnsembleResult.from_json(capfd.readouterr().out)
    assert result == extract_ensemble(json.loads(path.read_bytes()))
    assert result.skipped == ["revision"]
    assert result.second_consensus.selected == result.selected == "1 2!1 3~2 4>1"
    assert result.consensus.selected == "1 2!1 3>1 4>1"
