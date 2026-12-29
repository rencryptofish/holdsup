"""Compare readings, evidence policies, and repairs without pooling their supports."""

from __future__ import annotations

from collections.abc import Mapping
from itertools import combinations
from typing import Any, Literal

from pydantic import Field, JsonValue

from .analysis import Analyzer
from .identity import MeaningComparison, compare_claims
from .models import Argument, ById, Claim, Id, Model, Review, Text
from .report import Report
from .reviewing import EvidencePolicy, ReviewOptions, View
from .sources import SourcePack


class Edit(Model):
    path: list[str]
    before: JsonValue = None
    after: JsonValue = None


class Reading(Model):
    description: Text
    argument: Argument
    review: Review = Field(default_factory=Review)
    sources: SourcePack | None = None


class Repair(Reading):
    scope_cost: Text


class Views(Model):
    target: str
    as_argued: Report
    with_external: Report
    with_repair: Report
    edits: list[Edit]
    scope_cost: str | None
    repair_description: str | None


class Difference(Model):
    left: str
    right: str
    argument_edits: list[Edit]
    review_edits: list[Edit]
    changed_labels: list[str]
    flipped: bool
    unchanged_proofs: list[str]
    target_meaning: MeaningComparison
    source_revision_changed: bool


Stability = Literal[
    "stable_acceptance",
    "stable_nonacceptance",
    "sensitive",
    "different_targets",
    "unassessed",
    "incomplete",
]


class Comparison(Model):
    target: str
    descriptions: dict[str, str]
    reports: dict[str, Report]
    differences: list[Difference]
    smallest_flips: list[Difference]
    stability: Stability


def _diff(left: Any, right: Any, path: list[str]) -> list[Edit]:
    if isinstance(left, dict) and isinstance(right, dict):
        edits = []
        for key in sorted(left.keys() | right.keys()):
            edits.extend(_diff(left.get(key), right.get(key), [*path, str(key)]))
        return edits
    if left == right and type(left) is type(right):
        return []
    return [Edit(path=path, before=left, after=right)]


def _inputs(arg: Argument, rev: Review) -> dict[str, Any]:
    data = rev.model_dump(mode="json", exclude_none=True, exclude={"binding"})
    # Compare stable finding IDs when supplied, avoiding shifts after a deletion.
    if all(e.id for e in rev.evidence):
        data["evidence"] = {
            e.id: e.model_dump(mode="json", exclude_none=True) for e in rev.evidence
        }
    return {"argument": arg.model_dump(mode="json", exclude_none=True), "review": data}


def _options(options: ReviewOptions | dict[str, Any] | None) -> ReviewOptions:
    return ReviewOptions.model_validate(options if options is not None else {})


def _target(arg: Argument, target: str) -> Argument:
    if target not in arg.claims:
        raise ValueError(f"missing common target {target!r}")
    return arg.model_copy(update={"thesis": target})


def compare_views(
    argument: Argument | dict[str, Any],
    review: Review | dict[str, Any] | None = None,
    *,
    target: str | None = None,
    repair: Repair | dict[str, Any] | None = None,
    options: ReviewOptions | dict[str, Any] | None = None,
    sources: SourcePack | dict[str, Any] | None = None,
    timeout_ms: int = 2000,
) -> Views:
    """Use cumulative layers for additions or supply a separately reviewed replacement."""
    arg = Argument.model_validate(argument)
    target = target or arg.thesis
    arg = _target(arg, target)
    rev = Review.model_validate(review if review is not None else {})
    change = Repair.model_validate(repair) if repair is not None else None

    def run(view: View, graph: Argument, findings: Review) -> tuple[Report, dict[str, Any]]:
        settings = _options(options)
        settings.view = view
        pack = change.sources if view == "with_repair" and change else sources
        analyzer = Analyzer(
            graph, findings, options=settings, sources=pack, timeout_ms=timeout_ms
        )
        return analyzer.evaluate(), _inputs(analyzer._arg, analyzer._review)

    author, _ = run("as_argued", arg, rev)
    external, before = run("with_external", arg, rev)
    repaired, after = run(
        "with_repair",
        _target(change.argument, target) if change else arg,
        change.review if change else rev,
    )
    edits = _diff(before, after, [])
    return Views(
        target=target,
        as_argued=author,
        with_external=external,
        with_repair=repaired,
        edits=edits,
        scope_cost=change.scope_cost if change else None,
        repair_description=change.description if change else None,
    )


class ReadingQuery(Model):
    target: Id
    readings: ById[Reading] = Field(min_length=2)
    options: ReviewOptions = Field(default_factory=ReviewOptions)


def _target_meaning(
    target: str, lhs: Claim, rhs: Claim, first: Report, second: Report
) -> MeaningComparison:
    anchors = [report.audit.grounding[target] for report in (first, second)]
    issues = {issue.field for anchor in anchors for issue in anchor.issues}
    for report, anchor in zip((first, second), anchors, strict=True):
        if anchor.location == "ambiguous":
            issues.add("quote")
        if report.audit.sources:
            link = report.audit.sources.claims.get(target)
            if link and (link.status in {"conflict", "stale"} or link.location == "ambiguous"):
                issues.add("source")
    if issues:
        return MeaningComparison(
            relation="unassessed",
            method="grounding",
            reason="Resolve the grounding of both targets before comparing their meanings.",
            differences=sorted(issues),
        )
    same_passage = (
        first.source is not None
        and first.source == second.source
        and anchors[0].location == anchors[1].location == "unique"
        and (anchors[0].start, anchors[0].end) == (anchors[1].start, anchors[1].end)
        and anchors[0].speaker == anchors[1].speaker
    )
    return compare_claims(lhs, rhs, same_context=same_passage)


