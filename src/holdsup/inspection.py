"""Three distinct questions about a review, with no combined truth score."""

from __future__ import annotations

from typing import Any, Literal

import z3
from pydantic import Field

from .analysis import Analyzer
from .comparison import Comparison, Reading, compare_readings
from .grounded import Label, compile_argument
from .models import ById, Id, Model
from .report import Report, Verdict
from .scenarios import Coverage, ScenarioResult
from .sources import SourceAudit, audit_sources
from .symbolic import Budget, BudgetExceeded, Symbolic


class InspectionQuery(Model):
    """Use the graph thesis, active review and optional separately reviewed readings."""

    candidates: list[Id] | None = None
    limit: int = Field(default=32, ge=1, le=10000)
    readings: ById[Reading] = Field(default_factory=dict)
    timeout_ms: int | None = Field(default=None, ge=1, le=60000)


class Faithfulness(Model):
    """Agreement with supplied argument passages. Evidence is assessed separately."""

    status: Literal["checked", "incomplete", "conflict", "stale", "unassessed"]
    checked_claims: list[str]
    located_claims: list[str]
    checked_warrants: list[str]
    reconstructed_claims: list[str]
    reconstructed_warrants: list[str]
    blocked_claims: list[str]
    blocked_warrants: list[str]
    mapped_passages: int
    omitted_passages: int
    unresolved_passages: int
    coverage_complete: bool
    stale_coverage: list[str]
    archived_documents: list[str]


class Soundness(Model):
    """Support under the review and the effect of enforcing every review requirement."""

    verdict: Verdict
    strict_verdict: Verdict
    strict_supporting_steps: list[str]
    strict_withheld_grants: list[str]
    strict_withheld_steps: dict[str, list[str]]
    supporting_steps: list[str]
    unverified_findings: list[str]
    located_findings: list[str]
    transcribed_findings: list[str]
    verified_findings: list[str]
    unreviewed_objections: list[str]
    unresolved_inferences: dict[str, list[str]]
    assumed: list[str]
    disputed_claims: list[str]
    stale: list[str]
    incomplete_checks: list[str]


class ChallengeWitness(Model):
    admitted: list[str]
    withheld: list[str]
    active: list[str]


class ChallengeSensitivity(Model):
    """What if direct objections awaiting judgment were admitted or withheld?"""

    candidates: list[str]
    coverage: Coverage = "unknown"
    witnesses: dict[Label, ChallengeWitness] = Field(default_factory=dict)
    complete: bool = True
    reason: str | None = None


class Robustness(Model):
    completions: ScenarioResult
    withdrawals: ScenarioResult | None
    objections: ChallengeSensitivity
    readings: Comparison | None
    complete: bool


class Inspection(Model):
    faithfulness: Faithfulness
    soundness: Soundness
    robustness: Robustness
    report: Report


def _faithfulness(engine: Analyzer, sources: SourceAudit) -> Faithfulness:
    original = engine._original
    coverage = sources.coverage
    checks = [*sources.claims.values(), *sources.warrants.values()]
    argument_docs = [s for s in sources.documents.values() if s.role != "evidence"]
    states = {link.status for link in checks}
    status: Literal["checked", "incomplete", "conflict", "stale", "unassessed"]
    if (
        sources.stale_coverage
        or "stale" in states
        or any(s.status == "stale" for s in argument_docs)
    ):
        status = "stale"
    elif "conflict" in states:
        status = "conflict"
    elif not argument_docs:
        status = "unassessed"
    elif "incomplete" in states or not coverage.complete or not checks:
        status = "incomplete"
    else:
        status = "checked"
    return Faithfulness(
        status=status,
        located_claims=sorted(k for k, v in sources.claims.items() if v.location == "unique"),
        checked_claims=sorted(k for k, v in sources.claims.items() if v.status == "checked"),
        checked_warrants=sorted(
            k for k, v in sources.warrants.items() if v.status == "checked"
        ),
        blocked_claims=sources.blocked_claims,
        blocked_warrants=sources.blocked_steps,
        reconstructed_claims=sorted(
            k for k, c in original.claims.items() if c.origin == "reconstructed"
        ),
        reconstructed_warrants=sorted(
            k
            for k, s in original.steps.items()
            if s.warrant and s.warrant_origin == "reconstructed"
        ),
        mapped_passages=len(coverage.mapped),
        omitted_passages=len(coverage.omitted),
        unresolved_passages=len(coverage.unresolved),
        coverage_complete=coverage.complete,
        stale_coverage=sources.stale_coverage,
        archived_documents=sorted(
            k for k, d in sources.documents.items() if d.status == "archived"
        ),
    )


