import io
import json
from pathlib import Path

import pytest

from holdsup import (
    Argument,
    Claim,
    PassageInput,
    Proposition,
    audit_fidelity,
    extract_passage,
    load_fidelity_suite,
    score_fidelity,
)
from holdsup.cli import main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def reference_case(key):
    suite = load_fidelity_suite()
    suite.cases = {key: suite.cases[key]}
    return suite, suite.cases[key].reference.model_copy(deep=True)


def test_new_audit_does_not_rewrite_the_v1_score_or_input():
    suite, arg = reference_case("dev01")
    arg.steps["arrange"].scheme = " GENERAL "
    submission = {"predictions": {"dev01": arg}}
    baseline = score_fidelity(suite, submission, split="development")
    audit = audit_fidelity(suite, submission, split="development")
    assert audit.automatic_fidelity == baseline.summary.score == 0
    assert audit.normalized_scheme_fidelity == 1
    assert arg.steps["arrange"].scheme == " GENERAL "
    assert baseline == score_fidelity(suite, submission, split="development")


def test_disconnected_addition_changed_prose_and_structured_fields():
    suite, arg = reference_case("dev01")
    arg.claims["extra"] = Claim(origin="reconstructed", proposition="Attendance doubled.")
    audit = audit_fidelity(suite, {"predictions": {"dev01": arg}}, split="development")
    assert audit.automatic_fidelity == 1
    assert audit.passages_with_additions == 1 and audit.passages["dev01"].additions == [
        "claim extra"
    ]
    suite, arg = reference_case("dev03")
    arg.objections["error"].reason = "The scanner is accurate."
    audit = audit_fidelity(suite, {"predictions": {"dev03": arg}}, split="development")
    assert audit.automatic_fidelity == 1
    assert audit.mean_source_coverage < 1
    assert audit.passages["dev03"].check_wording == ["error"]
    suite, arg = reference_case("dev02")
    arg.claims["claim"].meaning = Proposition(modality="recommended")
    audit = audit_fidelity(suite, {"predictions": {"dev02": arg}}, split="development")
    assert audit.passages["dev02"].check_metadata == ["claim.modality"]
    assert audit.normalized_scheme_fidelity == audit.automatic_fidelity == 0


def test_denominator_retained_and_adjudication_boundary():
    suite, arg = reference_case("dev02")
    missing = audit_fidelity(suite, {"predictions": {}}, split="development")
    assert missing.negative_endpoints == 2 and missing.answered_negatives == 0
    assert missing.conservative_false_support == 1 and missing.false_support is None
    assert missing.mean_source_coverage == 0
    arg.claims["claim"].proposition = "We should sell the local radio station."
    predictions = {"dev02": arg}
    base = score_fidelity(suite, {"predictions": predictions}, split="development")
    revision = base.cases["dev02"].reading.claims["claim"].revision
    from holdsup import ExtractionDecision

    fake = ExtractionDecision(
        passage="dev02",
        reading="primary",
        target="claim",
        item="claim",
        revision=revision,
        equivalent=True,
        reviewer="Fixture",
        reason="Test only",
    )
    with pytest.raises(ValueError, match="own review"):
        audit_fidelity(
            suite, {"predictions": predictions, "decisions": [fake]}, split="development"
        )
    with pytest.raises(ValueError, match="date"):
        audit_fidelity(
            suite, {"predictions": predictions}, split="development", decisions=[fake]
        )
    fake.reviewed_on = "2026-12-28"
    result = audit_fidelity(
        suite, {"predictions": predictions}, split="development", decisions=[fake]
    )
    assert result.automatic_fidelity == 0 and result.reviewed_fidelity == 1
    fake.revision = "old"
    with pytest.raises(ValueError, match="stale"):
        audit_fidelity(
            suite, {"predictions": predictions}, split="development", decisions=[fake]
        )


def test_unsegmented_reuse_and_grounding():
    source = "Sam: We should cycle. Kai: The train is late. Sam: Cycling is quicker."
    direct = {
        "thesis": "bike",
        "claims": {
            "bike": {"speaker": "Sam", "quote": "We should cycle."},
            "late": {"speaker": "Kai", "quote": "The train is late."},
            "fast": {"speaker": "Sam", "quote": "Cycling is quicker."},
        },
        "steps": {
            "a": {"premises": ["late"], "conclusion": "fast"},
            "b": {"premises": ["late", "fast"], "conclusion": "bike"},
        },
    }
    edit = {
        "steps": {**direct["steps"], "a": {"premises": ["late"], "conclusion": "bike"}},
        "objections": {},
        "cue": "train is late",
    }
    run = extract_passage(source, reviews=["T"], responses={"D": direct, "T": edit})
    assert not run.pending
    assert run.readings["D"].claims["late"].speaker == "Kai"
    assert run.readings["D"].claims["late"].proposition == "The train is late."
    assert run.readings["T"].steps["a"].conclusion == "bike"
    assert run.readings["T"].steps["b"] == run.readings["D"].steps["b"]
    for change in [
        {"decisions": []},
        {"source": {"text": source}},
        {"claims": {"bike": {"quote": "fiction"}}},
    ]:
        failed = extract_passage(source, reviews=["T"], responses={"D": direct | change})
        assert failed.calls[0].error and failed.readings == {"D": None, "T": None}
    for change in [{"cue": "absent"}, {"claims": {}}, {"steps": {}}]:
        failed = extract_passage(
            source, reviews=["T"], responses={"D": direct, "T": edit | change}
        )
        assert failed.calls[-1].error and failed.readings["T"] == failed.readings["D"]


