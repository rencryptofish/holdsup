"""Optional attribution and conjecture proposals from an extracted graph and its source.

The proposed reading keeps a side record of original speaker fields. Treat this as an
alternative reading for review. This module is independent of any reference or scorer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from holdsup import Argument
from holdsup.models import Claim, Proposition, locate

# Be conservative about dialogue and direct speech. Times and ratios may contain colons.
_TURN = re.compile(
    r"(?:^|[.!?]\s+)[\w '\u2019.-]{1,60}:(?!\d)|^(?:[-\u2013\u2014]\s*|\[)|[\u201c\u201d\"\u00ab\u00bb\u2018]|(?:^|\s)'(?=\w)",
    re.MULTILINE,
)
_CONJECTURE = re.compile(
    r"^(?:I|We) (?:suspect|surmise|conjecture|hypothesize)"
    r"(?: that)? (?P<clause>[^.?!\n]+)\.$",
    re.IGNORECASE,
)
# This is only a proposal. Exclude obvious object phrases, questions, nested uncertainty
# and accusations. The direct cue has no single calibrated probability.
_CAUTION = re.compile(
    r"\b(?:of|for|if|may|might|could|perhaps|maybe|possible|possibly|plausible|"
    r"plausibly|likely|probably|certain|certainly|definitely|not|never|no)\b|n['\u2019]t\b",
    re.IGNORECASE,
)


@dataclass
class Proposal:
    reading: Argument
    attributed_sources: dict[str, str]
    conjectures: list[str]


def _can_project(text: str, claim: Claim) -> bool:
    if claim.origin != "stated" or claim.quote is None:
        return False
    if claim.quote != claim.proposition or claim.question or claim.qualifier:
        return False
    spans = locate(text, claim.quote, claim.selector)
    if len(spans) != 1:
        return False
    start, end = spans[0]
    left = text[:start].rstrip()
    return (not left or left[-1] in ".!?") and text[end - 1] in ".!?"


def _is_conjecture(text: str) -> bool:
    match = _CONJECTURE.fullmatch(text)
    if match is None:
        return False
    clause = match["clause"]
    return bool(len(clause.split()) >= 4 and not _CAUTION.search(clause))


def propose(original: Argument, *, reporting: bool = True, conjecture: bool = True) -> Proposal:
    """Project narrator vs reported source and suggest an explicit conjecture tag."""
    graph = original.model_copy(deep=True)
    result = Proposal(graph, {}, [])
    src = graph.source
    if src is None or src.speaker or _TURN.search(src.text):
        return result
    for key, claim in graph.claims.items():
        if not _can_project(src.text, claim):
            continue
        if reporting and claim.speaker and not (claim.meaning and claim.meaning.attribution):
            result.attributed_sources[key] = claim.speaker
            claim.speaker = None
        if conjecture and not claim.meaning and _is_conjecture(claim.proposition):
            claim.meaning = Proposition(modality="plausible")
            result.conjectures.append(key)
    result.reading = Argument.model_validate(graph)
    return result
