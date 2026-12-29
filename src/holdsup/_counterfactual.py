"""Independent benchmark semantics and source-aligned explanations for interventions.

The oracle is deliberately restricted to grants, contrary evidence, defeasible
steps and direct or inference-backed objections. It never calls the production
solver, its graph compiler or an SMT solver.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal, Self

from pydantic import Field, model_validator

from .grounded import Label
from .models import Argument, Id, Model
from .report import Report, Verdict


class FidelityState(Model):
    """A complete hypothetical situation. The empty set means no direct grounds."""

    grants: list[Id] = Field(default_factory=list)
    contradicts: list[Id] = Field(default_factory=list)
    expected: Literal["conditional", "unsupported", "defeated", "undecided"] | None = None

    @model_validator(mode="after")
    def disjoint(self) -> Self:
        inputs = self.grants + self.contradicts
        if len(inputs) != len(set(inputs)):
            raise ValueError("each input can have only one evidence state")
        return self

    @property
    def key(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        return tuple(sorted(self.grants)), tuple(sorted(self.contradicts))


@dataclass(frozen=True)
class Frame:
    """The observable parts of one evaluation needed to explain its verdict."""

    verdict: Verdict
    labels: dict[str, Label]
    bases: set[str]
    denied: set[str]
    supports: dict[str, list[str]]


def observed(report: Report) -> Frame:
    attacks: dict[str, Label] = {
        key: "in" if v.status == "active" else "out" if v.status == "inactive" else "undecided"
        for key, v in report.objections.items()
    }
    return Frame(
        report.verdict,
        {k: c.label for k, c in report.claims.items()}
        | {k: s.label for k, s in report.steps.items()}
        | attacks,
        {k for k, c in report.claims.items() if c.direct_basis != "none"},
        {k for k, c in report.claims.items() if c.evidence_status == "contradicted"},
        {k: c.supporting_steps for k, c in report.claims.items()},
    )


def reference_frame(arg: Argument, state: FidelityState) -> Frame:
    """Least fixed point of direct three-valued equations, including cycles.

    False, unknown and true are ordered 0, 1, 2 for conjunction/disjunction.
    In the information order every update refines unknown to true or false. A
    cycle that never acquires grounds for either polarity stays undecided.
    """
    offered = set(state.grants)
    denied = set(state.contradicts)
    incoming: dict[str, list[str]] = defaultdict(list)
    objections: dict[tuple[str, str], list[str]] = defaultdict(list)
    for sid, step in arg.steps.items():
        incoming[step.conclusion].append(sid)
    for oid, obj in arg.objections.items():
        objections[obj.kind, obj.target].append(oid)

    values = dict.fromkeys([*arg.claims, *arg.steps, *arg.objections], 1)

    def free(kind: str, target: str) -> int:
        return 2 - max((values[k] for k in objections[kind, target]), default=0)

    for _ in range(len(values) + 1):
        new = {}
        for oid, obj in arg.objections.items():
            new[oid] = min(values[obj.by], values[obj.via] if obj.via else 2)
        for sid, step in arg.steps.items():
            new[sid] = min(free("undercut", sid), *(values[x] for x in step.inputs))
        for key in arg.claims:
            basis = free("undermine", key) if key in offered else 0
            support = max((values[x] for x in incoming[key]), default=basis)
            new[key] = 0 if key in denied else min(free("rebut", key), max(basis, support))
        if new == values:
            break
        values = new
    else:
        raise RuntimeError("reference equations failed to reach a fixed point")

    lookup: tuple[Label, ...] = ("out", "undecided", "in")
    labels = {k: lookup[v] for k, v in values.items()}
    root = arg.thesis
    verdict: Verdict
    if labels[root] == "in":
        verdict = "conditional"
    elif labels[root] == "undecided":
        verdict = "undecided"
    elif min(free("undermine", root), free("rebut", root)) == 0:
        verdict = "defeated"
    else:
        verdict = "unsupported"
    return Frame(
        verdict,
        labels,
        {k for k in offered if free("undermine", k) == 2},
        denied,
        {
            k: [s for s in incoming[k] if labels[s] == "in"] if labels[k] == "in" else []
            for k in arg.claims
        },
    )


class FidelityTrace(Model):
    """A finite explanation using aligned IDs, including objections and missing inputs."""

    verdict: Verdict
    claims: list[str]
    steps: list[str]
    reasons: list[str]


def trace(arg: Argument, frame: Frame, names: dict[str, str]) -> FidelityTrace:
    """Trace live support, attempts blocked by attacks, and unmet prerequisites.

    Only trace the thesis slice. A dormant alternative with an absent premise
    does not compete with a successful argument. If no route succeeds, account
    for each failed route. Preserve all surviving routes, including branches
    that meet again before the final inference.
    """
    attacks: dict[str, list[str]] = defaultdict(list)
    incoming: dict[str, list[str]] = defaultdict(list)
    for oid, obj in arg.objections.items():
        attacks[obj.target].append(oid)
    for sid, step in arg.steps.items():
        incoming[step.conclusion].append(sid)
    labels = frame.labels
    reasons: set[str] = set()
    seen: set[str] = set()
    todo = [arg.thesis]

    def challenged(key: str) -> bool:
        return any(labels[oid] != "out" for oid in attacks[key])

    while todo:
        key = todo.pop()
        if key in seen:
            continue
        seen.add(key)
        name = names[key]
        reasons.add(f"{name} {labels[key]}")
        if key in arg.steps:
            step = arg.steps[key]
            inputs = " + ".join(sorted(names[x] for x in step.premises))
            if step.backing:
                inputs += " backed by " + " + ".join(sorted(names[x] for x in step.backing))
            reasons.add(f"{name} ({inputs}) -> {names[step.conclusion]}")
            todo.extend(step.inputs)
        else:
            if key in frame.denied:
                reasons.add(f"contradicted {name}")
                continue
            if key in frame.bases:
                reasons.add(f"granted {name}")
            live = frame.supports[key]
            for sid in live:
                reasons.add(f"{name} via {names[sid]}")
            todo.extend(live)
            for sid in incoming[key]:
                if labels[key] != "in" or (
                    challenged(sid) and all(labels[p] == "in" for p in arg.steps[sid].inputs)
                ):
                    todo.append(sid)
        for oid in attacks[key]:
            obj = arg.objections[oid]
            # An answered objection is part of the defense. An absent one
            # makes no contribution until it acquires grounds.
            if (
                labels[oid] == "out"
                and not challenged(obj.by)
                and not (obj.via and challenged(obj.via))
            ):
                continue
            via = f" via {names[obj.via]}" if obj.via else ""
            reasons.add(f"{obj.kind} {names[obj.by]}{via} -> {name} {labels[oid]}")
            todo.append(obj.by)
            if obj.via:
                todo.append(obj.via)
    return FidelityTrace(
        verdict=frame.verdict,
        claims=sorted(names[k] for k in seen if k in arg.claims),
        steps=sorted(names[k] for k in seen if k in arg.steps),
        reasons=sorted(reasons),
    )
