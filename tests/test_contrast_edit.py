"""Local edits require the same full reading from two independently prompted readers."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from holdsup import Argument, ContrastInput, RoleEditInput, RoleEditResult, edit_roles
from holdsup.cli import main
from holdsup.reader import Completion
from holdsup.relations import parse_relations

UNITS = {
    "1": "Extend library hours.",
    "2": "Extra staff cost money.",
    "3": "A donor covers those wages.",
    "4": "Students need evening study space.",
}
DRAFT = "1 2!1 3>1 4>1"
REVISION = "1 2!1 3~2 4>1"


def answer(*moves: str, cue: str = "implicit") -> dict[str, Any]:
    return {"moves": list(moves), "cue": cue}


def replay(draft: str = DRAFT, **responses: Any) -> RoleEditResult:
    return edit_roles(RoleEditInput(units=UNITS, draft=draft, responses=responses))


def test_pending_or_changed_responses_cannot_export_a_revision() -> None:
    partial = replay(propose=answer("3~2"))
    partial.selected = REVISION
    with pytest.raises(ValueError, match="retain the draft"):
        RoleEditResult.from_json(partial.model_dump_json()).argument()
    partial.status, partial.pending = "revised", {}
    with pytest.raises(ValueError, match="does not replay"):
        partial.argument()
    result = replay(**dict.fromkeys(("propose", "first", "second"), answer("3~2")))
    assert result.status == "revised"
    result.calls[-1].completion = Completion(text=json.dumps(answer("3>1")))
    with pytest.raises(ValueError, match="does not replay"):
        result.argument()


def test_blind_prompts_and_intact_alternatives() -> None:
    prompts: list[str] = []

    def critic(prompt: str) -> str:
        prompts.append(prompt)
        return json.dumps(answer("3~2", cue="A donor"))

    def review(prompt: str) -> Completion:
        prompts.append(prompt)
        return Completion(text=json.dumps(answer("3~2", cue="wages")), input_tokens=20)

    result = edit_roles(dict(units=UNITS, draft=DRAFT), critic, first=review, second=review)
    assert result.status == "revised"
    assert result.selected == result.proposed == REVISION
    assert result.focus == [3]
    assert [c.task for c in result.calls] == ["propose", "first", "second"]
    assert [c.cue for c in result.calls] == ["A donor", "wages", "wages"]
    assert all(c.reading == REVISION for c in result.calls)
    assert len(set(prompts)) == 3 and DRAFT in prompts[0]
    for prompt in prompts[1:]:
        assert "3>1" not in prompt and "3~2" not in prompt and "draft" not in prompt
        assert json.loads(prompt.split("\n\n")[-1]) == {"units": UNITS, "focus": [3]}
    panel = RoleEditResult.from_json(result.model_dump_json()).panel()
    assert panel.readings["draft"] == parse_relations(UNITS, DRAFT).argument(UNITS)
    assert panel.readings["proposed"] == result.argument()
    assert result.argument().objections["objection_3"].target == "move_2"


def test_replay_phases_and_prompt_binding() -> None:
    initial = replay()
    assert initial.status == "pending" and set(initial.pending) == {"propose"}
    assert not initial.calls and initial.selected == DRAFT
    proposed = replay(propose=answer("3~2"))
    assert set(proposed.pending) == {"first", "second"}
    assert proposed.status == "pending" and proposed.selected == DRAFT
    assert proposed.panel().readings["draft"] == proposed.argument()
    envelope = {
        "prompt_sha256": hashlib.sha256(proposed.pending["first"].encode()).hexdigest(),
        "response": answer("3~2"),
    }
    partial = replay(propose=answer("3~2"), first=envelope)
    assert partial.status == "pending" and partial.pending == {
        "second": proposed.pending["second"]
    }
    assert partial.selected == DRAFT
    stale = replay(propose=answer("3~2"), first=envelope, second=envelope)
    assert stale.status == "invalid" and stale.selected == DRAFT
    assert stale.calls[-1].error == "response is for a different prompt"
    confirmed = replay(propose=answer("3~2"), first=envelope, second=answer("3~2"))
    assert confirmed.selected == REVISION


@pytest.mark.parametrize(
    ("draft", "propose", "confirm", "expected"),
    [
        (DRAFT, ["3!2"], ["3!2"], "1 2!1 3!2 4>1"),
        (DRAFT, ["3>4"], ["3>4"], "1 2!1 3>4 4>1"),
        ("1 2+3>1 4>1", ["3+2!4"], ["2+3!4"], "1 2+3!4 4>1"),
        ("1 2+3>1 4>1", ["2>1", "3>4"], ["3>4", "2>1"], "1 2>1 3>4 4>1"),
        ("1 2>1 3>4 4>1", ["2+3>4"], ["3+2>4"], "1 2+3>4 4>1"),
        ("1 2+3>1 4>1", ["4~3"], ["4~2"], "1 2+3>1 4~2"),
    ],
)
def test_agreement_uses_parsed_moves(
    draft: str, propose: list[str], confirm: list[str], expected: str
) -> None:
    result = replay(
        draft, propose=answer(*propose), first=answer(*confirm), second=answer(*confirm)
    )
    assert result.status == "revised"
    assert result.selected == result.proposed == expected
    if len(propose) == 2 or "+" in propose[0]:
        assert result.focus == [2, 3]


@pytest.mark.parametrize(
    ("draft", "moves"),
    [
        (DRAFT, ["1>2"]),  # Cannot move the thesis.
        (DRAFT, ["3~1"]),
        (DRAFT, ["3>9"]),
        (DRAFT, ["3>3"]),
        (DRAFT, ["3>2", "4>2"]),
        (DRAFT, ["3>2 4>2"]),
        (DRAFT, ["3>2", "3>1"]),
        (DRAFT, ["2+3>1"]),  # Only supports may merge.
        ("1 2>3 3>1 4>1", ["3!2"]),  # Cycle.
        ("1 2+3>1 4>1", ["3!4"]),  # Incomplete source group.
        ("1 2+3>1 4>1", ["2>3", "3>1"]),  # Chain, not independent reasons.
        ("1 2+3>1 4>1", ["2!1", "3>1"]),
        ("1 2+3+4>1", ["2+3>1", "4>1"]),
        ("1 2+3>1 4~3", ["2>1", "3>1"]),  # Same 4~2 shorthand, different target.
        ("1 2>1 3>1 4~2", ["2+3>1"]),
    ],
)
def test_illegal_or_nonlocal_proposals(draft: str, moves: list[str]) -> None:
    result = replay(draft, propose=answer(*moves))
    assert result.status == "invalid" and result.selected == draft
    assert result.proposed is None and not result.focus and not result.pending
    assert result.calls[0].error


def test_no_change_skips_review_and_rejects_unused_answers() -> None:
    for proposal in (answer(), answer("3>1")):
        result = replay(propose=proposal)
        assert result.status == "unchanged" and result.selected == DRAFT
        assert result.proposed is None and not result.pending
        with pytest.raises(ValueError, match="no distinct proposal"):
            result.panel()
        with pytest.raises(ValueError, match="unexpected responses"):
            replay(propose=proposal, first=answer("3>1"))
    with pytest.raises(ValueError, match="unexpected responses"):
        replay(propose=answer("3~2"), misspelled=answer())
    with pytest.raises(ValueError, match="every non-thesis"):
        replay("1 2>1")


@pytest.mark.parametrize("vote", [answer(), answer("3!2"), answer("3>1")])
def test_disagreement_or_abstention_keeps_exact_draft(vote: dict[str, Any]) -> None:
    draft = "1  4>1 3>1 2!1"
    result = replay(draft, propose=answer("3~2"), first=vote, second=answer("3~2"))
    assert result.status == "unconfirmed" and result.proposed == REVISION
    assert result.selected == result.draft == draft
    assert result.argument() == result.panel().readings["draft"]


@pytest.mark.parametrize(
    "invalid",
    [
        answer("4>2"),  # Out of focus.
        answer("3~2", cue="invented quote"),
        {"moves": ["3~2"], "cue": "implicit", "thesis": 2},
        '{"moves":[],"moves":["3~2"],"cue":"implicit"}',
        "bad JSON",
    ],
)
def test_invalid_review_cannot_confirm(invalid: Any) -> None:
    result = replay(propose=answer("3~2"), first=invalid, second=answer("3~2"))
    assert result.status == "invalid" and result.selected == DRAFT
    assert result.calls[1].error and result.calls[2].reading == REVISION


def test_provider_failure_is_isolated_and_other_review_still_runs() -> None:
    def reader(prompt: str) -> str:
        return json.dumps(answer("3~2"))

    def failing(prompt: str) -> str:
        raise OSError("secret provider details")

    result = edit_roles(dict(units=UNITS, draft=DRAFT), reader, first=failing)
    assert result.status == "invalid" and result.selected == DRAFT
    assert result.calls[1].error == "OSError" and result.calls[2].reading == REVISION
    assert "secret" not in result.model_dump_json()


def test_offline_cli(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "edit.json"
    command = ["edit-roles", str(path)]
    request = RoleEditInput(units=UNITS, draft=DRAFT)
    path.write_text(request.model_dump_json())
    assert main([*command, "--prompts"]) == 0
    assert json.loads(capfd.readouterr().out) == edit_roles(request).pending
    assert main([*command, "--panel"]) == 2
    assert "no distinct proposal" in capfd.readouterr().err
    for task in ("propose", "first", "second"):
        request.responses[task] = answer("3~2")
    path.write_text(request.model_dump_json())
    assert main(command) == 0
    result = RoleEditResult.from_json(capfd.readouterr().out)
    assert result.status == "revised" and result.selected == REVISION
    assert main([*command, "--panel"]) == 0
    assert ContrastInput.from_json(capfd.readouterr().out) == result.panel()
    assert main([*command, "--argument"]) == 0
    assert Argument.from_json(capfd.readouterr().out) == result.argument()
    for schema in ("role-edit", "role-edit-input", "role-edit-result"):
        assert main(["schema", schema]) == 0
        assert json.loads(capfd.readouterr().out)["title"].startswith("RoleEdit")
