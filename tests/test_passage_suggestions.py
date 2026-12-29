"""A suggestion is reviewable evidence, never an automatic repair."""

import json

import pytest

from holdsup import Argument, Claim, PassageSuggestions, Proposition, suggest_passage_edits
from holdsup.cli import main


def narrative(line, speaker=None, prefix="", **fields):
    return Argument(
        source={"text": prefix + line},
        thesis="t",
        claims={"t": Claim(proposition=line, quote=line, speaker=speaker, **fields)},
    )


@pytest.mark.parametrize(
    ("line", "speaker", "kind", "cue"),
    [
        ("The curator says we lost a crate.", "curator", "reported_speaker", "curator"),
        ("Ana herself warned about the cost.", "Ana", "reported_speaker", "Ana"),
        ("I suspect that the door was unlocked.", None, "conjecture", "I suspect"),
        ("We surmise the cars were empty.", None, "conjecture", "We surmise"),
    ],
)
def test_suggestions_are_grounded_independent_copies(line, speaker, kind, cue):
    graph = narrative(line, speaker, "Café opens at 8:10. ")
    original = graph.model_copy(deep=True)
    result = suggest_passage_edits(graph)
    (edit,) = result.suggestions
    assert edit.kind == kind and edit.claim == "t" and edit.original_speaker == speaker
    assert graph.source.text[edit.start : edit.end] == edit.cue == cue
    c = result.argument.claims["t"]
    assert c.speaker is None and c.quote == c.proposition == line
    if kind == "conjecture":
        assert c.meaning == Proposition(modality="plausible")
    else:
        assert c.meaning is None
    assert suggest_passage_edits(result.argument).suggestions == []
    c.depends_on.append("unshared")
    assert graph == original


@pytest.mark.parametrize(
    ("line", "name", "prefix"),
    [
        ("Ana said the drive was short.", "Ana", "Ben: "),
        ("Ana said the drive was short.", "Ana", "Ben: We disagree.\n"),
        ("Ana said the drive was short.", "Ana", "Ana said the drive was short. "),
        ("Ana said the drive was short.", "Ana", "Because "),
        ("Ana said the drive was short.", "Ben", ""),
        ("She said the drive was short.", "She", ""),
        ("The clerk reports for duty at nine.", "clerk", ""),
        ("Ana said “the drive was short.”", "Ana", ""),
        ("Kai said 'try again' to me.", "Kai", ""),
        ("I suspect the newly appointed treasurer.", None, ""),
        ("I suspect the bank robber from yesterday.", None, ""),
        ("I suspect they may arrive early.", None, ""),
        ("I suspect we won't make the train.", None, ""),
        ("I suspect the manager of fraud.", None, ""),
        ("I suspect the gate is broken.", "Ava", ""),
        ("We surmise the train is early.", None, "Jo: "),
    ],
)
def test_abstain_when_metadata_is_ambiguous(line, name, prefix):
    graph = narrative(line, name, prefix)
    result = suggest_passage_edits(graph)
    assert result.suggestions == [] and result.argument == graph


def test_preserve_labeled_source_qualifiers_meaning_and_existing_paraphrase():
    line = "Ana reports the trains are late."
    graph = narrative(line, "Ana")
    for key, value in [
        ("source", {"text": line, "speaker": "Ada"}),
        ("source", None),
    ]:
        trial = graph.model_copy(update={key: value})
        assert not suggest_passage_edits(trial).suggestions
    for k, v in [
        ("meaning", Proposition(modality="possible")),
        ("qualifier", "today only"),
        ("question", "When?"),
        ("proposition", "Ana says delays affect trains."),
    ]:
        trial = graph.model_copy(deep=True)
        setattr(trial.claims["t"], k, v)
        assert not suggest_passage_edits(trial).suggestions


RULE = "The rental policy requires an indoor site in rain."


def policy(q=RULE, **step):
    premise = "It is raining."
    thesis = "Move the party."
    return Argument(
        source={"text": " ".join([q, premise, thesis])},
        claims={
            "rain": Claim(proposition=premise, quote=premise),
            "move": Claim(proposition=thesis, quote=thesis),
        },
        thesis="move",
        steps={
            "rule1": dict(
                conclusion="move",
                premises=["rain"],
                warrant_origin="stated",
                warrant=q,
                warrant_quote=q,
                **step,
            )
        },
    )


