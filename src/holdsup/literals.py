"""Suggest a few directly quoted English meaning fields for human inspection."""

from __future__ import annotations

import re
from datetime import date

from ._meaning import CONDITION, NEGATION, REPORT, scale
from .grounding import Grounding, check_grounding, check_passage
from .models import Argument, Claim, Modality, Model, Proposition, Text


class LiteralCue(Model):
    """An exact slice of claim.quote, with zero-based, end-exclusive character offsets."""

    text: Text
    start: int
    end: int


class LiteralSuggestion(Model):
    meaning: Proposition
    cues: dict[str, LiteralCue]


class LiteralReport(Model):
    argument: Argument
    suggestions: dict[str, LiteralSuggestion]


def _cue(text: str, match: re.Match[str], group: str = "cue") -> LiteralCue:
    start, end = match.span(group)
    return LiteralCue(text=text[start:end], start=start, end=end)


def _sentence(text: str) -> str:
    return " ".join(text.split()).removesuffix(".")


def _verbatim(claim: Claim, grounding: Grounding) -> bool:
    if (
        claim.origin != "stated"
        or claim.meaning
        or claim.qualifier
        or claim.question
        or not claim.quote
        or grounding.location != "unique"
        or grounding.issues
        or not grounding.context
    ):
        return False
    # Require the whole sentence. A clean grounding check alone can't rule out
    # a clipped comparison, quantity modifier, or embedded hypothetical.
    context = _sentence(grounding.context)
    if claim.speaker and claim.speaker == grounding.source_speaker:
        context = context.removeprefix(f"{claim.speaker}: ")
    return context == _sentence(claim.quote) == _sentence(claim.proposition)


_COMPLEX = re.compile(
    r"""[?!;:"“”]|\.\s+\S|\b(?:unless|whether|assuming|suppose|supposing|without|when|"""
    r"otherwise|would|should|must|can|ought|no|none|neither|nor|false|denied|disputed|"
    r"but|although|whereas|however|or|and)\b",
    re.I,
)

_MONTHS = (
    "January February March April May June July August September October November December"
)
_MONTH = _MONTHS.replace(" ", "|")
_YEAR = r"[12][0-9]{3}"
_PERIOD = re.compile(
    rf"\b(?:(?:in|during|throughout)\s+(?P<period>(?:(?:{_MONTH}|Q[1-4])\s+)?{_YEAR})"
    rf"|on\s+(?P<day>{_YEAR}-[0-9]{{2}}-[0-9]{{2}}|"
    rf"(?:{_MONTH})\s+[0-9]{{1,2}},?\s+{_YEAR}|[0-9]{{1,2}}\s+(?:{_MONTH})\s+{_YEAR}))"
    r"(?=\s*(?:[.,](?=\s|$)|$)|\s+(?:the|a|an|we|they|it|he|she|there)\b)",
    re.I,
)
_OTHER_DATE = re.compile(rf"\b(?:(?:18|19|20|21)[0-9]{{2}}|Q[1-4]|{_MONTH})\b")


def _valid_day(day: str) -> bool:
    try:
        if "-" in day:
            date.fromisoformat(day)
        else:
            first, second, year = day.replace(",", "").split()
            month, number = (second, first) if first.isdigit() else (first, second)
            date(int(year), _MONTHS.split().index(month.title()) + 1, int(number))
    except ValueError:
        return False
    return True


_MODALITIES: dict[str, Modality] = {
    "might": "possible",
    "may": "possible",
    "could": "possible",
    "perhaps": "possible",
    "maybe": "possible",
    "possible": "possible",
    "possibly": "possible",
    "plausible": "plausible",
    "plausibly": "plausible",
    "likely": "likely",
    "probable": "likely",
    "probably": "likely",
    "certain": "certain",
    "certainly": "certain",
    "definitely": "certain",
}
_MODAL = re.compile(r"\b(?P<cue>" + "|".join(_MODALITIES) + r")\b", re.I)


def _epistemic(text: str, match: re.Match[str]) -> bool:
    before = text[: match.start()].lower().rstrip()
    after = text[match.end() :].lower().strip().removesuffix(".")
    word = match[0].lower()
    if re.search(r"\b(?:less|more|as|equally|least|how|quite|barely|almost|nearly)$", before):
        return False
    if word in {"may", "might", "could"}:
        # Exclude a calendar name, a noun, and ambiguous permission or ability.
        if not before or match[0] != word or re.search(r"\b(?:a|the|of|in|you|i|we)$", before):
            return False
        if word == "might":
            return bool(re.match(r"(?!of\b)[a-z]", after))
        return bool(
            re.match(
                r"(?:be|have|become|remain|change|happen|occur|cause|lead|result|rise|fall|"
                r"grow|increase|decrease|decline|drop|improve|worsen|fail|succeed)\b",
                after,
            )
        )
    if word == "likely" and re.search(r"\b(?:will|has|have|had)$", before):
        return True
    if word in {"likely", "possible", "probable", "plausible", "certain"}:
        return bool(
            re.search(r"\b(?:is|are|was|were|seems?|appears?|looks?|be|remains?)$", before)
            and (not after or re.match(r"(?:that|to)\b", after))
        )
    return bool(after or before)


