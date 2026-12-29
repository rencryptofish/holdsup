"""Check the explicit and implicit commitments of a proposed inference."""

from __future__ import annotations

import re
from typing import Literal, get_args

from pydantic import Field

from ._meaning import REPORT
from .logic import LogicResult
from .models import Argument, CausalReview, Model, Review, ScopeField, ScopeReview
from .reviewing import ReviewTrail
from .schemes import scheme_name

Severity = Literal["review", "withhold", "reject", "override"]

_CONDITION = re.compile(
    r"\b(?:provided that|only if|as long as|unless|assuming that|on (?:the )?condition that|"
    r"on (?:the )?assumption that|except (?:when|if)|subject to)\b[^,.;!?]*",
    re.I,
)
_CAUSAL = re.compile(r"\b(?:caused|causes|led directly to|resulted in|was due to)\b", re.I)


class ScopeChange(Model):
    field: ScopeField
    premise: str
    before: str
    after: str
    review: ScopeReview | None = None


class InferenceIssue(Model):
    code: str
    severity: Severity
    question: str


class InferenceAudit(Model):
    scope: list[ScopeChange] = Field(default_factory=list)
    warrant_conditions: list[str] = Field(default_factory=list)
    warrant_basis: list[str] = Field(default_factory=list)
    causal: CausalReview | None = None
    causal_status: Literal[
        "not_applicable",
        "missing",
        "unavailable",
        "open",
        "conflict",
        "supported",
        "overridden",
    ] = "not_applicable"
    issues: list[InferenceIssue] = Field(default_factory=list)

    @property
    def withheld(self) -> bool:
        return any(issue.severity in {"reject", "withhold"} for issue in self.issues)

    @property
    def rejected(self) -> bool:
        return any(issue.severity == "reject" for issue in self.issues)


