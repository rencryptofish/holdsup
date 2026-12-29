"""Queries about constrained completions, joint withdrawals and nearby alternatives."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING, Annotated, Any, Literal, TypeVar

import z3
from pydantic import Field

from .grounded import Label
from .models import ById, Id, Model
from .reviewing import QueryContext
from .symbolic import Budget, BudgetExceeded, Clause, Condition, Goal, Symbolic

if TYPE_CHECKING:
    from .analysis import Analyzer
    from .report import Report

Cost = Annotated[int, Field(ge=1)]
Coverage = Literal["every", "some", "no", "inconsistent", "unknown"]


class ScenarioQuery(Model):
    target: Id | None = None
    assume: list[Id] = Field(default_factory=list)
    withdraw: list[Id] = Field(default_factory=list)
    candidates: list[Id] | None = None
    withdraw_candidates: list[Id] = Field(default_factory=list)
    clauses: list[Clause] = Field(default_factory=list)
    costs: ById[Cost] = Field(default_factory=dict)
    goal: Goal = "in"
    limit: int = Field(default=32, ge=1, le=10000)
    timeout_ms: int | None = Field(default=None, ge=1, le=60000)
    explain: bool = True


class Scenario(Model):
    input_revision: str
    target: str
    on: list[Id]
    assume: list[Id]
    withdraw: list[Id]
    label: Label
    cost: int

    def replay(self, engine: Analyzer) -> Report:
        if engine._fingerprint != self.input_revision:
            raise ValueError("the inputs or review options have changed since this scenario")
        report = engine.evaluate(assume=self.assume, withdraw=self.withdraw, explore=False)
        if self.target not in report.claims or report.claims[self.target].label != self.label:
            raise ValueError("scenario label did not survive replay")
        return report


class WitnessPair(Model):
    meets_goal: Scenario
    misses_goal: Scenario
    changes: list[Id]
    cost: int


class ScenarioResult(Model):
    context: QueryContext
    target: str
    query: ScenarioQuery
    candidates: list[str]
    candidate_policy: Literal["automatic", "explicit"]
    candidate_kinds: dict[str, str]
    costs: dict[str, int]
    coverage: Coverage = "unknown"
    witnesses: dict[Label, Scenario] = Field(default_factory=dict)
    minimum_cost: Scenario | None = None
    mandatory: Condition | None = None
    closest_pair: WitnessPair | None = None
    minimal: list[Scenario] | None = None
    conditions: list[Condition] | None = None
    complete: bool = True
    partial: list[str] = Field(default_factory=list)
    solver_checks: int = 0
    elapsed_ms: int = 0
    nodes: int = 0
    cyclic_nodes: int = 0


class Space:
    """Validated choices on one immutable analyzer, shared by structural and mass queries."""

    def __init__(self, engine: Analyzer, query: ScenarioQuery):
        self.engine = engine
        self.query = query
        self.target = query.target or engine._arg.thesis
        if self.target not in engine._arg.claims:
            raise ValueError(f"unknown or unavailable target {self.target!r}")
        self.node = f"c:{self.target}"
        self.grants = set(engine._review.assumptions) | set(query.assume)
        self.withdraw = set(query.withdraw)
        engine._validate_grants(self.grants)
        if self.target in self.grants:
            raise ValueError("cannot directly grant the query target")
        if not self.withdraw <= engine._gates.keys():
            raise ValueError("unknown withdrawal")
        self.disabled = (engine._disabled - {engine._gates[k] for k in self.grants}) | {
            engine._gates[k] for k in self.withdraw
        }
        self.baseline = engine._labels(self.disabled)
        self.relevant = engine._ancestors(self.target)
        grants = (
            engine._auto_candidates(self.baseline, self.grants, self.relevant)
            - {self.target}
            - self.withdraw
            if query.candidates is None
            else set(query.candidates)
        )
        if self.target in grants:
            raise ValueError("cannot directly grant the query target")
        if grants & (self.grants | self.withdraw):
            raise ValueError("a candidate is already fixed")
        engine._validate_grants(grants)
        remove = set(query.withdraw_candidates)
        if not remove <= engine._gates.keys() or any(
            engine._gates[k] in self.disabled for k in remove
        ):
            raise ValueError("withdrawal candidates must have enabled gates")
        self.candidates = sorted(grants | remove)
        self.switches = {k: engine._gates[k] for k in self.candidates}
        self.kinds = {
            k: "withdrawal" if k in remove else engine._candidate_kind(k)
            for k in self.candidates
        }
        self.costs = {k: query.costs.get(k, 1) for k in self.candidates}
        refs = set(query.costs)
        for clause in query.clauses:
            refs.update([*clause.on, *clause.off])
        if missing := refs - set(self.candidates):
            raise ValueError(f"unknown switch in constraints or costs: {sorted(missing)}")

    def scenario(self, on: Iterable[str]) -> Scenario:
        active = set(on)
        if not active <= self.switches.keys() or not all(
            c.matches(active) for c in self.query.clauses
        ):
            raise ValueError("disallowed scenario")
        changes = {self.switches[k] for k in active}
        label = self.engine._labels(self.disabled ^ changes)[self.node]
        remove = active.intersection(self.query.withdraw_candidates)
        return Scenario(
            input_revision=self.engine._fingerprint,
            target=self.target,
            on=sorted(active),
            assume=sorted(self.grants | (active - remove)),
            withdraw=sorted(self.withdraw | remove),
            label=label,
            cost=sum(self.costs[k] for k in active),
        )

    def compile(self, budget: Budget) -> Symbolic:
        return Symbolic(
            self.engine._graph,
            self.node,
            self.disabled,
            self.switches,
            self.query.clauses,
            budget,
        )


_T = TypeVar("_T")


def _bounded(
    items: Iterator[_T], limit: int, result: ScenarioResult, section: str
) -> Iterator[_T]:
    for i, item in enumerate(items):
        if i == limit:
            result.partial.append(section)
            return
        yield item


def robust(
    engine: Analyzer, query: ScenarioQuery | dict[str, Any] | None = None, **kwargs: Any
) -> ScenarioResult:
    """Ask whether the goal holds in every, some or no admissible completion."""
    if query is not None and kwargs:
        raise ValueError("supply a query or keyword options")
    spec = ScenarioQuery.model_validate(kwargs if query is None else query)
    budget = Budget(spec.timeout_ms or engine._timeout_ms)
    space = Space(engine, spec)
    result = ScenarioResult(
        context=engine._context(space.relevant),
        target=space.target,
        query=spec,
        candidates=space.candidates,
        candidate_policy="automatic" if spec.candidates is None else "explicit",
        candidate_kinds=space.kinds,
        costs=space.costs,
    )
    if result.context.incomplete_checks:
        result.complete = False
        result.partial.append("A relevant formal query was incomplete.")
        result.elapsed_ms = budget.elapsed_ms
        return result
    section = "coverage"
    try:
        symbolic = space.compile(budget)
        result.nodes, result.cyclic_nodes = symbolic.size, symbolic.cyclic_nodes
        solver = z3.Solver(ctx=symbolic.ctx)
        solver.add(symbolic.allowed)
        labels: tuple[Label, ...] = ("in", "out", "undecided")
        for label in labels:
            if budget.check(solver, symbolic.predicates[label]):
                witness = space.scenario(symbolic.active(solver.model()))
                if witness.label != label:
                    raise RuntimeError("symbolic witness failed grounded replay")
                result.witnesses[label] = witness
        outcomes = {
            label != "in" if spec.goal == "not_in" else label == spec.goal
            for label in result.witnesses
        }
        if not outcomes:
            result.coverage = "inconsistent"
        elif outcomes == {True}:
            result.coverage = "every"
        elif outcomes == {False}:
            result.coverage = "no"
        else:
            result.coverage = "some"
        if spec.explain:
            result.minimal, result.conditions = [], []
            if True in outcomes:
                section = "minimum_cost"
                cheap = symbolic.cheapest(spec.goal, space.costs)
                if cheap is not None:
                    result.minimum_cost = space.scenario(cheap)
                    section = "mandatory"
                    result.mandatory = symbolic.mandatory(spec.goal, cheap)
                if False in outcomes:
                    section = "closest_pair"
                    pair = symbolic.closest(spec.goal, space.costs)
                    if pair:
                        changes = sorted(set(pair[0]) ^ set(pair[1]))
                        result.closest_pair = WitnessPair(
                            meets_goal=space.scenario(pair[0]),
                            misses_goal=space.scenario(pair[1]),
                            changes=changes,
                            cost=sum(space.costs[k] for k in changes),
                        )
                section = "minimal"
                for active in _bounded(
                    symbolic.minimal(spec.goal), spec.limit, result, section
                ):
                    result.minimal.append(space.scenario(active))
                result.minimal.sort(key=lambda s: (len(s.on), s.on))
                section = "conditions"
                result.conditions.extend(
                    _bounded(
                        symbolic.sufficient(spec.goal, result.mandatory),
                        spec.limit,
                        result,
                        section,
                    )
                )
                result.conditions.sort(key=lambda c: (len(c.on) + len(c.off), c.on, c.off))
    except BudgetExceeded:
        result.partial.append(f"solver budget exhausted during {section}")
    result.complete = not result.partial
    result.elapsed_ms, result.solver_checks = budget.elapsed_ms, budget.checks
    return result


def withdrawals(
    engine: Analyzer,
    *,
    target: str | None = None,
    assume: list[str] | None = None,
    candidates: list[str] | None = None,
    **kwargs: Any,
) -> ScenarioResult:
    """Minimal jointly decisive withdrawals from an accepted target."""
    basis = Space(engine, ScenarioQuery(target=target, assume=assume or [], candidates=[]))
    if basis.baseline[basis.node] != "in":
        raise ValueError("withdrawals require a currently accepted target")
    if candidates is None:
        candidates = sorted(k for k in basis.relevant if engine._gates[k] not in basis.disabled)
    return robust(
        engine,
        target=target,
        assume=assume or [],
        candidates=[],
        withdraw_candidates=candidates,
        goal="not_in",
        **kwargs,
    )
