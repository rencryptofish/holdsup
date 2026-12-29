"""Independent, versioned source documents for extractions and evidence links.

A binding remembers an inspection. It neither authenticates the document nor
verifies the truth of a proposition. The library never follows a citation URL.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Self

from pydantic import Field, StringConstraints, TypeAdapter, model_validator

from ._meaning import paraphrases
from ._passages import (
    DocumentText,
    Locator,
    Mark,
    cover_document,
)
from ._passages import Passage as Passage
from ._passages import PassageDecision as PassageDecision
from ._passages import SourceCoverage as SourceCoverage
from .grounding import check_passage
from .models import (
    Argument,
    ById,
    Claim,
    Day,
    Evidence,
    Model,
    Review,
    Selector,
    Stance,
    Text,
)
from .provenance import finding_ids

Hash = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Status = Literal["checked", "incomplete", "conflict", "stale"]
Role = Literal["argument", "evidence", "both"]
Medium = Literal["text", "transcription"]


def _digest(*items: Any) -> str:
    value = json.dumps(
        items, sort_keys=True, separators=(",", ":"), default=lambda obj: obj.model_dump()
    )
    return hashlib.sha256(value.encode()).hexdigest()


class SourceDocument(Model):
    """One independently supplied snapshot. Revision is the exact UTF-8 text SHA-256."""

    role: Role = "argument"
    medium: Medium = "text"
    title: Text | None = None
    speaker: Text | None = None
    context: Text | None = None
    url: Text | None = None
    snapshot: Text | None = None
    published_on: Day | None = None
    scope: Literal["full", "excerpt"] = "full"
    text: Text | None = None
    revision: Hash | None = None
    unavailable_reason: Text | None = None

    @model_validator(mode="after")
    def valid_source(self) -> Self:
        if self.unavailable_reason and (self.text is not None or self.revision is not None):
            raise ValueError("an unavailable source cannot also supply text or a revision")
        if self.medium == "transcription" and not (self.snapshot and self.context):
            raise ValueError(
                "a transcription requires an original snapshot and attribution context"
            )
        return self

    def content_revision(self) -> str | None:
        if self.text is None:
            return self.revision
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()

    def signature(self) -> str:
        return _digest(self.model_dump(exclude={"text", "revision"}), self.content_revision())


class SourceAttestation(Model):
    """Review of the specified reading or finding stance, sealed by bind_sources."""

    decision: Literal["accepted", "rejected", "open"]
    evaluator: Text
    reason: Text
    reviewed_on: Day


class SourceRef(Locator):
    """Use the item's own quote by default. A second quote cannot replace it."""

    attestation: SourceAttestation | None = None


class SourceCheck(Model):
    status: Status = "incomplete"
    document: str | None = None
    medium: Medium | None = None
    revision: Hash | None = None
    quote_revision: Hash | None = None
    archived: bool = False
    location: Literal[
        "unique", "missing", "ambiguous", "no_quote", "no_source", "unavailable"
    ] = "no_source"
    start: int | None = None
    end: int | None = None
    speaker: str | None = None
    context: str | None = None
    meaning: Literal["verbatim", "reviewed", "unassessed", "conflict"] = "unassessed"
    declared_stance: Stance | None = None
    stance_check: Literal["consistent", "reviewed", "unassessed", "conflict"] | None = None
    attestation: SourceAttestation | None = None
    issues: list[str] = Field(default_factory=list)


class DocumentCheck(Model):
    revision: Hash | None
    snapshot: str | None
    url: str | None
    role: Role
    medium: Medium
    context: str | None
    scope: Literal["full", "excerpt"]
    published_on: Day | None
    unavailable_reason: str | None = None
    status: Literal["current", "archived", "stale", "unavailable", "future"]


class _LinkReceipt(Model):
    digest: Hash
    check: SourceCheck


class _CoverageReceipt(Model):
    digest: Hash
    coverage: SourceCoverage


class SourceBinding(Model):
    """Independent receipts keep edits to one link from invalidating unrelated links."""

    version: Literal[1] = 1
    documents: dict[str, Hash] = Field(default_factory=dict)
    links: dict[str, _LinkReceipt] = Field(default_factory=dict)
    coverage: dict[str, _CoverageReceipt] = Field(default_factory=dict)


