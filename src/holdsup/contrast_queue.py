"""Prioritize inspection without ballots, reference answers or automatic graph selection."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from .contrast_review import ContrastPlan, _stamp
from .models import ById, Id, Model, Text


class ContrastQueueInput(Model):
    """One private first-round plan per panel, before collecting reviewer answers."""

    plans: ById[ContrastPlan] = Field(min_length=1)
    by_source: bool = False
    audit_size: int = Field(default=0, ge=0)
    seed: int = 1789


class ContrastQueue(Model):
    """The first five lists partition the input IDs. No category certifies accuracy."""

    questioned: list[Id]
    related: list[Id]
    incomplete: list[Id]
    audit: list[Id]
    unflagged: list[Id]
    # Subset of 'questioned' where limit=0. Replan to actually see a question.
    needs_packet: list[Id]
    plan_revisions: ById[Text]
    by_source: bool
    audit_size: int
    seed: int


def queue_contrasts(request: ContrastQueueInput | dict[str, Any]) -> ContrastQueue:
    """Prioritize panels with questions and draw a repeatable sample of the rest.

    In source mode, assignments and the audit size apply to exact source documents,
    including their metadata. Incomplete searches always have their own queue. A
    related, otherwise unflagged panel is listed for inspection when another panel
    for the same source is incomplete or generated a question.
    """
    data = ContrastQueueInput.model_validate(request)
    groups: dict[str, list[str]] = {}
    questioned: set[str] = set()
    incomplete: set[str] = set()
    for key, plan in data.plans.items():
        group = _stamp(plan.packet.source.model_dump()) if data.by_source else key
        groups.setdefault(group, []).append(key)
        if not plan.complete:
            incomplete.add(key)
        elif plan.candidate_count:
            questioned.add(key)

    flagged = questioned | incomplete
    related: list[str] = []
    pool: list[str] = []
    for group, ids in groups.items():
        if flagged.intersection(ids):
            related.extend(k for k in ids if k not in flagged)
        else:
            pool.append(group)
    pool.sort(key=lambda k: _stamp(["contrast-audit-v1", data.seed, k]))
    return ContrastQueue(
        questioned=sorted(questioned),
        related=sorted(related),
        incomplete=sorted(incomplete),
        audit=sorted(k for g in pool[: data.audit_size] for k in groups[g]),
        unflagged=sorted(k for g in pool[data.audit_size :] for k in groups[g]),
        needs_packet=sorted(k for k in questioned if not data.plans[k].packet.questions),
        plan_revisions={k: data.plans[k].revision for k in sorted(data.plans)},
        by_source=data.by_source,
        audit_size=data.audit_size,
        seed=data.seed,
    )