def inspect_inference(
    arg: Argument, rev: Review, audit: ReviewTrail, sid: str, logic: LogicResult | None
) -> InferenceAudit:
    """Keep graph consequences separate from the underlying proof or human grades."""
    result = InferenceAudit()
    step = arg.steps[sid]
    conclusion = arg.claims[step.conclusion]
    options = audit.options
    assessment = rev.assessments.get(sid)

    def add(code: str, severity: Severity, question: str) -> None:
        result.issues.append(InferenceIssue(code=code, severity=severity, question=question))

    warrant = audit.warrants.get(sid)
    severity: Severity = "withhold" if options.enforces("warrants") else "review"
    if warrant and warrant.blocked:
        add(
            "warrant_conflict",
            "reject",
            "How should the warrant be corrected to match its source?",
        )
    elif audit.sources and sid in audit.sources.blocked_steps:
        add(
            "warrant_source",
            "withhold" if options.enforces("sources") else "review",
            "Which source passage establishes this warrant and its intended scope?",
        )
    if step.force == "defeasible" and not step.warrant:
        add(
            "implicit_warrant",
            severity,
            "Which unstated premise would make this inference work?",
        )
    elif (
        step.warrant
        and step.warrant_origin == "reconstructed"
        and not step.backing
        and not (assessment and assessment.approved)
    ):
        add(
            "reconstructed_warrant",
            "review",
            f"What justifies this warrant? {step.warrant}",
        )

    result.warrant_basis = list(
        dict.fromkeys(
            [*step.backing, *((assessment.warrant_basis or []) if assessment else [])]
        )
    )
    if step.warrant:
        result.warrant_conditions = [
            m.group().strip() for m in _CONDITION.finditer(step.warrant)
        ]
        if result.warrant_conditions and not result.warrant_basis:
            add(
                "warrant_condition",
                severity,
                "Which explicit inputs establish the warrant's conditions? "
                + " / ".join(result.warrant_conditions),
            )

    # Compare structured fields only when supplied by both sides. A change can
    # be legitimate, e.g. an explicit conversion. It requires an explanation.
    scope_reviews = {
        item.field: item for item in (assessment.scope_reviews or [] if assessment else [])
    }
    for cid in [*step.inputs, step.conclusion]:
        meaning = arg.claims[cid].meaning
        if meaning and meaning.unresolved:
            add(
                "unresolved_meaning",
                severity,
                f"How should the unresolved fields in {cid} be interpreted? "
                + ", ".join(meaning.unresolved)
                + ".",
            )
    if conclusion.meaning:
        for cid in step.premises:
            prior = arg.claims[cid].meaning
            if not prior:
                continue
            for field in get_args(ScopeField):
                left, right = getattr(prior, field), getattr(conclusion.meaning, field)
                if left is None or right is None or left == right:
                    continue
                row = scope_reviews.get(field)
                result.scope.append(
                    ScopeChange(field=field, premise=cid, before=left, after=right, review=row)
                )
                if not row:
                    add(
                        f"scope_{field}",
                        severity,
                        f"What justifies changing {field} from {left!r} in {cid} to {right!r}?",
                    )

    if logic and logic.repeated_inputs and not (assessment and assessment.approved):
        add(
            "repeated_conclusion",
            "withhold" if options.enforces("domain") else "review",
            "Why does an input repeat the conclusion's formula? Review the translation of "
            + ", ".join(logic.repeated_inputs)
            + ".",
        )
    if logic and logic.domain_audit:
        domain = logic.domain_audit
        if domain.status == "conditional":
            add(
                "domain_assumption",
                "withhold" if options.enforces("domain") else "review",
                "Which background assumptions need to become named premises? "
                "Justify any remaining definitions or invariants.",
            )
        if not domain.complete:
            add(
                "domain_incomplete",
                "withhold" if options.enforces("domain") else "review",
                "Can the search for background assumptions finish with a larger budget or smaller domain?",
            )

    scheme = scheme_name(step.scheme)
    row_causal = (rev.causal_checks or {}).get(sid)
    result.causal = row_causal
    if row_causal:
        check = row_causal.result
        if row_causal.decision == "override":
            result.causal_status = "overridden"
            add(
                "causal_override",
                "override",
                f"Does the override resolve the {check.status} result? {row_causal.reason}",
            )
        elif row_causal.decision == "supports":
            result.causal_status = "supported"
        elif (
            row_causal.decision == "opposes"
            or check.status == "temporal_conflict"
            or (check.status == "estimated" and not row_causal.agrees)
        ):
            result.causal_status = "conflict"
            add(
                "causal_conflict",
                "reject",
                f"How can the proposed causal direction be reconciled with the {check.status} result?",
            )
        else:
            result.causal_status = "open"
            details = ", ".join(check.missing) or check.status
            add(
                "causal_open",
                "withhold",
                f"How should the causal check be resolved ({details})?",
            )
    elif f"causal:{sid}" in audit.excluded and f"causal:{sid}" not in audit.out_of_view:
        result.causal_status = "unavailable"
        add(
            "causal_unavailable",
            "withhold",
            "What current causal evidence and review are available for this step?",
        )
    elif (
        scheme
        in {
            "CAUSAL",
            "CORRELATION_TO_CAUSE",
            "CAUSE_TO_EFFECT",
            "CAUSATION",
        }
        or scheme_name(conclusion.kind) in {"CAUSAL", "CAUSATION"}
        or (
            _CAUSAL.search(conclusion.proposition)
            and scheme_name(conclusion.kind) not in {"ATTRIBUTION", "REPORT", "REPORTED_SPEECH"}
            and not (conclusion.meaning and conclusion.meaning.attribution)
            and not REPORT.search(conclusion.proposition)
        )
    ):
        result.causal_status = "missing"
        add(
            "causal_missing",
            "withhold" if options.enforces("causal") else "review",
            "Does the cause precede the effect, and what comparison rules out alternative explanations?",
        )
    return result
