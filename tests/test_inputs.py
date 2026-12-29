import json

import pytest
from jsonschema import Draft202012Validator

from holdsup import Analyzer, Argument, Report, Review, Source, analyze


def test_schema_matches_worked_example_and_reports(library):
    doc, review = library
    report = analyze(doc, review)
    for model, example in (
        (Argument, doc),
        (Review, review),
        (Report, report.model_dump(mode="json")),
    ):
        schema = model.model_json_schema()
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(example)
    doc["claims"]["invalid key"] = {"proposition": "Test."}
    review["checks"]["scope"]["symbols"]["invalid key"] = "int"
    assert not Draft202012Validator(Argument.model_json_schema()).is_valid(doc)
    assert not Draft202012Validator(Review.model_json_schema()).is_valid(review)


def test_source_anchoring_with_and_without_embedded_text(library):
    doc, _ = library
    source = doc.pop("source")
    trusted = Source.model_validate(source)
    extracted = Argument.from_extraction(json.dumps(doc), source=trusted)
    assert extracted.source.speaker == "Hypothetical columnist"
    assert "source" not in doc
    embedded = {**doc, "source": {**source, "speaker": "Fabricated metadata"}}
    assert Argument.from_extraction(embedded, source=trusted) == extracted
    assert Argument.from_extraction(doc, source=trusted.text).source.speaker is None
    with pytest.raises(ValueError, match="differs"):
        Argument.from_extraction(embedded, source="Different original.")
    with pytest.raises(ValueError, match="JSON object"):
        Argument.from_extraction("[]", source="Original.")
    with pytest.raises(ValueError, match="duplicate JSON key"):
        Argument.from_extraction('{"a": 1, "a": 2}', source="A.")


def test_quoted_text_and_reconstructions_are_distinct(library):
    doc, _ = library
    claim = doc["claims"]["access"]
    claim["quote"] = "This invented quote never appeared."
    with pytest.raises(ValueError, match="claim access needs a matching quote"):
        Argument.model_validate(doc)
    claim["origin"] = "reconstructed"
    with pytest.raises(ValueError, match="reconstructed but has a quote"):
        Argument.model_validate(doc)
    del claim["quote"]
    assert Argument.model_validate(doc).claims["access"].quote is None
    step = doc["steps"]["inclusion"]
    del step["warrant_quote"]
    with pytest.raises(ValueError, match="warrant inclusion needs a matching quote"):
        Argument.model_validate(doc)
    del step["warrant"]
    with pytest.raises(ValueError, match="stated warrant requires"):
        Argument.model_validate(doc)
    step.update(warrant_quote="That alone is reason enough.", warrant_origin="reconstructed")
    with pytest.raises(ValueError, match="reconstructed warrant cannot"):
        Argument.model_validate(doc)


def test_single_claim_without_source_or_steps_is_allowed():
    arg = {"thesis": "a", "claims": {"a": {"proposition": "A."}}}
    assert analyze(arg).verdict == "unsupported"
    review = {"evidence": [{"claim": "a", "stance": "supports", "source": "Record 23."}]}
    assert analyze(arg, review).verdict == "supported"


def test_json_rejects_duplicate_keys_and_excessive_nesting():
    with pytest.raises(ValueError, match="duplicate JSON key"):
        Argument.from_json('{"claims":{"a":{}, "a":{}}}')
    # Depending on the interpreter, the JSON parser or the type validator
    # rejects this input first. Both should surface a controlled input error.
    with pytest.raises(ValueError):
        Review.from_json("[" * 10000 + "]" * 10000)


@pytest.mark.parametrize(
    ("edit", "error"),
    [
        (lambda a: a.update(thesis="missing"), "unknown thesis"),
        (lambda a: a.update(assumptions=["joint"]), "Extra inputs"),
        (lambda a: a["claims"]["c"].update(verified=True), "Extra inputs"),
        (lambda a: a["claims"]["a"].update(proposition=11), "string"),
        (lambda a: a["claims"]["c"].update(proposition=" \n "), "pattern"),
        (lambda a: a["claims"].update({"bad key": {"proposition": "d"}}), "pattern"),
        (lambda a: a["steps"]["joint"].update(premises=[]), "at least 1"),
        (lambda a: a["steps"]["joint"].update(backing=["a"]), "duplicate premise"),
        (lambda a: a["steps"]["joint"].update(conclusion="x"), "unknown claim"),
        (lambda a: a["steps"]["joint"].update(backing=["x"]), "unknown claim"),
        (lambda a: a["steps"].update(a=a["steps"]["joint"]), "distinct"),
        (lambda a: a["steps"]["joint"].update(conclusion="a"), "circular support"),
        (
            lambda a: a["steps"].update(loop={"premises": ["t"], "conclusion": "a"}),
            "circular support",
        ),
        (
            lambda a: a.update(objections={"o": {"by": "x", "kind": "rebut", "target": "a"}}),
            "existing claim",
        ),
        (
            lambda a: a.update(
                objections={"o": {"by": "a", "kind": "rebut", "target": "other"}}
            ),
            "target a claim",
        ),
        (
            lambda a: a.update(
                objections={"o": {"by": "a", "kind": "undercut", "target": "b"}}
            ),
            "target a step",
        ),
    ],
)
def test_malformed_extraction_rejected(simple, edit, error):
    edit(simple)
    with pytest.raises(ValueError, match=error):
        Argument.model_validate(simple)


def test_review_references_and_exact_translation_coverage(library):
    doc, review = library
    with pytest.raises(ValueError, match="unknown claim"):
        analyze(doc, {"evidence": [{"claim": "x", "stance": "supports", "source": "paper"}]})
    with pytest.raises(ValueError, match="unknown step"):
        analyze(doc, {"assessments": {"x": {"reason": "Needs a source."}}})
    check = review["checks"]["scope"]
    with pytest.raises(ValueError, match="requires a necessary step"):
        analyze(doc, {"checks": {"usage": check}})
    check["premises"]["extra"] = "True"
    with pytest.raises(ValueError, match="translate exactly"):
        analyze(doc, review)
    doc["steps"]["scope"]["backing"] = ["expanded"]
    del check["premises"]["extra"]
    with pytest.raises(ValueError, match="translate exactly"):
        analyze(doc, review)
    check["premises"]["expanded"] = "missing"
    with pytest.raises(ValueError, match=r"formal check scope.*undeclared symbol"):
        analyze(doc, review)


def test_invalid_scenarios_never_reach_the_solver(simple):
    engine = Analyzer(simple)
    with pytest.raises(ValueError, match="thesis"):
        engine.evaluate(assume=["t"])
    with pytest.raises(ValueError, match="collection"):
        engine.evaluate(assume="a")
    with pytest.raises(ValueError, match="each ID"):
        engine.evaluate(assume=["a", 42])
    with pytest.raises(ValueError, match="unknown assumption"):
        engine.evaluate(candidates=["typo"])
    with pytest.raises(ValueError, match="unknown assumption"):
        Analyzer(simple, {"assumptions": ["missing"]})
    with pytest.raises(ValueError, match="timeout"):
        Analyzer(simple, timeout_ms=0)


def test_validation_is_rechecked_on_mutated_inputs(simple):
    arg = Argument.model_validate(simple)
    engine = Analyzer(arg)
    arg.steps["other"].premises.clear()
    with pytest.raises(ValueError, match="at least 1"):
        Analyzer(arg)
    assert engine.evaluate().steps["other"].premises == ["c"]
