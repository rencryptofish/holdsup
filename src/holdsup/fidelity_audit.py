"""Separate, whole-passage diagnostics alongside frozen v1 intervention scores."""

from __future__ import annotations

from collections import Counter
from fractions import Fraction
from statistics import mean
from typing import Any, Literal

from pydantic import Field

from .extraction import ExtractionDecision, Split, _measure
from .fidelity import FidelityResult, FidelitySubmission, FidelitySuite, Scope, score_fidelity
from .models import Argument, Day, Id, Model, Objection, Source, Text
from .provenance import _digest
from .schemes import scheme_name


class FidelityOutcome(Model):
    """One disjoint outcome, with pooled counts and equal-weight passage share."""

    count: int
    share: float
    probes: dict[str, list[str]]


class FidelityBreakdown(Model):
    """Trace a v1 result back to the tests that passed or failed each requirement."""

    suite_revision: str
    prediction_revision: str
    scope: Scope
    split: Split
    run: Literal["reference", "unchanged", "submission"]
    path_score: float
    outcomes: dict[str, FidelityOutcome]


def fidelity_breakdown(result: FidelityResult) -> FidelityBreakdown:
    """Report the first failed requirement per intervention without rescoring."""
    names = ("missing", "invalid", "verdict", "path", "meaning", "passed")
    probes: dict[str, dict[str, list[str]]] = {key: {} for key in names}
    path_rates: list[Fraction] = []
    if not result.cases or any(not case.trials for case in result.cases.values()):
        raise ValueError("expected a complete fidelity result with trials")
    for key, case in result.cases.items():
        path_rates.append(
            Fraction(sum(t.paths for t in case.trials.values()), len(case.trials))
        )
        for name, trial in case.trials.items():
            reason: str
            if case.status != "scored":
                reason = case.status
            elif not trial.verdicts:
                reason = "verdict"
            elif not trial.paths:
                reason = "path"
            elif not trial.meaning:
                reason = "meaning"
            else:
                reason = "passed"
            probes[reason].setdefault(key, []).append(name)
    return FidelityBreakdown(
        suite_revision=result.suite_revision,
        prediction_revision=result.prediction_revision,
        scope=result.scope,
        split=result.split,
        run=result.run,
        path_score=float(mean(path_rates)),
        outcomes={
            reason: FidelityOutcome(
                count=sum(map(len, items.values())),
                share=float(
                    sum(
                        Fraction(len(ids), len(result.cases[key].trials))
                        for key, ids in items.items()
                    )
                    / len(result.cases)
                ),
                probes=items,
            )
            for reason, items in probes.items()
        },
    )


class AdditionAssessment(Model):
    """A source review can reject material even when a local probe never used it."""

    passage: Id
    revision: Text
    reviewer: Text
    reviewed_on: Day
    unsupported: list[Text]
    reason: Text


class Adjudications(Model):
    decisions: list[ExtractionDecision] = Field(default_factory=list)
    assessments: list[AdditionAssessment] = Field(default_factory=list)


class PassageAudit(Model):
    revision: str
    status: Literal["scored", "missing", "invalid"]
    expected_claims: int
    matched_claims: int
    expected_objections: int
    matched_objections: int
    coverage: float
    additions: list[str]
    missing: list[str]
    check_wording: list[str]
    check_metadata: list[str]


class FidelityAudit(Model):
    protocol: Literal["passage_audit_v1"] = "passage_audit_v1"
    suite_revision: str
    submission_revision: str
    split: Split
    arguments: int
    automatic_fidelity: float
    normalized_scheme_fidelity: float
    reviewed_fidelity: float | None
    negative_endpoints: int
    answered_negatives: int
    false_acceptances: int
    false_support: float | None
    conservative_false_support: float | None
    unassessed: float
    decisive_recall: float | None
    mean_source_coverage: float
    passages_with_additions: int
    reviewed_for_additions: int
    unsupported_addition_rate: float | None
    assessments: list[AdditionAssessment] = Field(default_factory=list)
    passages_needing_review: int
    passages: dict[str, PassageAudit]
    decisions: list[ExtractionDecision] = Field(default_factory=list)


