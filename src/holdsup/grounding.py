"""Auditable location and conservative, language-specific extraction checks."""

from __future__ import annotations

import re
from decimal import Decimal
from fractions import Fraction
from typing import Any, Literal

from pydantic import Field

from ._meaning import (
    ADJACENT,
    CONDITION,
    NEGATION,
    REPORT,
    canonical,
    paraphrases,
    reversed_direction,
    reversed_polarity,
    scale,
)
from ._meaning import unit as _unit
from .models import Argument, Claim, Interval, Model, Source, _QuoteIndex


class GroundingIssue(Model):
    field: str
    severity: Literal["conflict", "review"]
    reason: str


class Grounding(Model):
    location: Literal["unique", "ambiguous", "no_source", "reconstructed"]
    quote: str | None
    start: int | None = None
    end: int | None = None
    context: str | None = None
    context_start: int | None = None
    context_end: int | None = None
    speaker: str | None = None
    source_speaker: str | None = None
    issues: list[GroundingIssue] = Field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return any(issue.severity == "conflict" for issue in self.issues)


_NUMBER = r"[+-]?\d{1,64}(?:,\d{3}){0,20}(?:\.\d{1,64})?"
_MEASURE = re.compile(
    rf"(?<![\w.,])(?:(?P<between>(?i:between))\s+)?(?P<first>{_NUMBER})"
    rf"(?:\s*(?(between)(?i:and)|(?i:[-\u2013\u2014]|to))\s*(?P<last>{_NUMBER}))?"
    r"\s*(?P<unit>%|(?i:percentage points?)|[a-zA-Zµ]+(?:-hours?)?(?:/[a-zA-Z]+)?)"
)
_NON_UNITS = re.compile(
    r"a|an|and|are|as|at|be|by|could|for|from|in|is|it|may|might|of|on|or|the|to|was|were|will|with|would",
    re.I,
)
_YEAR = re.compile(r"\b(?:19|20|21)\d{2}\b")
_DAY = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_WEEKDAY = re.compile(r"\b(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)days?\b", re.I)
_WEEK = re.compile(r"\b(?:weekly|all week|whole week|entire week)\b", re.I)
_WEAK = re.compile(r"\b(?:could|might|may|possible|plausible|likely|probably)\b", re.I)
_STRONG = re.compile(r"\b(?:must|will|certain|certainly|guaranteed|definitely)\b", re.I)
_LIKELY = re.compile(r"\b(?:likely|probable|probably)\b", re.I)
_LOWER = re.compile(r"\b(?:at least|no less than|minimum)\b", re.I)
_UPPER = re.compile(r"\b(?:at most|up to|no more than|maximum)\b", re.I)


_DENIAL = re.compile(
    r"\b(?:false|untrue|incorrect|unfounded|baseless|debunked|disproved|refuted|"
    r"denied|denies|disputed|retracted|no evidence (?:that|for)|not true)\b",
    re.I,
)
_SAMPLE = re.compile(
    r"\b(?:survey (?:respondents|participants)|respondents|those surveyed|"
    r"people surveyed|sample(?:d)?|interviewees|surveyed \w+)\b",
    re.I,
)
_QUANTIFIER = re.compile(r"\b(not all|some|every|all|none|no(?! (?:more|less))|most)\b", re.I)
_DENOMINATOR = re.compile(r"\bper\s+((?:\d[\d,]*\s+)?[\w-]+)|/(\w[\w-]*)", re.I)
_PERCENT_BASE = re.compile(r"(?:%|percent)\s+of\s+(?:the\s+)?([\w-]+)", re.I)
_QUESTION = re.compile(r"\?\s*$")
_ATTRIBUTION = re.compile(
    r"^([A-Z][\w.-]*)\s+((?:said|says|claims|claimed|reported|reports|argued|argues|denied|denies)\b.+)"
)
_DAY_NAMES = re.compile(
    r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)s?\b", re.I
)
_NUMBER_ONLY = re.compile(rf"(?<![\w.])({_NUMBER})(?!\w)")
_ROLE = re.compile(
    r"^([a-z]+) (supports?|opposes?|hired|fired|defeated|caused|beat|led|"
    r"helped|followed|criticized|endorsed|rejected|accused|paid|funded|"
    r"preceded|succeeded|outperformed|sued|taught|advised|replaced|exceeds?|"
    r"(?:is|are|was|were) (?:higher|lower|greater|less|larger|smaller) than) ([a-z]+)$"
)


