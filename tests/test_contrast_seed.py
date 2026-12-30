"""A complete dependencies reading as a hidden starting point for alternative structures."""

import json

import pytest

from holdsup import (
    Argument,
    ClaimInventory,
    ContrastExtraction,
    extract_contrasts,
    extract_passage,
)

SOURCE = {"text": "Rain is likely. The hall is open. Hold the event inside."}
DRAFT = {
    "thesis": "hidden_target",
    "claims": {
        "hidden_target": {"quote": "Hold the event inside."},
        "unused": {"quote": "The hall is open."},
        "weather": {"quote": "Rain is likely."},
        "bridge": {"origin": "reconstructed", "proposition": "A hidden bridge."},
    },
    "steps": {
        "secret_route": {"premises": ["weather", "bridge"], "conclusion": "hidden_target"}
    },
}
CERTAINTY = {"modalities": {"weather": {"cue": "likely", "modality": "likely"}}}
REQUEST = {"source": SOURCE, "strategy": "dependencies"}
RESPONSES = {"D": DRAFT, "M": CERTAINTY}


def rival(revision):
    return {
        "revision": revision,
        "thesis": "c3",
        "steps": {"move": {"premises": ["c1", "c2"], "conclusion": "c3"}},
    }


def test_dependency_draft_and_certainty_are_existing_reader_prompts():
    for replies in ({}, {"D": DRAFT}, RESPONSES):
        comparison = extract_contrasts({**REQUEST, "responses": replies})
        old = extract_passage(SOURCE, strategy="dependencies", reviews=["M"], responses=replies)
        if old.pending:
            assert comparison.pending == old.pending
        assert comparison.calls == old.calls
        assert comparison.baseline == (old.readings["M"] or old.readings["D"])
        assert comparison.status == "pending"
        with pytest.raises(ValueError, match="not ready"):
            comparison.panel()


def test_independent_readers_never_see_seed_structure_or_implicit_premise():
    run = extract_contrasts({**REQUEST, "responses": RESPONSES})
    assert set(run.pending) == {"reading_2", "reading_3"}
    for prompt in run.pending.values():
        for private in ("bridge.", "secret_route", "hidden_target", "weather", "unused"):
            assert private not in prompt
        payload = json.loads(prompt.rsplit("\n\n", 1)[1])
        assert payload["revision"] == run.revision
        assert list(payload["claims"]) == ["c1", "c2", "c3"]
        assert payload["claims"]["c1"]["quote"] == "Rain is likely."
        assert payload["claims"]["c1"]["meaning"] == {"modality": "likely"}
        assert payload["claims"]["c3"]["quote"] == "Hold the event inside."
    complete = extract_contrasts(
        {**REQUEST, "responses": {**RESPONSES, **{k: rival(run.revision) for k in run.pending}}}
    )
    result = ContrastExtraction.from_json(complete.model_dump_json())
    assert result.status == "ready"
    panel = result.panel()
    assert panel.readings["reading_1"] == run.baseline
    assert panel.readings["reading_2"].thesis == "c3"
    assert len(panel.readings) == 3
    result.baseline.claims["weather"].proposition = "Edited"
    with pytest.raises(ValueError, match="baseline"):
        result.panel()


def test_callbacks_are_separate_and_a_count_of_two_includes_the_baseline():
    base_prompts = []

    def base(prompt):
        base_prompts.append(prompt)
        return json.dumps(DRAFT if len(base_prompts) == 1 else CERTAINTY)

    def other(prompt):
        body = json.loads(prompt.rsplit("\n\n", 1)[1])
        return json.dumps(rival(body["revision"]))

    run = extract_contrasts({**REQUEST, "count": 2}, other, inventory_reader=base)
    assert len(base_prompts) == 2
    assert [call.task for call in run.calls] == ["D", "M", "reading_2"]
    assert list(run.panel().readings) == ["reading_1", "reading_2"]


def test_duplicate_occurrence_in_baseline_is_reported_without_calling_other_readers():
    draft = {**DRAFT, "claims": {**DRAFT["claims"], "again": DRAFT["claims"]["weather"]}}
    run = extract_contrasts({**REQUEST, "responses": {"D": draft, "M": {}}})
    assert run.status == "invalid" and not run.pending and run.anchor_error
    assert "same occurrence" in run.anchor_error
    assert run.baseline is not None
    assert run.inventory is None


def test_seed_refuses_hidden_override_or_unusable_certainty_reply():
    run = extract_contrasts({**REQUEST, "responses": RESPONSES})
    with pytest.raises(ValueError, match="own inventory"):
        extract_contrasts({**REQUEST, "inventory": run.inventory})
    with pytest.raises(ValueError, match="source"):
        ClaimInventory.from_argument(
            Argument.model_validate({"thesis": "a", "claims": {"a": {"proposition": "A"}}})
        )
    bad = extract_contrasts({**REQUEST, "responses": {"D": DRAFT, "M": {"thesis": "fake"}}})
    assert bad.status == "invalid" and not bad.pending
    assert bad.baseline is not None and bad.proposals == {}
