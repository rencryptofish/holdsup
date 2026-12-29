"""Sharp bounds on acceptance under an explicitly described population of reviews."""

from __future__ import annotations

from fractions import Fraction
from itertools import combinations, product
from math import prod
from typing import TYPE_CHECKING, Any, Literal, Self

import z3
from pydantic import Field, model_validator

from .models import ById, Id, Model, Text
from .rates import Probability, exact
from .reviewing import QueryContext
from .scenarios import Scenario, ScenarioQuery, Space
from .symbolic import Budget, BudgetExceeded, Clause, Condition

if TYPE_CHECKING:
    from .analysis import Analyzer


class MassRange(Model):
    lower: Probability
    upper: Probability

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if exact(self.lower) > exact(self.upper):
            raise ValueError("lower mass exceeds upper mass")
        return self


class MassConstraint(Model):
    event: Condition
    probability: Probability | MassRange
    given: Condition | None = None
    minimum_given: Probability | None = None
    rationale: Text

    @model_validator(mode="after")
    def conditioning(self) -> Self:
        if self.given is not None:
            if self.minimum_given is None or exact(self.minimum_given) <= 0:
                raise ValueError("conditional bounds need a positive minimum_given")
        elif self.minimum_given is not None:
            raise ValueError("minimum_given needs a conditioning event")
        return self


class ProbabilityQuery(Model):
    """The event is grounded acceptance across the declared review population."""

    population: Text
    candidates: list[Id]
    target: Id | None = None
    assume: list[Id] = Field(default_factory=list)
    withdraw: list[Id] = Field(default_factory=list)
    withdraw_candidates: list[Id] = Field(default_factory=list)
    clauses: list[Clause] = Field(default_factory=list)
    marginals: ById[Probability | MassRange] = Field(default_factory=dict)
    constraints: ById[MassConstraint] = Field(default_factory=dict)
    independent: bool = False
    max_worlds: int = Field(default=1024, ge=1, le=16384)
    timeout_ms: int = Field(default=10000, ge=1, le=60000)

    @model_validator(mode="after")
    def valid_distribution(self) -> Self:
        keys = set(self.candidates) | set(self.withdraw_candidates)
        refs = set(self.marginals)
        for item in self.constraints.values():
            for event in (item.event, item.given):
                if event:
                    refs.update([*event.on, *event.off])
        if refs - keys:
            raise ValueError(f"unknown probability switches: {sorted(refs - keys)}")
        if self.independent and (
            keys != set(self.marginals)
            or any(isinstance(x, MassRange) for x in self.marginals.values())
        ):
            raise ValueError("independence requires point marginals for every switch")
        if not self.marginals and not self.constraints:
            raise ValueError("declare at least one probability constraint")
        return self


class Mass(Model):
    scenario: Scenario
    probability: str


class Measurement(Model):
    event: Condition
    at_lower: str
    at_upper: str


class ProbabilityResult(Model):
    context: QueryContext
    interpretation: Literal["review_acceptance"] = "review_acceptance"
    target: str
    query: ProbabilityQuery
    status: Literal["bounded", "inconsistent", "unknown", "too_large"] = "unknown"
    lower: str | None = None
    upper: str | None = None
    lower_distribution: list[Mass] = Field(default_factory=list)
    upper_distribution: list[Mass] = Field(default_factory=list)
    independent: str | None = None
    independent_conflicts: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    distinguishing_measurements: list[Measurement] = Field(default_factory=list)
    worlds: int = 0
    complete: bool = False
    elapsed_ms: int = 0
    reason: str | None = None


def _worlds(
    space: Space, spec: ProbabilityQuery, budget: Budget, result: ProbabilityResult
) -> list[Scenario]:
    worlds = []
    if len(space.candidates) <= spec.max_worlds.bit_length() - 1:
        for mask in product((False, True), repeat=len(space.candidates)):
            budget.remaining()
            active = {key for key, value in zip(space.candidates, mask, strict=True) if value}
            if all(clause.matches(active) for clause in spec.clauses):
                worlds.append(space.scenario(active))
    elif not spec.clauses:
        result.status = "too_large"
        result.reason = "More allowed worlds than max_worlds. No distribution was optimized."
    else:
        # Constrained spaces can have few allowed worlds even with many switches.
        symbolic = space.compile(budget)
        solver = symbolic.solver(symbolic.true)
        while budget.check(solver):
            if len(worlds) == spec.max_worlds:
                result.status = "too_large"
                result.reason = "Admissible worlds exceed max_worlds. No truncated estimate."
                break
            on = set(symbolic.active(solver.model()))
            worlds.append(space.scenario(on))
            solver.add(
                symbolic.any(
                    symbolic.negate(term) if key in on else term
                    for key, term in symbolic.vars.items()
                )
            )
    result.worlds = len(worlds)
    return worlds


