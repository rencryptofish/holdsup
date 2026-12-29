"""Synthetic examples for the opt-in, quote-grounded English reader."""

import pytest

from holdsup.contextual import suggest_contextual_literals
from holdsup.grounding import check_grounding
from holdsup.literals import suggest_literals
from holdsup.models import Argument, Claim, Proposition, Source


def _argument(quote: str, *, source: str | None = None, **updates: object) -> Argument:
    claim = Claim(proposition=quote, quote=quote).model_copy(update=updates)
    return Argument(
        source=Source(text=source or quote, published_on="2025-12-31"),
        claims={"main": claim},
        thesis="main",
    )


@pytest.mark.parametrize(
    ("quote", "period", "modal"),
    [
        ("Traffic could double next year.", "next year", "could"),
        ("Next week, storms may develop.", "Next week", "may"),
        ("A dispute may soon arise.", None, "may"),
        ("It could snow tomorrow morning.", "tomorrow morning", "could"),
        ("The change could take effect in May 2028.", "May 2028", "could"),
        ("An eclipse may occur this summer.", "this summer", "may"),
        ("There's a chance that rain will return tonight.", "tonight", "a chance"),
        (
            "It\u2019s possible that work will resume by next Friday.",
            "by next Friday",
            "possible",
        ),
        ("It is conceivable that costs will double.", None, "conceivable"),
        ("There is a possibility that it will rain.", None, "a possibility"),
        ("The crowd might disperse later today.", "later today", "might"),
        ("The ferry will leave in two hours.", "in two hours", None),
        ("We will meet the day after tomorrow.", "the day after tomorrow", None),
        (
            "Work could accelerate by the end of this month.",
            "by the end of this month",
            "could",
        ),
        ("We met three weeks ago.", "three weeks ago", None),
        ("We will meet a month from now.", "a month from now", None),
        ("Sales fell over the past quarter.", "over the past quarter", None),
        ("The ice will melt within the next few days.", "within the next few days", None),
        ("We will finish in the next 3 months.", "in the next 3 months", None),
        ("Yesterday the team visited.", "Yesterday", None),
        ("The stream rose last night.", "last night", None),
    ],
)
def test_exact_period_and_modality(quote: str, period: str | None, modal: str | None) -> None:
    argument = _argument(quote)
    before = argument.model_dump()
    report = suggest_contextual_literals(argument)
    suggestion = report.suggestions["main"]
    expected = Proposition(period=period, modality="possible" if modal else None)
    assert suggestion.meaning == expected == report.argument.claims["main"].meaning
    assert {key: cue.text for key, cue in suggestion.cues.items()} == {
        key: text for key, text in {"period": period, "modality": modal}.items() if text
    }
    for cue in suggestion.cues.values():
        assert quote[cue.start : cue.end] == cue.text
    assert not check_grounding(report.argument)["main"].issues
    assert argument.model_dump() == before


def test_extends_existing_suggestions_and_preserves_quote_relative_offsets() -> None:
    quote = "The café will probably seat 48 people next  month."
    source = "Plans were updated.\nPat: " + quote.replace("  ", "\n")
    argument = _argument(quote, source=source, speaker="Pat")
    original = suggest_literals(argument).suggestions["main"]
    result = suggest_contextual_literals(argument).suggestions["main"]
    assert result.meaning == Proposition(
        period="next  month", modality="likely", value=48, unit="people"
    )
    assert result.cues["period"].start == quote.index("next")
    assert result.cues["period"].end == quote.index("month") + len("month")
    assert {k: v for k, v in result.cues.items() if k != "period"} == original.cues


@pytest.mark.parametrize(
    "quote",
    [
        "You may enter tomorrow.",
        "Visitors may leave next week.",
        "She could swim last year.",
        "They could read a map.",
        "They could develop software last year.",
        "Customers may freeze their accounts tomorrow.",
        "May arrived yesterday.",
        "The might of the crowd grew yesterday.",
        "The flood could not recede tomorrow.",
        "The storm won\u2019t end tonight.",
        "It could snow if temperatures fall.",
        "They said it could snow tomorrow.",
        "Could it snow next week?",
        "The wind may rise and fall tomorrow.",
        "A rebound may or may not happen next month.",
        "Costs could probably double next year.",
        "The bridge will close.",
        "New prices took effect in June 2025.",
        "The signal grew stronger yesterday than today.",
        "The team met before yesterday's vote.",
        "The owner cancelled next week's meeting.",
        "She arrived earlier than last week.",
        "The seal broke on February 30, 2025.",
        "It could snow on February 30, 2025.",
        "They are planning for the end of next year.",
        "We will meet two weeks after tomorrow.",
        "A repair costs $45.",
    ],
)
def test_no_new_reading_for_unsupported_or_ambiguous_text(quote: str) -> None:
    argument = _argument(quote)
    assert suggest_contextual_literals(argument) == suggest_literals(argument)


@pytest.mark.parametrize(
    "updates",
    [
        {"meaning": Proposition(subject="storm")},
        {"meaning": Proposition(unresolved=["modality"])},
        {"question": "Is the timing clear?"},
        {"qualifier": "subject to confirmation"},
        {"proposition": "It will snow tomorrow."},
        {"source": "It could snow tomorrow. It could snow tomorrow."},
        {"source": "They wrote \u2018It could snow tomorrow.\u2019"},
        {"source": "It could snow tomorrow. However, the forecast is disputed."},
    ],
)
def test_only_original_unambiguous_whole_statements_are_eligible(
    updates: dict[str, object],
) -> None:
    argument = _argument("It could snow tomorrow.", **updates)
    result = suggest_contextual_literals(argument)
    assert result.argument == argument
    assert not result.suggestions


def test_no_source_or_reconstructed_claim() -> None:
    quote = "It could snow tomorrow."
    argument = Argument(
        thesis="stated",
        claims={
            "stated": Claim(proposition=quote, quote=quote),
            "reconstructed": Claim(proposition=quote, origin="reconstructed"),
        },
    )
    assert not suggest_contextual_literals(argument).suggestions
