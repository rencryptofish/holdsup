"""Checks using tiny authored arguments, no downloads."""

import json
from xml.etree import ElementTree

import pytest
from compare import compare, outcomes, read
from transfer import compatible, corpus_slice, run

from holdsup import load_fidelity_suite, score_fidelity

EXAMPLE = """<arggraph topic_id="test">
<edu id="e1">Reserve the hall.</edu><edu id="e2">The hall is available.</edu>
<adu id="a1"/><adu id="a2"/>
<edge type="seg" src="e1" trg="a1" id="c1"/>
<edge type="seg" src="e2" trg="a2" id="c2"/>
<edge type="sup" src="a2" trg="a1" id="c3"/>
</arggraph>"""


def test_transfer_inclusion_and_missing(tmp_path):
    g = ElementTree.fromstring(EXAMPLE)
    assert compatible(g)
    implicit = ElementTree.fromstring(EXAMPLE.replace('id="e1"', 'id="e1" implicit="true"'))
    split = ElementTree.fromstring(EXAMPLE.replace('trg="a2"', 'trg="a1"'))
    assert not compatible(implicit)
    assert not compatible(split)
    with pytest.raises(ValueError, match="171"):
        corpus_slice(tmp_path)
    roots = dict(one=g, two=g, three=g)
    control = run(roots)
    result = run(roots, {"one": "1 2>1", "two": "1 2~1"})
    assert control.suite_revision == result.suite_revision
    assert control.summary.score == 1
    assert result.summary.score == 1 / 3
    assert result.summary.invalid == ["two"]
    assert result.summary.missing == ["three"]
    with pytest.raises(ValueError, match="mapping"):
        run(roots, {"decisions": []})


def test_missing_prediction_cannot_hide_answered_denominator():
    suite = load_fidelity_suite()
    suite.cases = {k: suite.cases[k] for k in ("dev01", "dev02")}
    guesses = {k: case.reference.model_copy(deep=True) for k, case in suite.cases.items()}
    guesses["dev01"].steps["arrange"].premises = ["booking"]
    bad = score_fidelity(suite, {"predictions": guesses}, split="development")
    omitted = score_fidelity(
        suite, {"predictions": {"dev02": guesses["dev02"]}}, split="development"
    )
    assert outcomes(bad)["macro_fidelity"] == outcomes(omitted)["macro_fidelity"] == 0.5
    assert outcomes(bad)["false_support"] == 2 / 5
    assert outcomes(omitted)["false_support"] == 0
    assert outcomes(omitted)["conservative_false_support"] == 3 / 5


def test_paired_draws_keep_a_topic_together_and_reject_mismatch(tmp_path):
    g = ElementTree.fromstring(EXAMPLE)
    roots = dict(one=g, two=g, three=g)
    a = run(roots, {"one": "1 2>1"})
    b = run(roots, {"two": "1 2>1", "three": "1 2>1"})
    clusters = {k: "shared" for k in roots}
    file = tmp_path / "report.json"
    file.write_text(json.dumps({**a.model_dump(), "clusters": clusters}))
    assert read(file) == (a, clusters)
    stats = compare(a, b, clusters, 1)
    assert (stats["wins"], stats["losses"], stats["ties"]) == (2, 1, 0)
    assert stats["gain_points"] == pytest.approx(100 / 3)
    assert stats["paired_95_interval_points"] == pytest.approx([100 / 3, 100 / 3])
    assert compare(a, b, None, 1)["paired_95_interval_points"] == [-100.0, 100.0]
    with pytest.raises(ValueError, match="cluster"):
        compare(a, b, {"one": "shared"}, 1)
    with pytest.raises(ValueError, match="suite_revision"):
        compare(a, run({"one": g}, {}), None, 1)
    file.write_text(run(roots).model_dump_json())
    with pytest.raises(ValueError, match="controls"):
        read(file)
