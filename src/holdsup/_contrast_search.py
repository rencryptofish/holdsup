"""Paired symbolic search over the same source-anchored switches in two graphs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import z3

from .analysis import Analyzer
from .scenarios import ScenarioQuery, Space
from .symbolic import Budget, Symbolic

SupportGroup = tuple[tuple[str, ...], tuple[str, ...]]

ContrastStatus = Literal[
    "single_withdrawal",
    "difference_without_single_withdrawal",
    "no_acceptance_difference",
    "no_joint_support",
    "incomplete",
]


@dataclass(frozen=True)
class SearchResult:
    status: ContrastStatus
    grants: list[str] | None = None
    removed: str | None = None


@dataclass
class Scope:
    """Per-reader settings. Only switch names cross the two independent Z3 contexts."""

    engine: Analyzer
    target: str
    steps: set[str]
    roots: dict[str, str]  # Canonical -> local
    groups: dict[SupportGroup, list[str]]  # Shared occurrences, local direct step IDs

    def active_groups(self, steps: list[str]) -> set[SupportGroup]:
        live = set(steps)
        return {group for group, ids in self.groups.items() if live.intersection(ids)}

    def active_if_accepted(
        self, group: SupportGroup, model: Symbolic, budget: Budget
    ) -> z3.BoolRef:
        """True when at least one direct inference of this shape is active.

        Called only under joint acceptance. A derived target cannot be granted,
        so a sole group already has to be active if the target is accepted.
        """
        ids = self.groups.get(group, [])
        if not ids:
            return model.false
        if len(ids) == len(self.engine._incoming[self.target]):
            return model.true
        return model.any(
            self.compile(budget, step).predicates["in"].translate(model.ctx)
            for step in ids
            if step in self.steps
        )

    def compile(self, budget: Budget, step: str | None = None) -> Symbolic:
        query = ScenarioQuery(
            target=self.target,
            assume=sorted(self.steps),
            candidates=list(self.roots.values()),
            explain=False,
        )
        space = Space(self.engine, query)
        switches = {name: space.switches[key] for name, key in self.roots.items()}
        return Symbolic(
            self.engine._graph,
            f"s:{step}" if step else space.node,
            space.disabled,
            switches,
            [],
            budget,
        )


def _minimum(
    model: Symbolic, predicate: z3.BoolRef, drops: dict[str, z3.BoolRef] | None = None
) -> tuple[list[str], str | None] | None:
    """Prove the minimum cardinality, then choose the earliest tied grants and drop."""
    check = model.budget.check
    solver = model.solver(predicate)
    if not check(solver):
        return None
    variables = model.vars
    costs = [(v, 1) for v in variables.values()]
    lo, hi = 0, len(model.active(solver.model()))
    while lo < hi:
        mid = (lo + hi) // 2
        if check(solver, z3.PbLe(costs, mid)):
            hi = len(model.active(solver.model()))
        else:
            lo = mid + 1
    if costs:
        solver.add(z3.PbEq(costs, lo))
    chosen: list[str] = []
    for i, (key, var) in enumerate(variables.items()):
        if len(chosen) == lo:
            break
        if len(variables) - i == lo - len(chosen) or check(solver, var):
            solver.add(var)
            chosen.append(key)
        else:
            solver.add(z3.Not(var))
    if len(chosen) != lo:
        raise RuntimeError("minimum grant search lost a valid assignment")
    if drops is not None:
        for key in chosen:
            if check(solver, drops[key]):
                return chosen, key
        raise RuntimeError("minimum grant search lost its withdrawal")
    return chosen, None


def _single(
    model: Symbolic, both: z3.BoolRef, differs: z3.BoolRef
) -> tuple[list[str], str | None] | None:
    """Keep all switches fixed except for exactly one granted starting claim."""
    if not model.vars:
        return None
    drops = {key: z3.Bool("drop:" + key, model.ctx) for key in model.vars}
    pairs = [(v, z3.And(v, z3.Not(drops[key]))) for key, v in model.vars.items()]
    single = z3.And(
        both,
        z3.PbEq([(term, 1) for term in drops.values()], 1),
        *[z3.Implies(term, model.vars[key]) for key, term in drops.items()],
        z3.substitute(differs, *pairs),
    )
    return _minimum(model, single, drops)


class PairSearch:
    """Share the same two grounded acceptance predicates across both directions."""

    def __init__(self, a: Scope, b: Scope, budget: Budget):
        if a.roots.keys() != b.roots.keys():
            raise ValueError("a paired comparison needs the same root switches")
        self.a, self.b = a, b
        self.model = a.compile(budget)
        self.left = self.model.predicates["in"]
        self.right = b.compile(budget).predicates["in"].translate(self.model.ctx)

    def reverse(self, *, left_accepted: bool) -> list[str] | None:
        """Find the smallest assignment where the other reader alone accepts."""
        yes, no = (self.right, self.left) if left_accepted else (self.left, self.right)
        found = _minimum(self.model, z3.And(yes, z3.Not(no)))
        return found[0] if found is not None else None

    def primary(self) -> SearchResult:
        model, budget = self.model, self.model.budget
        a, b = self.a, self.b
        left, right = self.left, self.right
        both = z3.And(left, right)
        differs = z3.Xor(left, right)
        if not budget.check(model.solver(both)):
            # Distinguish an unreachable pair from a single available route.
            example = _minimum(model, differs)
            return SearchResult("no_joint_support", example[0] if example else None)
        if not budget.check(model.solver(differs)):
            # Compare live groups even if the two readers named exactly the same
            # groups. An objection can disable just one of two alternative routes.
            paths = model.any(
                z3.Xor(
                    a.active_if_accepted(group, model, budget),
                    b.active_if_accepted(group, model, budget),
                )
                for group in sorted(a.groups.keys() | b.groups.keys())
            )
            example = None if z3.is_false(paths) else _minimum(model, z3.And(both, paths))
            return SearchResult("no_acceptance_difference", example[0] if example else None)
        example = _single(model, both, differs)
        if example is not None:
            return SearchResult("single_withdrawal", *example)
        example = _minimum(model, differs)
        if example is None:
            raise RuntimeError("lost a distinguishing assignment")
        return SearchResult("difference_without_single_withdrawal", example[0])