def _soundness(
    engine: Analyzer, report: Report, strict: Report, sources: SourceAudit
) -> Soundness:
    relevant = engine._ancestors(pending=True)
    finding_ids = {link.id for link in report.audit.findings if link.finding.claim in relevant}
    issues = {
        sid: [issue.code for issue in step.inference.issues]
        for sid, step in report.steps.items()
        if sid in relevant and step.inference.issues
    }
    for sid, step in report.steps.items():
        if sid in relevant and step.local in {"open", "rejected", "assumed"}:
            issues.setdefault(sid, []).append(step.local)
    return Soundness(
        verdict=report.verdict,
        strict_verdict=strict.verdict,
        strict_supporting_steps=strict.claims[report.thesis].supporting_steps,
        strict_withheld_grants=sorted(set(report.assumptions) - set(strict.assumptions)),
        strict_withheld_steps={
            sid: [
                issue.code
                for issue in step.inference.issues
                if issue.severity in {"reject", "withhold"}
            ]
            for sid, step in strict.steps.items()
            if sid in relevant and step.inference.withheld
        },
        supporting_steps=report.claims[report.thesis].supporting_steps,
        unverified_findings=sorted(finding_ids.intersection(sources.blocked_findings)),
        verified_findings=sorted(
            k for k in finding_ids if sources.findings[k].status == "checked"
        ),
        located_findings=sorted(
            k for k in finding_ids if sources.findings[k].location == "unique"
        ),
        transcribed_findings=sorted(
            k
            for k in finding_ids
            if sources.findings[k].location == "unique"
            and sources.findings[k].medium == "transcription"
        ),
        unreviewed_objections=sorted(
            k
            for k, o in report.objections.items()
            if o.target in relevant
            and o.decision.status in {"unreviewed", "open", "unavailable"}
        ),
        unresolved_inferences=issues,
        assumed=report.assumptions,
        disputed_claims=sorted(
            k
            for k, c in report.claims.items()
            if k in relevant and c.evidence_status in {"contradicted", "conflicting"}
        ),
        stale=report.context.stale,
        incomplete_checks=report.context.incomplete_checks,
    )


def _challenges(engine: Analyzer, report: Report, timeout_ms: int) -> ChallengeSensitivity:
    # Vary the *permission* to attack. The objection's grounds and any via
    # inference must still be accepted by the grounded labelling.
    relevant = engine._ancestors(pending=True)
    candidates = sorted(
        k
        for k, obj in report.objections.items()
        if obj.target in relevant and obj.decision.status in {"open", "unreviewed"}
    )
    result = ChallengeSensitivity(candidates=candidates)
    if engine._incomplete.intersection(relevant):
        result.complete = False
        result.reason = "A relevant formal check was incomplete."
        return result
    if not candidates:
        label = report.claims[report.thesis].label
        result.coverage = "every" if label == "in" else "no"
        result.witnesses[label] = ChallengeWitness(admitted=[], withheld=[], active=[])
        return result
    budget = Budget(timeout_ms)
    gates = {oid: f"o:{oid}" for oid in candidates}
    graph = compile_argument(
        engine._arg,
        engine._routes,
        inactive_objections=engine._inactive - gates.keys(),
        optional_objections=candidates,
    )
    disabled = (engine._disabled - {engine._gates[k] for k in report.assumptions}) | set(
        gates.values()
    )
    target = f"c:{report.thesis}"
    try:
        compiled = Symbolic(graph, target, disabled, gates, [], budget)
        solver = z3.Solver(ctx=compiled.ctx)
        labels: tuple[Label, ...] = ("in", "out", "undecided")
        for label in labels:
            if not budget.check(solver, compiled.predicates[label]):
                continue
            admitted = set(compiled.active(solver.model()))
            replay = graph.grounded(disabled - {gates[k] for k in admitted})
            if replay[target] != label:
                raise RuntimeError("objection witness failed grounded replay")
            result.witnesses[label] = ChallengeWitness(
                admitted=sorted(admitted),
                withheld=sorted(gates.keys() - admitted),
                active=sorted(k for k in admitted if replay[gates[k]] == "in"),
            )
        if "in" not in result.witnesses:
            result.coverage = "no"
        elif len(result.witnesses) == 1:
            result.coverage = "every"
        else:
            result.coverage = "some"
    except BudgetExceeded:
        result.complete = False
        result.reason = "Objection analysis exceeded its solver budget."
    return result


def inspect_argument(
    engine: Analyzer, query: InspectionQuery | dict[str, Any] | None = None
) -> Inspection:
    """Independently inspect the supplied graph, citations and challenge scenarios."""
    spec = InspectionQuery.model_validate(query if query is not None else {})
    if "primary" in spec.readings:
        raise ValueError("reading ID 'primary' is reserved for the graph being inspected")
    timeout_ms = spec.timeout_ms or engine._timeout_ms
    report = engine.evaluate(explore=False)
    options = report.audit.options
    sources = report.audit.sources or audit_sources(
        engine._original, engine._submitted, engine._sources, as_of=options.as_of
    )
    report.audit.sources = sources
    strict = (
        report
        if options.strict
        else Analyzer(
            engine._original,
            engine._submitted,
            sources=engine._sources,
            options=options.model_copy(update={"strict": True}),
            timeout_ms=engine._timeout_ms,
        ).evaluate(explore=False)
    )
    completions = engine.robust(
        candidates=spec.candidates, limit=spec.limit, timeout_ms=timeout_ms
    )
    cuts = (
        engine.withdrawals(limit=spec.limit, timeout_ms=timeout_ms)
        if report.claims[report.thesis].label == "in"
        else None
    )
    challenges = _challenges(engine, report, timeout_ms)
    readings = None
    if spec.readings:
        primary = Reading(
            description="Primary reading",
            argument=engine._original,
            review=engine._submitted,
            sources=engine._sources,
        )
        readings = compare_readings(
            {"primary": primary, **spec.readings},
            target=report.thesis,
            options=options,
            timeout_ms=engine._timeout_ms,
        )
    robustness = Robustness(
        completions=completions,
        withdrawals=cuts,
        objections=challenges,
        readings=readings,
        complete=completions.complete
        and challenges.complete
        and (cuts is None or cuts.complete)
        and (readings is None or readings.stability != "incomplete"),
    )
    return Inspection(
        faithfulness=_faithfulness(engine, sources),
        soundness=_soundness(engine, report, strict, sources),
        robustness=robustness,
        report=report,
    )
