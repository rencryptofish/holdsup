"""Synthetic passages for the opt-in literal reader."""

import pytest

from holdsup.grounding import check_grounding
from holdsup.literals import LiteralReport, suggest_literals
from holdsup.models import Argument, Claim, Proposition, Selector, Source, Step


def _argument(quote: str, *, source: str | None = None) -> Argument:
    return Argument(
        thesis="c",
        source=Source(text=source or quote),
        claims={"c": Claim(proposition=quote, quote=quote)},
    )


def test_report_is_sparse_traceable_and_idempotent() -> None:
    first = "In May 2028, café patrons probably ordered 1,234 drinks."
    second = "The menu changed."
    argument = Argument(
        source=Source(text=first + " " + second),
        thesis="b",
        claims={
            "a": Claim(proposition=first, quote=first),
            "b": Claim(proposition=second, quote=second),
        },
        steps={"s": Step(premises=["a"], conclusion="b")},
    )
    before = argument.model_dump()
    report = suggest_literals(argument)
    assert set(report.suggestions) == {"a"}
    suggestion = report.suggestions["a"]
    assert suggestion.meaning == Proposition(
        period="May 2028", modality="likely", value=1234, unit="drinks"
    )
    assert report.argument.claims["a"].meaning == suggestion.meaning
    assert report.argument.claims["b"] == argument.claims["b"]
    assert {key: cue.text for key, cue in suggestion.cues.items()} == {
        "period": "May 2028",
        "modality": "probably",
        "value": "1,234",
        "unit": "drinks",
    }
    for cue in suggestion.cues.values():
        assert first[cue.start : cue.end] == cue.text
    assert argument.model_dump() == before
    assert not check_grounding(report.argument)["a"].issues
    assert LiteralReport.from_json(report.model_dump_json()) == report
    assert suggest_literals(report.argument).suggestions == {}
    report.argument.steps["s"].premises.append("extra")
    assert argument.model_dump() == before


@pytest.mark.parametrize(
    ("quote", "modality"),
    [
        ("Public enthusiasm might fade.", "possible"),
        ("The delay may cause confusion.", "possible"),
        ("The outcome could be accidental.", "possible"),
        ("Perhaps the reserve will last.", "possible"),
        ("It is plausible that wind caused the damage.", "plausible"),
        ("The result is likely to stand.", "likely"),
        ("Debate will probably continue.", "likely"),
        ("The rule will certainly expire.", "certain"),
    ],
)
def test_explicit_epistemic_reading(quote: str, modality: str) -> None:
    suggestion = suggest_literals(_argument(quote)).suggestions["c"]
    assert suggestion.meaning.model_dump(exclude_none=True, exclude_defaults=True) == {
        "modality": modality
    }
    assert set(suggestion.cues) == {"modality"}


@pytest.mark.parametrize(
    ("quote", "period"),
    [
        ("The competition began in 1996.", "1996"),
        ("During Q2 2031, the archive reopened.", "Q2 2031"),
        ("In May 2027, it reopened.", "May 2027"),
        ("The team met on 2028-02-29.", "2028-02-29"),
        ("On 29 February 2028, it reopened.", "29 February 2028"),
        ("The team met on May 12, 2029.", "May 12, 2029"),
    ],
)
def test_single_calendar_period(quote: str, period: str) -> None:
    suggestion = suggest_literals(_argument(quote)).suggestions["c"]
    assert suggestion.meaning == Proposition(period=period)
    assert suggestion.cues["period"].text == period


@pytest.mark.parametrize(
    ("quote", "value", "unit"),
    [
        ("The bar measures 0.2500 m.", "0.2500", "m"),
        ("The device consumes 8mW.", 8, "mW"),
        ("Visitors occupied 23% of seats.", 23, "%"),
        ("The margin was 2.5 percentage points.", "2.5", "percentage points"),
        ("The class includes 12 children.", 12, "children"),
        ("The trip lasted 4.50 days.", "4.50", "days"),
        ("The library lent 0 books.", 0, "books"),
        ("The total cost was £1,320.60.", "1320.60", "£"),
    ],
)
def test_single_exact_amount(quote: str, value: str | int, unit: str) -> None:
    suggestion = suggest_literals(_argument(quote)).suggestions["c"]
    assert suggestion.meaning == Proposition(value=value, unit=unit)
    assert suggestion.cues["unit"].text == unit