def test_grouping_preserves_targets_and_objections():
    _, a = reference_case("dev01")
    data = a.model_dump(exclude={"source"}, exclude_defaults=True)
    premise1, premise2 = a.steps["arrange"].premises
    edit = {
        "steps": {
            "a": {"premises": [premise1], "conclusion": "claim"},
            "b": {"premises": [premise2], "conclusion": "claim"},
        },
        "objections": {},
        "cue": "implicit",
    }
    r = extract_passage(
        a.source, reviews=["T", "G"], responses={"D": data, "T": edit, "G": edit}
    )
    assert r.readings["T"] == r.readings["D"] and r.calls[1].error
    assert len(r.readings["G"].steps) == 2
    data["objections"] = {"problem": {"by": "cafe", "kind": "undercut", "target": "arrange"}}
    r = extract_passage(a.source, reviews=["G"], responses={"D": data, "G": edit})
    assert r.readings["G"] == r.readings["D"] and r.calls[1].error


def test_cli_inputs_and_schemas(capfd, monkeypatch):
    def call(*args, obj=None):
        if obj is not None:
            monkeypatch.setattr(
                "sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(obj).encode()))
            )
        assert main(list(args)) == 0
        return json.loads(capfd.readouterr().out)

    for name in [
        "passage",
        "passage-result",
        "relations",
        "relations-result",
        "reader-options",
        "reading",
        "explicit-reading",
        "relation-review",
        "link-answer",
        "fidelity-audit",
        "adjudications",
        "ranked-moves",
    ]:
        assert call("schema", name)["additionalProperties"] is False
    out = call("relations", str(EXAMPLES / "relations.json"), "--argument", "T")
    assert Argument.model_validate(out).objections["objection_3"].target == "move_2"
    assert "D" in call("extract", "-", obj={"source": {"text": "Stay here."}})["pending"]
    out = call("fidelity-audit", "-", "--split", "development", obj={"predictions": {}})
    assert out["automatic_fidelity"] == 0 and out["conservative_false_support"] == 1


def test_dependency_reader_examples_without_answer_data():
    suite = load_fidelity_suite()
    samples = [c.reference for c in suite.select("development").values()]
    passage = next(iter(suite.passages().values()))
    prompt = extract_passage(passage, strategy="dependencies").pending["D"]
    assert (
        prompt
        == extract_passage(passage, strategy="dependencies", examples=samples).pending["D"]
    )
    assert all(sample.source.text in prompt.replace("\\n", "\n") for sample in samples)
    assert "probes" not in prompt and "expected" not in prompt
    assert all(
        item.text not in prompt.replace("\\n", "\n")
        for item in suite.passages().values()
        if item != passage
    )
    same = extract_passage(samples[0].source, strategy="dependencies").pending["D"]
    assert same.replace("\\n", "\n").count(samples[0].source.text) == 1
    with pytest.raises(ValueError, match="worked examples"):
        extract_passage(samples[0].source, strategy="dependencies", examples=samples)
    with pytest.raises(ValueError, match="unknown passage strategy"):
        extract_passage(passage, strategy="unknown")


def test_dependencies_cli_and_saved_review_agree_with_callable(tmp_path, capsys):
    job = json.loads((EXAMPLES / "passage.json").read_bytes())
    source = job["source"]["text"]
    path = tmp_path / "passage.json"
    for options, flags in (({}, ["--dependencies"]), ({"strategy": "dependencies"}, [])):
        path.write_text(json.dumps({"source": job["source"], **options}))
        assert main(["extract", str(path), *flags]) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["pending"] == extract_passage(source, strategy="dependencies").pending
    path.write_text(
        json.dumps({"source": job["source"], "strategy": "dependencies", "examples": []})
    )
    assert main(["extract", str(path)]) == 0
    assert "worked examples" not in json.loads(capsys.readouterr().out)["pending"]["D"]
    assert main(["extract", str(path), "--sentences"]) != 0
    assert "whole-passage" in capsys.readouterr().err
    answers = {"D": job["responses"]["D"], "M": {}}
    replay = extract_passage(source, strategy="dependencies", reviews=["M"], responses=answers)
    calls = iter(json.dumps(answer) for answer in answers.values())
    live = extract_passage(
        source, lambda _: next(calls), strategy="dependencies", reviews=["M"]
    )
    assert live.readings["D"] and live.readings == replay.readings
    assert [c.prompt_sha256 for c in live.calls] == [c.prompt_sha256 for c in replay.calls]
    assert all(not c.error for c in live.calls)


def test_dependency_request_round_trip_and_offline_example():
    job = PassageInput.from_json((EXAMPLES / "dependencies.json").read_bytes())
    assert job.strategy == "dependencies" and len(job.examples) == 6
    replay = PassageInput.from_json(job.model_dump_json())
    assert replay == job
    assert PassageInput(source=job.source).examples == []
    bare = PassageInput(source=job.source, strategy="dependencies", examples=[])
    assert PassageInput.from_json(bare.model_dump_json()).examples == []
    run = extract_passage(
        replay.source,
        strategy=replay.strategy,
        reviews=replay.reviews,
        responses=replay.responses,
        examples=replay.examples,
    )
    graph = run.readings["M"]
    assert graph and graph.steps["qualify"].premises == ["promise", "move"]
    assert graph.objections["wrong_year"].target == "move"
    assert graph.claims["refund"].meaning.modality == "likely"
    with pytest.raises(ValueError):
        PassageInput.from_json('{"strategy": "dependencies"}')
