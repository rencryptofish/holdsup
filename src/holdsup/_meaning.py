"""Small, inspectable English comparisons shared by location and grading.

Preserve word order, arguments, numbers, logical operators and unit case. Do not
use a bag of words or a similarity threshold to decide semantic equivalence.
"""

from __future__ import annotations

import re
from fractions import Fraction

# Named units are case-insensitive. Unit *symbols* are case-sensitive.
_NAMES = {
    "percent": "%",
    "percentage point": "pp",
    "percentage points": "pp",
    "gigawatt": "GW",
    "megawatt": "MW",
    "kilowatt": "kW",
    "watt": "W",
    "gigawatt-hour": "GWh",
    "megawatt-hour": "MWh",
    "kilowatt-hour": "kWh",
    "terawatt-hour": "TWh",
    "kilometer": "km",
    "kilometre": "km",
    "meter": "m",
    "metre": "m",
    "kilogram": "kg",
    "gram": "g",
    "hour": "h",
    "minute": "min",
}
_UNITS: dict[str, tuple[str, Fraction]] = {
    "%": ("%", Fraction(1)),
    "pp": ("pp", Fraction(1)),
    "km": ("m", Fraction(1000)),
    "m": ("m", Fraction(1)),
    "cm": ("m", Fraction(1, 100)),
    "mm": ("m", Fraction(1, 1000)),
    "g": ("g", Fraction(1)),
    "kg": ("g", Fraction(1000)),
    "h": ("min", Fraction(60)),
    "min": ("min", Fraction(1)),
}
for _symbol in ["W", "Wh"]:
    for _prefix, _exponent in zip(["m", "", "k", "M", "G", "T"], range(-3, 13, 3), strict=True):
        _UNITS[_prefix + _symbol] = _symbol, Fraction(10) ** _exponent


def unit(name: str) -> str:
    word = name.casefold()
    return _NAMES.get(word, _NAMES.get(word.removesuffix("s"), name))


def scale(name: str) -> tuple[str, Fraction] | None:
    return _UNITS.get(unit(name))


def words(text: str) -> str:
    return " ".join(text.replace("\u2019", "'").split()).removesuffix(".")


NEGATION = re.compile(r"\b(?:not|never|cannot)\b|n['\u2019]t\b", re.I)
# Use the same adjacent-sentence cues whether a document is embedded or
# supplied through a source pack. A cue requests review, never a truth label.
ADJACENT = re.compile(
    r"^(?:but|however|except|unless|only if|provided|this (?:assumes|requires|applies|depends)|"
    r"that (?:assumes|requires|applies|depends)|in fact|"
    r"(?:this|that)(?: (?:claim|statement|report|figure|estimate))? (?:is|was|has been) "
    r"(?:false|disputed|retracted|incorrect|untrue|denied|refuted|withdrawn)|"
    r"(?:the )?(?:\w+ ){1,4}(?:retracted|withdrew|disputed|denied) (?:this|that|the claim)|"
    r"correction|retraction|subject to|conditional on|assuming|contingent on|"
    r"as long as|yet|nevertheless|although|even if)\b",
    re.I,
)
REPORT = re.compile(
    r"\b(?:said|says?|claims?|claimed|reported|reports?|argued|argues|denied|denies|"
    r"according to|asserted|alleged|believes?|believed|testified)\b",
    re.I,
)
CONDITION = re.compile(
    r"\b(?:only if|if|unless|except(?: when| for)?|provided(?: that)?|as long as|"
    r"conditional on|subject to|contingent on|on (?:the )?condition that|"
    r"with (?:these|those|both) (?:\w+ )?conditions)\b",
    re.I,
)
QUALIFIED = re.compile(
    r"\b(?:could|might|may|possible|plausible|likely|probably|possibly|perhaps|would|"
    r"can|should|ought|roughly|about|around|approximately|estimated)\b",
    re.I,
)

# Mappings are restricted to a fixed tense. Neither generic stemming nor
# deleting stopwords is sound for propositions.
_SYNONYMS = {
    "increased": "rose",
    "decreased": "fell",
    "declined": "fell",
    "dropped": "fell",
    "might": "may",
    "ought to": "should",
    "at a minimum": "at least",
    "no less than": "at least",
    "no more than": "at most",
}
_SYNONYM = re.compile(r"\b(?:" + "|".join(_SYNONYMS) + r")\b", re.I)
_HEAD = re.compile(r"^(?:therefore|so(?=,| we\b)|thus|for (?:these|those) reasons),?\s+", re.I)
_CONTRACTION = re.compile(
    r"\b(are|is|was|were|do|does|did|have|has|had|would|should|could)n't\b", re.I
)
_NUMBER_UNIT = re.compile(
    r"(?<![\w.,])([+-]?\d{1,64}(?:,\d{3}){0,20}(?:\.\d{1,64})?)"
    r"\s*(%|(?i:percentage points?)|[a-zA-Z]+(?:-hours?)?\b)"
)