class SourcePack(Model):
    documents: ById[SourceDocument] = Field(default_factory=dict)
    claims: ById[SourceRef] = Field(default_factory=dict)
    warrants: ById[SourceRef] = Field(default_factory=dict)
    # Anonymous legacy findings have content IDs starting with '@'.
    findings: dict[Text, SourceRef] = Field(default_factory=dict)
    passages: list[PassageDecision] = Field(default_factory=list)
    binding: SourceBinding | None = None

    def without_text(self) -> SourcePack:
        """Return a portable receipt. Explicit quote fields and reviewer reasons remain."""
        if not self.binding:
            raise ValueError("bind sources before removing document text")
        result = SourcePack.model_validate(self)
        for key, document in result.documents.items():
            revision = document.content_revision()
            if self.binding.documents.get(key) != document.signature() or (
                document.revision and revision != document.revision
            ):
                raise ValueError(f"document {key!r} changed after inspection")
            document.revision = revision
            document.text = None
        return result


class SourceAudit(Model):
    status: Status = "checked"
    input_revision: Hash
    documents: dict[str, DocumentCheck] = Field(default_factory=dict)
    claims: dict[str, SourceCheck] = Field(default_factory=dict)
    warrants: dict[str, SourceCheck] = Field(default_factory=dict)
    findings: dict[str, SourceCheck] = Field(default_factory=dict)
    blocked_claims: list[str] = Field(default_factory=list)
    blocked_steps: list[str] = Field(default_factory=list)
    blocked_findings: list[str] = Field(default_factory=list)
    stale_coverage: list[str] = Field(default_factory=list)
    coverage: SourceCoverage = Field(default_factory=SourceCoverage)
    warnings: list[str] = Field(default_factory=list)


@dataclass
class _Document:
    data: SourceDocument
    signature: str
    check: DocumentCheck
    source: DocumentText | None


def _document(
    key: str, document: SourceDocument, binding: SourceBinding | None, as_of: Day | None
) -> _Document:
    revision = document.content_revision()
    signature = document.signature()
    check = DocumentCheck(
        revision=revision,
        snapshot=document.snapshot,
        url=document.url,
        role=document.role,
        medium=document.medium,
        context=document.context,
        scope=document.scope,
        published_on=document.published_on,
        unavailable_reason=document.unavailable_reason,
        status="current",
    )
    if (document.revision and document.revision != revision) or (
        binding and binding.documents.get(key) != signature
    ):
        check.status = "stale"
    elif as_of and document.published_on and document.published_on > as_of:
        check.status = "future"
    elif document.text is None:
        check.status = "archived" if binding and revision else "unavailable"
    return _Document(
        document, signature, check, DocumentText(document.text) if document.text else None
    )


@dataclass
class _Subject:
    key: str
    group: Literal["claims", "warrants", "findings"]
    statement: Claim | str | None
    revision: str
    quote: str | None
    selector: Selector | None
    finding: Evidence | None = None

    @property
    def token(self) -> str:
        return f"{self.group}:{self.key}"


def _subjects(arg: Argument, rev: Review) -> list[_Subject]:
    subjects = [
        _Subject(key, "claims", claim, _digest(claim), claim.quote, claim.selector)
        for key, claim in arg.claims.items()
        if claim.origin == "stated"
    ]
    for key, step in arg.steps.items():
        if step.warrant_origin == "stated":
            endpoints = {cid: arg.claims[cid] for cid in [*step.inputs, step.conclusion]}
            subjects.append(
                _Subject(
                    key,
                    "warrants",
                    step.warrant,
                    _digest(step, endpoints),
                    step.warrant_quote,
                    step.warrant_selector,
                )
            )
    keys = finding_ids(rev)
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate evidence ID")
    for key, item in zip(keys, rev.evidence, strict=True):
        claim = arg.claims.get(item.claim)
        subjects.append(
            _Subject(key, "findings", claim, _digest(item, claim), item.quote, None, item)
        )
    return subjects


def _base(url: str) -> str:
    return url.partition("#")[0]