def _measurements(
    result: ProbabilityResult, keys: list[str], budget: Budget
) -> list[Measurement]:
    """Joint measurements separating the two returned extremal distributions."""
    if result.lower == result.upper:
        return []
    differences = []
    for n in (1, 2):
        for group in combinations(keys, n):
            budget.remaining()
            event = Condition(on=list(group))
            low, high = (
                sum(
                    (
                        exact(row.probability)
                        for row in distribution
                        if event.matches(set(row.scenario.on))
                    ),
                    Fraction(0),
                )
                for distribution in [result.lower_distribution, result.upper_distribution]
            )
            if low != high:
                differences.append(
                    (
                        abs(low - high),
                        Measurement(event=event, at_lower=str(low), at_upper=str(high)),
                    )
                )
    differences.sort(key=lambda x: -x[0])
    return [m for _, m in differences[:5]]


def _optimize(
    space: Space,
    spec: ProbabilityQuery,
    worlds: list[Scenario],
    result: ProbabilityResult,
    budget: Budget,
) -> None:
    ctx = z3.Context()
    active = [set(w.on) for w in worlds]
    # Retain zero-mass forbidden worlds for small problems so the unsat core
    # can name exactly which admissibility clauses conflict with which rates.
    full = len(space.candidates) < spec.max_worlds.bit_length()
    if spec.clauses and full:
        for mask in product((False, True), repeat=len(space.candidates)):
            budget.remaining()
            on = {k for k, value in zip(space.candidates, mask, strict=True) if value}
            if not all(c.matches(on) for c in spec.clauses):
                active.append(on)
    masses = [z3.Real(f"mass:{i}", ctx=ctx) for i in range(len(active))]
    zero = z3.RealVal(0, ctx=ctx)

    def amount(indices: list[int]) -> z3.ArithRef:
        return z3.Sum([masses[i] for i in indices]) if indices else zero

    def rational(value: Probability) -> z3.ArithRef:
        return z3.RealVal(str(exact(value)), ctx=ctx)

    requirements = {
        f"marginal:{k}": MassConstraint(
            event=Condition(on=[k]), probability=p, rationale="Supplied marginal"
        )
        for k, p in spec.marginals.items()
    }
    requirements.update({f"constraint:{k}": c for k, c in spec.constraints.items()})
    background = [m >= 0 for m in masses] + [z3.Sum(masses) == 1]
    restrictions = {}
    if full:
        for i, clause in enumerate(spec.clauses):
            restrictions[f"clause:{i}"] = (
                amount([j for j, on in enumerate(active) if not clause.matches(on)]) == 0
            )
    for name, rule in requirements.items():
        budget.remaining()
        base = [
            i for i, on in enumerate(active) if rule.given is None or rule.given.matches(on)
        ]
        subset = [i for i in base if rule.event.matches(active[i])]
        numerator = amount(subset)
        denominator = amount(base) if rule.given else z3.RealVal(1, ctx=ctx)
        p = rule.probability
        tests = (
            [
                numerator >= rational(p.lower) * denominator,
                numerator <= rational(p.upper) * denominator,
            ]
            if isinstance(p, MassRange)
            else [numerator == rational(p) * denominator]
        )
        if rule.minimum_given is not None:
            tests.append(denominator >= rational(rule.minimum_given))
        restrictions[name] = z3.And(*tests)
    feasibility = z3.Solver(ctx=ctx)
    feasibility.add(*background)
    for key, constraint in restrictions.items():
        feasibility.assert_and_track(constraint, z3.Bool(key, ctx=ctx))
    if not budget.check(feasibility):
        result.status = "inconsistent"
        result.conflicts = sorted(str(label) for label in feasibility.unsat_core())
        if not full:
            result.conflicts.extend(f"clause:{i}" for i in range(len(spec.clauses)))
        result.reason = (
            "No joint distribution on the allowed scenarios satisfies these constraints."
        )
        result.complete = True
        return
    wins = [i for i, w in enumerate(worlds) if w.label == "in"]
    objective = amount(wins)
    for maximize in (False, True):
        solver = z3.Optimize(ctx=ctx)
        solver.add(*background, *restrictions.values())
        handle = solver.maximize(objective) if maximize else solver.minimize(objective)
        if not budget.check(solver):
            raise BudgetExceeded
        value = Fraction(str(handle.value()))
        model = solver.model()
        weights = [Fraction(str(model.eval(m))) for m in masses]
        if value != sum(weights[i] for i in wins):
            raise BudgetExceeded
        atoms = [
            Mass(scenario=w, probability=str(p))
            for w, p in zip(worlds, weights[: len(worlds)], strict=True)
            if p
        ]
        if maximize:
            result.upper, result.upper_distribution = str(value), atoms
        else:
            result.lower, result.lower_distribution = str(value), atoms
    if spec.independent:
        rates = {k: exact(p) for k, p in spec.marginals.items() if not isinstance(p, MassRange)}
        weights = [
            prod((p if k in on else 1 - p for k, p in rates.items()), start=Fraction(1))
            for on in active
        ]
        if sum(weights) != 1:
            result.independent_conflicts.append(
                "allowed scenarios exclude positive product mass"
            )
        else:
            substitutions = [
                (m, rational(str(p))) for m, p in zip(masses, weights, strict=True)
            ]
            for key, test in restrictions.items():
                if not z3.is_true(z3.simplify(z3.substitute(test, *substitutions))):
                    result.independent_conflicts.append(key)
        if not result.independent_conflicts:
            result.independent = str(sum((weights[i] for i in wins), Fraction(0)))
    result.distinguishing_measurements = _measurements(result, space.candidates, budget)
    result.status = "bounded"
    result.complete = True


