"""Budgeted, resumable blind review of a set of intact argument graphs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from .contrast import ContrastInput, ContrastSession
from .contrast_review import (
    ContrastBallot,
    ContrastDecision,
    ContrastPacket,
    ContrastPlan,
    _normalized,
    contrast_plan,
    contrast_prompt,
    dispute_packet,
    reconcile_ballots,
    resolve_contrasts,
    validate_ballot,
)
from .models import Argument, ById, Id, Model
from .reader import Reader, ReaderCall, _Run

_Status = Literal["pending", "invalid", "selected", "ambiguous", "unresolved", "conflict"]
_Stop = Literal[
    "waiting",
    "invalid_response",
    "incomplete_search",
    "no_questions",
    "single_survivor",
    "no_survivors",
    "budget",
    "exhausted",
]


class ContrastWorkflowInput(Model):
    """Replaying responses refits the plan from the original graphs at each round."""

    panel: ContrastInput
    questions_per_round: int = Field(default=1, ge=1, le=512)
    max_rounds: int = Field(default=3, ge=1, le=64)
    max_subsets: int = Field(default=256, ge=1, le=65536)
    responses: ById[Any] = Field(default_factory=dict)


class ContrastRound(Model):
    plan: ContrastPlan
    decision: ContrastDecision | None = None


class ContrastWorkflow(Model):
    """The plans and calls are private. Only pending prompts are intended for readers."""

    comparison_revision: str
    max_subsets: int = Field(ge=1, le=65536)
    complete: bool
    partial: list[str]
    rounds: list[ContrastRound]
    remaining: list[Id]
    selected: Id | None = None
    status: _Status
    stop: _Stop
    calls: list[ReaderCall]
    pending: ById[str]

    def argument(self, panel: ContrastInput | dict[str, Any]) -> Argument:
        """Export a complete selected reading for the usual, separate evidence checks."""
        if self.status != "selected" or self.selected is None:
            raise ValueError("no unique reviewed reading, inspect the remaining alternatives")
        session = ContrastSession(panel)
        if session.revision != self.comparison_revision:
            raise ValueError("the graph panel has changed since review")
        remaining = sorted(session.readings)
        asked: set[str] = set()
        for row in self.rounds:
            decision = row.decision
            if (
                decision is None
                or not row.plan.complete
                or row.plan.partial
                or row.plan.readers != remaining
                or asked.intersection(row.plan.packet.questions)
            ):
                raise ValueError("inconsistent review history")
            replay = resolve_contrasts(
                session,
                row.plan,
                decision.resolution.ballots,
                adjudicator=decision.resolution.adjudicator,
                max_subsets=self.max_subsets,
            )
            if replay != decision:
                raise ValueError("review decision does not replay")
            remaining = decision.remaining
            asked.update(row.plan.packet.questions)
        if (
            not self.complete
            or self.partial
            or self.pending
            or self.stop != "single_survivor"
            or any(call.error for call in self.calls)
            or not asked
            or self.remaining != remaining
            or remaining != [self.selected]
            or self.rounds[-1].decision is None
            or self.rounds[-1].decision.status != "selected"
            or _review_status(self.rounds, remaining) != "selected"
        ):
            raise ValueError("selected reading does not match the reviewed decisions")
        return session.readings[self.selected]


def _review_status(rounds: list[ContrastRound], remaining: list[str]) -> _Status:
    # New evidence can eliminate a previously untestable reading. It cannot
    # settle an earlier disputed answer.
    decisions = [r.decision for r in rounds if r.decision is not None]
    if any(d.resolution.unresolved or d.skipped.keys() & set(remaining) for d in decisions):
        return "unresolved"
    if len(remaining) > 1 or any(
        endpoint.support not in ("yes", "no") or endpoint.missing
        for d in decisions
        for answer in d.resolution.answers.values()
        for endpoint in (answer.before, answer.after)
        if endpoint is not None
    ):
        return "ambiguous"
    return "selected"


def _ask(
    run: _Run,
    provider: Reader | None,
    packet: ContrastPacket,
    number: int,
    reviewer: str,
    tickets: list[str],
    previous: list[ContrastBallot],
) -> ContrastBallot | None:
    """The adjudicator receives the ticket IDs, never earlier votes or graph predictions."""
    task = f"r{number}.{reviewer}"
    public = dispute_packet(packet, previous) if reviewer == "adjudicate" else packet
    prompt = (
        f"Your reviewer identifier is {reviewer}. Answer only these question IDs: "
        + ", ".join(tickets)
        + "\n\n"
        + contrast_prompt(public)
    )
    live = task not in run.responses
    run.reader = provider

    def parse(raw: str) -> ContrastBallot:
        vote = ContrastBallot.from_json(raw)
        validate_ballot(packet if vote.revision == packet.revision else public, vote)
        if live and (vote.kind != "model" or vote.reviewer != reviewer):
            raise ValueError(
                "a model callback must use kind=model and its assigned reviewer ID"
            )
        if _normalized(vote.reviewer) in {_normalized(v.reviewer) for v in previous}:
            raise ValueError("reviewers and adjudicator must be distinct")
        if vote.answers.keys() - set(tickets):
            raise ValueError("answer only assigned questions")
        return vote

    return run.ask(task, prompt, parse)


def review_contrasts(
    request: ContrastWorkflowInput | dict[str, Any],
    reviewer: Reader | None = None,
    *,
    second_reviewer: Reader | None = None,
    adjudicator: Reader | None = None,
) -> ContrastWorkflow:
    """Ask new questions among survivors, retaining unresolved earlier judgments.

    Each callback must start a fresh context. By default the first callable also
    handles the other roles. Omit callables to collect prompts for offline use.
    """
    data = ContrastWorkflowInput.model_validate(request)
    session = ContrastSession(data.panel)
    report = session.compare()
    rounds: list[ContrastRound] = []
    calls: list[ReaderCall] = []
    pending: dict[str, str] = {}
    run = _Run(None, data.responses, calls, pending)
    remaining = sorted(data.panel.readings)
    asked: list[str] = []
    if second_reviewer is None:
        second_reviewer = reviewer
    if adjudicator is None:
        adjudicator = reviewer

    def finish(
        stop: _Stop,
    ) -> ContrastWorkflow:
        run.check_consumed()
        status: _Status
        if any(call.error for call in calls):
            status, stop = "invalid", "invalid_response"
        elif pending:
            status = "pending"
        elif not remaining:
            status = "conflict"
        elif not report.complete or not asked:
            status = "unresolved"
        else:
            status = _review_status(rounds, remaining)
        return ContrastWorkflow(
            comparison_revision=report.revision,
            max_subsets=data.max_subsets,
            complete=report.complete,
            partial=report.partial,
            rounds=rounds,
            remaining=remaining,
            selected=remaining[0] if status == "selected" else None,
            status=status,
            stop=stop,
            calls=calls,
            pending=pending,
        )

    if not report.complete:
        return finish("incomplete_search")

    for number in range(1, data.max_rounds + 1):
        plan = contrast_plan(
            session,
            report,
            limit=data.questions_per_round,
            readers=remaining,
            exclude=asked,
        )
        if not plan.packet.questions:
            return finish("exhausted" if asked else "no_questions")
        row = ContrastRound(plan=plan)
        rounds.append(row)
        votes: list[ContrastBallot] = []
        for role, provider in (("review_1", reviewer), ("review_2", second_reviewer)):
            vote = _ask(
                run, provider, plan.packet, number, role, list(plan.packet.questions), votes
            )
            if vote is not None:
                votes.append(vote)
        if len(votes) < 2:
            return finish("waiting")
        resolution = reconcile_ballots(plan.packet, votes)
        third = None
        if resolution.conflicts:
            third = _ask(
                run, adjudicator, plan.packet, number, "adjudicate", resolution.conflicts, votes
            )
            if third is None:
                return finish("waiting")
        row.decision = resolve_contrasts(
            session, plan, votes, adjudicator=third, max_subsets=data.max_subsets
        )
        asked.extend(plan.packet.questions)
        remaining = row.decision.remaining
        if not remaining:
            return finish("no_survivors")
        if len(remaining) == 1:
            return finish("single_survivor")
        if plan.omitted == 0:
            return finish("exhausted")
    return finish("budget")