def _reference(
    subject: _Subject, pack: SourcePack, documents: dict[str, _Document]
) -> SourceRef | None:
    explicit: dict[str, SourceRef] = getattr(pack, subject.group)
    if subject.key in explicit:
        return explicit[subject.key]
    if subject.finding:
        citation = subject.finding.source
        matches = [
            key
            for key, doc in documents.items()
            if doc.data.role != "argument"
            and (key == citation or (doc.data.url and _base(doc.data.url) == _base(citation)))
        ]
    elif "source" in documents and "source" not in pack.documents:
        matches = ["source"]
    else:
        matches = [key for key, doc in documents.items() if doc.data.role != "evidence"]
    return SourceRef(document=matches[0]) if len(matches) == 1 else None


def _verbatim(quote: str, statement: str) -> bool:
    return " ".join(quote.split()).removesuffix(".") == " ".join(
        statement.split()
    ).removesuffix(".")


def _meaning(
    check: SourceCheck,
    subject: _Subject,
    quote: str,
    *,
    whole: bool,
    signed_off: bool,
) -> None:
    statement = subject.statement
    if statement is None:
        check.issues.append("The finding's claim is no longer in the argument.")
        return
    proposition = statement.proposition if isinstance(statement, Claim) else statement
    same = _verbatim(quote, proposition)
    issues = check_passage(quote, statement, context=check.context)
    check.issues.extend(f"{item.field}: {item.reason}" for item in issues)
    stance = check.declared_stance
    if stance == "contradicts":
        # A polarity difference can be the reason for a contradictory finding.
        # Unit or population drift is not proof of opposition. Require explicit review.
        if paraphrases(quote, proposition) and (whole or not check.context or not issues):
            check.issues.append("A restatement of the claim is labeled as contradicting it.")
            check.status = "conflict"
            check.stance_check = "conflict"
            if same and whole and not issues:
                check.meaning = "verbatim"
        elif signed_off:
            check.meaning = "reviewed"
            check.stance_check = "reviewed"
        return
    if stance == "insufficient":
        if signed_off:
            check.meaning = "reviewed"
            check.stance_check = "reviewed"
        return
    if any(item.severity == "conflict" for item in issues):
        check.status = "conflict"
        check.meaning = "conflict"
        if stance:
            check.stance_check = "conflict"
    elif signed_off:
        check.meaning = "reviewed"
        if stance:
            check.stance_check = "reviewed"
    elif whole and same and not issues:
        check.meaning = "verbatim"
        if stance:
            check.stance_check = "consistent"