def _numbers(text: str) -> tuple[dict[str, set[Decimal]], dict[str, tuple[Decimal, Decimal]]]:
    values: dict[str, set[Decimal]] = {}
    ranges = {}
    for match in _MEASURE.finditer(text):
        unit = _unit(match["unit"])
        if _NON_UNITS.fullmatch(unit):
            continue
        first = Decimal(match["first"].replace(",", ""))
        values.setdefault(unit, set()).add(first)
        if match["last"]:
            last = Decimal(match["last"].replace(",", ""))
            values[unit].add(last)
            if first < last:
                ranges[unit] = first, last
    # Only interpret a unique, unambiguous pair of endpoints as a range.
    return values, {k: pair for k, pair in ranges.items() if values[k] == set(pair)}


def _different_units(a: dict[str, set[Decimal]], b: dict[str, set[Decimal]]) -> bool:
    """Only compare one known measure on each side. Keep exact scale conversions."""
    left = {k: vals for k, vals in a.items() if scale(k)}
    right = {k: vals for k, vals in b.items() if scale(k)}
    if len(left) != 1 or len(right) != 1:
        return False
    ak, bk = next(iter(left)), next(iter(right))
    if ak == bk:
        return False
    x, y = scale(ak), scale(bk)
    assert x and y
    return x[0] != y[0] or (
        {Fraction(n) * x[1] for n in left[ak]} != {Fraction(n) * y[1] for n in right[bk]}
    )


def _denominators(text: str) -> set[str]:
    return {
        (m[1] or m[2]).replace(",", "").casefold()
        for m in _DENOMINATOR.finditer(text)
        if m[1] or (not m[2].isdigit() and re.search(r"\d", text))
    }


def _quantifier(text: str) -> str | None:
    match = _QUANTIFIER.search(text)
    if not match:
        return None
    value = match[1].casefold()
    return {"every": "all", "none": "no"}.get(value, value)


def _same_frame(a: str, b: str) -> bool:
    return _QUANTIFIER.sub("@", canonical(a)) == _QUANTIFIER.sub("@", canonical(b))


