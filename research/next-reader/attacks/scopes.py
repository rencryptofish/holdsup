"""Research-only suggestions for inspecting objection scope in prose drafts.

These policies make alternative annotations, never evidence judgments. The narrower policies
look for syntactic support before suggesting an edit. The others check assumptions about
how an annotator treats an unelaborated factual challenge. No gold inputs or model calls.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from holdsup import Argument


def _terms(pattern: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + pattern + r")\b", re.I)


# A statement about an account is different from a claim with a source attribution.
# In "X reports P" we can question the report without settling P. In "P, according to X",
# an attack might directly deny P even when X's testimony is immaterial.
_ACCOUNT = _terms(
    r"says?|said|tells?|told|reports?|reported|recalled|recalls?|remembers?|remembered|"
    r"insists?|insisted|objects?|objected|claims?|claimed|maintains?|maintained|"
    r"testif(?:y|ies|ied)|alleges?|alleged|by (?:my|our|his|her|their|your) (?:reckoning|count|estimate|calculation)|"
    r"(?:my|our|your|their|his|her|[\w]+['\u2019]s) (?:tally|count|account|estimate|measurements?)"
)
_REPORT = _terms(
    r"report|measurement|poll|survey|ballot|tally|inventory|register|testimony|"
    r"account|ledger|catalogue?|statement|affidavit|notice|record|document|letter|agreement|"
    r"recording|footage|list|sign|log|entry|diary|contract|certificate|policy"
)
_CHALLENGE = _terms(
    r"unreliable|misread|misquoted|incorrectly|misstated|falsified|forged|fake|forgery|"
    r"incomplete|mistranscribed|misleading|uncorroborated|fabricated|outdated|miscounted"
)
_MEASUREMENT = _terms(
    r"measured|estimated|tested|surveyed|calculated|counted|recorded|weighed|assessed|"
    r"evaluated|inspected|checked|sampled|rated|examined|diagnosed"
)
_OPEN = _terms(
    r"however established|no matter how|regardless|independent(?:ly)?|"
    r"any source|any evidence|doesn['\u2019]t matter"
)


# Guarded variants distinguish a claim about a source or testimony from
# a plain assertion with an incidental attribution. Scope is still ambiguous.
_ATTRIBUTED = _terms(
    r"says|said|tells|told|reports that|reported|recalls|recalled|remembers|remembered|"
    r"insists|insisted|objects that|objected|claims that|claimed|maintains that|maintained|"
    r"testifies|testified|alleges|alleged|by (?:my|our|his|her|their|your) (?:reckoning|count|estimate|calculation)|"
    r"(?:my|our|your|their|his|her|[\w]+['\u2019]s) (?:tally|count|estimate|measurements?)"
)
_DOCUMENT = _terms(
    r"(?:is|was|were|are|be) (?:an? |the )?(?:report|measurement|poll|survey|ballot|tally|"
    r"inventory|register|testimony|account|record|estimate)|"
    r"(?:shows?|records?|reports?|lists?|puts?|claims?|suggests?|notes?|identif(?:ies|y)|"
    r"states?|allows?|forbids?|requires?|permits?|prohibits?)"
)
_REBUTTAL = _terms(
    r"even if|no matter|however (?:proved|established)|independent(?:ly)?|regardless|"
    r"any source|any evidence|whether or not|cannot be true|impossible|never happened"
)
_COMPARISON = _terms(
    r"but|however|unless|on the other hand|give up|oppose|opposed|should|ought|must|"
    r"cannot|never|not|neither|no one|nothing|impossible|isn['\u2019]t|didn['\u2019]t"
)


def _direct(target: str) -> bool:
    return bool(
        _ATTRIBUTED.search(target) or (_REPORT.search(target) and _DOCUMENT.search(target))
    )


def _account_as_claim(quote: str) -> bool:
    # A noun like "a report" cannot also serve as its own governing verb.
    return bool(
        _ATTRIBUTED.search(quote)
        or any(
            noun.span() != verb.span()
            for noun in _REPORT.finditer(quote)
            for verb in _DOCUMENT.finditer(quote)
        )
    )


def _shared_source(target: str, reply: str) -> bool:
    return bool(
        set(_REPORT.findall(target.casefold())) & set(_REPORT.findall(reply.casefold()))
    )


@dataclass(frozen=True)
class Edit:
    oid: str
    field: str
    old: str | None
    new: str
    reason: str


def inspect(g: Argument, rules: frozenset[str]) -> list[Edit]:
    def quoted(key: str) -> str:
        c = g.claims[key]
        return (c.quote or "") if c.origin == "stated" else ""

    def incoming(key: str) -> list[str]:
        return [sid for sid, s in g.steps.items() if s.conclusion == key]

    def attacked(key: str) -> bool:
        return any(o.target == key for o in g.objections.values())

    attackers = {o.by for o in g.objections.values()}
    opposition_inputs = {
        p for s in g.steps.values() if s.conclusion in attackers for p in s.inputs
    }
    edits = []
    for oid, o in g.objections.items():
        if o.kind == "rebut" and o.target != g.thesis and not incoming(o.target):
            if not (quoted(o.target) and quoted(o.by)):
                continue
            checks = [
                (
                    "testimony",
                    _account_as_claim(quoted(o.target)) and not _REBUTTAL.search(quoted(o.by)),
                ),
                (
                    "dispute",
                    attacked(o.by)
                    and _account_as_claim(quoted(o.by))
                    and not _REBUTTAL.search(quoted(o.by))
                    and not _COMPARISON.search(quoted(o.target)),
                ),
                ("direct", _direct(quoted(o.target)) and not _REBUTTAL.search(quoted(o.by))),
                (
                    "answer",
                    _direct(quoted(o.by))
                    and not (
                        _REBUTTAL.search(quoted(o.by))
                        or _COMPARISON.search(quoted(o.by))
                        or _COMPARISON.search(quoted(o.target))
                    ),
                ),
                ("account", bool(_ACCOUNT.search(quoted(o.target)))),
                ("record", bool(_REPORT.search(quoted(o.target)))),
                ("rival", o.target in opposition_inputs),
                ("all", True),
            ]
            for reason, eligible in checks:
                if reason in rules and eligible:
                    edits.append(Edit(oid, "kind", o.kind, "undermine", reason))
                    break
        if rules.intersection({"forgery", "source"}) and o.kind == "undercut":
            step = g.steps[o.target]
            if len(step.inputs) == 1 and _CHALLENGE.search(quoted(o.by)):
                basis = step.inputs[0]
                if (
                    not incoming(basis)
                    and _REPORT.search(quoted(basis))
                    and ("forgery" in rules or _shared_source(quoted(basis), quoted(o.by)))
                    and o.by != basis
                    and not any(
                        z.by == o.by and z.target == basis for z in g.objections.values()
                    )
                ):
                    edits.append(Edit(oid, "kind", o.kind, "undermine", "forgery"))
                    edits.append(Edit(oid, "target", o.target, basis, "forgery"))
        if "measurement" in rules and o.via is None:
            routes = incoming(o.by)
            if len(routes) == 1 and attacked(routes[0]) and not _OPEN.search(quoted(o.by)):
                sid = routes[0]
                step = g.steps[sid]
                if len(step.inputs) == 1 and _MEASUREMENT.search(quoted(step.inputs[0])):
                    edits.append(Edit(oid, "via", None, sid, "measurement"))
    return edits


def propose(g: Argument, rules: frozenset[str]) -> tuple[Argument, list[Edit]]:
    changes = inspect(g, rules)
    if not changes:
        return g, []
    other = g.model_copy(deep=True)
    for e in changes:
        setattr(other.objections[e.oid], e.field, e.new)
    return Argument.model_validate(other), changes
