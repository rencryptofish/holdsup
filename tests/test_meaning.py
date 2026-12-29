"""Regression cases for the semantic probes in research/holdsup-02-audit.md."""

from copy import deepcopy
from pathlib import Path

import pytest

from holdsup import Argument, bind_review
from holdsup.extraction import ExtractionSet, grade_extractions
from holdsup.grounding import check_grounding, check_passage, check_warrants
from holdsup.identity import compare_claims, compare_identity


def stated(source, reading, quote=None, **fields):
    return Argument.from_extraction(
        {
            "thesis": "t",
            "claims": {"t": dict(quote=quote or source, proposition=reading, **fields)},
        },
        source=source,
    )


@pytest.mark.parametrize(
    ("source", "reading", "field"),
    [
        ("Visits rose by 5%.", "Visits fell by 5%.", "direction"),
        ("Demand hit 10 GW.", "Demand hit 10 MW.", "unit"),
        ("No workers left.", "All workers left.", "quantifier"),
        ("No workers left.", "Workers left.", "quantifier"),
        ("Some workers left.", "Every worker left.", "quantifier"),
        ("Workers did not leave.", "Workers left.", "polarity"),
        ("The series might expand.", "The series might shrink.", "direction"),
        ("We should plant the trees.", "We should remove the trees.", "direction"),
        ("So we should rent them.", "So we should decline to rent them.", "polarity"),
        ("Use moved from 3 to 7.", "Use moved from 7 to 3.", "value"),
        ("Use increased by 5%.", "Use increased by 5 percentage points.", "unit"),
        ("Use exceeds 10 MW.", "Use exceeds 10 mW.", "unit"),
        ("The rate is 5 per hour.", "The rate is 5 per year.", "denominator"),
        ("60% of respondents agreed.", "60% of all residents agreed.", "population"),
        ("At least 8 voted.", "At most 8 voted.", "comparison"),
        ("Alice hired Bob.", "Bob hired Alice.", "subject"),
        ("The vote was on Sunday.", "The vote was on Tuesday.", "period"),
        ("Alex said sales rose.", "Jo said sales rose.", "attribution"),
    ],
)
def test_changed_reading_cannot_bind(source, reading, field):
    argument = stated(source, reading)
    result = check_grounding(argument)["t"]
    assert result.location == "unique"
    assert any(issue.field == field and issue.severity == "conflict" for issue in result.issues)
    with pytest.raises(ValueError, match="grounding"):
        bind_review(argument, {})


@pytest.mark.parametrize(
    ("quote", "reading"),
    [
        ("Some members did not vote.", "Not all members voted."),
        ("Some members didn't vote.", "Not all members voted."),
        ("Not all families are eligible.", "Some families are not eligible."),
        ("Demand hit 10 GW.", "Demand hit 10,000 MW."),
        ("Demand hit 10 gigawatts.", "Demand hit 10 GW."),
        ("Visits rose by 5%.", "Visits increased by 5 percent."),
        ("Sales fell.", "Sales decreased."),
        ("We should plant trees.", "We ought to plant trees."),
        ("The series may expand.", "The series might expand."),
    ],
)
def test_faithful_paraphrases_are_accepted_in_both_directions(quote, reading):
    for original, extracted in [(quote, reading), (reading, quote)]:
        assert not check_passage(original, extracted)
        assert (
            compare_claims(
                {"proposition": original}, {"proposition": extracted}, same_context=True
            ).relation
            == "equivalent"
        )
        bind_review(stated(original, extracted), {})


@pytest.mark.parametrize(
    ("context", "quote", "reading", "field"),
    [
        (
            "The library will open on Sundays only if funding passes.",
            "The library will open on Sundays",
            "The library will open on Sundays.",
            "condition",
        ),
        (
            "If funding passes, the library will open.",
            "the library will open.",
            "The library will open.",
            "condition",
        ),
        (
            "The rumor that sales doubled was false.",
            "sales doubled",
            "Sales doubled.",
            "denial",
        ),
        ("Jules denied that sales doubled.", "sales doubled", "Sales doubled.", "denial"),
        ("The club did not open.", "open.", "The club opened.", "polarity"),
    ],
)
def test_context_outside_exact_quote_matters(context, quote, reading, field):
    text = f"First line. {context} Last line."
    finding = check_grounding(stated(text, reading, quote))["t"]
    assert finding.context == text[finding.context_start : finding.context_end] == context
    assert finding.quote == text[finding.start : finding.end] == quote
    assert any(i.field == field and i.severity == "conflict" for i in finding.issues)
    assert not check_passage(quote, context, context=context)