def _context_issues(quote: str, sentence: str, context: str, result: Grounding) -> None:
    """Look outside the selected span for a condition, report, or repudiation."""
    text = " ".join(context.split())
    span = " ".join(quote.split())
    if span not in text:
        raise ValueError("context must contain the selected quote")
    if paraphrases(text, sentence):
        return
    text = re.sub(r"^[A-Z][\w'.-]*(?: [A-Z][\w'.-]*){0,2}:\s+", "", text)
    if paraphrases(text, sentence):
        return
    direct = paraphrases(quote, sentence) or (
        canonical(sentence) in canonical(text) and len(sentence.split()) >= 2
    )

    def flag(field: str, reason: str, conflict: bool = False) -> None:
        result.issues.append(
            GroundingIssue(
                field=field, reason=reason, severity="conflict" if conflict else "review"
            )
        )

    if text != span:
        if reversed_polarity(text, sentence) and not NEGATION.search(quote):
            flag("polarity", "The selected quote leaves a negation outside its span.", True)
        elif NEGATION.search(text) and not (
            NEGATION.search(quote) or NEGATION.search(sentence)
        ):
            flag("polarity", "Check the scope of a nearby negation.")
        if _quantifier(text) and not (_quantifier(quote) or _quantifier(sentence)):
            flag("quantifier", "Check the quantifier outside the selected span.")
        if _WEAK.search(re.sub(r"\bMay (?=\d)", "", text)) and not (
            _WEAK.search(quote) or _WEAK.search(sentence)
        ):
            flag("modality", "Check the uncertainty outside the selected span.")
        if _YEAR.search(text) and not (_YEAR.search(quote) or _YEAR.search(sentence)):
            flag("period", "Check the time restriction outside the selected span.")
        if _SAMPLE.search(text) and not (_SAMPLE.search(quote) or _SAMPLE.search(sentence)):
            flag("population", "Check the sample restriction outside the selected span.")
    # A dropped restriction at the end or start of a sentence is stronger
    # evidence of a misreading than a qualification in a neighboring sentence.
    match = CONDITION.search(text)
    other = CONDITION.search(sentence)
    if match and not other:
        remaining = text[match.start() :]
        adjacent = bool(re.search(r"[.!?]\s+", text[: match.start()]))
        restricts = canonical(text[: match.start()].rstrip(" ,")) == canonical(sentence) or (
            "," in remaining and canonical(remaining.split(",", 1)[-1]) == canonical(sentence)
        )
        flag(
            "condition",
            "The surrounding passage has a condition or exception missing from the reading.",
            direct and restricts and not adjacent,
        )
    elif match and other and match[0].casefold() != other[0].casefold():
        same_rest = CONDITION.sub("@", canonical(text)) == CONDITION.sub(
            "@", canonical(sentence)
        )
        flag("condition", "Check whether the direction of the condition changed.", same_rest)
    elif (
        match
        and other
        and canonical(text[match.start() :].split(",", 1)[0])
        != canonical(sentence[other.start() :].split(",", 1)[0])
        and canonical(text[: match.start()]) == canonical(sentence[: other.start()])
    ):
        flag("condition", "Check the wording of the retained condition.")
    if _DENIAL.search(text) and not _DENIAL.search(sentence) and not NEGATION.search(sentence):
        # Tie a hard conflict to the proposition that is actually repudiated.
        # "That claim was false, but sales doubled" leaves sales unchallenged.
        before, content, after = canonical(text).partition(canonical(sentence) or "\0")
        denial = content and (
            re.match(
                r"""^["'\u2019\u201d]?\s+(?:was|were|is|are|proved|has been) (?:entirely |completely )?"""
                r"(?:false|untrue|incorrect|baseless|debunked|disproved|refuted)\b",
                after,
            )
            or re.search(
                r"\b(?:it is false that|no evidence that|denied that|denies that)\s+$", before
            )
        )
        flag(
            "denial",
            "The surrounding passage disputes or denies a statement.",
            direct and bool(denial),
        )
    elif REPORT.search(text) and not REPORT.search(sentence):
        flag("attribution", "A reported assertion may have been read as an event.")
    elif (
        (from_name := _ATTRIBUTION.match(text))
        and (to_name := _ATTRIBUTION.match(sentence))
        and from_name[1] != to_name[1]
    ):
        flag(
            "attribution",
            "The named source of an assertion changed.",
            paraphrases(from_name[2], to_name[2]),
        )
    if _QUESTION.search(text) and not _QUESTION.search(sentence):
        flag("context", "A question may have been read as an assertion.")
    if ADJACENT.search(text.partition(span)[2].lstrip(' ."\u2019\u201d')) and not (
        match or _DENIAL.search(text)
    ):
        flag("context", "Check the adjacent qualification or exception.")


