import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from holdsup import (
    ExtractionSet,
    check_causal,
    compare_rates,
    grade_extractions,
)

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"


def dataset():
    return ExtractionSet.from_json((BENCH / "extraction.json").read_bytes())


def test_reference_readings_and_alternate():
    data = dataset()
    for split in ["development", "held_out"]:
        predictions = {
            k: p.readings.get("alternative", p.readings["primary"])
            for k, p in data.cases.items()
            if p.split == split
        }
        r = grade_extractions({"dataset": data, "predictions": predictions, "split": split})
        assert r.exact == r.total == 3 and not r.error_counts
    assert r.closest["canopy"].reading == "alternative"
    assert r.per_reading["canopy"]["primary"].errors
    assert r.closest["rooms"].changed[0]["reference"] == ["-conclusion", "-demand"]
    assert grade_extractions({"dataset": data, "predictions": {}}).exact == 0


def test_structural_mutations_and_cli():
    mutation = subprocess.check_output(
        [sys.executable, str(BENCH / "extraction.py"), "--export"]
    )
    scored = json.loads(
        subprocess.check_output([sys.executable, "-m", "holdsup", "grade", "-"], input=mutation)
    )
    assert scored["exact"] == 1 and scored["total"] == 3
    assert {
        "scope",
        "modality",
        "attribution",
        "grouping",
        "missed_objection",
        "downstream",
    } <= scored["error_counts"].keys()
    assert scored["closest"]["canopy"]["reading"] == "alternative"


def test_reject_source_topic_and_date_leakage():
    for field in ("topic", "source_id"):
        data = dataset()
        setattr(data.cases["bus"], field, getattr(data.cases["rooms"], field))
        with pytest.raises(ValueError, match="leakage"):
            ExtractionSet.model_validate(data)
    data = dataset()
    data.cases["bus"].source.published_on = "2025-02-07"
    with pytest.raises(ValueError, match="dates"):
        ExtractionSet.model_validate(data)


def test_graph_scoring_aligns_unique_quotes_without_agreed_ids():
    data = dataset()
    guess = data.cases["rooms"].readings["primary"].model_copy(deep=True)
    guess.claims["new"] = guess.claims.pop("survey")
    guess.steps["forecast"].premises = ["new"]
    r = grade_extractions({"dataset": data, "predictions": {"rooms": guess}})
    assert not r.closest["rooms"].errors and len(r.missing) == 2
    guess.claims["new"].quote = "An invented quote."
    with pytest.raises(ValueError, match="matching quote"):
        grade_extractions({"dataset": data, "predictions": {"rooms": guess}})


def test_inductive_update_with_shared_and_repeated_evidence():
    base = {
        "events": 1,
        "observations": 10,
        "definition": "Other readers",
        "families": ["survey"],
    }
    other = {
        "events": 3,
        "observations": 10,
        "definition": "Sunday readers",
        "families": ["survey", "survey"],
    }
    spec = dict(baseline=base, comparison=other, outcome="visited twice", period="April")
    r = compare_rates(spec)
    assert (r.rate_difference, r.rate_ratio) == ("1/5", "3")
    assert r.shared_families == r.repeated_families == ["survey"]
    base["events"] = 0
    assert compare_rates(spec).rate_ratio is None
    base["events"] = 11
    with pytest.raises(ValueError, match="observations"):
        compare_rates(spec)


def test_causal_check_requires_model_and_identification_before_estimation():
    order = []
    spec = {
        "treatment": "x",
        "outcome": "y",
        "comparison": "weekday schedule",
        "data_source": "synthetic",
        "alternatives": ["selection"],
        "assumptions": ["no further common causes"],
        "temporal_order": "precedes",
    }
    est = SimpleNamespace(
        estimands={},
        treatment_variable=["x"],
        outcome_variable=["y"],
        get_backdoor_variables=lambda: ["day"],
    )

    class ExampleModel:
        def identify_effect(self, **kwargs):
            order.append("identify")
            assert kwargs == {"proceed_when_unidentifiable": False}
            return est

        def estimate_effect(self, diagnosis, **kwargs):
            order.append("estimate")
            assert diagnosis is est and kwargs["method_name"] == "backdoor.linear_regression"
            return SimpleNamespace(value=1.5)

    model = ExampleModel()
    assert check_causal(spec).missing == ["model"]
    assert (
        check_causal({**spec, "temporal_order": "reversed"}, model=model).status
        == "temporal_conflict"
    )
    assert check_causal({**spec, "temporal_order": "unresolved"}, model=model).status == "open"
    assert not order
    assert check_causal(spec, model=model).status == "not_identified" and order == ["identify"]
    est.estimands = {"backdoor": {"expression": "fixture"}}
    checked = check_causal(spec, model=model)
    assert checked.adjustment == ["day"] and checked.estimate == 1.5
    assert order == ["identify", "identify", "estimate"]
    with pytest.raises(ValueError, match="different variables"):
        check_causal({**spec, "outcome": "other"}, model=model)