def test_context_needs_judgment_instead_of_blocking_unrelated_denial():
    findings = check_passage(
        "sales doubled", "Sales doubled.", context="That claim was false, but sales doubled."
    )
    assert findings and all(i.severity == "review" for i in findings)
    text = "Visits rose. But not for members. Another sentence."
    finding = check_grounding(stated(text, "Visits rose.", "Visits rose."))["t"]
    assert finding.context == "Visits rose. But not for members."
    assert not finding.blocked and "context" in {i.field for i in finding.issues}
    with pytest.raises(ValueError, match="context"):
        check_passage("Missing", "Changed", context="Wrong text.")


def test_attribution_and_scope_drift_remain_reviewable():
    pairs = [
        ("Jordan said the team won.", "the team won.", "The team won.", "attribution"),
        ("Some members voted.", "members voted.", "Members voted.", "quantifier"),
        ("Alex may resign.", "resign.", "Alex resigns.", "modality"),
        ("The center opens in 2027.", "The center opens", "The center opens.", "period"),
        (
            "If funded, the team grows.",
            "If funded, the team grows.",
            "If invited, the team grows.",
            "condition",
        ),
    ]
    for source, span, reading, field in pairs:
        issues = check_passage(span, reading, context=source)
        assert any(i.field == field and i.severity == "review" for i in issues)
        assert not any(i.severity == "conflict" for i in issues)


def test_structure_inconsistency_matters_even_with_verbatim_text():
    source = "Demand hit 10 GW on Sunday."
    result = check_grounding(
        stated(source, source, meaning={"unit": "MW", "value": 10, "period": "Monday"})
    )["t"]
    assert {"unit", "period"} <= {i.field for i in result.issues if i.severity == "conflict"}
    assert not check_grounding(stated(source, source, meaning={"unit": "MW", "value": 10_000}))[
        "t"
    ].issues
    unresolved = check_grounding(
        stated(source, source, meaning={"unresolved": ["population"]})
    )["t"]
    assert not unresolved.blocked and unresolved.issues[0].field == "unresolved"


def test_stated_and_reconstructed_warrants_have_separate_checks():
    argument = {
        "source": {"text": "A. B. Demand rose."},
        "thesis": "b",
        "claims": {
            "a": {"proposition": "A.", "quote": "A."},
            "b": {"proposition": "B.", "quote": "B."},
        },
        "steps": {
            "x": {
                "premises": ["a"],
                "conclusion": "b",
                "warrant": "Demand fell.",
                "warrant_origin": "stated",
                "warrant_quote": "Demand rose.",
            },
            "y": {"premises": ["a"], "conclusion": "b", "warrant": "Maybe the bridge holds."},
            "z": {"premises": ["a"], "conclusion": "b"},
        },
    }
    checks = check_warrants(argument)
    assert set(checks) == {"x", "y"}
    assert checks["x"].location == "unique" and checks["x"].blocked
    assert checks["y"].location == "reconstructed" and not checks["y"].blocked


def grading():
    path = Path(__file__).parents[1] / "benchmarks" / "extraction.json"
    dataset = ExtractionSet.from_json(path.read_bytes())
    predictions = {
        k: p.readings["primary"].model_copy(deep=True)
        for k, p in dataset.cases.items()
        if p.split == "held_out"
    }
    return {"dataset": dataset, "predictions": predictions}


def test_three_reversed_theses_preserve_structure_while_losing_meaning():
    query = grading()
    replacements = {
        "schedule": "With those two conditions, the Sunday series may shrink.",
        "canopy": "For these reasons we should remove the trees.",
        "rooms": "So we should decline to rent them.",
    }
    guesses = query["predictions"]
    for name, wording in replacements.items():
        guesses[name].claims["conclusion"].proposition = wording
    result = grade_extractions(query)
    assert result.structure_exact == result.coverage_exact == result.total == 3
    assert result.meaning_exact == result.meaning_unassessed == result.exact == 0
    assert result.meaning_different == 3
    assert all(s.claims["conclusion"].status == "different" for s in result.closest.values())
    assert all(
        not [x for x in s.errors if x.category == "downstream"] for s in result.closest.values()
    )
    for name, argument in guesses.items():
        original = query["dataset"].cases[name].readings["primary"].claims["conclusion"]
        argument.claims["conclusion"].proposition = original.proposition.replace(
            "may", "might"
        ).replace("should", "ought to")
    result = grade_extractions(query)
    assert result.exact == result.meaning_exact == result.structure_exact == 3