def _test_meaning(claim: Claim, result: Grounding, speaker: str | None) -> None:
    original = claim.quote or ""
    sentence = claim.proposition
    typed = claim.meaning
    # When a short selection is expanded into its original sentence, evaluate
    # structured fields against that whole sentence, including its negation.
    if (
        result.context
        and original
        and " ".join(original.split()) in " ".join(result.context.split())
        and paraphrases(result.context, sentence)
    ):
        original = result.context

    def flag(field: str, reason: str, block: bool = True) -> None:
        result.issues.append(
            GroundingIssue(
                field=field, severity="conflict" if block else "review", reason=reason
            )
        )

    (a, ranges), (b, _) = _numbers(original), _numbers(sentence)
    equivalent = paraphrases(original, sentence)
    if _different_units(a, b):
        flag("unit", "The extraction changes the unit without preserving the quantity.")
    for unit in sorted(a.keys() & b.keys()):
        if b[unit] - a[unit]:
            flag(
                "value",
                f"The extraction introduces a different value in {unit}.",
                a[unit].isdisjoint(b[unit]) or len(b[unit]) <= len(a[unit]),
            )
        elif unit in ranges and len(b[unit]) == 1:
            low, high = ranges[unit]
            if not (
                (low in b[unit] and _LOWER.search(sentence))
                or (high in b[unit] and _UPPER.search(sentence))
            ):
                flag(
                    "value", f"The extraction reduces a quoted range in {unit} to one endpoint."
                )
    if not equivalent and original:
        if reversed_direction(original, sentence):
            flag("direction", "A movement, comparison or proposed action was reversed.")
        if reversed_polarity(original, sentence):
            flag("polarity", "The reading reverses a negation.")
        elif bool(NEGATION.search(original)) != bool(NEGATION.search(sentence)):
            flag("polarity", "Check a changed negation.", False)
        elif (
            NEGATION.search(original)
            and NEGATION.search(sentence)
            and _quantifier(original) != _quantifier(sentence)
        ):
            flag("polarity", "Check whether the scope of the negation changed.", False)
        before, after = (
            _ROLE.fullmatch(canonical(original)),
            _ROLE.fullmatch(canonical(sentence)),
        )
        if (
            before
            and after
            and before[1] == after[3]
            and before[3] == after[1]
            and before[2] == after[2]
        ):
            flag("subject", "The participants exchange roles.")
        # Catch bare counts and reversals like 'from 3 to 7' -> 'from 7 to 3'.
        if _NUMBER_ONLY.sub("@", canonical(original)) == _NUMBER_ONLY.sub(
            "@", canonical(sentence)
        ) and (
            [Decimal(n.replace(",", "")) for n in _NUMBER_ONLY.findall(canonical(original))]
            != [Decimal(n.replace(",", "")) for n in _NUMBER_ONLY.findall(canonical(sentence))]
            and not _YEAR.search(original)
            and not any(i.field in {"value", "unit"} for i in result.issues)
        ):
            flag("value", "The reading changes or reorders numeric values.")
        if (_LOWER.search(original) and _UPPER.search(sentence)) or (
            _UPPER.search(original) and _LOWER.search(sentence)
        ):
            flag(
                "comparison",
                "The reading changes a lower bound to an upper bound or vice versa.",
            )
        denoms, parsed = _denominators(original), _denominators(sentence)
        if denoms and denoms != parsed:
            flag(
                "denominator",
                "Check the denominator of the stated rate.",
                bool(
                    parsed
                    and denoms.isdisjoint(parsed)
                    and _DENOMINATOR.sub("@", canonical(original))
                    == _DENOMINATOR.sub("@", canonical(sentence))
                ),
            )
        if _SAMPLE.search(original) and not _SAMPLE.search(sentence):
            flag(
                "population",
                "The stated sample may have been generalized to the full population.",
                bool(re.search(r"\b(?:all|every|entire|whole)\b", sentence, re.I)),
            )
        elif (
            (base := _PERCENT_BASE.search(original))
            and (new_base := _PERCENT_BASE.search(sentence))
            and base[1].casefold() != new_base[1].casefold()
        ):
            flag("population", "Check the group used as the base of the percentage.", False)
    stated_years = set(_YEAR.findall(original))
    extracted_years = set(_YEAR.findall(sentence))
    if stated_years and extracted_years - stated_years:
        flag(
            "period",
            "The extraction introduces a different year.",
            stated_years.isdisjoint(extracted_years)
            or len(extracted_years) <= len(stated_years),
        )
    elif (
        not equivalent
        and stated_years
        and not extracted_years
        and not (typed and (typed.period or typed.deadline))
    ):
        flag("period", "Check the omitted year or deadline.", False)
    if (
        _WEEKDAY.search(original)
        and not _WEEK.search(original)
        and (_WEEK.search(sentence) or (typed and _WEEK.search(typed.period or "")))
    ):
        flag(
            "period",
            "Check the change from a day of the week to a weekly total.",
            not _WEEKDAY.search(sentence),
        )
    first_days = {m.casefold() for m in _DAY_NAMES.findall(original)}
    last_days = {m.casefold() for m in _DAY_NAMES.findall(sentence)}
    if first_days and last_days and first_days.isdisjoint(last_days):
        flag("period", "The reading changes the day of the week.")
    if _DAY.search(original) and set(_DAY.findall(sentence)) - set(_DAY.findall(original)):
        flag("period", "The reading changes a calendar date.")
    # Avoid treating the month in an English date as a modal verb.
    qualified = re.sub(r"\bMay (?=\d)", "", original)
    if _WEAK.search(qualified) and (
        (_STRONG.search(sentence) and not _STRONG.search(original))
        or (typed and typed.modality in {"certain", "required"})
        or (
            not _LIKELY.search(original)
            and (_LIKELY.search(sentence) or (typed and typed.modality == "likely"))
        )
    ):
        flag("modality", "The reading strengthens a qualified statement.")
    elif _WEAK.search(qualified) and not (_WEAK.search(sentence) or (typed and typed.modality)):
        flag("modality", "Check whether the quoted uncertainty was retained.", False)
    q, r = _quantifier(original), _quantifier(sentence)
    specified = _quantifier(typed.quantifier or "") if typed else None
    if (
        q
        and q != "not all"
        and (
            (not equivalent and r and q != r and r != "not all")
            or (specified and q != specified and specified != "not all")
        )
    ):
        flag(
            "quantifier",
            "The reading changes how many instances the claim covers.",
            _same_frame(original, sentence)
            or (q in {"some", "most"} and (r == "all" or specified == "all")),
        )
    elif q and not (r or specified or equivalent):
        flag(
            "quantifier",
            "The reading omits a quantifier.",
            q == "no" and canonical(original).removeprefix("no ") == canonical(sentence),
        )
    if original:
        _context_issues(
            original,
            sentence,
            result.context if result.context is not None else original,
            result,
        )
    if speaker and claim.speaker and speaker.casefold() != claim.speaker.casefold():
        flag("attribution", f"The source identifies {speaker} as speaker.", False)
    if not typed:
        return
    if (
        typed.attribution
        and (claim.speaker or speaker)
        and typed.attribution != (claim.speaker or speaker)
    ):
        flag("attribution", "Check quoted speech against the named speaker.", False)
    if typed.unresolved:
        flag("unresolved", "Resolve " + ", ".join(typed.unresolved) + ".", False)
    if typed.relation and (
        (
            _LOWER.search(original)
            and typed.relation.casefold() in {"<=", "<", "at most", "less than"}
        )
        or (
            _UPPER.search(original)
            and typed.relation.casefold() in {">=", ">", "at least", "greater than"}
        )
    ):
        flag("comparison", "The structured relation reverses the quoted bound.")
    if typed.period:
        years = set(_YEAR.findall(typed.period))
        days = {m.casefold() for m in _DAY_NAMES.findall(typed.period)}
        if (years and stated_years and years.isdisjoint(stated_years)) or (
            days and first_days and days.isdisjoint(first_days)
        ):
            flag("period", "The structured period differs from the quotation.")
    if typed.population and _SAMPLE.search(original) and not _SAMPLE.search(typed.population):
        flag("population", "Check the structured population against the quoted sample.", False)
    if (
        typed.denominator
        and _denominators(original)
        and not any(d in typed.denominator.casefold() for d in _denominators(original))
    ):
        flag("denominator", "Check the structured denominator against the quoted rate.", False)
    if typed.deadline and stated_years and typed.deadline[:4] not in stated_years:
        flag("deadline", "The deadline year is absent from the quoted years.")
    elif (
        typed.deadline
        and _DAY.search(original)
        and typed.deadline not in _DAY.findall(original)
    ):
        flag("deadline", "The deadline differs from the date in the quote.")
    if (
        typed.unit
        and typed.value is None
        and scale(typed.unit)
        and (_unit(typed.unit) not in a and any(scale(k) for k in a))
    ):
        flag("unit", "Check the structured unit against the quoted measure.", False)
    if (
        typed.unit is None
        and isinstance(typed.value, (str, int, float))
        and re.fullmatch(r"-?\d+(?:\.\d+)?", str(typed.value))
        and not stated_years
    ):
        bare = _NUMBER_ONLY.findall(original)
        if len(bare) == 1 and Decimal(bare[0].replace(",", "")) != Decimal(str(typed.value)):
            flag("value", "The structured value differs from the quoted count.", not a)
    if typed.unit and typed.value is not None and not isinstance(typed.value, (Interval, bool)):
        value = str(typed.value)
        unit = _unit(typed.unit)
        if re.fullmatch(r"-?\d+(?:\.\d+)?", value):
            for label, amounts in [("quote", a), ("proposition", b)]:
                if _different_units(amounts, {unit: {Decimal(value)}}):
                    flag("unit", f"The structured quantity changes the unit from the {label}.")
                if unit in amounts and Decimal(value) not in amounts[unit]:
                    flag("value", f"The structured quantity differs from the {label}.")
            if unit in ranges:
                low, high = ranges[unit]
                relation = (typed.relation or "equals").casefold()
                if (
                    relation in {"=", "==", "is", "equals"}
                    or (relation in {">=", "at least"} and Decimal(value) > low)
                    or (relation in {"<=", "at most"} and Decimal(value) < high)
                ):
                    flag("value", "The structured value excludes part of the quoted range.")
    if typed.unit and isinstance(typed.value, Interval) and _unit(typed.unit) in ranges:
        lo, hi = ranges[_unit(typed.unit)]
        value_range = typed.value
        lower = Decimal(str(value_range.lower)) if value_range.lower is not None else None
        upper = Decimal(str(value_range.upper)) if value_range.upper is not None else None
        if (
            (lower is not None and lower > lo)
            or (upper is not None and upper < hi)
            or (lower == lo and not value_range.lower_inclusive)
            or (upper == hi and not value_range.upper_inclusive)
        ):
            flag("value", "The structured interval excludes part of the quoted range.")
    if (
        typed.polarity
        and original
        and (bool(NEGATION.search(original) or q == "no") != (typed.polarity == "negative"))
    ):
        flag("polarity", "Check the structured polarity against the quoted predicate.", False)


