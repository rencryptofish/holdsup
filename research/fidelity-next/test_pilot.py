"""The generation and evaluation processes agree on what was submitted."""

import hashlib
import json
from pathlib import Path

import pytest
from compare import outcomes
from contrast import contrast, costs, guardrails
from pairs import cases, exported, measure
from pilot import generate, generate_passages
from prose import build
from score import read_seal, score_prose

from holdsup import Completion, ReaderOptions, load_fidelity_suite, score_fidelity


def export(path, values):
    path.write_text(json.dumps(values, indent=2, ensure_ascii=False) + "\n")
    return path


def test_generation_resume_and_tamper(tmp_path):
    units = {"1": "Adopt a mural.", "2": "It is affordable.", "3": "Paint is expensive."}
    inputs = {"../../no": units, "secret_id": units}
    opts = ReaderOptions(arms=["S"], questions=["combined"])
    src = export(tmp_path / "input.json", inputs)
    out = tmp_path / "run"
    calls = iter(["1 2>1 3>1", "1 2>1 3!1", "1 2>1 3!1", None] * 2)

    def reply(message):
        assert "secret_id" not in message and "../../no" not in message
        code = next(calls)
        data = {"reading": code, "cue": "implicit"} if code else {"kind": "unclear"}
        return Completion(text=json.dumps(data), input_tokens=6, output_tokens=3, cost=0.01)

    generate(src, out, reply, options=opts, model="fake")
    manifest, submissions, sessions = read_seal(out, inputs)
    assert submissions["S_links"]["../../no"] == "1 2>1 3!1"
    assert sessions["secret_id"].review.moves[-1].example
    assert manifest["usage"]["I2"]["cost"] == 0.02
    assert list((out / "history").glob("*.json"))
    with pytest.raises(ValueError, match="already sealed"):
        generate(src, out, reply, options=opts, model="fake", resume=True)
    (out / "sealed.json").unlink()
    with pytest.raises(ValueError, match="refusing"):
        generate(src, out, reply, options=opts, model="other", resume=True)
    generate(
        src,
        out,
        lambda _: pytest.fail("must use cached responses"),
        options=opts,
        model="fake",
        resume=True,
    )
    read_seal(out, inputs)
    with pytest.raises(ValueError, match="different source"):
        read_seal(out, {**inputs, "more": units})
    file = out / "D.json"
    saved = file.read_bytes()
    file.write_bytes(saved + b" ")
    with pytest.raises(ValueError, match="submission changed"):
        read_seal(out, inputs)
    file.write_bytes(saved)
    path = out / "history/00001.json"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="response log"):
        read_seal(out, inputs)


def test_raw_private_logs_standard_submission_and_omissions(tmp_path):
    suite = load_fidelity_suite()
    suite.cases = {"dev01": suite.cases["dev01"]}
    src = export(
        tmp_path / "prose.json",
        {k: v.model_dump(exclude_none=True) for k, v in suite.passages("development").items()},
    )
    control = tmp_path / "control"
    trial = tmp_path / "trial"
    generate_passages(src, control, lambda _: "{}", model="bad", reviews=["T"])
    model_answer = suite.cases["dev01"].reference.model_dump_json(exclude={"source"})
    generate_passages(src, trial, lambda _: model_answer, model="test", reviews=[])
    blank = score_prose(control, suite, "development")
    good = score_prose(trial, suite, "development")
    assert blank["arms"]["T"]["macro_fidelity"] == 0
    assert blank["arms"]["T"]["usage"]["calls"] == 1
    assert good["arms"]["D"]["macro_fidelity"] == 1
    assert good["arms"]["D"]["usage"]["input_tokens"] is None
    assert "source" not in json.loads((trial / "D.json").read_bytes())["predictions"]["dev01"]
    suitefile = export(tmp_path / "suite.json", suite.model_dump(exclude_none=True))
    stats = contrast(suitefile, "development", [(control, "D"), (trial, "D")], prose=True)
    assert stats["gain_points"] == 100 and not stats["decision"]["worsened"]
    assert stats["guardrails"]["source_coverage"]["difference_points"] == 100
    assert stats["budget"]["incremental_per_equivalent"]["cost"] is None


def test_guardrails_use_pooled_denominators_including_missing():
    suite = load_fidelity_suite()
    suite.cases = {k: suite.cases[k] for k in ["dev01", "dev02"]}
    good = score_fidelity(
        suite,
        {"predictions": {k: v.reference for k, v in suite.cases.items()}},
        split="development",
    )
    missing = score_fidelity(
        suite, {"predictions": {"dev02": suite.cases["dev02"].reference}}, split="development"
    )
    metrics = guardrails(good, missing, dict.fromkeys(suite.cases, "one"), draws=100)
    assert (
        metrics["conservative_false_support"]["challenger"]
        == outcomes(missing)["conservative_false_support"]
        == 3 / 5
    )
    assert metrics["negative_coverage"]["paired_95_interval_points"] == [-60, -60]
    assert not metrics["valid_arguments"]["preserved_point_estimate"]
    usage = dict(calls=1, input_tokens=1, output_tokens=1, seconds=1, cost=1)
    assert (
        costs(usage, usage, {"gain_points": 0, "arguments": 10})["incremental_per_equivalent"][
            "calls"
        ]
        is None
    )


def test_authored_controls_have_full_coverage_and_no_holdout():
    suite = build()
    control = score_fidelity(suite, split="development", baseline="reference")
    assert control.summary.score == 1
    assert control.summary.probes.total == 90 and control.summary.arguments == 30
    assert set(control.summary.by_genre) == {"article", "essay", "debate"}
    with pytest.raises(ValueError, match="no cases"):
        suite.select("held_out")


def test_minimal_pairs_require_both_and_distinguish_grouping_errors():
    controls = {k: code for k, _, code, *_ in cases()}
    assert len(exported()) == 28
    assert measure(controls)["both_correct"] == 14
    first, second = list(cases())[:2]
    controls[first[0]], controls[second[0]] = second[2], first[2]
    stats = measure(controls)
    assert stats["spurious_merges"] == stats["spurious_splits"] == 1
    assert stats["both_correct"] == 13
    del controls[first[0]]
    assert measure(controls)["missing_or_invalid"] == 1


def test_archived_arm_checksums_and_control_boundaries():
    root = Path(__file__).parent
    results = json.loads((root / "reader-results.json").read_bytes())
    files = json.loads((root / "reader-predictions.json").read_bytes())
    assert files.keys() == results["runs"].keys()
    assert (
        results["plan_sha256"]
        == hashlib.sha256((root / "transfer-plan.md").read_bytes()).hexdigest()
    )
    for name, run in results["runs"].items():
        assert run["submissions"].keys() == files[name].keys()
        for arm, checksum in run["submissions"].items():
            batch = files[name][arm]
            payload = (
                json.dumps(batch, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
            ).encode()
            assert hashlib.sha256(payload).hexdigest() == checksum
            if run["dataset"] in {"authored", "existing"}:
                assert set(batch) == {"predictions"}
                for candidate in batch["predictions"].values():
                    if candidate:
                        assert set(candidate) <= {"thesis", "claims", "steps", "objections"}
            else:
                assert all(value is None or isinstance(value, str) for value in batch.values())
    assert results["comparisons"]["transfer"]["decision"]["worsened"] == [
        "conservative_false_support"
    ]