_QUALIFIED_AMOUNT = re.compile(
    r"[<>=≤≥≈~±+\u2212/\u00d7]|\b(?:about|around|approximately|roughly|estimated?|nearly|almost|"
    r"some|several|close|only|just|barely|circa|least|most|minimum|maximum|up\s+to|"
    r"as\s+(?:many|much|few|little)\s+as|between|over|under|above|below|beyond|"
    r"greater|higher|lower|fewer|less|more|than|exceed\w*|surpass\w*|per|each|times|"
    r"from|rose|fell|grew|dropped|increas\w*|decreas\w*|declin\w*|chang\w*|"
    r"(?:hundred|thousand|million|billion|trillion|dozen)s?)\b",
    re.I,
)
_AMOUNT = re.compile(
    r"(?<!\S)(?P<currency>[$£€])?"
    r"(?P<value>(?:[1-9][0-9]{0,2}(?:,[0-9]{3}){1,20}|0|[1-9][0-9]{0,63})(?:\.[0-9]{1,64})?)"
    r"(?(currency)|\s*(?P<unit>%|°[CF]|(?i:percentage points?)|[a-zA-Z]+(?:-hours?)?))"
    r"(?=$|[\s,.])"
)
_COUNT = re.compile(r"people|children|women|men|feet|[a-z]{2,}(?<![sui])s")
_NAMED_UNIT = re.compile(
    r"(?:dollar|euro|pound|ounce|mile|yard|litre|liter|second|day|week|month|year)s?", re.I
)
_LABEL = re.compile(
    r"\b(?:number|chapter|section|article|page|figure|table|part|version|model|group|"
    r"option|plan|case|level|grade|class|phase|stage|round|item|line|question)\s+$",
    re.I,
)


def _quantity(text: str, cues: dict[str, LiteralCue]) -> int | str | None:
    if _QUALIFIED_AMOUNT.search(text):
        return None
    match = _AMOUNT.search(text)
    if (
        not match
        or re.search(r"\d", text[: match.start()] + text[match.end() :])
        or re.search(r"[-\u2013\u2014]\s*$", text[: match.start()])
        or _LABEL.search(text[: match.start()])
    ):
        return None
    value = match["value"].replace(",", "")
    unit = match["unit"] or match["currency"]
    tail = text[match.end() :].strip().lower()
    if re.match(r"(?:a|an|to|through|plus|apart|out\s+of|[a-z]+er)\b", tail):
        return None
    measured = match["currency"] or scale(unit) or unit in {"°C", "°F", "L", "mL"}
    # Unknown units must look like simple, separate plural count nouns.
    if (
        not measured
        and not _NAMED_UNIT.fullmatch(unit)
        and (
            "." in value
            or match.start("unit") == match.end("value")
            or not _COUNT.fullmatch(unit)
            or unit in {"has", "was", "its", "his", "thus", "this", "versus"}
        )
    ):
        return None
    cues["value"] = _cue(text, match, "value")
    cues["unit"] = _cue(text, match, "currency" if match["currency"] else "unit")
    return value if "." in value else int(value)


def _read(text: str) -> LiteralSuggestion | None:
    if any(pattern.search(text) for pattern in (CONDITION, NEGATION, REPORT, _COMPLEX)):
        return None

    cues: dict[str, LiteralCue] = {}
    period = _PERIOD.search(text)
    if period:
        if period["day"] and not _valid_day(period["day"]):
            return None
        cues["period"] = _cue(text, period, "day" if period["day"] else "period")
        # Mask dates without moving other cues. Neither May nor a year is a
        # modal verb or a measured quantity here.
        text = text[: period.start()] + " " * len(period[0]) + text[period.end() :]
    if _OTHER_DATE.search(text):
        return None

    modality = None
    modal = _MODAL.search(text)
    if modal:
        if _MODAL.search(text, modal.end()) or not _epistemic(text, modal):
            return None
        cues["modality"] = _cue(text, modal)
        modality = _MODALITIES[modal[0].lower()]
    value = _quantity(text, cues)
    if not cues:
        return None
    meaning = Proposition(
        period=cues["period"].text if period else None,
        modality=modality,
        value=value,
        unit=cues["unit"].text if value is not None else None,
    )
    return LiteralSuggestion(meaning=meaning, cues=cues)


def suggest_literals(argument: Argument) -> LiteralReport:
    """Return a copy with sparse suggestions and their quote-relative evidence.

    Only uniquely grounded, verbatim statements are eligible. Existing readings,
    unresolved fields, qualifications and questions are left to their authors.
    No scope, truth, credibility or inferential judgment is supplied.
    """
    result = argument.model_copy(deep=True)
    suggestions: dict[str, LiteralSuggestion] = {}
    for key, grounding in check_grounding(argument).items():
        claim = result.claims[key]
        if not claim.quote or not _verbatim(claim, grounding):
            continue
        suggestion = _read(claim.quote)
        if suggestion:
            candidate = claim.model_copy(update={"meaning": suggestion.meaning})
            if not check_passage(claim.quote, candidate, context=grounding.context):
                result.claims[key] = candidate
                suggestions[key] = suggestion
    return LiteralReport(argument=result, suggestions=suggestions)