def negative_counts(report: FidelityResult) -> tuple[int, int, int]:
    """Denominator includes negative endpoints of missing and invalid submissions."""
    negatives = sum(
        case.expected[key].verdict != "conditional"
        for case in report.cases.values()
        for probe in case.trials.values()
        for key in (probe.before, probe.after)
    )
    answered = report.summary.false_support.total
    false = report.summary.false_support.count
    return negatives, answered, false


def _normalize(arg: Argument) -> Argument:
    clean = arg.model_copy(deep=True)
    for step in clean.steps.values():
        canonical = scheme_name(step.scheme)
        if canonical:
            step.scheme = canonical
    return clean


def _reason(obj: Objection) -> str:
    return " ".join((obj.reason or "").split())


def _audit_one(
    key: str, ref: Argument, arg: Argument | None, report: FidelityResult
) -> PassageAudit:
    case = report.cases[key]
    wanted = len(ref.claims) + len(ref.objections)
    revision = _digest([key, ref, arg])
    missing = []
    additions = []
    metadata: list[str] = []
    wording = []
    claims = attacks = 0
    if arg is None:
        missing = [*ref.claims, *ref.objections]
    else:
        match = _measure(key, "primary", ref, arg, [], {})
        for k in ref.claims:
            if match.score.claims[k].status == "equivalent":
                claims += 1
            else:
                missing.append(k)
        for seen, expected in match.claims.items():
            if expected not in ref.claims:
                additions.append(f"claim {seen}")
                continue
            a, b = ref.claims[expected], arg.claims[seen]
            if b.meaning:
                fields = b.meaning.model_dump(exclude_defaults=True)
                original = a.meaning.model_dump(exclude_defaults=True) if a.meaning else {}
                metadata.extend(
                    f"{seen}.{name}" for name in sorted(fields.keys() - original.keys())
                )
        for sid, aligned in match.steps.items():
            if aligned not in ref.steps:
                additions.append(f"step {sid}")
            elif arg.steps[sid].warrant and not ref.steps[aligned].warrant:
                additions.append(f"warrant {sid}")

        # Preserve the directed target, the exact via step, and multiplicity.
        def shape(o: Objection) -> tuple[str, str, str, str]:
            target = match.steps[o.target] if o.kind == "undercut" else match.claims[o.target]
            return match.claims[o.by], o.kind, target, match.steps[o.via] if o.via else ""

        available = Counter((shape(o), _reason(o)) for o in arg.objections.values())
        for oid, obj in ref.objections.items():
            expected_shape: tuple[str, str, str, str] = (
                obj.by,
                obj.kind,
                obj.target,
                obj.via or "",
            )
            item = (expected_shape, _reason(obj))
            if available[item]:
                available[item] -= 1
                attacks += 1
            else:
                missing.append(oid)
                if any(n and s == expected_shape for (s, _), n in available.items()):
                    wording.append(oid)
        for oid, obj in arg.objections.items():
            item = (shape(obj), _reason(obj))
            if available[item]:
                available[item] -= 1
                additions.append(f"objection {oid}")
    return PassageAudit(
        revision=revision,
        status=case.status,
        expected_claims=len(ref.claims),
        matched_claims=claims,
        expected_objections=len(ref.objections),
        matched_objections=attacks,
        coverage=(claims + attacks) / wanted,
        additions=sorted(additions),
        missing=sorted(missing),
        check_wording=sorted(wording),
        check_metadata=sorted(metadata),
    )