@pytest.mark.parametrize(
    "quote",
    [
        "If repairs start, 14 rooms will reopen.",
        "The price was not £15.",
        "The box held no more than 8 pens.",
        "The bus carried at least 43 people.",
        "The share was approximately 24%.",
        "The share was > 24%.",
        "The share fell by 12%.",
        "The return was - 4%.",
        "The trip was 3 minutes faster.",
        "The beam was 7 cm shorter.",
        "The room holds 3 to 7 desks.",
        "The room holds 3\u20137 desks.",
        "The walk took 2 hours 10 minutes.",
        "The figures cover 3.6 million people.",
        "The river flows at 3 m/s.",
        "Chapter 3 covers the proposal.",
        "Model 4 includes warranty protection.",
        "Barely 17% volunteered.",
        "They bought 6 tickets each.",
        "They bought 3 new bikes.",
        "We inspected 7.",
        "The margin was .5%.",
        "The target is due by 2029.",
        "They worked in 2026\u20132027.",
        "The bridge closed in 2020 and 2021.",
        "The team met on 2027-02-29.",
        "The team met on April 31, 2028.",
        "May chairs the group.",
        "Visitors may leave early.",
        "They could swim.",
        "You must vote.",
        "A certain result surprised us.",
        "It is less likely to rain.",
        "The route might possibly close.",
        "The mayor says the city probably won.",
        "Does the box weigh 6 kg?",
    ],
)
def test_ambiguous_or_unsupported(quote: str) -> None:
    assert not suggest_literals(_argument(quote)).suggestions


@pytest.mark.parametrize(
    "source",
    [
        "12 people attended. 12 people attended.",
        "Approximately 12 people attended.",
        "12 people attended. However, this figure is disputed.",
        "If it rained, 12 people attended.",
    ],
)
def test_uncertain_grounding_and_incomplete_quotes(source: str) -> None:
    assert not suggest_literals(_argument("12 people attended.", source=source)).suggestions


def test_keep_offsets_relative_to_selected_quote() -> None:
    quote = "The   box weighs 6 kg"
    source = "Lee: The box weighs 6 kg. Rin: The box weighs 6 kg."
    argument = Argument(
        source=Source(text=source),
        thesis="c",
        claims={
            "c": Claim(
                proposition="The box weighs 6 kg.",
                quote=quote,
                selector=Selector(prefix="Rin: "),
                speaker="Rin",
            )
        },
    )
    cue = suggest_literals(argument).suggestions["c"].cues["value"]
    assert cue.start == quote.index("6")
    assert cue.text == quote[cue.start : cue.end] == "6"


def test_leave_authored_readings_and_ungrounded_text_alone() -> None:
    quote = "The parcel weighs 6 kg."
    claim = Claim(proposition=quote, quote=quote)
    claims = {
        "supplied": claim.model_copy(update={"meaning": Proposition(subject="parcel")}),
        "unresolved": claim.model_copy(update={"meaning": Proposition(unresolved=["unit"])}),
        "question": claim.model_copy(update={"question": "Is that a net weight?"}),
        "qualified": claim.model_copy(update={"qualifier": "estimate"}),
        "paraphrase": claim.model_copy(update={"proposition": "The parcel weighs 6000 g."}),
        "reconstructed": Claim(proposition=quote, origin="reconstructed"),
    }
    argument = Argument(source=Source(text=quote), thesis="supplied", claims=claims)
    report = suggest_literals(argument)
    assert not report.suggestions
    assert report.argument == argument
    assert not suggest_literals(Argument(thesis="x", claims={"x": claim})).suggestions
