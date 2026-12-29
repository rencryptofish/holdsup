"""Compare independent whole-passage readings under the same hypothetical withdrawals."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import Field

from .models import Argument, ById, Id, Model, Selector, locate
from .provenance import _digest
from .schemes import scheme_name
from .selection import SelectorPolicy, _distance, _grants, _panel, _simulate


class PassagePanel(Model):
    readings: ById[Argument] = Field(min_length=2)
    selector: SelectorPolicy = "first"
    max_pairs: int = Field(default=128, ge=1)
    seed: int = 1789


class PassageDifference(Model):
    alternative: Id
    removed: list[Id]
    added: list[Id]
    verdict_impact: float
    path_impact: float
    example: list[list[Id]] | None = Field(default=None, min_length=2, max_length=2)


class PassageReview(Model):
    revision: str
    selected: Id | None = None
    selections: dict[str, Id] = Field(default_factory=dict)
    issues: list[str] = Field(default_factory=list)
    differences: list[PassageDifference] = Field(default_factory=list)
    interventions: int = 0
    sampled: bool = False


@dataclass
class _Alignment:
    names: dict[str, str]
    claims: dict[str, str]
    links: dict[str, str]


def _align(arg: Argument) -> _Alignment:
    source = arg.source
    if source is None:
        raise ValueError("supply the original source for alignment")

    def anchor(
        key: str, quote: str | None, selector: Selector | None
    ) -> tuple[int, int] | None:
        if not quote:
            return None
        spans = locate(source.text, quote, selector)
        if len(spans) != 1:
            raise ValueError(f"ambiguous occurrence for {key}")
        return spans[0]

    names = {}
    claims = {}
    links = {}
    for key, claim in arg.claims.items():
        # Require the same source occurrence, speaker, proposition, qualifications
        # and structured meaning. Uncertain paraphrases require a person.
        name = "claim:" + _digest(
            [
                anchor(key, claim.quote, claim.selector),
                claim.model_dump(exclude={"quote", "selector"}),
            ]
        )
        if name in claims:
            raise ValueError(f"indistinguishable claims for {key}")
        names[key] = name
        claims[name] = key
    for key, step in arg.steps.items():
        if step.force != "defeasible":
            raise ValueError("only defeasible steps can be replayed on this panel")
        content = step.model_dump(exclude={"warrant_quote", "warrant_selector"})
        content.update(
            premises=sorted(names[k] for k in step.premises),
            backing=sorted(names[k] for k in step.backing),
            conclusion=names[step.conclusion],
            scheme=scheme_name(step.scheme) or step.scheme,
        )
        name = "step:" + _digest(
            [anchor(key, step.warrant_quote, step.warrant_selector), content]
        )
        if name in links:
            raise ValueError(f"indistinguishable steps for {key}")
        names[key] = name
        links[name] = key
    for key, obj in arg.objections.items():
        content = obj.model_dump()
        content.update(
            by=names[obj.by], target=names[obj.target], via=names[obj.via] if obj.via else None
        )
        name = "objection:" + _digest(content)
        if name in links:
            raise ValueError(f"indistinguishable objections for {key}")
        links[name] = key
    return _Alignment(names, claims, links)


def review_passages(panel: PassagePanel | dict[str, Any]) -> PassageReview:
    """Abstain if a roster or attribution differs. Never splice competing readings.

    Rank changes by their observed joint impact. With multiple differences
    this does not attribute a whole-graph effect to any individual link.
    """
    job = PassagePanel.model_validate(panel)
    report = PassageReview(revision=_digest([job, list(job.readings)]))
    first = next(iter(job.readings))
    original = job.readings[first]
    aligned = {}
    for key, arg in job.readings.items():
        if arg.source != original.source:
            report.issues.append(f"{key}: source differs from {first}")
            continue
        try:
            aligned[key] = _align(arg)
        except ValueError as exc:
            report.issues.append(f"{key}: {exc}")
    if report.issues:
        return report
    draft = aligned[first]
    for key, row in aligned.items():
        if row.claims.keys() != draft.claims.keys():
            report.issues.append(
                f"{key}: check source spans, speakers and claim meanings against {first}"
            )
        elif row.names[job.readings[key].thesis] != draft.names[original.thesis]:
            report.issues.append(f"{key}: thesis differs from {first}")
    if report.issues:
        return report
    internal = {s.conclusion for s in original.steps.values()}
    leaves = sorted(
        draft.names[k] for k in original.claims.keys() - internal - {original.thesis}
    )
    pairs, report.sampled = _panel(leaves, job.max_pairs, job.seed)
    report.interventions = len(pairs)
    local = {k: [row.claims[i] for i in leaves] for k, row in aligned.items()}
    results = {
        k: _simulate(job.readings[k], row.names, local[k], pairs) for k, row in aligned.items()
    }
    choices = report.selections
    choices["first"] = first
    choices["links"] = min(
        aligned,
        key=lambda k: sum(
            len(aligned[k].links.keys() ^ row.links.keys()) for row in aligned.values()
        ),
    )
    for method in ("verdict", "path"):
        losses = {
            k: sum(_distance(row, other, method == "path") for other in results.values())
            for k, row in results.items()
        }
        choices[method] = min(losses, key=losses.__getitem__)
    report.selected = selected = choices[job.selector]
    before = aligned[selected].links
    baseline = results[selected]
    for key, row in aligned.items():
        after = row.links
        if before.keys() == after.keys():
            continue
        example = None
        for (a, b), x, y in zip(pairs, baseline, results[key], strict=True):
            if x != y:
                example = [_grants(a, local[selected]), _grants(b, local[selected])]
                break
        report.differences.append(
            PassageDifference(
                alternative=key,
                removed=sorted(before[k] for k in before.keys() - after.keys()),
                added=sorted(after[k] for k in after.keys() - before.keys()),
                verdict_impact=_distance(baseline, results[key], False) / max(1, len(pairs)),
                path_impact=_distance(baseline, results[key], True) / max(1, len(pairs)),
                example=example,
            )
        )
    report.differences.sort(key=lambda x: -x.path_impact)
    return report