def audit_fidelity(
    suite: FidelitySuite,
    submission: FidelitySubmission | dict[str, Any],
    *,
    split: Split = "held_out",
    decisions: list[ExtractionDecision] | None = None,
    assessments: list[AdditionAssessment] | None = None,
) -> FidelityAudit:
    """Compute original v1, an isolated scheme-normalization diagnostic, and coverage.

    Never accept decisions from the prediction file. If supplied separately,
    reviewer decisions must be dated and valid for the original v1 comparison.
    Flags cover the whole passage, not only the branches exercised by a probe.
    """
    data = FidelitySubmission.model_validate(submission)
    if data.decisions:
        raise ValueError("automatic submissions cannot supply their own review decisions")
    if suite.scope != "passage":
        raise ValueError("a whole-source audit requires a passage suite")
    original = score_fidelity(suite, data, split=split)
    reviewed = None
    if decisions:
        if any(d.reviewed_on is None for d in decisions):
            raise ValueError("supply a date for each independent review")
        bundle = FidelitySubmission(predictions=data.predictions, decisions=decisions)
        reviewed = score_fidelity(suite, bundle, split=split).summary.score
    normalized = suite.model_copy(deep=True)
    inputs: dict[str, Any] = {}
    rows: dict[str, PassageAudit] = {}
    for k, case in normalized.select(split).items():
        ref = case.reference = _normalize(case.reference)
        source = ref.source
        assert isinstance(source, Source)
        raw = data.predictions.get(k)
        arg = None
        if original.cases[k].status == "scored":
            assert raw is not None
            value = raw.model_dump() if isinstance(raw, Argument) else raw
            arg = _normalize(Argument.from_extraction(value, source=source))
            inputs[k] = arg
        elif raw is not None:
            inputs[k] = {}
        rows[k] = _audit_one(k, ref, arg, original)
    secondary = score_fidelity(normalized, {"predictions": inputs}, split=split)
    checked: set[str] = set()
    assessments = [AdditionAssessment.model_validate(v) for v in (assessments or [])]
    for ruling in assessments:
        row = rows.get(ruling.passage)
        if row is None or row.status != "scored" or ruling.passage in checked:
            raise ValueError("review each available prediction at most once")
        if ruling.revision != row.revision:
            raise ValueError("stale whole-source assessment")
        if len(set(ruling.unsupported)) != len(ruling.unsupported):
            raise ValueError("duplicate unsupported item")
        # Reviewers inspect all nodes, even where the reference aligns. Do not
        # restrict them to the automatic list of unmatched IDs.
        arg = inputs[ruling.passage]
        names = {
            f"{kind} {k}"
            for kind, items in (
                ("claim", arg.claims),
                ("step", arg.steps),
                ("objection", arg.objections),
            )
            for k in items
        }
        names.update(f"warrant {k}" for k, s in arg.steps.items() if s.warrant)
        if set(ruling.unsupported) - names:
            raise ValueError("unsupported item does not exist in this prediction")
        checked.add(ruling.passage)
    negatives, answered, false = negative_counts(original)
    stats = original.summary
    return FidelityAudit(
        suite_revision=original.suite_revision,
        submission_revision=original.prediction_revision,
        split=split,
        arguments=len(rows),
        automatic_fidelity=stats.score,
        normalized_scheme_fidelity=secondary.summary.score,
        reviewed_fidelity=reviewed,
        negative_endpoints=negatives,
        answered_negatives=answered,
        false_acceptances=false,
        false_support=stats.false_support.rate,
        conservative_false_support=(false + negatives - answered) / negatives
        if negatives
        else None,
        unassessed=stats.unassessed.rate or 0,
        decisive_recall=stats.decisive_recall.rate,
        mean_source_coverage=float(
            mean(
                Fraction(
                    x.matched_claims + x.matched_objections,
                    x.expected_claims + x.expected_objections,
                )
                for x in rows.values()
            )
        ),
        passages_with_additions=sum(bool(x.additions) for x in rows.values()),
        reviewed_for_additions=len(checked),
        unsupported_addition_rate=(
            sum(bool(r.unsupported) for r in assessments) / len(rows)
            if len(checked) == len(rows)
            else None
        ),
        assessments=assessments,
        passages_needing_review=sum(
            bool(x.additions or x.missing or x.check_wording or x.check_metadata)
            for x in rows.values()
        ),
        passages=rows,
        decisions=decisions or [],
    )
