"""Raw passage comparisons align graphs without using benchmark answers."""

import json
from pathlib import Path

from holdsup import (
    Argument,
    PassageInput,
    PassageReview,
    extract_passage,
    review_passages,
)
from holdsup.cli import main


def variants():
    job = PassageInput.from_json(
        (Path(__file__).parents[1] / "examples/passage.json").read_bytes()
    )
    graphs = extract_passage(job.source, reviews=job.reviews, responses=job.responses).readings
    return graphs["D"], graphs["T"]


def renumber(arg):
    return Argument(
        source=arg.source,
        thesis="a",
        claims={
            "a": arg.claims["more"],
            "b": arg.claims["tickets"],
            "c": arg.claims["audience"],
        },
        steps={"x": {"premises": ["b"], "conclusion": "a"}},
        objections={"y": {"by": "c", "kind": "undercut", "target": "x"}},
    )


def test_renaming_and_prose_vote(tmp_path, capfd):
    a, b = variants()
    c = renumber(b)
    panel = review_passages({"readings": {"b": b, "c": c}})
    assert not panel.issues and not panel.differences
    assert panel.revision != review_passages({"readings": {"c": c, "b": b}}).revision
    data = {"readings": {"a": a, "b": b, "c": c}, "selector": "path"}
    panel = review_passages(data)
    assert panel.selections == {"first": "a", "links": "b", "verdict": "a", "path": "b"}
    assert panel.selected == "b" and panel.interventions == 4 and not panel.sampled
    (diff,) = panel.differences
    assert diff.alternative == "a" and diff.removed == diff.added == ["difference"]
    assert diff.verdict_impact == 0 and diff.path_impact == 0.75 and diff.example
    path = tmp_path / "panel.json"
    path.write_text(
        json.dumps(
            {
                "readings": {k: v.model_dump() for k, v in data["readings"].items()},
                "selector": "path",
            }
        )
    )
    assert main(["review-passages", str(path)]) == 0
    assert PassageReview.from_json(capfd.readouterr().out) == panel


def test_ambiguity_or_changed_claim_requires_review():
    def rejected(other):
        result = review_passages({"readings": {"draft": a, "other": other}})
        assert result.issues and not result.selected and result.interventions == 0

    a, b = variants()
    for field, value in [("speaker", "Ira"), ("proposition", "The club has fewer members.")]:
        wrong = b.model_copy(deep=True)
        setattr(wrong.claims["more"], field, value)
        rejected(wrong)
    changed = b.model_copy(deep=True)
    changed.thesis = "audience"
    rejected(changed)
    changed = b.model_copy(deep=True)
    changed.source.text += " More text."
    rejected(changed)
    changed = b.model_copy(deep=True)
    changed.claims["duplicate"] = changed.claims["more"]
    rejected(changed)
    ambiguous = a.model_copy(deep=True)
    ambiguous.source.text += " " + ambiguous.claims["tickets"].quote
    assert (
        "ambiguous" in review_passages({"readings": {"a": ambiguous, "b": ambiguous}}).issues[0]
    )


def test_joint_vs_independent_without_changing_claims():
    raw = {
        "thesis": "a",
        "claims": {
            "a": {"quote": "Go."},
            "b": {"quote": "We have tickets."},
            "c": {"quote": "Our friends will be there."},
        },
        "steps": {"s": {"premises": ["b", "c"], "conclusion": "a"}},
    }
    source = "Go. We have tickets. Our friends will be there."
    joint = extract_passage(source, responses={"D": raw}).readings["D"]
    raw["steps"] = {
        "u": {"premises": ["b"], "conclusion": "a"},
        "v": {"premises": ["c"], "conclusion": "a"},
    }
    independent = extract_passage(source, responses={"D": raw}).readings["D"]
    panel = review_passages({"readings": {"both": joint, "either": independent}})
    row = panel.differences[0]
    assert row.removed == ["s"] and row.added == ["u", "v"]
    assert row.verdict_impact > 0
    short = review_passages(
        {"readings": {"both": joint, "either": independent}, "max_pairs": 2}
    )
    assert short.sampled and short.interventions == 2
