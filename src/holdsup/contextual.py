"""Optional literal suggestions for relative times and tentative events."""

from __future__ import annotations

import re

from ._meaning import CONDITION, NEGATION, REPORT
from .grounding import check_grounding, check_passage
from .literals import (
    _COMPLEX,
    _MODAL,
    _OTHER_DATE,
    LiteralCue,
    LiteralReport,
    LiteralSuggestion,
    _cue,
    _read,
    _verbatim,
    suggest_literals,
)
from .models import Argument, Proposition

_UNIT = r"(?:hour|day|week|month|quarter|year|decade)"
_COUNT = r"(?:[2-9]|[1-9][0-9]|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|few|several)"
_SPAN = rf"(?:(?:an?|one|1)\s+{_UNIT}|(?:a\s+few|{_COUNT})\s+{_UNIT}s)"
_RELATIVE = re.compile(
    r"\b(?P<cue>"
    rf"(?:in|within)\s+{_SPAN}|{_SPAN}\s+(?:ago|from\s+now)|"
    r"(?:(?:by(?:\s+the\s+end\s+of)?|before|after|until|since|through|during|over|within|in|for)\s+)?"
    r"(?:(?:early|late|earlier|later)\s+)?"
    r"(?:the\s+day\s+(?:after\s+tomorrow|before\s+yesterday)|"
    r"(?:today|tomorrow|yesterday)(?:\s+(?:morning|afternoon|evening))?|tonight|"
    r"(?:last|this|next)\s+(?:morning|afternoon|evening|night|weekend|spring|summer|"
    r"autumn|fall|winter|monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
    rf"(?:this|last|next)\s+{_UNIT}|"
    rf"the\s+(?:last|past|next|coming|previous|following)\s+(?:{_UNIT}|{_COUNT}\s+{_UNIT}s)"
    r"))\b",
    re.I,
)
_CLIPPED = re.compile(
    r"\b(?:from|to|between|of|about|around|almost|roughly|only|just|than|as|"
    rf"early|late|before|after|by|until|through|since|the|in|over|within|for|during|{_UNIT}s?)$",
    re.I,
)


def _period(text: str) -> LiteralCue | None:
    match = _RELATIVE.search(text)
    if not match or _RELATIVE.search(text, match.end()):
        return None
    # Restrict attachment to a sentence edge. Avoid possessives, fragments
    # of comparisons, and modifiers such as "next week's agenda".
    before, after = text[: match.start()].strip(), text[match.end() :].strip()
    if before:
        if after not in {"", "."} or _CLIPPED.search(before):
            return None
    elif not re.match(r"(?:,\s+\w|(?:the|a|an|it|there|we|they|he|she|i)\b)", after, re.I):
        return None
    return _cue(text, match)


# Restrict new auxiliary readings to event predicates. A future time alone
# cannot distinguish a prediction from permission ("may enter tomorrow").
_EVENT = re.compile(
    r"\b(?P<cue>may|could|might)\s+(?:(?:soon|still|even|eventually|yet|well)\s+)?"
    r"(?:occur|happen|arise|emerge|ensue|recur|materiali[sz]e|disappear|unfold|develop|"
    r"take\s+(?:place|effect)|come\s+to\s+pass|break\s+out|collapse|double|triple|"
    r"shrink|expand|rebound|accelerate|slow|peak|rise|fall|grow|decline|"
    r"increase|decrease|improve|worsen|rain|snow|freeze)\b"
)
_CHANCE = re.compile(
    r"^\s*(?:there(?:\s+is|['\u2019]s)\s+(?P<chance>a\s+(?:chance|possibility))|"
    r"it(?:\s+is|['\u2019]s)\s+(?P<adjective>possible|conceivable))\s+that\s+\w",
    re.I,
)


def _tentative(text: str, period: LiteralCue | None) -> LiteralCue | None:
    chance = _CHANCE.match(text)
    if chance:
        return _cue(text, chance, "chance" if chance["chance"] else "adjective")
    event = _EVENT.search(text)
    if event:
        subject = text[: event.start()].rsplit(maxsplit=1)
        # Avoid transitive uses such as "could develop software".
        end = period.start if period and period.start >= event.end() else len(text)
        tail = text[event.end() : end].strip()
        if (
            subject
            and subject[-1].isalpha()
            and subject[-1].lower() not in {"a", "the", "of", "in", "you", "i", "we"}
            and (tail in {"", "."} or re.match(r"(?:in|during|on|by|at|to|from|over)\s", tail))
        ):
            return _cue(text, event)
    return None


def _extend(text: str, base: LiteralSuggestion | None) -> LiteralSuggestion | None:
    if any(pattern.search(text) for pattern in (CONDITION, NEGATION, REPORT, _COMPLEX)):
        return None
    period = _period(text)
    modal = None if base and base.meaning.modality else _tentative(text, period)
    if not period and not modal:
        return None
    if modal:
        # Let the original reader handle dates and quantities that an unfamiliar
        # auxiliary would otherwise block. Keep offsets in the original quote.
        text = text[: modal.start] + " " * len(modal.text) + text[modal.end :]
        base = base or _read(text)
        if base and base.meaning.modality:
            return None
    if not base and (_MODAL.search(text) or _OTHER_DATE.search(text)):
        return None
    fields = base.meaning.model_dump(exclude_none=True) if base else {}
    cues = dict(base.cues) if base else {}
    if period:
        if "period" in cues:
            return None
        # A numeral inside a relative time isn't a separate measurement.
        if (value := cues.get("value")) and period.start <= value.start < period.end:
            for key in ("value", "unit"):
                del fields[key], cues[key]
        fields["period"] = period.text
        cues["period"] = period
    if modal:
        fields["modality"] = "possible"
        cues["modality"] = modal
    return LiteralSuggestion(meaning=Proposition.model_validate(fields), cues=cues)


def suggest_contextual_literals(argument: Argument) -> LiteralReport:
    """Extend literal suggestions for human inspection on a copy of the argument.

    Relative times stay in the speaker's words. No publication date, deadline
    or degree of certainty is inferred from the future tense.
    """
    report = suggest_literals(argument)
    for key, grounding in check_grounding(argument).items():
        claim = argument.claims[key]
        if not claim.quote or not _verbatim(claim, grounding):
            continue
        suggestion = _extend(claim.quote, report.suggestions.get(key))
        if suggestion:
            candidate = report.argument.claims[key].model_copy(
                update={"meaning": suggestion.meaning}
            )
            if not check_passage(claim.quote, candidate, context=grounding.context):
                report.argument.claims[key] = candidate
                report.suggestions[key] = suggestion
    return report
