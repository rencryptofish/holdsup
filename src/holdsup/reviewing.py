"""Resolve dated evidence and review policies before compiling the graph."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal, Self

from pydantic import Field, model_validator

from .grounding import Grounding, check_grounding, check_warrants
from .models import (
    Argument,
    Challenge,
    Day,
    Evidence,
    Model,
    ObjectionReview,
    Review,
    Scoped,
    Text,
)
from .provenance import RevisionAudit, audit_review, finding_ids
from .sources import SourceAudit, SourcePack

View = Literal["as_argued", "with_external", "with_repair"]
Requirement = Literal["sources", "objections", "domain", "warrants", "causal"]


class Priority(Model):
    rank: int = Field(ge=1)
    reason: Text


class EvidencePolicy(Model):
    mode: Literal["conservative", "source_priority"] = "conservative"
    priorities: dict[Text, Priority] = Field(default_factory=dict)

    @model_validator(mode="after")
    def explicit(self) -> Self:
        if bool(self.priorities) != (self.mode == "source_priority"):
            raise ValueError(
                "source_priority requires justified family rankings, conservative takes none"
            )
        return self


class ReviewOptions(Model):
    view: View = "with_repair"
    as_of: Day | None = None
    undated: Literal["include", "exclude"] = "include"
    withdraw_families: list[Text] = Field(default_factory=list)
    withdraw_findings: list[Text] = Field(default_factory=list)
    policy: EvidencePolicy = Field(default_factory=EvidencePolicy)
    require_bound: bool = False
    strict: bool | None = None
    require: list[Requirement] | None = None

    def enforces(self, check: Requirement) -> bool:
        return bool(self.strict) or check in (self.require or ())


class ObjectionDecision(Model):
    status: Literal["approved", "via", "unreviewed", "rejected", "open", "unavailable"]
    enabled: bool
    review: ObjectionReview | None = None
    reason: str


class FindingDecision(Model):
    id: str
    finding: Evidence
    challenges: dict[str, Challenge] = Field(default_factory=dict)
    used: bool = True
    reason: str | None = None


class ReviewTrail(Model):
    options: ReviewOptions
    revisions: RevisionAudit
    grounding: dict[str, Grounding]
    warrants: dict[str, Grounding] = Field(default_factory=dict)
    objections: dict[str, ObjectionDecision] = Field(default_factory=dict)
    sources: SourceAudit | None = None
    findings: list[FindingDecision] = Field(default_factory=list)
    excluded: dict[str, str] = Field(default_factory=dict)
    out_of_view: list[str] = Field(default_factory=list)
    policy_decisions: dict[str, str] = Field(default_factory=dict)
    undated: list[str] = Field(default_factory=list)


class QueryContext(Model):
    input_revision: str
    options: ReviewOptions
    review_status: Literal["unbound", "current", "stale"]
    stale: list[str]
    incomplete_checks: list[str]


@dataclass
class Prepared:
    argument: Argument
    review: Review
    audit: ReviewTrail


def prepare(
    arg: Argument, rev: Review, options: ReviewOptions, sources: SourcePack | None = None
) -> Prepared:
    """Build new filtered inputs, without changing or re-binding the originals."""
    revisions = audit_review(arg, rev)
    if options.require_bound and revisions.status != "current":
        raise ValueError(f"a current bound review is required, got {revisions.status}")
    if not rev.binding:
        rev.check_references(arg)
    elif revisions.status == "current":
        rev.check_receipt_date(rev.binding.reviewed_on)
    evidence_ids = finding_ids(rev)
    if len(set(evidence_ids)) != len(evidence_ids):
        raise ValueError("duplicate evidence ID")
    missing = set(options.withdraw_findings) - set(evidence_ids)
    if missing:
        raise ValueError(f"unknown evidence to withdraw: {sorted(missing)}")
    audit = ReviewTrail(
        options=options,
        revisions=revisions,
        grounding=check_grounding(arg),
        warrants=check_warrants(arg),
    )
    excluded = audit.excluded
    excluded.update({key: "stale review dependency" for key in revisions.stale})
    if arg.source is not None or sources is not None or options.enforces("sources"):
        from .sources import audit_sources

        audit.sources = audit_sources(arg, rev, sources, as_of=options.as_of)
        if options.enforces("sources"):
            for name in audit.sources.blocked_findings:
                status = audit.sources.findings[name].status
                excluded.setdefault(f"finding:{name}", f"source verification {status}")
    withdrawn = set(options.withdraw_families)
    layers = {
        "as_argued": {"author"},
        "with_external": {"author", "external"},
        "with_repair": {"author", "external", "repair"},
    }[options.view]

    def available(key: str, item: Scoped, *, review: bool = False) -> bool:
        if key in excluded:
            return False
        if item.layer not in layers:
            excluded[key] = f"outside {options.view}"
            audit.out_of_view.append(key)
        elif withdrawn.intersection(item.depends_on):
            excluded[key] = "depends on a withdrawn family"
        elif options.as_of:
            dates = [item.available_on]
            if review:
                dates.append(getattr(item, "reviewed_on", None))
                if rev.binding:
                    dates.append(rev.binding.reviewed_on)
            elif arg.source and item.layer == "author":
                dates.append(arg.source.published_on)
            if isinstance(item, Evidence) and not item.available_on:
                dates.append(item.evidence_date)
            dated = [d for d in dates if d]
            if dated and max(dated) > options.as_of:
                excluded[key] = f"unavailable until {max(dated)}"
            elif not dated:
                audit.undated.append(key)
                if options.undated == "exclude":
                    excluded[key] = "no availability date"
        return key not in excluded

    claims = {cid: c for cid, c in arg.claims.items() if available(f"claim:{cid}", c)}
    if arg.thesis not in claims:
        raise ValueError(f"target {arg.thesis!r} unavailable in this view")
    steps = {}
    for sid, step in arg.steps.items():
        key = f"step:{sid}"
        if not available(key, step):
            continue
        if any(cid not in claims for cid in [*step.inputs, step.conclusion]):
            excluded[key] = "unavailable input or conclusion"
            continue
        steps[sid] = step
    objections = {}
    for oid, obj in arg.objections.items():
        key = f"objection:{oid}"
        if not available(key, obj):
            continue
        if (
            obj.by not in claims
            or obj.target not in (steps if obj.kind == "undercut" else claims)
            or (obj.via and obj.via not in steps)
        ):
            excluded[key] = "unavailable endpoint"
            continue
        objections[oid] = obj
    filtered = Argument(
        thesis=arg.thesis, source=arg.source, claims=claims, steps=steps, objections=objections
    )
    audit.grounding = {cid: audit.grounding[cid] for cid in claims}
    audit.warrants = {sid: g for sid, g in audit.warrants.items() if sid in steps}
    effective = Review(policy=rev.policy)
    rulings = rev.objection_reviews or {}
    for oid in rulings.keys() - objections.keys():
        excluded.setdefault(f"ruling:{oid}", "unavailable objection")
    for oid, obj in objections.items():
        row = rulings.get(oid)
        key = f"ruling:{oid}"
        if row and not available(key, row, review=True):
            if key not in audit.out_of_view:
                audit.objections[oid] = ObjectionDecision(
                    status="unavailable", enabled=False, reason=excluded[key]
                )
                continue
            row = None
        if row:
            if effective.objection_reviews is None:
                effective.objection_reviews = {}
            effective.objection_reviews[oid] = row
            decision = ObjectionDecision(
                status="approved" if row.approved else "rejected" if row.failed else "open",
                enabled=row.approved,
                reason=row.reason,
                review=row,
            )
        elif obj.via:
            decision = ObjectionDecision(
                status="via",
                enabled=True,
                reason=f"Requires inference {obj.via} and its conclusion.",
            )
        else:
            decision = ObjectionDecision(
                status="unreviewed",
                enabled=not options.enforces("objections"),
                reason="The relevance and target of this direct objection have not been reviewed.",
            )
        audit.objections[oid] = decision
    for sid, assessment in rev.assessments.items():
        key = f"assessment:{sid}"
        if sid not in steps:
            excluded.setdefault(key, "unavailable step")
        elif available(key, assessment, review=True):
            effective.assessments[sid] = assessment
    for sid, check in rev.checks.items():
        key = f"check:{sid}"
        if sid not in steps:
            excluded.setdefault(key, "unavailable step")
        elif available(key, check, review=True):
            if options.as_of and check.domain_reviews:
                retained = []
                for i, classification in enumerate(check.domain_reviews):
                    if classification.reviewed_on > options.as_of:
                        excluded[f"domain:{sid}:{i}"] = (
                            f"unavailable until {classification.reviewed_on}"
                        )
                    else:
                        retained.append(classification)
                check = check.model_copy(update={"domain_reviews": retained or None})
            effective.checks[sid] = check
    for grant in rev.assumptions:
        key = f"grant:{grant}"
        if grant not in claims and grant not in steps:
            excluded.setdefault(key, "unavailable claim or step")
        elif available(key, rev.grant_details.get(grant, Scoped()), review=True):
            effective.assumptions.append(grant)
            if grant in rev.grant_details:
                effective.grant_details[grant] = rev.grant_details[grant]

    challenges: dict[str, dict[str, Challenge]] = defaultdict(dict)
    for name, challenge in rev.challenges.items():
        if available(f"challenge:{name}", challenge, review=True):
            challenges[challenge.finding][name] = challenge
    groups: dict[str, list[FindingDecision]] = defaultdict(list)
    for name, finding in zip(evidence_ids, rev.evidence, strict=True):
        key = f"finding:{name}"
        link = FindingDecision(id=name, finding=finding, challenges=challenges[name])
        audit.findings.append(link)
        if finding.claim not in claims:
            excluded.setdefault(key, "unavailable claim")
        elif finding.lineage in withdrawn or name in options.withdraw_findings:
            excluded.setdefault(key, "withdrawn by reviewer")
        elif available(key, finding, review=True) and any(
            c.ruling == "upheld" for c in link.challenges.values()
        ):
            excluded[key] = "challenge upheld against this finding"
        if key in excluded:
            link.used, link.reason = False, excluded[key]
        else:
            groups[finding.claim].append(link)
    if options.policy.mode == "source_priority":
        ranks = options.policy.priorities

        def rank(link: FindingDecision) -> int:
            family = link.finding.lineage
            return ranks[family].rank if family in ranks else 0

        for cid, group in groups.items():
            positions = {link.finding.stance for link in group}
            if not {"supports", "contradicts"} <= positions:
                continue
            decisive = [link for link in group if link.finding.stance != "insufficient"]
            best = max(map(rank, decisive))
            for link in decisive:
                if rank(link) < best:
                    link.used = False
                    link.reason = excluded[f"finding:{link.id}"] = f"below priority {best}"
            leading = [link for link in decisive if link.used]
            if len({link.finding.stance for link in leading}) > 1:
                audit.policy_decisions[cid] = (
                    "Tied priorities. The conservative conflict rule applies."
                )
            else:
                reasons = sorted({ranks[link.finding.lineage].reason for link in leading})
                audit.policy_decisions[cid] = (
                    f"Highest priority {best} {leading[0].finding.stance}. " + " ".join(reasons)
                )
    effective.evidence = [link.finding for link in audit.findings if link.used]
    # Resolve these links after challenges, withdrawals and source priorities.
    accepted = {link.id for link in audit.findings if link.used}
    for sid, causal in (rev.causal_checks or {}).items():
        key = f"causal:{sid}"
        if sid not in steps:
            excluded.setdefault(key, "unavailable step")
        elif available(key, causal, review=True):
            missing_findings = sorted(set(causal.findings) - accepted)
            if missing_findings:
                excluded[key] = f"unavailable findings {missing_findings}"
                continue
            if effective.causal_checks is None:
                effective.causal_checks = {}
            effective.causal_checks[sid] = causal
    effective.check_references(filtered)
    return Prepared(filtered, effective, audit)