def test_unknown_paraphrase_can_be_judged_with_a_revision():
    query = grading()
    guess = query["predictions"]["rooms"]
    guess.claims["conclusion"].proposition = "We should lease the rehearsal rooms."
    first = grade_extractions(query)
    score = first.closest["rooms"].claims["conclusion"]
    assert first.meaning_unassessed == 1 and first.exact == 2
    assert score.status == "unassessed"
    decision = {
        "passage": "rooms",
        "reading": "primary",
        "target": "claim",
        "item": "conclusion",
        "revision": score.revision,
        "reviewer": "Ari",
        "equivalent": True,
        "reason": "Lease and rent refer to the proposed rehearsal-room arrangement.",
    }
    query["decisions"] = [decision]
    judged = grade_extractions(query)
    assert judged.exact == 3
    assert judged.closest["rooms"].claims["conclusion"].comparison.relation == "unassessed"
    decision["equivalent"] = False
    assert grade_extractions(query).meaning_different == 1
    query["decisions"] = [decision, decision]
    with pytest.raises(ValueError, match="duplicate"):
        grade_extractions(query)
    query["decisions"] = [decision]
    guess.claims["conclusion"].proposition = "We should avoid renting any space."
    with pytest.raises(ValueError, match="stale"):
        grade_extractions(query)


def test_warrant_grading_survives_step_renaming_and_detects_changes_or_absence():
    query = grading()
    case = query["dataset"].cases["rooms"]
    step = case.readings["primary"].steps["rent"]
    step.warrant = "The benefit exceeds the cost."
    guess = query["predictions"]["rooms"]
    guess.steps["renamed"] = step.model_copy(deep=True)
    del guess.steps["rent"]
    assert grade_extractions(query).exact == 3
    guess.steps["renamed"].warrant = "The anticipated benefit could justify the fee."
    graded = grade_extractions(query)
    assert graded.meaning_unassessed == 1 and graded.structure_exact == 3
    assert graded.closest["rooms"].warrants["rent"].status == "unassessed"
    guess.steps["renamed"].warrant = "The benefit does not exceed the cost."
    assert grade_extractions(query).meaning_different == 1
    guess.steps["renamed"].warrant = None
    graded = grade_extractions(query)
    assert graded.coverage_exact == 2 and graded.structure_exact == 3
    assert graded.closest["rooms"].warrants["rent"].comparison.method == "missing"


def test_same_quote_different_occurrence_is_a_coverage_change():
    query = grading()
    passage = query["dataset"].cases["schedule"]
    source = passage.source
    quote = passage.readings["primary"].claims["staff"].quote
    source.text = source.text.replace(quote, "A: " + quote) + "\nB: " + quote
    guess = query["predictions"]["schedule"]
    from holdsup.models import Selector

    passage.readings["primary"].claims["staff"].selector = Selector(prefix="A: ")
    guess.claims["staff"].selector = Selector(prefix="B: ")
    result = grade_extractions(query)
    assert result.structure_exact == 3
    assert result.coverage_exact == result.exact == 2
    assert {"anchor", "attribution"} <= result.error_counts.keys()


def test_unsupported_structured_additions_do_not_count_as_exact():
    query = grading()
    guess = query["predictions"]["rooms"]
    guess.claims["survey"].meaning.period = "2024"
    result = grade_extractions(query)
    assert result.structure_exact == result.coverage_exact == 3
    assert result.exact == 2 and result.error_counts["scope"]


def claim(sentence, **fields):
    return {"proposition": sentence, **fields}