def _inspect_link(
    item: _Subject, ref: SourceRef | None, doc: _Document | None, bound: bool
) -> SourceCheck:
    finding = item.finding
    attestation = ref.attestation if ref else None
    check = SourceCheck(
        document=ref.document if ref else None,
        medium=doc.data.medium if doc else None,
        revision=doc.check.revision if doc else None,
        declared_stance=finding.stance if finding else None,
        stance_check="unassessed" if finding else None,
        attestation=attestation,
    )
    quote = item.quote or (ref.quote if ref else None)
    whole = False
    if ref is None or doc is None:
        check.issues.append("Supply a document reference for this item.")
    elif doc.source is None:
        check.location = "unavailable"
        check.issues.append(
            doc.data.unavailable_reason or "No document text or current location receipt."
        )
    elif quote is None and ref.start is None:
        check.location = "no_quote"
        check.issues.append("Supply a quote or exact offsets.")
    elif ref.quote and quote and ref.quote.split() != quote.split():
        check.location = "missing"
        check.status = "conflict"
        check.issues.append("The reference attempts to replace the item's quotation.")
    else:
        matches = ref.matches(doc.source.text, quote, item.selector)
        if len(matches) == 1:
            check.location = "unique"
            check.start, check.end = matches[0]
            quote = doc.source.text[check.start : check.end]
            check.quote_revision = hashlib.sha256(quote.encode("utf-8")).hexdigest()
            check.context, speaker, whole = doc.source.context(
                check.start, check.end, excerpt=doc.data.scope == "excerpt"
            )
            check.speaker = speaker or doc.data.speaker
        else:
            check.location = "ambiguous" if matches else "missing"
            check.issues.append("The quotation and locators must identify one exact passage.")

    if doc:
        if doc.data.role == ("argument" if finding else "evidence"):
            check.status = "conflict"
            check.issues.append("The document's declared role excludes this use.")
        if finding:
            if "://" in finding.source and _base(finding.source) != _base(doc.data.url or ""):
                check.status = "conflict"
                check.issues.append("The evidence URL does not match this document.")
        elif (
            isinstance(item.statement, Claim)
            and check.speaker
            and item.statement.speaker
            and item.statement.speaker.casefold() != check.speaker.casefold()
        ):
            check.status = "conflict"
            check.issues.append("The source names a different speaker.")
        if doc.data.scope == "excerpt":
            whole = False
            check.issues.append("Only an excerpt is available for context review.")
        if doc.data.medium == "transcription":
            whole = False
            check.issues.append(
                "The location refers to a transcription. Check the original separately."
            )

    signed_off = bool(bound and attestation and attestation.decision == "accepted")
    if quote:
        _meaning(
            check,
            item,
            quote,
            whole=whole,
            signed_off=signed_off and check.location == "unique",
        )
    if attestation and attestation.decision == "rejected":
        check.status = "conflict"
        check.issues.append("Reviewer rejected this interpretation or stance.")
    elif attestation and not signed_off:
        check.issues.append("A current, bound acceptance is required.")
    elif check.status == "incomplete" and check.location == "unique":
        if check.meaning in ("reviewed", "verbatim"):
            check.status = "checked"
        else:
            check.issues.append("Review the reading or evidence stance and bind the decision.")
    if (
        doc
        and attestation
        and doc.data.published_on
        and attestation.reviewed_on < doc.data.published_on
    ):
        check.status = "conflict"
        check.meaning = "unassessed"
        if finding:
            check.stance_check = "unassessed"
        check.issues.append("The attestation predates this document's publication.")
    if (
        doc
        and finding
        and finding.snapshot
        and finding.snapshot not in (doc.data.snapshot, check.revision)
    ):
        check.status = "stale"
        check.issues.append("The evidence snapshot differs from this revision.")
    return check


def _audited_link(
    item: _Subject,
    ref: SourceRef | None,
    doc: _Document | None,
    binding: SourceBinding | None,
    dependency: str,
    *,
    sealing: bool,
    as_of: Day | None,
) -> SourceCheck:
    previous = binding.links.get(item.token) if binding else None
    current = bool(previous and previous.digest == _digest(dependency, previous.check))
    if doc and doc.check.status == "archived" and previous and current:
        check = previous.check.model_copy(deep=True)
        check.archived = True
    else:
        check = _inspect_link(item, ref, doc, sealing or current)
    if (binding and not current) or (doc and doc.check.status == "stale"):
        check.status = "stale"
        check.issues.append("The document, target, reference or receipt changed.")
    elif as_of:
        dates = [check.attestation.reviewed_on if check.attestation else None]
        if item.finding:
            dates.extend((item.finding.reviewed_on, item.finding.evidence_date))
        if doc:
            dates.append(doc.data.published_on)
        if any(day and day > as_of for day in dates):
            check.status = "incomplete"
            check.issues.append(f"Source or review unavailable as of {as_of}.")
            if check.meaning == "reviewed":
                check.meaning = "unassessed"
            if check.stance_check == "reviewed":
                check.stance_check = "unassessed"
    return check


def _coverage(
    key: str,
    doc: _Document,
    decisions: list[PassageDecision],
    graph_ids: set[str],
    marks: list[Mark],
    *,
    stale: bool,
    previous: _CoverageReceipt | None,
) -> SourceCoverage:
    if doc.check.status == "archived" and not stale and previous:
        return previous.coverage
    if doc.source is None or doc.check.status == "future":
        return SourceCoverage(
            unavailable=[key],
            issues=[f"{key}: recheck stale coverage decisions."] if stale else [],
        )
    result = cover_document(
        key,
        doc.source,
        marks,
        [] if stale else decisions,
        graph_ids,
        excerpt=doc.data.scope == "excerpt",
    )
    if stale:
        result.complete = False
        result.issues.append(f"{key}: recheck stale coverage decisions.")
    return result


