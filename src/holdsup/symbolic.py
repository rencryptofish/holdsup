"""Symbolic grounded labelling over a finite set of changing gates.

Use one Boolean expression per acyclic gate. Unroll only strongly connected
components and start them at the least informative labelling.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from math import ceil
from time import monotonic
from typing import Any, Literal

import z3
from pydantic import Field, model_validator

from .grounded import Framework, Label
from .models import Id, Model


class Clause(Model):
    """A disjunction. At least one named on-switch or off-switch must match."""

    on: list[Id] = Field(default_factory=list)
    off: list[Id] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_clause(self) -> Clause:
        if not self.on and not self.off:
            raise ValueError("an empty clause has no literals")
        return self

    def matches(self, active: set[str]) -> bool:
        return bool(active.intersection(self.on) or set(self.off) - active)


class Condition(Model):
    """A conjunction. Unmentioned switches are free."""

    on: list[Id] = Field(default_factory=list)
    off: list[Id] = Field(default_factory=list)

    @model_validator(mode="after")
    def disjoint(self) -> Condition:
        if set(self.on) & set(self.off):
            raise ValueError("a condition cannot require a switch both on and off")
        return self

    def matches(self, active: set[str]) -> bool:
        return set(self.on) <= active and not active.intersection(self.off)


class BudgetExceeded(Exception):
    pass


class Budget:
    def __init__(self, timeout_ms: int):
        if type(timeout_ms) is not int or not 1 <= timeout_ms <= 60000:
            raise ValueError("timeout_ms must be 1 to 60000")
        self.start = monotonic()
        self.deadline = self.start + timeout_ms / 1000
        self.checks = 0

    def remaining(self) -> int:
        ms = ceil((self.deadline - monotonic()) * 1000)
        if ms <= 0:
            raise BudgetExceeded
        return ms

    def check(self, solver: Any, *assumptions: z3.BoolRef) -> bool:
        solver.set(timeout=self.remaining())
        self.checks += 1
        state = solver.check(*assumptions)
        if state == z3.unknown:
            raise BudgetExceeded
        return bool(state == z3.sat)

    @property
    def elapsed_ms(self) -> int:
        return ceil((monotonic() - self.start) * 1000)


def _components(edges: dict[str, list[str]], root: str) -> Iterator[list[str]]:
    """Iterative Kosaraju on the reachable slice. Yield dependencies first."""
    seen: set[str] = set()
    order: list[str] = []
    reverse: dict[str, list[str]] = {}
    todo = [(root, False)]
    while todo:
        node, exit_node = todo.pop()
        if exit_node:
            order.append(node)
        elif node not in seen:
            seen.add(node)
            todo.append((node, True))
            for child in edges[node]:
                reverse.setdefault(child, []).append(node)
                todo.append((child, False))
    groups = []
    for node in reversed(order):
        if node not in seen:
            continue
        stack = [node]
        group = []
        while stack:
            child = stack.pop()
            if child in seen:
                seen.remove(child)
                group.append(child)
                stack.extend(reverse.get(child, ()))
        groups.append(group)
    yield from reversed(groups)


Goal = Literal["in", "out", "undecided", "not_in"]


class Symbolic:
    """The same labelled graph as Framework.grounded, parameterized by switch IDs."""

    def __init__(
        self,
        graph: Framework,
        target: str,
        disabled: set[str],
        switches: dict[str, str],
        clauses: list[Clause],
        budget: Budget,
    ) -> None:
        self.budget = budget
        self.ctx = ctx = z3.Context()
        self.true, self.false = z3.BoolVal(True, ctx=ctx), z3.BoolVal(False, ctx=ctx)
        self.vars = {key: z3.Bool(f"switch:{key}", ctx=ctx) for key in switches}
        self.allowed = self.all(
            self.any(
                [
                    *(self.vars[k] for k in clause.on),
                    *(z3.Not(self.vars[k]) for k in clause.off),
                ]
            )
            for clause in clauses
        )
        enabled = {
            gate: self.vars[k] if gate in disabled else z3.Not(self.vars[k])
            for k, gate in switches.items()
        }
        incoming = graph.attackers()
        for gate in disabled - enabled.keys():
            incoming[gate] = []
            enabled[gate] = self.false
        states: dict[str, tuple[z3.BoolRef, z3.BoolRef]] = {}
        self.rounds = 0
        self.cyclic_nodes = 0
        for group in _components(incoming, target):
            budget.remaining()
            cyclic = len(group) > 1 or group[0] in incoming[group[0]]
            if cyclic:
                self.cyclic_nodes += len(group)
                for node in group:
                    states[node] = (self.false, self.negate(enabled.get(node, self.true)))
            for _ in range(len(group)):
                self.rounds += 1
                updates = {}
                for node in group:
                    active = enabled.get(node, self.true)
                    parents = [states[prev] for prev in incoming[node]]
                    accepted = self.all([active, *(out for _, out in parents)])
                    defeated = self.any([self.negate(active), *(yes for yes, _ in parents)])
                    updates[node] = (accepted, defeated)
                if cyclic and all(
                    z3.eq(yes, states[n][0]) and z3.eq(no, states[n][1])
                    for n, (yes, no) in updates.items()
                ):
                    break
                states.update(updates)
                budget.remaining()
        self.size = len(states)
        yes, no = states[target]
        self.predicates: dict[Goal, z3.BoolRef] = {
            "in": yes,
            "out": no,
            "undecided": self.negate(self.any([yes, no])),
            "not_in": self.negate(yes),
        }

    def negate(self, term: z3.BoolRef) -> z3.BoolRef:
        if z3.is_true(term):
            return self.false
        if z3.is_false(term):
            return self.true
        return term.arg(0) if z3.is_not(term) else z3.Not(term)

    def all(self, terms: Iterable[z3.BoolRef]) -> z3.BoolRef:
        remaining = []
        for term in terms:
            if z3.is_false(term):
                return self.false
            if not z3.is_true(term):
                remaining.append(term)
        if not remaining:
            return self.true
        return remaining[0] if len(remaining) == 1 else z3.And(*remaining)

    def any(self, terms: Iterable[z3.BoolRef]) -> z3.BoolRef:
        remaining = []
        for term in terms:
            if z3.is_true(term):
                return self.true
            if not z3.is_false(term):
                remaining.append(term)
        if not remaining:
            return self.false
        return remaining[0] if len(remaining) == 1 else z3.Or(*remaining)

    def solver(self, predicate: z3.BoolRef) -> z3.Solver:
        solver = z3.Solver(ctx=self.ctx)
        solver.add(self.allowed, predicate)
        return solver

    def active(self, model: z3.ModelRef) -> list[str]:
        return [
            key
            for key, term in self.vars.items()
            if z3.is_true(model.eval(term, model_completion=True))
        ]

    def evaluate(self, on: set[str]) -> Label:
        """Evaluate a full assignment, useful as a differential testing oracle."""
        pairs = [(v, self.true if k in on else self.false) for k, v in self.vars.items()]
        if z3.is_true(z3.simplify(z3.substitute(self.predicates["in"], *pairs))):
            return "in"
        if z3.is_true(z3.simplify(z3.substitute(self.predicates["out"], *pairs))):
            return "out"
        return "undecided"

    def minimal(self, goal: Goal = "in") -> Iterator[list[str]]:
        """Enumerate inclusion-minimal satisfying switch sets, all other switches off."""
        solver = self.solver(self.predicates[goal])
        while self.budget.check(solver):
            current = self.active(solver.model())
            while current:
                smaller = self.all(
                    [
                        *(self.negate(self.vars[k]) for k in self.vars.keys() - set(current)),
                        self.any(self.negate(self.vars[k]) for k in current),
                    ]
                )
                if not self.budget.check(solver, smaller):
                    break
                current = self.active(solver.model())
            yield current
            if not current:
                return
            solver.add(self.any(self.negate(self.vars[k]) for k in current))

    def mandatory(self, goal: Goal, winning: list[str]) -> Condition:
        """Collect the signed literals true in every allowed winning assignment."""
        solver = self.solver(self.predicates[goal])
        on = set(winning)
        possible = set(self.vars)
        while possible:
            differs = self.any(
                self.negate(self.vars[k]) if k in on else self.vars[k] for k in sorted(possible)
            )
            if not self.budget.check(solver, differs):
                break
            possible -= on ^ set(self.active(solver.model()))
        return Condition(on=sorted(on & possible), off=sorted(possible - on))

    def sufficient(self, goal: Goal, mandatory: Condition | None = None) -> Iterator[Condition]:
        """Prime signed conditions under constraints, including overlapping primes.

        A dual variable selects each literal of a candidate conjunction. A second
        solver finds counterexamples. Each one rules out every candidate that
        admits it. Blocking only full satisfying assignments would miss primes.
        """
        adverse = self.solver(self.negate(self.predicates[goal]))
        if mandatory is not None and z3.is_true(self.allowed):
            # On an unrestricted cube every prime must include every mandatory
            # literal. If that conjunction suffices, it is the unique prime.
            fixed_atoms = [self.vars[k] for k in mandatory.on] + [
                self.negate(self.vars[k]) for k in mandatory.off
            ]
            if not self.budget.check(adverse, *fixed_atoms):
                yield mandatory
                return
        candidate = self.solver(self.predicates[goal])
        literals: dict[tuple[str, bool], z3.BoolRef] = {}
        selectors: dict[tuple[str, bool], z3.BoolRef] = {}
        for k, term in self.vars.items():
            for sign in (True, False):
                tag = (k, sign)
                literals[tag] = term if sign else self.negate(term)
                selectors[tag] = z3.Bool(f"fixed:{sign}:{k}", ctx=self.ctx)
                candidate.add(z3.Implies(selectors[tag], literals[tag]))

        def counterexample(fixed: list[tuple[str, bool]]) -> bool:
            if not self.budget.check(adverse, *(literals[tag] for tag in fixed)):
                return False
            losing = set(self.active(adverse.model()))
            candidate.add(self.any(selectors[k, k not in losing] for k in self.vars))
            return True

        first = True
        while self.budget.check(candidate):
            model = candidate.model()
            if first:
                on = set(self.active(model))
                fixed = [(k, k in on) for k in self.vars]
                first = False
            else:
                fixed = [
                    tag
                    for tag, s in selectors.items()
                    if z3.is_true(model.eval(s, model_completion=True))
                ]
                if counterexample(fixed):
                    continue
            # Every subset still admits the original winning witness. Failure
            # of sufficiency is preserved under further deletion.
            for tag in fixed.copy():
                trial = [t for t in fixed if t != tag]
                if not counterexample(trial):
                    fixed = trial
            yield Condition(
                on=[k for k, sign in fixed if sign], off=[k for k, sign in fixed if not sign]
            )
            if not fixed:
                return
            candidate.add(self.any(self.negate(selectors[tag]) for tag in fixed))

    def cheapest(self, goal: Goal, costs: dict[str, int]) -> list[str] | None:
        engine = z3.Optimize(ctx=self.ctx)
        engine.add(self.allowed, self.predicates[goal])
        if self.vars:
            engine.minimize(z3.Sum([z3.If(v, costs[k], 0) for k, v in self.vars.items()]))
        if not self.budget.check(engine):
            return None
        return self.active(engine.model())

    def closest(self, goal: Goal, costs: dict[str, int]) -> tuple[list[str], list[str]] | None:
        if not self.vars:
            return None
        other = {k: z3.Bool(f"other:{k}", ctx=self.ctx) for k in self.vars}
        pairs = [(v, other[k]) for k, v in self.vars.items()]
        solver = z3.Optimize(ctx=self.ctx)
        solver.add(
            self.allowed,
            self.predicates[goal],
            z3.substitute(self.allowed, *pairs),
            z3.Not(z3.substitute(self.predicates[goal], *pairs)),
        )
        changes = [z3.If(v != other[k], costs[k], 0) for k, v in self.vars.items()]
        solver.minimize(z3.Sum(changes))
        solver.minimize(z3.Sum([z3.If(v, costs[k], 0) for k, v in self.vars.items()]))
        if not self.budget.check(solver):
            return None
        model = solver.model()
        return self.active(model), [
            k for k, v in other.items() if z3.is_true(model.eval(v, model_completion=True))
        ]