def test_identity_never_infers_equivalence_from_partial_labels_or_deictic_wording():
    for left, right in [
        (claim("It will pass."), claim("It will pass.")),
        (claim("Sales rose today."), claim("Sales rose today.")),
        (claim("Demand rose.", meaning={"unresolved": ["period"]}), claim("Demand rose.")),
        (
            claim("Trees provide shade.", meaning={"modality": "asserted"}),
            claim("Trees increase traffic.", meaning={"modality": "asserted"}),
        ),
        (claim("The plan is feasible."), claim("The proposal is realistic.")),
    ]:
        assert compare_claims(left, right).relation == "unassessed"


def test_identity_keeps_an_event_separate_from_its_attribution():
    event = claim("Sales doubled.")
    statement = claim("Sales doubled.", kind="attribution", speaker="Jo")
    assert compare_claims(event, statement).relation == "distinct"
    assert compare_claims(event, claim("Jo said sales doubled.")).relation == "distinct"
    assert compare_claims(statement, dict(statement, speaker="Sam")).relation == "distinct"
    assert (
        compare_claims(dict(event, speaker="Jo"), dict(event, speaker="Sam")).relation
        == "equivalent"
    )
    assert compare_claims(event, claim("Sales did not double.")).relation == "contradiction"
    assert (
        compare_claims(claim("Sales might rise."), claim("Sales might fall.")).relation
        == "distinct"
    )


def measure(sentence, value, relation="equals", unit="GW", **meaning):
    return claim(
        sentence,
        meaning={
            "subject": "peak demand",
            "relation": relation,
            "value": value,
            "unit": unit,
            **meaning,
        },
    )


@pytest.mark.parametrize(
    ("left", "right", "relation"),
    [
        (
            measure("Peak demand hit 1 GW.", 1),
            measure("Peak demand hit 1,000 MW.", "1000.0", unit="MW"),
            "equivalent",
        ),
        (
            measure("Peak demand hit 1 GW.", 1),
            measure("Peak demand hit 1 MW.", 1, unit="MW"),
            "contradiction",
        ),
        (
            measure("Peak demand hit 1 GW.", 1, period="2025"),
            measure("Peak demand hit 2 GW.", 2, period="2026"),
            "distinct",
        ),
        (
            measure("A", {"lower": "1", "upper": "2"}),
            measure("B", {"lower": "2", "upper": "3"}),
            "overlap",
        ),
        (
            measure("A", {"lower": "1", "upper": "2", "upper_inclusive": False}),
            measure("B", {"lower": "2", "upper": "3"}),
            "contradiction",
        ),
        (measure("A", "1", "at least"), measure("B", "1", "less than"), "contradiction"),
        (measure("A", "1", "at least"), measure("B", "1", "at most"), "overlap"),
        (measure("A", "1", polarity="negative"), measure("B", 1), "contradiction"),
        (measure("A", "1", polarity="negative"), measure("B", 2), "overlap"),
    ],
)
def test_identity_uses_precise_bounds_symmetrically(left, right, relation):
    for a, b in [(left, right), (right, left)]:
        assert compare_claims(a, b).relation == relation


def test_identity_pairs_are_bounded_reversible_and_never_merge_evidence():
    query = {
        "documents": {
            "a": {
                "thesis": "x",
                "claims": {
                    "x": claim("We agree."),
                    "y": claim("Visits rose.", depends_on=["log"]),
                },
            },
            "b": {
                "thesis": "x",
                "claims": {"x": claim("We agree."), "z": claim("Visits fell.")},
            },
            "c": {"thesis": "x", "claims": {"x": claim("Visits increased.")}},
        },
        "max_pairs": 1,
    }
    original = deepcopy(query)
    first = compare_identity(query)
    assert (
        not first.complete
        and first.total_pairs == 8
        and len(first.matches) == first.unassessed == 1
    )
    assert query == original
    chosen = first.matches[0]
    reverse = {"left": chosen.pair.right, "right": chosen.pair.left}
    query["pairs"] = [reverse]
    query["decisions"] = [
        dict(
            pair=chosen.pair,
            revision=chosen.revision,
            reviewer="Jo",
            reason="Different speakers.",
            relation="distinct",
        )
    ]
    judged = compare_identity(query)
    assert judged.complete and judged.total_pairs == 1
    assert judged.matches[0].relation == "distinct"
    assert judged.matches[0].comparison.relation == "unassessed"
    assert judged.matches[0].revision == chosen.revision
    query["documents"]["a"]["claims"]["x"]["proposition"] = "We disagree."
    with pytest.raises(ValueError, match="stale"):
        compare_identity(query)
    query["pairs"] = [chosen.pair, reverse]
    with pytest.raises(ValueError, match="duplicate"):
        compare_identity(query)
    query["pairs"] = [{"left": chosen.pair.left, "right": {"document": "b", "claim": "absent"}}]
    with pytest.raises(ValueError, match="unknown"):
        compare_identity(query)


