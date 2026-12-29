"""Auditable pairwise comparisons. No claim, evidence, or speaker is merged."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from itertools import combinations, islice
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from ._meaning import (
    CONDITION,
    NEGATION,
    QUALIFIED,
    REPORT,
    canonical,
    paraphrases,
    reversed_direction,
    reversed_polarity,
    scale,
    words,
)
from .grounding import Grounding, check_grounding
from .models import Argument, ById, Claim, Day, Id, Interval, Model, Proposition, Text
from .provenance import _digest

Relation = Literal["equivalent", "overlap", "contradiction", "distinct", "unassessed"]


class MeaningComparison(Model):
    relation: Relation
    method: str
    reason: str
    differences: list[str] = Field(default_factory=list)


class ClaimRef(Model):
    document: Id
    claim: Id


class IdentityPair(Model):
    left: ClaimRef
    right: ClaimRef

    @model_validator(mode="after")
    def different(self) -> Self:
        if self.left == self.right:
            raise ValueError("select two different claims")
        return self


class IdentityDecision(Model):
    """An independent judgment about one revision of a pair."""

    pair: IdentityPair
    revision: Text
    relation: Relation
    reviewer: Text
    reason: Text
    reviewed_on: Day | None = None


class IdentityQuery(Model):
    documents: ById[Argument] = Field(min_length=1)
    pairs: list[IdentityPair] | None = Field(default=None, min_length=1)
    decisions: list[IdentityDecision] = Field(default_factory=list)
    max_pairs: int = Field(default=1_000, ge=1, le=100_000)


class IdentityMatch(Model):
    pair: IdentityPair
    revision: str
    comparison: MeaningComparison
    decision: IdentityDecision | None = None
    relation: Relation


class IdentityResult(Model):
    matches: list[IdentityMatch]
    complete: bool
    total_pairs: int
    unassessed: int


@dataclass(frozen=True)
class _Range:
    lower: Fraction | None
    upper: Fraction | None
    lower_closed: bool = True
    upper_closed: bool = True

    def before(self, other: _Range) -> bool:
        if self.upper is None or other.lower is None:
            return False
        return self.upper < other.lower or (
            self.upper == other.lower and not (self.upper_closed and other.lower_closed)
        )

    def complement(self) -> tuple[_Range, ...]:
        pieces = []
        if self.lower is not None:
            pieces.append(_Range(None, self.lower, True, not self.lower_closed))
        if self.upper is not None:
            pieces.append(_Range(self.upper, None, not self.upper_closed))
        return tuple(pieces)


def _amounts(p: Proposition) -> tuple[str, tuple[_Range, ...]] | None:
    """Only ordered, one-dimensional numeric predicates have interval semantics."""
    dimension, factor = scale(p.unit or "") or (p.unit or "", Fraction(1))
    value = p.value
    relation = (p.relation or "=").casefold()
    if isinstance(value, Interval):
        region = _Range(
            None if value.lower is None else factor * Fraction(str(value.lower)),
            None if value.upper is None else factor * Fraction(str(value.upper)),
            value.lower is None or value.lower_inclusive,
            value.upper is None or value.upper_inclusive,
        )
    elif (
        value is None
        or isinstance(value, bool)
        or (isinstance(value, str) and not re.fullmatch(r"-?\d{1,64}(?:\.\d{1,64})?", value))
    ):
        return None
    else:
        point = Fraction(str(value)) * factor
        if relation in {"is", "equals", "=", "=="}:
            region = _Range(point, point)
        elif relation in {">", ">=", "at least", "greater than"}:
            region = _Range(point, None, relation in {">=", "at least"})
        elif relation in {"<", "<=", "at most", "less than"}:
            region = _Range(None, point, True, relation in {"<=", "at most"})
        else:
            return None
    return dimension, region.complement() if p.polarity == "negative" else (region,)


def _numeric(a: Proposition, b: Proposition) -> Relation | None:
    if isinstance(a.value, Interval) or isinstance(b.value, Interval):
        # "Added [1, 2]" and "removed [1, 2]" need a predicate check.
        predicates = {
            "is",
            "equals",
            "=",
            "==",
            "at least",
            "at most",
            "greater than",
            "less than",
            ">",
            ">=",
            "<",
            "<=",
        }
        if a.relation != b.relation and not all(
            (r or "=").casefold() in predicates for r in [a.relation, b.relation]
        ):
            return None
    left, right = _amounts(a), _amounts(b)
    if not left or not right or left[0] != right[0]:
        return None
    if left[1] == right[1]:
        return "equivalent"
    if all(x.before(y) or y.before(x) for x in left[1] for y in right[1]):
        return "contradiction"
    return "overlap"


def _fields(c: Claim) -> dict[str, Any]:
    fields = c.meaning.model_dump(exclude_none=True, exclude_defaults=True) if c.meaning else {}
    if c.event_on:
        fields["event_on"] = c.event_on
    if c.qualifier:
        fields["qualifier"] = c.qualifier
    return fields


def _different(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return left is not right
    if isinstance(left, str) and isinstance(right, str):
        return left.split() != right.split()
    return bool(left != right)


_PERSON = re.compile(
    r"\b(?:I|my|we|our|you|they|them|their|he|she|it|this|these|those|here)\b", re.I
)
_RELATIVE = re.compile(
    r"\b(?:today|tomorrow|yesterday|now|(?:next|last|this) (?:week|month|year))\b", re.I
)
_COUNT = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?![\w.])")
_BOUND = re.compile(
    r"(?:<|>|=|\b(?:at least|at most|less than|more than|between|up to|over|under)\b)"
)
_QUANTITY = {"relation", "value", "unit", "polarity"}
_SCOPE = {
    "period",
    "population",
    "denominator",
    "scenario",
    "deadline",
    "quantifier",
    "modality",
    "qualifier",
}


def _unresolved(c: Claim) -> bool:
    if _RELATIVE.search(c.proposition) and not (
        c.event_on or (c.meaning and (c.meaning.period or c.meaning.deadline))
    ):
        return True
    return bool(_PERSON.search(c.proposition) and not (c.meaning and c.meaning.subject))


def _report(c: Claim) -> bool:
    return bool(
        c.kind.casefold() in {"attribution", "report", "reported speech"}
        or (c.meaning and c.meaning.attribution)
        or REPORT.search(c.proposition)
    )


def _factual(c: Claim) -> bool:
    return not (
        _report(c)
        or c.kind.casefold() in {"recommendation", "value", "prediction"}
        or (c.meaning and c.meaning.modality not in {None, "asserted", "certain"})
        or c.qualifier
        or QUALIFIED.search(c.proposition)
        or CONDITION.search(c.proposition)
        or "?" in c.proposition
    )


def _different_counts(a: str, b: str) -> bool:
    """One changed exact amount in an otherwise identical unqualified frame."""
    x, y = canonical(a), canonical(b)
    if _BOUND.search(x) or _BOUND.search(y) or NEGATION.search(x) or NEGATION.search(y):
        return False
    if re.search(r"\b(?:19|20|21)\d{2}\b", a + " " + b):
        return False
    lhs, rhs = _COUNT.findall(x), _COUNT.findall(y)
    return (
        len(lhs) == len(rhs) == 1
        and Decimal(lhs[0]) != Decimal(rhs[0])
        and _COUNT.sub("@", x) == _COUNT.sub("@", y)
    )


def compare_claims(
    left: Claim | dict[str, Any],
    right: Claim | dict[str, Any],
    *,
    same_context: bool = False,
) -> MeaningComparison:
    """Compare two readings without treating matching annotations as proof.

    Set same_context only for readings of the same passage and occurrence.
    The comparison does not verify either reading against an original source.
    """
    a, b = Claim.model_validate(left), Claim.model_validate(right)
    x, y = a.proposition, b.proposition
    af, bf = _fields(a), _fields(b)
    changes = {key for key in af.keys() | bf.keys() if _different(af.get(key), bf.get(key))}

    def result(relation: Relation, method: str, reason: str) -> MeaningComparison:
        return MeaningComparison(
            relation=relation, method=method, reason=reason, differences=sorted(changes)
        )

    if "unresolved" in af or "unresolved" in bf:
        return result(
            "unassessed",
            "unresolved",
            "An interpretation explicitly leaves a field unresolved.",
        )
    if _report(a) != _report(b):
        return result(
            "distinct",
            "attribution",
            "An attribution and the event it describes are separate claims.",
        )
    if "attribution" in changes or (_report(a) and a.speaker != b.speaker):
        return result(
            "distinct",
            "attribution",
            "The source of the reported assertion differs or is unspecified.",
        )
    if not same_context and (_unresolved(a) or _unresolved(b)):
        return result(
            "unassessed",
            "context",
            "Resolve references to people, events or relative dates across documents.",
        )
    if "subject" in changes or "event_on" in changes:
        return result(
            "distinct", "scope", "The stated subject or event date differs or is unspecified."
        )
    same_text = paraphrases(x, y)
    same_subject = bool(af.get("subject") and af.get("subject") == bf.get("subject"))
    if changes & _SCOPE:
        if changes & {"period", "scenario", "denominator"}:
            return result("distinct", "scope", "The periods, scenarios or denominators differ.")
        if same_text or (
            same_subject and af.get("relation") and af.get("relation") == bf.get("relation")
        ):
            return result(
                "overlap", "scope", "A common statement has different scope or qualifications."
            )
        return result(
            "unassessed", "scope", "Resolve the changed scope before comparing predicates."
        )
    factual = _factual(a) and _factual(b)
    if not changes and same_text:
        if words(x) == words(y):
            return result("equivalent", "text", "Wording and supplied fields agree.")
        return result(
            "equivalent", "paraphrase", "A supported paraphrase preserves the supplied fields."
        )
    if same_subject and a.meaning and b.meaning and changes <= _QUANTITY:
        if (
            factual
            and a.meaning.relation
            and a.meaning.relation == b.meaning.relation
            and isinstance(a.meaning.value, bool)
            and isinstance(b.meaning.value, bool)
            and changes <= {"value", "polarity"}
            and (a.meaning.value ^ (a.meaning.polarity == "negative"))
            != (b.meaning.value ^ (b.meaning.polarity == "negative"))
        ):
            return result(
                "contradiction",
                "predicate",
                "The same Boolean predicate has opposite truth values.",
            )
        relation = _numeric(a.meaning, b.meaning)
        if relation == "equivalent" and same_text:
            return result(relation, "quantity", "The wording and exact scaled ranges agree.")
        if relation == "overlap" and factual:
            return result(relation, "quantity", "The exact scaled ranges intersect but differ.")
        if relation == "contradiction" and factual:
            return result(
                relation, "quantity", "The exact scaled ranges of this quantity are disjoint."
            )
    if changes <= {"polarity"} and reversed_polarity(x, y):
        return result(
            "contradiction" if factual else "distinct",
            "polarity",
            "The same predicate has opposite polarity.",
        )
    if changes <= {"polarity"} and reversed_direction(x, y):
        exclusive = factual and not (NEGATION.search(x) or NEGATION.search(y))
        return result(
            "contradiction" if exclusive else "distinct",
            "direction",
            "The direction changed within the same verbal frame.",
        )
    if factual and changes <= {"unit", "value"} and _different_counts(x, y):
        return result(
            "contradiction",
            "quantity",
            "The same unqualified measure has two different exact values.",
        )
    if changes:
        return result(
            "unassessed", "fields", "Review differences in the supplied interpretations."
        )
    return result(
        "unassessed",
        "text",
        "No implemented rule establishes the relation between these wordings.",
    )


_Key = tuple[str, str]
_PairKey = tuple[_Key, _Key]


def _key(pair: IdentityPair) -> _PairKey:
    a = (pair.left.document, pair.left.claim)
    b = (pair.right.document, pair.right.claim)
    return (a, b) if a < b else (b, a)


def _all_pairs(documents: dict[str, Argument]) -> Iterator[IdentityPair]:
    for a, b in combinations(sorted(documents), 2):
        for i in sorted(documents[a].claims):
            for j in sorted(documents[b].claims):
                yield IdentityPair(
                    left=ClaimRef(document=a, claim=i), right=ClaimRef(document=b, claim=j)
                )


def _compare_anchored(
    pair: IdentityPair,
    docs: dict[str, Argument],
    cache: dict[str, dict[str, Grounding]],
) -> MeaningComparison:
    """Keep a disputed extraction out of automated cross-document links."""
    claims = []
    spans = []
    for ref in [pair.left, pair.right]:
        arg = docs[ref.document]
        if ref.document not in cache:
            cache[ref.document] = check_grounding(arg)
        anchor = cache[ref.document][ref.claim]
        if anchor.location == "ambiguous" or anchor.issues:
            fields = sorted({i.field for i in anchor.issues})
            return MeaningComparison(
                relation="unassessed",
                method="grounding",
                reason=f"Resolve grounding of {ref.document}/{ref.claim} before comparing readings.",
                differences=fields,
            )
        spans.append(anchor)
        claim = arg.claims[ref.claim]
        if _report(claim) and not claim.speaker and anchor.source_speaker:
            claim = claim.model_copy(update={"speaker": anchor.source_speaker})
        claims.append(claim)
    same = (
        pair.left.document == pair.right.document
        and spans[0].location == spans[1].location == "unique"
        and (spans[0].start, spans[0].end) == (spans[1].start, spans[1].end)
    )
    return compare_claims(claims[0], claims[1], same_context=same)


def compare_identity(query: IdentityQuery | dict[str, Any]) -> IdentityResult:
    """Compare selected pairs, or enumerate cross-document pairs in stable order.

    Decisions attach to the content of both documents. Incomplete enumeration is
    visible and unused, stale or duplicate judgments are rejected.
    """
    spec = IdentityQuery.model_validate(query)
    docs = spec.documents
    if spec.pairs is not None:
        seen: set[_PairKey] = set()
        for pair in spec.pairs:
            key = _key(pair)
            if key in seen:
                raise ValueError(f"duplicate pair: {key}")
            for document, claim in key:
                if document not in docs or claim not in docs[document].claims:
                    raise ValueError(f"unknown document or claim: {document}/{claim}")
            seen.add(key)
        requested = iter(spec.pairs)
        total = len(spec.pairs)
    else:
        if len(docs) < 2:
            raise ValueError("supply at least two documents or select specific pairs")
        requested = _all_pairs(docs)
        sizes = [len(doc.claims) for doc in docs.values()]
        total = (sum(sizes) ** 2 - sum(n * n for n in sizes)) // 2
    decisions = {_key(d.pair): d for d in spec.decisions}
    if len(decisions) != len(spec.decisions):
        raise ValueError("duplicate identity decision")
    revisions = {doc: _digest(arg) for doc, arg in docs.items()}
    grounding: dict[str, dict[str, Grounding]] = {}
    matches = []
    for pair in islice(requested, spec.max_pairs):
        key = _key(pair)
        revision = _digest([[d, k, revisions[d]] for d, k in key])
        decision = decisions.pop(key, None)
        if decision and decision.revision != revision:
            raise ValueError(f"stale identity decision for {key}")
        comparison = _compare_anchored(pair, docs, grounding)
        matches.append(
            IdentityMatch(
                pair=pair,
                revision=revision,
                comparison=comparison,
                decision=decision,
                relation=decision.relation if decision else comparison.relation,
            )
        )
    if decisions:
        raise ValueError("identity decisions must refer to evaluated pairs")
    return IdentityResult(
        matches=matches,
        complete=total == len(matches),
        total_pairs=total,
        unassessed=sum(m.relation == "unassessed" for m in matches),
    )
