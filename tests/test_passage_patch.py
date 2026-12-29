import json
from pathlib import Path

import pytest

from holdsup import Argument, PassagePatch, PassageResult, extract_passage
from holdsup.cli import main

SAMPLE = Path(__file__).resolve().parents[1] / "examples/patches.json"


def example():
    job = json.loads(SAMPLE.read_bytes())
    job["source"] = job["source"]["text"]
    return job


def test_combine_preserves_original_source_graph_and_validates_each_edit(capfd):
    job = example()
    result = extract_passage(**job)
    assert not result.pending
    assert all(not c.error for c in result.calls)
    assert main(["extract", str(SAMPLE)]) == 0
    saved = PassageResult.from_json(capfd.readouterr().out)
    assert saved == result
    original = result.readings["D"]
    before = original.model_dump()
    combined = saved.combine("M", "O", "A")
    assert combined == saved.combine("A", "M", "O")
    assert combined.source == original.source
    assert combined.thesis == original.thesis
    assert original.model_dump() == before
    assert result.readings["M"].objections == original.objections
    assert result.readings["O"].claims == original.claims
    assert result.readings["A"].objections == original.objections
    assert combined.claims["orders"].meaning.modality == "likely"
    assert combined.objections["bias"].target == "predict"
    assert combined.objections["bias"].kind == "undercut"
    assert combined.claims["conversion"].origin == "reconstructed"
    assert combined.claims["conversion"].quote is None
    assert combined.steps["predict"].backing == ["conversion"]
    assert all(g.steps["predict"].backing == [] for k, g in result.readings.items() if k != "A")
    assert main(["extract", str(SAMPLE), "--argument", "M+O+A"]) == 0
    assert Argument.from_json(capfd.readouterr().out) == combined
    assert main(["schema", "passage-patch"]) == 0
    assert json.loads(capfd.readouterr().out)["title"] == "PassagePatch"
    for edits in [[], ["M", "M"], ["M", "G"], ["D"], ["foo"]]:
        with pytest.raises(ValueError):
            saved.combine(*edits)
    saved.readings["O"].objections.clear()
    with pytest.raises(ValueError, match="disagree"):
        saved.combine("O")


def test_independent_reader_prompts_only_include_draft_and_source():
    job = example()
    replies = job.pop("responses")
    run = extract_passage(**job, responses={"D": replies["D"], "A": replies["A"]})
    assert set(run.pending) == {"M", "O"}
    for prompt in run.pending.values():
        body = json.loads(prompt.rsplit("\n\n", 1)[-1])
        assert set(body) == {"initial", "source"}
        assert body["initial"]["objections"]["bias"]["kind"] == "rebut"
        assert "conversion" not in body["initial"]["claims"]
    with pytest.raises(ValueError, match="missing"):
        run.combine("O")
    answers = iter(json.dumps(v) for v in replies.values())
    online = extract_passage(**job, reader=lambda _: next(answers))
    assert online.readings == extract_passage(**example()).readings


@pytest.mark.parametrize(
    ("role", "value"),
    [
        ("M", {"modalities": {"votes": {"cue": "probably", "modality": "likely"}}}),
        ("M", {"modalities": {"orders": {"cue": "probably", "modality": "certain"}}}),
        ("M", {"assumptions": {}}),
        ("O", {"remove": {"no": "yes votes"}}),
        ("O", {"remove": {"bias": "Lunch"}}),
        (
            "O",
            {
                "objections": {
                    "bias": {
                        "by": "votes",
                        "kind": "undercut",
                        "target": "predict",
                        "cue": "poll",
                    }
                }
            },
        ),
        (
            "O",
            {
                "objections": {
                    "x": {
                        "by": "selection",
                        "kind": "rebut",
                        "target": "votes",
                        "cue": "promoted",
                    }
                }
            },
        ),
        (
            "O",
            {
                "objections": {
                    "x": {"by": "votes", "kind": "rebut", "target": "votes", "cue": "poll"}
                }
            },
        ),
        (
            "O",
            {
                "objections": {
                    "x": {
                        "by": "votes",
                        "kind": "rebut",
                        "target": "orders",
                        "cue": "poll",
                        "via": "predict",
                    }
                }
            },
        ),
        (
            "O",
            {
                "remove": {"bias": "promoted"},
                "objections": {
                    "bias": {
                        "by": "selection",
                        "kind": "rebut",
                        "target": "orders",
                        "cue": "promoted",
                    }
                },
            },
        ),
        (
            "A",
            {
                "assumptions": {
                    "orders": {"proposition": "Other.", "steps": ["predict"], "cue": "votes"}
                }
            },
        ),
        (
            "A",
            {
                "assumptions": {
                    "new": {"proposition": "Other.", "steps": ["predict"], "cue": "customers"}
                }
            },
        ),
        (
            "A",
            {"assumptions": {"new": {"proposition": "Other.", "steps": ["no"], "cue": "poll"}}},
        ),
        (
            "A",
            {
                "assumptions": {
                    "new": {
                        "proposition": "Other.",
                        "steps": ["predict", "predict"],
                        "cue": "poll",
                    }
                }
            },
        ),
        (
            "A",
            {
                "assumptions": {
                    "new": {
                        "proposition": "Lunch orders will probably double.",
                        "steps": ["predict"],
                        "cue": "poll",
                    }
                }
            },
        ),
        ("A", {"evidence": [{}]}),
    ],
)
def test_bad_patch_falls_back_to_original_and_cannot_be_combined(role, value):
    job = example()
    job["responses"][role] = value
    result = extract_passage(**job)
    assert result.readings[role] == result.readings["D"]
    assert next(c for c in result.calls if c.task == role).error
    with pytest.raises(ValueError, match="failed"):
        result.combine("O", "M", "A")


def test_remove_objection_and_reject_existing_qualifier_or_absent_source():
    arg = extract_passage(**example()).readings["D"]
    revised = PassagePatch(remove={"bias": "promoted"}).apply(arg)
    assert revised.objections == {} and arg.objections
    response = PassagePatch.model_validate(example()["responses"]["M"])
    arg.claims["orders"].qualifier = "likely"
    with pytest.raises(ValueError, match="degree"):
        response.apply(arg)
    arg.source = None
    with pytest.raises(ValueError, match="source"):
        response.apply(arg)


def test_contextual_cli(tmp_path, capfd):
    job = example()
    job["responses"]["D"]["claims"]["votes"]["quote"] = "We held the poll yesterday."
    job["source"] = job["source"].replace(
        "Our new poll received twice as many yes votes.", "We held the poll yesterday."
    )
    graph = extract_passage(job["source"], responses={"D": job["responses"]["D"]}).readings["D"]
    path = tmp_path / "argument.json"
    path.write_text(graph.model_dump_json())
    assert main(["literals", str(path), "--contextual", "--argument"]) == 0
    got = Argument.from_json(capfd.readouterr().out)
    assert got.claims["votes"].meaning.period == "yesterday"
    assert graph.claims["votes"].meaning is None