def test_denied_cross_document_link_is_unassessed_even_when_sentences_match():
    docs = {
        "a": stated(
            "The rumor that sales doubled was false.", "Sales doubled.", "sales doubled"
        ),
        "b": stated("Sales doubled.", "Sales doubled."),
    }
    link = compare_identity({"documents": docs}).matches[0]
    assert link.relation == "unassessed"
    assert link.comparison.method == "grounding"
    assert "denial" in link.comparison.differences


def test_cross_document_attribution_uses_inline_speaker():
    docs = {
        name: stated(
            f"{name}: Sales doubled.", "Sales doubled.", "Sales doubled.", kind="attribution"
        )
        for name in ["Ari", "Bo"]
    }
    link = compare_identity({"documents": docs}).matches[0]
    assert link.relation == "distinct" and link.comparison.method == "attribution"


def test_truth_values_and_predicates_are_checked_separately():
    a = claim(
        "The test passed.", meaning={"subject": "test", "relation": "passed", "value": True}
    )
    b = claim(
        "The test failed.", meaning={"subject": "test", "relation": "passed", "value": False}
    )
    assert compare_claims(a, b).relation == "contradiction"
    b["meaning"]["polarity"] = "negative"
    assert compare_claims(a, b).relation == "unassessed"
    x = measure("Output grew.", {"lower": 1, "upper": 2}, "increase")
    y = measure("Output fell.", {"lower": 3, "upper": 4}, "decline")
    assert compare_claims(x, y).relation == "unassessed"


def test_equal_decimals_never_produce_a_numeric_conflict():
    a, b = "Staff numbered 5.", "Staff numbered 5.0."
    assert not check_passage(a, b)
    assert compare_claims(claim(a), claim(b)).relation != "contradiction"


def test_structured_interval_must_include_the_quoted_endpoints():
    source = "Load is 2 to 4 GW."
    reading = stated(
        source,
        source,
        meaning={
            "value": {"lower": 2, "upper": 4, "upper_inclusive": False},
            "unit": "GW",
        },
    )
    assert check_grounding(reading)["t"].blocked
    source = "At least 3 GW."
    reading = stated(source, source, meaning={"relation": "<", "value": 3, "unit": "GW"})
    assert check_grounding(reading)["t"].blocked
    source = "Staff numbered 20."
    reading = stated(source, source, meaning={"value": 30})
    assert check_grounding(reading)["t"].blocked


def test_an_undercut_targets_an_inference_even_if_two_have_identical_premises():
    query = grading()
    gold = query["dataset"].cases["rooms"].readings["primary"]
    step = gold.steps["forecast"]
    step.warrant = "Members will use the rooms they requested."
    gold.steps["price"] = step.model_copy(
        update={"warrant": "A price discount will attract members."}
    )
    guess = gold.model_copy(deep=True)
    query["predictions"]["rooms"] = guess
    guess.steps["discount"] = guess.steps.pop("price")
    assert grade_extractions(query).exact == 3
    guess.objections["sample"].target = "discount"
    result = grade_extractions(query)
    assert result.structure_exact == 2 and result.meaning_exact == 3
    assert result.error_counts["missed_objection"] == 1


def test_adjudication_cannot_erase_an_observed_conflict():
    query = grading()
    guess = query["predictions"]["rooms"]
    guess.claims["conclusion"].proposition = "So we should decline to rent them."
    target = grade_extractions(query).closest["rooms"].claims["conclusion"]
    assert target.status == "different"
    query["decisions"] = [
        {
            "passage": "rooms",
            "reading": "primary",
            "target": "claim",
            "item": "conclusion",
            "reviewer": "Ari",
            "reason": "Rejected override.",
            "revision": target.revision,
            "equivalent": True,
        }
    ]
    with pytest.raises(ValueError, match="unassessed"):
        grade_extractions(query)
