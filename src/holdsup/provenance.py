"""Content revisions for review decisions. A binding is a receipt, not a signature."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from typing import Any, Literal

from pydantic import Field

from .models import Argument, Day, Model, Review, ReviewBinding, locate


class RevisionAudit(Model):
    status: Literal["unbound", "current", "stale"]
    revisions: dict[str, str]
    dependencies: dict[str, dict[str, str]]
    binding: ReviewBinding | None = None
    stale: dict[str, list[str]] = Field(default_factory=dict)
    affected_claims: list[str] = Field(default_factory=list)


def _normalized(value: Any) -> Any:
    if isinstance(value, Model):
        return _normalized(value.model_dump(exclude_none=True))
    if isinstance(value, dict):
        return {k: _normalized(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalized(v) for v in value]
    if isinstance(value, str):
        return " ".join(value.split())
    return value


def _digest(value: Any) -> str:
    encoded = json.dumps(_normalized(value), sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def finding_ids(review: Review) -> list[str]:
    """Stable explicit IDs or content IDs for anonymous legacy findings."""
    counts: Counter[str] = Counter()
    keys = []
    for finding in review.evidence:
        if finding.id:
            keys.append(finding.id)
        else:
            content = _digest(finding)
            counts[content] += 1
            keys.append(f"@{content}.{counts[content]}")
    return keys


def _revisions(arg: Argument, rev: Review) -> dict[str, str]:
    revisions = {"policy": _digest(rev.policy)}
    if arg.source:
        revisions["source"] = _digest(arg.source)
    for cid, claim in arg.claims.items():
        revisions[f"claim:{cid}"] = _digest(claim.model_dump(exclude={"question"}))
    for sid, step in arg.steps.items():
        revisions[f"step:{sid}"] = _digest(step.model_dump(exclude={"question"}))
    for oid, obj in arg.objections.items():
        revisions[f"objection:{oid}"] = _digest(obj)
    for key, finding in zip(finding_ids(rev), rev.evidence, strict=True):
        revisions[f"finding:{key}"] = _digest(finding)
    for sid, check in rev.checks.items():
        revisions[f"translation:{sid}"] = _digest(check)
    for sid, causal in (rev.causal_checks or {}).items():
        revisions[f"causal_result:{sid}"] = _digest(causal)
    for oid, ruling in (rev.objection_reviews or {}).items():
        revisions[f"ruling:{oid}"] = _digest(ruling)
    return revisions


def _dependencies(
    arg: Argument, rev: Review, revisions: dict[str, str]
) -> dict[str, dict[str, str]]:
    deps: dict[str, dict[str, str]] = {}

    def record(key: str, item: Any, refs: list[str], *, target: str | None = None) -> None:
        refs = [*refs, "policy"]
        if arg.source and any(
            (
                r.startswith("claim:")
                and r[6:] in arg.claims
                and arg.claims[r[6:]].origin == "stated"
            )
            or (
                r.startswith("step:")
                and r[5:] in arg.steps
                and arg.steps[r[5:]].warrant_origin == "stated"
            )
            for r in refs
        ):
            refs.append("source")
        deps[key] = {
            "record": _digest(item),
            "reviewed_on": _digest(rev.binding.reviewed_on if rev.binding else None),
            **{ref: revisions.get(ref, "missing") for ref in refs},
        }
        # Preserve the destination even when an edit deletes or retargets a
        # step or attack. Recovering it from the new graph alone is impossible.
        if target:
            cid = arg.steps[target].conclusion if target in arg.steps else target
            deps[key][f"target:{cid}"] = _digest(cid)

    def inputs(sid: str) -> list[str]:
        refs = [f"step:{sid}"]
        if sid in arg.steps:
            step = arg.steps[sid]
            refs.extend(f"claim:{key}" for key in [*step.inputs, step.conclusion])
        if sid in rev.checks:
            refs.append(f"translation:{sid}")
        causal = (rev.causal_checks or {}).get(sid)
        if causal:
            refs.append(f"causal_result:{sid}")
            for name in causal.findings:
                refs.append(f"finding:{name}")
                if name in links:
                    refs.append(f"claim:{links[name].claim}")
        return refs

    links = dict(zip(finding_ids(rev), rev.evidence, strict=True))
    for name, finding in links.items():
        record(f"finding:{name}", finding, [f"claim:{finding.claim}"])
    for name, challenge in rev.challenges.items():
        refs = [f"finding:{challenge.finding}"]
        if challenge.finding in links:
            refs.append(f"claim:{links[challenge.finding].claim}")
        record(f"challenge:{name}", challenge, refs)
    for sid, assessment in rev.assessments.items():
        record(
            f"assessment:{sid}",
            assessment,
            inputs(sid),
            target=sid if sid in arg.steps else None,
        )
    for sid, check in rev.checks.items():
        record(f"check:{sid}", check, inputs(sid), target=sid if sid in arg.steps else None)
    for sid, causal in (rev.causal_checks or {}).items():
        record(f"causal:{sid}", causal, inputs(sid), target=sid if sid in arg.steps else None)
    for key in rev.assumptions:
        record(
            f"grant:{key}",
            [key, rev.grant_details.get(key)],
            inputs(key) if key in arg.steps else [f"claim:{key}"],
            target=key if key in arg.steps or key in arg.claims else None,
        )
    for oid, obj in arg.objections.items():
        refs = [f"objection:{oid}", f"claim:{obj.by}"]
        refs.extend(inputs(obj.target) if obj.target in arg.steps else [f"claim:{obj.target}"])
        if obj.via:
            refs.extend(inputs(obj.via))
        ruling = (rev.objection_reviews or {}).get(oid)
        if ruling:
            record(f"ruling:{oid}", ruling, refs, target=obj.target)
            refs.append(f"ruling:{oid}")
        record(f"objection:{oid}", obj, refs, target=obj.target)
    for oid, ruling in (rev.objection_reviews or {}).items():
        if oid not in arg.objections:
            record(f"ruling:{oid}", ruling, [f"objection:{oid}"])
    return deps


def bind_review(
    argument: Argument | dict[str, Any],
    review: Review | dict[str, Any],
    *,
    reviewed_on: Day | None = None,
    replace: bool = False,
) -> Review:
    """Explicitly attest the supplied review against these exact inputs."""
    arg = Argument.model_validate(argument)
    rev = Review.model_validate(review)
    if rev.binding and not replace:
        raise ValueError(
            "already bound. Recheck affected items before explicitly replacing the binding"
        )
    rev.check_references(arg)
    rev.check_receipt_date(reviewed_on)
    # Saving a review is an explicit act. Fail before issuing a receipt for a
    # malformed translation, impossible grant or conflicting extraction.
    from .analysis import Analyzer

    rev.binding = None
    validation = Analyzer(arg, rev)
    validation._validate_grants(set(rev.assumptions))
    conflicts = [cid for cid, g in validation.audit.grounding.items() if g.blocked]
    conflicts.extend(sid for sid, g in validation.audit.warrants.items() if g.blocked)
    if conflicts:
        raise ValueError(f"resolve grounding conflicts before binding: {conflicts}")
    if arg.source:
        anchors = [(c.quote, c.selector) for c in arg.claims.values()]
        anchors.extend((s.warrant_quote, s.warrant_selector) for s in arg.steps.values())
        for quote, selector in anchors:
            if quote and len(locate(arg.source.text, quote, selector)) != 1:
                raise ValueError(f"ambiguous quote {quote!r} needs a selector before binding")
    revisions = _revisions(arg, rev)
    rev.binding = ReviewBinding(dependencies={}, reviewed_on=reviewed_on)
    rev.binding.dependencies = _dependencies(arg, rev, revisions)
    return rev


def audit_review(
    argument: Argument | dict[str, Any], review: Review | dict[str, Any]
) -> RevisionAudit:
    arg = Argument.model_validate(argument)
    rev = Review.model_validate(review)
    revisions = _revisions(arg, rev)
    deps = _dependencies(arg, rev, revisions)
    audit = RevisionAudit(
        status="current" if rev.binding else "unbound",
        revisions=revisions,
        dependencies=deps,
        binding=rev.binding,
    )
    if not rev.binding:
        return audit
    before = rev.binding.dependencies
    affected: set[str] = set()
    keys = sorted(before.keys() | deps.keys())
    # Losing or retargeting an upheld challenge must not silently rehabilitate
    # its finding. Include the old endpoint, including on legacy receipts.
    contested: dict[str, set[str]] = {}
    for key in keys:
        if not key.startswith("challenge:") or before.get(key) == deps.get(key):
            continue
        for ref in before.get(key, {}).keys() | deps.get(key, {}).keys():
            if ref.startswith("finding:"):
                contested.setdefault(ref, set()).add(key)
    for key in keys:
        old, new = before.get(key, {}), deps.get(key, {})
        changes = {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}
        if contested and not key.startswith("challenge:"):
            for ref in ({key} | old.keys() | new.keys()) & contested.keys():
                changes.update(contested[ref])
        if not changes and key in before and key in deps:
            continue
        audit.status = "stale"
        audit.stale[key] = sorted(changes)
        kind, _, name = key.partition(":")
        affected.update(f[7:] for f in old.keys() | new.keys() if f.startswith("target:"))
        if kind in {"check", "assessment", "grant", "causal"} and name in arg.steps:
            affected.add(arg.steps[name].conclusion)
        elif kind == "grant" and name in arg.claims:
            affected.add(name)
        elif kind in {"finding", "challenge"}:
            affected.update(f[6:] for f in old.keys() | new.keys() if f.startswith("claim:"))
        elif kind in {"objection", "ruling"} and name in arg.objections:
            target = arg.objections[name].target
            affected.add(arg.steps[target].conclusion if target in arg.steps else target)
    # Mark downstream results for recomputation without discarding independent paths.
    pending = list(affected)
    downstream: dict[str, set[str]] = {k: set() for k in arg.claims}
    for step in arg.steps.values():
        for inp in step.inputs:
            downstream[inp].add(step.conclusion)
    for obj in arg.objections.values():
        downstream[obj.by].add(
            arg.steps[obj.target].conclusion if obj.target in arg.steps else obj.target
        )
    while pending:
        for cid in downstream.get(pending.pop(), set()) - affected:
            pending.append(cid)
            affected.add(cid)
    audit.affected_claims = sorted(affected)
    return audit
