"""Reverse mapping of an argument document to the graph, with exact source offsets."""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from ._meaning import ADJACENT
from .models import Id, Model, Selector, Text, locate

Offset = Annotated[int, Field(ge=0)]
Disposition = Literal["mapped", "omitted", "unresolved"]


class Locator(Model):
    document: Id
    quote: Text | None = None
    selector: Selector | None = None
    start: Offset | None = None
    end: Offset | None = None

    @model_validator(mode="after")
    def valid_span(self) -> Self:
        if (self.start is None) != (self.end is None) or (
            self.start is not None and self.end is not None and self.end <= self.start
        ):
            raise ValueError("supply both offsets with start < end, or neither")
        return self

    def matches(
        self, text: str, quote: str | None, selector: Selector | None = None
    ) -> list[tuple[int, int]]:
        """Offset, quote and both selectors must agree. None overrides another."""
        if self.start is not None and self.end is not None:
            if self.end > len(text):
                return []
            raw = text[self.start : self.end]
            if not raw.strip():
                return []
            if quote and re.sub(r"\s+", " ", quote) != re.sub(r"\s+", " ", raw):
                return []
            if not selector and not self.selector:
                return [(self.start, self.end)]
            quote = quote or raw
        if not quote:
            return []
        matches = locate(text, quote, self.selector or selector)
        if self.selector and selector and self.selector != selector:
            allowed = set(locate(text, quote, selector))
            matches = [pair for pair in matches if pair in allowed]
        if self.start is not None:
            matches = [pair for pair in matches if pair == (self.start, self.end)]
        return matches


class PassageDecision(Locator):
    """An explicit disposition of a source span, independent of evidence quality."""

    disposition: Disposition
    targets: list[Id] = Field(default_factory=list)
    reason: Text | None = None

    @model_validator(mode="after")
    def sensible_decision(self) -> Self:
        if self.quote is None and self.start is None:
            raise ValueError("passage decisions require a quote or offsets")
        if self.disposition == "omitted" and self.reason is None:
            raise ValueError("explain why this passage was omitted")
        if bool(self.targets) != (self.disposition == "mapped"):
            raise ValueError("only mapped passages require graph targets")
        if len(self.targets) != len(set(self.targets)):
            raise ValueError("duplicate passage target")
        return self


class Passage(Model):
    document: Id
    start: Offset
    end: Offset
    text: str | None = None
    cues: list[str] = Field(default_factory=list)
    targets: list[str] = Field(default_factory=list)
    reason: str | None = None


class SourceCoverage(Model):
    mapped: list[Passage] = Field(default_factory=list)
    omitted: list[Passage] = Field(default_factory=list)
    unresolved: list[Passage] = Field(default_factory=list)
    unavailable: list[str] = Field(default_factory=list)
    excerpts: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    complete: bool = False

    def redacted(self) -> SourceCoverage:
        result = self.model_copy(deep=True)
        for group in (result.mapped, result.omitted, result.unresolved):
            for span in group:
                span.text = None
        return result

    @classmethod
    def combine(cls, documents: list[SourceCoverage]) -> SourceCoverage:
        coverage = cls(complete=bool(documents) and all(c.complete for c in documents))
        for document in documents:
            for name in (
                "mapped",
                "omitted",
                "unresolved",
                "unavailable",
                "excerpts",
                "issues",
            ):
                getattr(coverage, name).extend(getattr(document, name))
        priority = {cue: rank for rank, cue in enumerate(_CUES)}
        coverage.unresolved.sort(
            key=lambda p: min(
                (priority.get(cue, len(priority)) for cue in p.cues), default=len(priority)
            )
        )
        return coverage


# Conservative English review hints. Keep uncued text in the denominator too.
_CUES = {
    "exception": r"except(?:ion|ions)?|unless|apart from|excluding|other than|save for",
    "alternative": r"or|alternatively|instead|another (?:reason|explanation)|rather than|one[- ]off|on the other hand",
    "qualification": r"only if|if|provided that|assuming|but|however|although|despite|nevertheless|subject to|yet|whereas|even if|may|might|could",
    "objection": r"objection|counterexample|critics?|opponents?|dispute[sd]?|contrary to",
    "reason": r"because|given that|therefore|since|as a result|consequently",
}
_CUE_PATTERNS = {key: re.compile(rf"\b(?:{value})\b", re.I) for key, value in _CUES.items()}
_BREAK = re.compile(r"\n+|(?<=[.!?;])\s+")
_CLAUSE = re.compile(
    r"\b(?:but (?:only if|if)|only if|even if|if|but|although|however|yet|unless|except|"
    r"or|alternatively|another (?:reason|explanation)|rather than|instead|because|"
    r"provided that|subject to|on the other hand)\b",
    re.I,
)
_SPEAKER = re.compile(r"^([\w '.-]{1,60}):(?:\s+|$)")