def check_passage(
    quote: str, statement: Claim | str, *, context: str | None = None
) -> list[GroundingIssue]:
    """Check a passage against text or a structured claim.

    The caller provides a selected passage and optionally its sentence and
    adjacent qualifier. This does not locate the quote or verify the source.
    """
    if not quote.strip():
        raise ValueError("a nonempty quote is required")
    claim = (
        Claim(proposition=statement)
        if isinstance(statement, str)
        else Claim.model_validate(statement)
    )
    result = Grounding(location="no_source", quote=quote, context=context)
    _test_meaning(claim.model_copy(update={"quote": quote}), result, None)
    return result.issues


_BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n+(?=[\w '.-]{1,60}:\s)")
# A colon between digits belongs to a time or ratio, even at the start of a line.
_SPEAKER = re.compile(r"(?:^|[.!?]\s+)([\w '.-]{1,60}):")


def _surrounding(text: str, start: int, end: int) -> tuple[int, int]:
    left = 0
    for boundary in _BOUNDARY.finditer(text, 0, start + 1):
        if boundary.end() <= start:
            left = boundary.end()
    last = _BOUNDARY.search(text, end)
    if not last:
        return left, len(text)
    if ADJACENT.match(text[last.end() :]):
        following = _BOUNDARY.search(text, last.end())
        return left, following.start() if following else len(text)
    return left, last.start()


def _inspect(source: Source | None, claim: Claim, index: _QuoteIndex | None) -> Grounding:
    speaker = source.speaker if source and claim.origin == "stated" else None
    result = Grounding(
        location="reconstructed" if claim.origin == "reconstructed" else "no_source",
        quote=claim.quote,
        speaker=claim.speaker or speaker,
    )
    if source and index and claim.quote:
        spans = index.locate(claim.quote, claim.selector)
        if len(spans) == 1:
            result.location = "unique"
            start, end = spans[0]
            result.start, result.end = start, end
            result.quote = source.text[start:end]
            left, right = _surrounding(source.text, start, end)
            result.context_start, result.context_end = left, right
            result.context = source.text[left:right]
            line_start = source.text.rfind("\n", 0, start) + 1
            for named in _SPEAKER.finditer(source.text[line_start:start]):
                # A quote may itself start immediately after the colon.
                after = line_start + named.end()
                if named[1][-1].isdecimal() and source.text[after : after + 1].isdecimal():
                    continue
                speaker = named[1].strip()
        else:
            result.location = "ambiguous"
            result.issues.append(
                GroundingIssue(
                    field="quote",
                    severity="review",
                    reason="Supply a prefix or suffix to select one occurrence.",
                )
            )
    result.source_speaker = speaker
    _test_meaning(claim, result, speaker)
    return result


def check_grounding(argument: Argument | dict[str, Any]) -> dict[str, Grounding]:
    """Locate claims and check for changes in meaning. Silence is not certification."""
    arg = Argument.model_validate(argument)
    index = _QuoteIndex(arg.source.text) if arg.source else None
    return {cid: _inspect(arg.source, claim, index) for cid, claim in arg.claims.items()}


def check_warrants(argument: Argument | dict[str, Any]) -> dict[str, Grounding]:
    """Apply the same location and fidelity checks to each supplied warrant."""
    arg = Argument.model_validate(argument)
    index = _QuoteIndex(arg.source.text) if arg.source else None
    return {
        sid: _inspect(
            arg.source,
            Claim(
                proposition=step.warrant,
                origin=step.warrant_origin,
                quote=step.warrant_quote,
                selector=step.warrant_selector,
            ),
            index,
        )
        for sid, step in arg.steps.items()
        if step.warrant is not None
    }
