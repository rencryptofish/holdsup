"""Source-only attribution proposals. Retain the original and surface all edits."""

from __future__ import annotations

import re
from dataclasses import dataclass

from holdsup import Argument, check_grounding

# Skip possible dialogue throughout the passage. This sacrifices mixed passages.
_SPEECH = re.compile(
    r"""["“”«»\u2018]|(?:^|\s)'\w|^\s*[-\u2013\u2014\[>]|(?<!\d):|:(?!\d)""", re.M
)
_OPEN = re.compile(
    r"^(?:(?:and|but|yet|however,?)\s+)?"
    r"(?:(?:a|an|the|one|my|our|his|her|their|its|your)\s+)?$",
    re.I,
)
_REPORT = re.compile(
    r"\s+(?:(?:itself|herself|himself|themselves|has|had|have)\s+)*"
    r"(?:said|says?|told|tells?|wrote|writes?|thought|thinks?|believes?|believed|"
    r"reckons?|reckoned|reminds?|reminded|wonder(?:s|ed)?|warn(?:s|ed)?|"
    r"(?:argue|note)(?:s|d)?|"
    r"(?:insist|object|suggest|report|claim|question|caution|respond|"
    r"assert|explain|complain)(?:s|ed)?)\s+",
    re.I,
)


@dataclass(frozen=True)
class ReportedSource:
    claim: str
    speaker: str
    start: int
    end: int


def propose_reports(original: Argument) -> tuple[Argument, list[ReportedSource]]:
    """Move a reported agent out of the narrator field in a review copy only."""
    src = original.source
    if not src or src.speaker or _SPEECH.search(src.text):
        return original, []
    locations = check_grounding(original)
    alt = original.model_copy(deep=True)
    proposals = []
    for key, claim in alt.claims.items():
        loc = locations[key]
        text, who = claim.quote, claim.speaker
        if (
            not who
            or who.casefold() in {"i", "we", "you", "he", "she", "they", "it"}
            or claim.origin != "stated"
            or claim.question
            or claim.qualifier
            or (claim.meaning and (claim.meaning.attribution or claim.meaning.unresolved))
            or not text
            or not (loc.quote == text == claim.proposition)
            or loc.location != "unique"
            or loc.source_speaker
            or loc.blocked
            or loc.start is None
            or text[-1] != "."
            or re.search(r"[.?!;\n]", text[:-1])
        ):
            continue
        left = src.text[: loc.start].rstrip()
        if left and left[-1] not in ".!?":
            continue
        # Require the reported person or role to be the grammatical subject of
        # a local reporting cue. A listener or a name inferred by coreference
        # does not suffice. Preserve exact source offsets for inspection.
        name = re.search(r"(?<!\w)" + re.escape(who) + r"(?!\w)", text, re.I)
        if name and _OPEN.fullmatch(text[: name.start()]) and _REPORT.match(text, name.end()):
            proposals.append(
                ReportedSource(key, who, loc.start + name.start(), loc.start + name.end())
            )
            claim.speaker = None
    return Argument.model_validate(alt), proposals