def _passage_targets(
    arg: Argument, nodes: dict[str, Model], decisions: list[PassageDecision]
) -> dict[str, Model | None]:
    """An explicit mapping to a step or objection also depends on its endpoints."""
    keys = {target for decision in decisions for target in decision.targets}
    for key in keys.intersection(arg.objections):
        objection = arg.objections[key]
        keys.update((objection.by, objection.target))
        if objection.via:
            keys.add(objection.via)
    for key in keys.intersection(arg.steps):
        step = arg.steps[key]
        keys.update([*step.inputs, step.conclusion])
    return {key: nodes.get(key) for key in sorted(keys)}


def _run(
    arg: Argument, rev: Review, pack: SourcePack, *, as_of: Day | None, sealing: bool
) -> tuple[SourceAudit, SourceBinding]:
    audit = SourceAudit(input_revision=_digest(arg, rev, pack, as_of))
    binding = pack.binding
    saved = SourceBinding()
    inputs = dict(pack.documents)
    if arg.source:
        if "source" in inputs:
            raise ValueError("document ID 'source' is reserved for the embedded source")
        inputs["source"] = SourceDocument.model_validate(arg.source.model_dump())
    documents = {k: _document(k, d, binding, as_of) for k, d in sorted(inputs.items())}
    stale = False
    for key, doc in documents.items():
        audit.documents[key] = doc.check
        saved.documents[key] = doc.signature
        if doc.check.status == "stale":
            stale = True
        if doc.check.status not in ("current", "archived"):
            audit.warnings.append(f"Document {key!r} is {doc.check.status}.")
        if sealing and doc.check.status != "current" and not doc.data.unavailable_reason:
            raise ValueError(f"binding requires current source text for document {key!r}")

    subjects = _subjects(arg, rev)
    tokens = {subject.token for subject in subjects}
    orphans = sorted(
        f"{group}:{key}"
        for group in ("claims", "warrants", "findings")
        for key in getattr(pack, group)
        if f"{group}:{key}" not in tokens
    )
    if orphans:
        if sealing:
            raise ValueError(f"references without a stated item or finding: {orphans}")
        stale |= binding is not None
        audit.warnings.append(f"References without a stated item or finding: {orphans}.")
    if binding and (
        binding.documents.keys() != documents.keys() or binding.links.keys() != tokens
    ):
        stale = True
        audit.warnings.append("The bound set of source documents or items changed.")

    conflict = False
    stale_coverage: set[str] = set()
    marks: dict[str, list[Mark]] = defaultdict(list)
    dependencies: dict[str, dict[str, str]] = defaultdict(dict)
    for item in subjects:
        ref = _reference(item, pack, documents)
        document = documents.get(ref.document) if ref else None
        dependency = _digest(
            item.token, item.revision, ref, document.signature if document else None
        )
        check = _audited_link(
            item, ref, document, binding, dependency, sealing=sealing, as_of=as_of
        )
        # Repeating the author's own passage is evidence of what the author
        # said. A reviewer must justify using it as support for the proposition.
        if item.finding and check.stance_check == "consistent" and check.status == "checked":
            anchor = audit.claims.get(item.finding.claim)
            if (
                anchor
                and anchor.location == "unique"
                and anchor.revision
                and anchor.revision == check.revision
                and anchor.quote_revision == check.quote_revision
            ):
                check.status = "incomplete"
                check.stance_check = "unassessed"
                check.issues.append(
                    "This repeats the cited passage in the argument. "
                    "Explain why this source can establish the claim."
                )
        if (
            item.finding
            and ref
            and item.finding.source in documents
            and item.finding.source != ref.document
            and check.status != "stale"
        ):
            check.status = "conflict"
            reason = "The reference redirects the cited document ID."
            if reason not in check.issues:
                check.issues.append(reason)
        getattr(audit, item.group)[item.key] = check
        stale |= check.status == "stale"
        conflict |= check.status == "conflict"
        if sealing:
            portable = check.model_copy(update={"context": None})
            saved.links[item.token] = _LinkReceipt(
                digest=_digest(dependency, portable), check=portable
            )
        if ref and not item.finding:
            dependencies[ref.document][item.token] = dependency
            if check.status == "stale":
                stale_coverage.add(ref.document)
            if check.start is not None and check.end is not None and check.status != "stale":
                marks[ref.document].append(Mark(check.start, check.end, "mapped", [item.key]))

    decisions: dict[str, list[PassageDecision]] = defaultdict(list)
    for decision in pack.passages:
        decisions[decision.document].append(decision)
    arguments = {key for key, doc in documents.items() if doc.data.role != "evidence"}
    if binding and binding.coverage.keys() != arguments:
        stale = True
        stale_coverage.update(binding.coverage.keys() ^ arguments)
        audit.warnings.append("The set of documents under coverage review changed.")
    coverage: list[SourceCoverage] = []
    nodes: dict[str, Model] = {**arg.claims, **arg.steps, **arg.objections}
    for key in sorted(arguments):
        doc = documents[key]
        targets = _passage_targets(arg, nodes, decisions[key])
        dependency = _digest(key, doc.signature, dependencies[key], decisions[key], targets)
        previous = binding.coverage.get(key) if binding else None
        changed = (
            key in stale_coverage
            or doc.check.status == "stale"
            or bool(
                binding
                and (not previous or previous.digest != _digest(dependency, previous.coverage))
            )
        )
        stale |= changed
        if changed:
            stale_coverage.add(key)
        result = _coverage(
            key, doc, decisions[key], set(nodes), marks[key], stale=changed, previous=previous
        )
        coverage.append(result)
        if sealing:
            portable_coverage = result.redacted()
            saved.coverage[key] = _CoverageReceipt(
                digest=_digest(dependency, portable_coverage), coverage=portable_coverage
            )
    audit.coverage = SourceCoverage.combine(coverage)
    for key in sorted(dependencies.keys() - arguments):
        audit.coverage.complete = False
        audit.coverage.unavailable.append(key)
    for key in sorted(set(decisions) - arguments):
        audit.coverage.complete = False
        audit.coverage.issues.append(f"Document {key!r} is not an argument document.")
        stale |= binding is not None
        if binding:
            stale_coverage.add(key)
    audit.stale_coverage = sorted(stale_coverage)
    if sealing and audit.coverage.issues:
        raise ValueError(" ".join(audit.coverage.issues))
    if not audit.coverage.complete:
        audit.warnings.append(
            f"Source coverage is incomplete ({len(audit.coverage.unresolved)} unresolved passages)."
        )
        audit.warnings.extend(audit.coverage.issues)

    def blocked(group: str, checks: dict[str, SourceCheck]) -> list[str]:
        keys = sorted(k for k, check in checks.items() if check.status != "checked")
        if keys:
            audit.warnings.append(f"Unchecked {group}: {', '.join(keys)}.")
        return keys

    audit.blocked_claims = blocked("claims", audit.claims)
    audit.blocked_steps = blocked("warrants", audit.warrants)
    audit.blocked_findings = blocked("findings", audit.findings)
    if stale:
        audit.status = "stale"
    elif conflict:
        audit.status = "conflict"
    elif audit.warnings:
        audit.status = "incomplete"
    return audit, saved