def _clause_conflict(spec: ProbabilityQuery, budget: Budget) -> list[str]:
    ctx = z3.Context()
    solver = z3.Solver(ctx=ctx)
    variables = {
        k: z3.Bool(f"switch:{k}", ctx=ctx)
        for k in [*spec.candidates, *spec.withdraw_candidates]
    }
    for i, clause in enumerate(spec.clauses):
        solver.assert_and_track(
            z3.Or(
                *(variables[k] for k in clause.on), *(z3.Not(variables[k]) for k in clause.off)
            ),
            z3.Bool(f"clause:{i}", ctx=ctx),
        )
    if budget.check(solver):
        raise RuntimeError("empty scenario space was satisfiable")
    return sorted(str(label) for label in solver.unsat_core())


def probability_bounds(
    engine: Analyzer,
    query: ProbabilityQuery | dict[str, Any] | None = None,
    **kwargs: Any,
) -> ProbabilityResult:
    """Optimize mass on accepted scenarios. No prior is assigned by default."""
    if query is not None and kwargs:
        raise ValueError("supply a probability query or keywords")
    spec = ProbabilityQuery.model_validate(kwargs if query is None else query)
    budget = Budget(spec.timeout_ms)
    space = Space(
        engine,
        ScenarioQuery(
            target=spec.target,
            assume=spec.assume,
            withdraw=spec.withdraw,
            candidates=spec.candidates,
            withdraw_candidates=spec.withdraw_candidates,
            clauses=spec.clauses,
        ),
    )
    result = ProbabilityResult(
        context=engine._context(space.relevant), target=space.target, query=spec
    )
    if result.context.incomplete_checks:
        result.reason = "A relevant formal query was incomplete."
        result.elapsed_ms = budget.elapsed_ms
        return result
    try:
        worlds = _worlds(space, spec, budget, result)
        if result.status == "too_large":
            pass
        elif not worlds:
            result.status = "inconsistent"
            result.conflicts = _clause_conflict(spec, budget)
            result.reason = "The clauses allow no scenarios."
            result.complete = True
        else:
            _optimize(space, spec, worlds, result, budget)
    except BudgetExceeded:
        result.reason = "The solver budget ended before all requested results were available."
    result.elapsed_ms = budget.elapsed_ms
    return result