def _normalize_unit(match: re.Match[str]) -> str:
    conversion = scale(match[2])
    if not conversion:
        return match[0]
    dimension, factor = conversion
    value = Fraction(match[1].replace(",", "")) * factor
    return f"{value} {dimension}"


def canonical(sentence: str) -> str:
    """Limited paraphrases, preserving operators, word order and scope."""
    text = words(sentence)
    text = _HEAD.sub("", text)
    # A unit written only at the end of a range can modify both endpoints.
    if not re.search(r"\d\s*(?:[-\u2013\u2014]|to|and)\s*\d", text):
        text = _NUMBER_UNIT.sub(_normalize_unit, text)
    text = _CONTRACTION.sub(r"\1 not", text)
    text = re.sub(r"\bdecline(?:d|s)? to\b", "not", text, flags=re.I)
    text = _SYNONYM.sub(lambda m: _SYNONYMS[m[0].casefold()], text)
    return text.casefold()


def _not_all(original: str, candidate: str) -> bool:
    # Existential negation is not a universal negation. Match a complete,
    # simple clause, so 'some did not vote twice' never equals 'none voted'.
    parts = re.fullmatch(r"some (.+?) (did|do|are|were|have|will|can) not (.+)", original)
    if not parts or not candidate.startswith(f"not all {parts[1]} "):
        return False
    verb, _, rest = parts[3].partition(" ")
    if not verb.isalpha() or re.search(
        r"\b(?:and|or|if|unless|not)\b", parts[1] + " " + parts[3]
    ):
        return False
    if parts[2] == "did":
        verb = {"leave": "left", "go": "went", "come": "came", "win": "won"}.get(
            verb, verb + ("d" if verb.endswith("e") else "ed")
        )
    elif parts[2] != "do":
        verb = f"{parts[2]} {verb}"
    return candidate == f"not all {parts[1]} {verb} {rest}".rstrip()


def paraphrases(left: str, right: str) -> bool:
    a, b = canonical(left), canonical(right)
    return a == b or _not_all(a, b) or _not_all(b, a)


# Lexical oppositions only count as reversals if the remaining clause matches.
# Opposite movements may be alternatives in a modal claim, so a reversal of
# the quote need not be a contradiction between *events*.
_DIRECTIONS = (
    (r"rose|went up|grew", r"fell|went down|shrank"),
    (r"increase|rise|grow|expand|go up", r"decrease|fall|shrink|contract|go down"),
    (r"rises|increases|expands|grows", r"falls|decreases|shrinks|contracts"),
    (r"expanded", r"contracted"),
    (r"higher|greater|larger|more", r"lower|smaller|less|fewer"),
    (r"above|over", r"below|under"),
    (r"up", r"down"),
    (r"support", r"oppose"),
    (r"plant", r"remove"),
    (r"approve", r"reject"),
    (r"open", r"close"),
)
_DIRECTION = [
    (re.compile(rf"\b(?:{up})\b"), re.compile(rf"\b(?:{down})\b")) for up, down in _DIRECTIONS
]


def reversed_direction(left: str, right: str) -> bool:
    a, b = canonical(left), canonical(right)

    def neutral(pattern: re.Pattern[str], sentence: str) -> str:
        frame = pattern.sub("@", sentence, count=1)
        return re.sub(r"@ by (?=[+-]?\d)", "@ ", frame.replace("@ the ", "@ "))

    for pos, neg in _DIRECTION:
        for first, second in [(a, b), (b, a)]:
            if (
                pos.search(first)
                and neg.search(second)
                and neutral(pos, first) == neutral(neg, second)
            ):
                return True
    return False


def reversed_polarity(left: str, right: str) -> bool:
    a, b = canonical(left), canonical(right)
    if bool(NEGATION.search(a)) == bool(NEGATION.search(b)):
        return False
    positive, negative = (b, a) if NEGATION.search(a) else (a, b)
    stripped = re.sub(r"\bcannot\b", "can", negative)
    stripped = re.sub(r"\bwon't\b", "will", stripped)
    stripped = re.sub(r"\bcan't\b", "can", stripped)
    stripped = words(NEGATION.sub("", stripped))
    if positive == stripped:
        return True
    # Do-support: 'did not rise' vs 'rose', 'does not exceed' vs 'exceeds'.
    match = re.fullmatch(r"(.+) (did|do|does) ([a-z]+)(.*)", stripped)
    if match:
        verb = match[3]
        if match[2] == "did":
            verb = {
                "rise": "rose",
                "increase": "rose",
                "decrease": "fell",
                "fall": "fell",
                "leave": "left",
                "go": "went",
            }.get(verb, verb + ("d" if verb.endswith("e") else "ed"))
        if match[2] == "does":
            verb = (
                "has"
                if verb == "have"
                else verb + ("es" if verb.endswith(("s", "x", "z", "ch", "sh")) else "s")
            )
        return positive == f"{match[1]} {verb}{match[4]}"
    return False
