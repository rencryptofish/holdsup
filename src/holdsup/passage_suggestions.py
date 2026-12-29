"""Source-anchored alternatives to inspect alongside a whole-passage reading."""

from __future__ import annotations

import re
from typing import Literal

from .grounding import check_grounding, check_warrants
from .models import Argument, Claim, Id, Model, Proposition, Text


class PassageSuggestion(Model):
    """A proposed change with end-exclusive offsets in the original source."""

    kind: Literal["reported_speaker", "conjecture", "local_rule"]
    claim: Id
    step: Id | None = None
    original_speaker: Text | None = None
    cue: Text
    start: int
    end: int


class PassageSuggestions(Model):
    """A separate reading. The input remains available for independent comparison."""

    argument: Argument
    suggestions: list[PassageSuggestion]


# Leave mixed dialogue, quotations, and marked turns to a human. A source
# reporting another person's words is different from that person speaking.
_SPEECH = re.compile(
    r"""["“”«»\u2018]|(?:^|\s)'\w|^\s*[-\u2013\u2014\[>]|(?<!\d):|:(?!\d)""", re.M
)
_INTRO = re.compile(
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
_CONJECTURE = re.compile(
    r"((?:I|We) (?:suspect|surmise|conjecture|hypothesize))(?: that)? (.+)\.", re.I
)
# In short fragments, "I suspect" may name a person rather than assess a claim.
_CLAUSE = re.compile(
    r"^(?:I|we|she|he|they|you|it)\b|\b(?:is|am|are|was|were|will|has|had|have)\b", re.I
)
# "That" can introduce either a proposition or a suspect ("that man").
# For a longer phrase look for an overt predicate before offering a change.
_PREDICATE = re.compile(
    r"\s(?:still|often|already|usually|always|sometimes|recently)\s+\w+\b|"
    r"\s(?:\w{3,}ed|bought|made|took|gave|went|came|got|did|saw|lost|found|knew|said|"
    r"told|thought|wrote|sent|paid|sold|met|felt|ran|ate|chose)\s+\w+\s+\w+\b",
    re.I,
)
_NOT_REPORT = re.compile(
    r"\b(?:report(?:s|ed)? (?:for|to|at|on|in|back)\b|wrote (?:to|for)\b)", re.I
)
_AMBIGUOUS = re.compile(
    r"\b(?:of|for|if|may|might|could|perhaps|maybe|possible|possibly|plausible|"
    r"plausibly|likely|probably|certain|certainly|definitely|not|never|no)\b|n['\u2019]t\b",
    re.I,
)


def _metadata(graph: Argument, text: str) -> list[PassageSuggestion]:
    if _SPEECH.search(text):
        return []
    changes = []
    for key, loc in check_grounding(graph).items():
        c = graph.claims[key]
        quote = c.quote
        if (
            loc.location != "unique"
            or loc.start is None
            or loc.source_speaker
            or loc.blocked
            or c.question
            or c.qualifier
            or c.meaning
            or not quote
            or not (loc.quote == quote == c.proposition)
            or not quote.endswith(".")
            or re.search(r"[.?!;\n]", quote[:-1])
        ):
            continue
        before = text[: loc.start].rstrip()
        if before and before[-1] not in ".!?":
            continue
        who = c.speaker
        if who:
            if who.casefold() in {"i", "we", "you", "he", "she", "they", "it"}:
                continue
            match = re.search(r"(?<!\w)" + re.escape(who) + r"(?!\w)", quote, re.I)
            if (
                not match
                or not _INTRO.fullmatch(quote[: match.start()])
                or not _REPORT.match(quote, match.end())
                or _NOT_REPORT.search(quote, match.end())
            ):
                continue
            changes.append(
                PassageSuggestion(
                    kind="reported_speaker",
                    claim=key,
                    original_speaker=who,
                    cue=match[0],
                    start=loc.start + match.start(),
                    end=loc.start + match.end(),
                )
            )
            c.speaker = None
        elif conjecture := _CONJECTURE.fullmatch(quote):
            clause = conjecture[2]
            words = len(clause.split())
            if (
                words < 4
                or _AMBIGUOUS.search(clause)
                or (not _CLAUSE.search(clause) and (words < 7 or not _PREDICATE.search(clause)))
            ):
                continue
            changes.append(
                PassageSuggestion(
                    kind="conjecture",
                    claim=key,
                    cue=conjecture[1],
                    start=loc.start,
                    end=loc.start + conjecture.end(1),
                )
            )
            c.meaning = Proposition(modality="plausible")
    return changes


# A rule adopted by an actor or a reported practice can itself be withdrawn.
# General inferential maxims and mere conditional phrasing are insufficient.
_PRACTICE = re.compile(
    r"\b(?:polic(?:y|ies)|rules?|by-?laws?|charter|regulations?|statutes?|legislation|"
    r"agreement|custom|tradition|protocol|committed|agreed|adopted|promis(?:e|ed)|"
    r"pledged|undertook|vowed|stipulat(?:es?|ed)|ratified|mandated|"
    r"typically|normally|usually|traditionally|habitually|customarily|routinely|"
    r"in practice|as a rule)\b",
    re.I,
)
_PRINCIPLE = re.compile(
    r"\b(?:in general|in principle|generally speaking|as a general|should|ought|"
    r"sufficient|necessary|justif(?:y|ies|ied)|reason to|reason for|feasible|"
    r"implies|means that|it follows|is enough|are enough)\b",
    re.I,
)


def _rules(graph: Argument) -> tuple[Argument, list[PassageSuggestion]]:
    changes = []
    for sid, loc in check_warrants(graph).items():
        step = graph.steps[sid]
        q = step.warrant_quote
        if (
            not q
            or not (step.warrant == loc.quote == q)
            or loc.location != "unique"
            or loc.start is None
            or loc.end is None
            or loc.issues
            or step.force != "defeasible"
            or step.qualifier
            or step.question
            or step.backing
            or not _PRACTICE.search(q)
            or _PRINCIPLE.search(q)
        ):
            continue
        candidate = graph.model_copy(deep=True)
        # Source anchoring permits whitespace changes. Do not turn another
        # rendering of that same sentence into a second required input.
        existing = [
            k for k, c in graph.claims.items() if c.quote and c.quote.split() == q.split()
        ]
        if len(existing) > 1:
            continue
        if existing:
            key = existing[0]
            claim = graph.claims[key]
            if (
                claim.quote != q
                or claim.proposition != q
                or claim.speaker != loc.source_speaker
                or claim.meaning
                or claim.qualifier
                or claim.question
                or claim.layer != step.layer
                or claim.available_on != step.available_on
                or claim.depends_on != step.depends_on
                or claim.selector != step.warrant_selector
            ):
                continue
        else:
            occupied = graph.claims.keys() | graph.steps.keys() | graph.objections.keys()
            key = next(
                f"rule{i}" for i in range(1, len(occupied) + 2) if f"rule{i}" not in occupied
            )
            candidate.claims[key] = Claim(
                proposition=q,
                quote=q,
                speaker=loc.source_speaker,
                selector=step.warrant_selector,
                layer=step.layer,
                available_on=step.available_on,
                depends_on=step.depends_on,
            )
        edited = candidate.steps[sid]
        if key not in edited.inputs:
            edited.premises.append(key)
        edited.warrant = edited.warrant_quote = edited.warrant_selector = None
        edited.warrant_origin = "reconstructed"
        try:
            graph = Argument.model_validate(candidate)
        except ValueError:
            # Reusing an existing claim can introduce a support cycle.
            continue
        changes.append(
            PassageSuggestion(
                kind="local_rule", claim=key, step=sid, cue=q, start=loc.start, end=loc.end
            )
        )
    return graph, changes


def suggest_passage_edits(
    argument: Argument, *, include_rules: bool = False
) -> PassageSuggestions:
    """Return a review copy and exact source cues, preserving the input graph.

    By default only narrative speaker and conjecture fields may change.
    include_rules also permits moving a quoted warrant to a required premise.
    Review those edits before using them. They can change the verdict.
    """
    graph = Argument.model_validate(argument).model_copy(deep=True)
    changes: list[PassageSuggestion] = []
    if graph.source and not graph.source.speaker:
        changes.extend(_metadata(graph, graph.source.text))
    if graph.source and include_rules:
        graph, extra = _rules(graph)
        changes.extend(extra)
    return PassageSuggestions(argument=graph, suggestions=changes)