def _speaker(text: str) -> str | None:
    match = _SPEAKER.match(text)
    if not match:
        return None
    words = match[1].split()
    if not words or len(words) > 4 or not words[0][0].isalpha():
        return None
    if words[0].casefold() in {"abstract", "figure", "note", "source", "summary", "title"}:
        return None
    if any(word[0].islower() for word in words[1:]):
        return None
    return match[1].strip()


class DocumentText:
    """Reuse sentence boundaries for context, inline speakers and coverage."""

    def __init__(self, text: str):
        self.text = text
        self.starts = [0, *(match.end() for match in _BREAK.finditer(text))]

    def context(
        self, start: int, end: int, *, excerpt: bool = False
    ) -> tuple[str, str | None, bool]:
        first = self.starts[bisect_right(self.starts, start) - 1]
        following = bisect_right(self.starts, end - 1)
        last = self.starts[following] if following < len(self.starts) else len(self.text)
        prefix = self.text[first:start].strip()
        speaker = _speaker(self.text[first:last].lstrip())
        whole = (not prefix or bool(speaker and _SPEAKER.fullmatch(prefix))) and not self.text[
            end:last
        ].strip().strip(".!?")
        # Blank lines can separate independently captured excerpts.
        if following < len(self.starts) and not (excerpt and "\n\n" in self.text[end:last]):
            following_end = (
                self.starts[following + 1]
                if following + 1 < len(self.starts)
                else len(self.text)
            )
            adjacent = self.text[last:following_end].lstrip()
            if (
                ADJACENT.match(adjacent)
                or _CLAUSE.match(adjacent)
                or _CUE_PATTERNS["exception"].match(adjacent)
            ):
                last = following_end
        return self.text[first:last].strip(), speaker, whole


@dataclass
class Mark:
    start: int
    end: int
    disposition: Disposition
    targets: list[str]
    reason: str | None = None


def _record(
    result: SourceCoverage,
    document: str,
    text: str,
    start: int,
    end: int,
    marks: Iterable[Mark],
    before_mapping: bool,
) -> None:
    raw = text[start:end]
    span = raw.strip()
    if not re.search(r"\w", span):
        return
    start += len(raw) - len(raw.lstrip())
    active = list(marks)
    if (
        not active
        and before_mapping
        and "\n" not in raw
        and _SPEAKER.fullmatch(span)
        and _speaker(span)
        and not any(pattern.search(span) for pattern in _CUE_PATTERNS.values())
    ):
        return
    dispositions = {mark.disposition for mark in active}
    targets = sorted({target for mark in active for target in mark.targets})
    reasons = sorted({mark.reason for mark in active if mark.reason})
    disposition: Disposition = "unresolved"
    if len(dispositions) == 1:
        disposition = dispositions.pop()
    elif dispositions:
        reasons.append("Overlapping dispositions disagree.")
    passage = Passage(
        document=document,
        start=start,
        end=start + len(span),
        text=span,
        cues=[key for key, pattern in _CUE_PATTERNS.items() if pattern.search(span)],
        targets=targets,
        reason=" ".join(reasons) or None,
    )
    getattr(result, disposition).append(passage)


def cover_document(
    document: str,
    source: DocumentText,
    marks: list[Mark],
    decisions: list[PassageDecision],
    graph_ids: set[str],
    *,
    excerpt: bool,
) -> SourceCoverage:
    """Partition at every anchor edge. A short quote cannot cover the rest of a sentence."""
    result = SourceCoverage(excerpts=[document] if excerpt else [])
    for number, decision in enumerate(decisions, 1):
        locations = decision.matches(source.text, decision.quote)
        label = f"{document} passage {number}"
        if len(locations) != 1:
            result.issues.append(f"{label} requires exactly one matching span.")
            continue
        start, end = locations[0]
        missing = sorted(set(decision.targets) - graph_ids)
        if missing:
            result.issues.append(f"{label} has unknown targets {missing}.")
            continue
        marks.append(Mark(start, end, decision.disposition, decision.targets, decision.reason))

    boundaries = set(source.starts)
    boundaries.add(len(source.text))
    boundaries.update(m.start() for m in _CLAUSE.finditer(source.text))
    starts: dict[int, list[int]] = defaultdict(list)
    ends: dict[int, list[int]] = defaultdict(list)
    for index, mark in enumerate(marks):
        boundaries.update((mark.start, mark.end))
        starts[mark.start].append(index)
        ends[mark.end].append(index)
    active: dict[int, Mark] = {}
    previous = 0
    for boundary in sorted(boundaries):
        mapped = any(marks[i].disposition == "mapped" for i in starts.get(boundary, []))
        _record(result, document, source.text, previous, boundary, active.values(), mapped)
        for index in ends.get(boundary, []):
            del active[index]
        for index in starts.get(boundary, []):
            active[index] = marks[index]
        previous = boundary
    result.complete = not (result.unresolved or result.issues or excerpt)
    return result