def test_moving_a_rule_requires_opt_in_and_preserves_its_scope():
    graph = policy(layer="repair", available_on="2022-06-02", depends_on=["lease"])
    assert not suggest_passage_edits(graph).suggestions
    result = suggest_passage_edits(graph, include_rules=True)
    (edit,) = result.suggestions
    assert edit.kind == "local_rule" and edit.step == "rule1" and edit.claim == "rule2"
    assert graph.source.text[edit.start : edit.end] == edit.cue == RULE
    assert graph.steps["rule1"].warrant_quote == RULE
    assert "rule2" not in graph.claims
    node = result.argument.claims[edit.claim]
    assert node.layer == "repair" and node.available_on == "2022-06-02"
    assert node.depends_on == ["lease"]
    assert node.proposition == node.quote == RULE
    step = result.argument.steps[edit.step]
    assert step.premises == ["rain", "rule2"]
    assert step.warrant is None and step.warrant_quote is None and step.warrant_selector is None
    assert step.warrant_origin == "reconstructed"
    assert not suggest_passage_edits(result.argument, include_rules=True).suggestions


def test_reuse_an_existing_matching_rule_without_duplicate_inputs():
    graph = policy()
    graph.claims["existing"] = Claim(proposition=RULE, quote=RULE)
    for already_used in [False, True]:
        if already_used:
            graph.steps["rule1"].premises.append("existing")
        result = suggest_passage_edits(graph, include_rules=True)
        assert result.suggestions[0].claim == "existing"
        assert result.argument.steps["rule1"].premises == ["rain", "existing"]
        assert result.argument.claims == graph.claims


def test_no_rule_change_for_cycles_duplicates_unmatched_scope_and_qualified_claims():
    for condition in ["cycle", "duplicate", "scope", "speaker", "partial"]:
        graph = policy()
        claim = Claim(proposition=RULE, quote=RULE)
        graph.claims["existing"] = claim
        if condition == "cycle":
            graph.steps["rule1"].conclusion = "existing"
        if condition == "duplicate":
            graph.claims["again"] = claim
        if condition == "scope":
            claim.available_on = "2029-01-01"
        if condition == "speaker":
            claim.speaker = "Quin"
        if condition == "partial":
            claim.qualifier = "if still active"
        result = suggest_passage_edits(graph, include_rules=True)
        assert result.argument == graph and not result.suggestions


@pytest.mark.parametrize(
    "q, options",
    [
        ("Sound policy should account for local climate.", {}),
        ("A person in wet clothes will shiver.", {}),
        (RULE, {"force": "necessary"}),
        (RULE, {"question": "Has the contract expired?"}),
        (RULE, {"qualifier": "Mostly"}),
    ],
)
def test_no_changes_to_general_principles_and_modified_steps(q, options):
    graph = policy(q, **options)
    assert not suggest_passage_edits(graph, include_rules=True).suggestions


def test_suggestions_cli_and_schema(tmp_path, capsys):
    target = tmp_path / "input.json"
    graph = policy()
    target.write_text(graph.model_dump_json())
    assert main(["schema", "passage-suggestions"]) == 0
    assert json.loads(capsys.readouterr().out)["additionalProperties"] is False
    for extra in [[], ["--include-rules"]]:
        assert main(["suggest-passage", str(target), *extra]) == 0
        result = PassageSuggestions.from_json(capsys.readouterr().out)
        assert result == suggest_passage_edits(graph, include_rules=bool(extra))
        assert Argument.from_json(target.read_bytes()) == graph


@pytest.mark.parametrize(
    "line",
    [
        "I suspect that man in the blue coat.",
        "I suspect the former chief financial officer at city hall.",
    ],
)
def test_suspecting_a_person_is_not_a_confidence_degree(line):
    assert not suggest_passage_edits(narrative(line)).suggestions


def test_cannot_require_the_same_policy_twice_under_whitespace_variations():
    graph = policy(RULE.replace("rental policy", "rental  policy"))
    graph.claims["existing"] = Claim(proposition=RULE, quote=RULE)
    graph.steps["rule1"].premises.append("existing")
    result = suggest_passage_edits(graph, include_rules=True)
    assert not result.suggestions
    assert result.argument == graph