def audit_sources(
    argument: Argument | dict[str, Any],
    review: Review | dict[str, Any] | None = None,
    pack: SourcePack | dict[str, Any] | None = None,
    *,
    as_of: Day | None = None,
) -> SourceAudit:
    """Check citation links and coverage without granting any graph support."""
    return _run(
        Argument.model_validate(argument),
        Review.model_validate(review) if review is not None else Review(),
        SourcePack.model_validate(pack) if pack is not None else SourcePack(),
        as_of=TypeAdapter(Day).validate_python(as_of) if as_of is not None else None,
        sealing=False,
    )[0]


def bind_sources(
    argument: Argument | dict[str, Any],
    review: Review | dict[str, Any] | None = None,
    pack: SourcePack | dict[str, Any] | None = None,
    *,
    replace: bool = False,
) -> SourcePack:
    """Record inspected passages and decisions, preserving incomplete and conflicting checks."""
    arg = Argument.model_validate(argument)
    rev = Review.model_validate(review) if review is not None else Review()
    result = SourcePack.model_validate(pack) if pack is not None else SourcePack()
    if result.binding and not replace:
        raise ValueError("already bound. Recheck edits before explicitly replacing the binding")
    rev.check_references(arg)
    result.binding = None
    _, result.binding = _run(arg, rev, result, as_of=None, sealing=True)
    return result