def compare_readings(
    readings: Mapping[str, Reading | dict[str, Any]],
    *,
    target: str,
    options: ReviewOptions | dict[str, Any] | None = None,
    timeout_ms: int = 2000,
) -> Comparison:
    """Find the smallest observed flips among the submitted, complete readings only."""
    query = ReadingQuery.model_validate(
        {"readings": dict(readings), "target": target, "options": _options(options)}
    )
    reports = {}
    inputs = {}
    for name, reading in query.readings.items():
        arg = _target(reading.argument, target)
        engine = Analyzer(
            arg,
            reading.review,
            options=query.options,
            sources=reading.sources,
            timeout_ms=timeout_ms,
        )
        reports[name] = engine.evaluate()
        inputs[name] = _inputs(arg, reading.review)
    differences = []
    for a, b in combinations(reports, 2):
        first, second = reports[a], reports[b]
        left_arg, right_arg = query.readings[a].argument, query.readings[b].argument
        first_source = query.readings[a].sources
        second_source = query.readings[b].sources
        lhs, rhs = left_arg.claims[target], right_arg.claims[target]
        changes = _diff(inputs[a]["argument"], inputs[b]["argument"], ["argument"])
        review_changes = _diff(inputs[a]["review"], inputs[b]["review"], ["review"])
        changed = {e.path[2] for e in changes if len(e.path) > 2 and e.path[1] == "claims"}
        proofs = []
        for sid in sorted(first.steps.keys() & second.steps.keys()):
            left, right = first.steps[sid], second.steps[sid]
            if (
                left.translation
                and left.translation == right.translation
                and left.logic
                and left.logic.status == "entailed"
                and changed.intersection([*left.inputs, left.conclusion])
            ):
                proofs.append(sid)
        labels = sorted(
            k
            for k in first.claims.keys() & second.claims.keys()
            if first.claims[k].label != second.claims[k].label
        )
        differences.append(
            Difference(
                left=a,
                right=b,
                argument_edits=changes,
                review_edits=review_changes,
                changed_labels=labels,
                flipped=(first.claims[target].label == "in")
                != (second.claims[target].label == "in"),
                unchanged_proofs=proofs,
                target_meaning=_target_meaning(target, lhs, rhs, first, second),
                source_revision_changed=(
                    left_arg.source != right_arg.source
                    or {
                        k: d.signature()
                        for k, d in (first_source.documents if first_source else {}).items()
                    }
                    != {
                        k: d.signature()
                        for k, d in (second_source.documents if second_source else {}).items()
                    }
                ),
            )
        )
    # Prefer differences that isolate interpretation from independent review changes.
    flips = [
        d
        for d in differences
        if d.flipped
        and d.target_meaning.relation == "equivalent"
        and not reports[d.left].context.incomplete_checks
        and not reports[d.right].context.incomplete_checks
    ]

    def cost(d: Difference) -> tuple[bool, int, int]:
        return (
            bool(d.review_edits) or d.source_revision_changed,
            len(d.argument_edits) + len(d.review_edits) + int(d.source_revision_changed),
            len(d.review_edits),
        )

    least = min(map(cost, flips), default=None)
    relations = {diff.target_meaning.relation for diff in differences}
    stability: Stability
    if relations & {"contradiction", "distinct", "overlap"}:
        stability = "different_targets"
    elif "unassessed" in relations:
        stability = "unassessed"
    elif any(report.context.incomplete_checks for report in reports.values()):
        stability = "incomplete"
    elif any(diff.flipped for diff in differences):
        stability = "sensitive"
    else:
        accepted = all(report.claims[target].label == "in" for report in reports.values())
        stability = "stable_acceptance" if accepted else "stable_nonacceptance"
    return Comparison(
        target=target,
        descriptions={name: r.description for name, r in query.readings.items()},
        reports=reports,
        differences=differences,
        smallest_flips=[d for d in flips if cost(d) == least],
        stability=stability,
    )


def compare_policies(
    argument: Argument | dict[str, Any],
    review: Review | dict[str, Any],
    policies: Mapping[str, EvidencePolicy | dict[str, Any]],
    *,
    options: ReviewOptions | dict[str, Any] | None = None,
    sources: SourcePack | dict[str, Any] | None = None,
    timeout_ms: int = 2000,
) -> dict[str, Report]:
    """A source policy changes the query, leaving historical review bindings intact."""
    if len(policies) < 2:
        raise ValueError("supply at least two policies")
    reports = {}
    for name, policy in policies.items():
        settings = _options(options)
        settings.policy = EvidencePolicy.model_validate(policy)
        reports[name] = Analyzer(
            argument, review, options=settings, sources=sources, timeout_ms=timeout_ms
        ).evaluate()
    return reports
