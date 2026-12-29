"""Immediate effects and remaining ways to support a target after a check."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from typing import TYPE_CHECKING, Any, Literal, Self

import z3
from pydantic import Field, model_validator

from .grounded import Label
from .models import ById, Id, Model, Text
from .rates import Number, exact
from .scenarios import Cost, Coverage, Scenario, ScenarioQuery, ScenarioResult, Space
from .schemes import questions_for
from .symbolic import Budget, BudgetExceeded, Clause, Condition, Symbolic

if TYPE_CHECKING:
    from .analysis import Analyzer
    from .report import Report

CheckKind = Literal["measurement", "value", "interpretation", "warrant"]
Answer = Literal["favorable", "unfavorable", "unresolved"]


class Change(Model):
    assume: list[Id] = Field(default_factory=list)
    withdraw: list[Id] = Field(default_factory=list)

    @model_validator(mode="after")
    def disjoint(self) -> Self:
        if set(self.assume) & set(self.withdraw):
            raise ValueError("an answer cannot grant and withdraw the same gate")
        return self


class ProposedCheck(Model):
    question: Text
    kind: CheckKind
    favorable: Change
    unfavorable: Change
    unresolved: Change = Field(default_factory=Change)
    cost: Number | None = None
    feasible: bool | None = None

    @model_validator(mode="after")
    def check_cost(self) -> Self:
        if self.cost is not None and exact(self.cost) < 0:
            raise ValueError("cost cannot be negative")
        return self


class PlanQuery(Model):
    target: Id | None = None
    assume: list[Id] = Field(default_factory=list)
    withdraw: list[Id] = Field(default_factory=list)
    candidates: list[Id] | None = None
    clauses: list[Clause] = Field(default_factory=list)
    checks: ById[ProposedCheck] = Field(default_factory=dict)
    costs: ById[Cost] = Field(default_factory=dict)
    feasible: ById[bool] = Field(default_factory=dict)
    budget: Number | None = None
    limit: int = Field(default=32, ge=1, le=10000)
    timeout_ms: int | None = Field(default=None, ge=1, le=60000)

    @model_validator(mode="after")
    def check_budget(self) -> Self:
        if self.budget is not None and exact(self.budget) < 0:
            raise ValueError("budget cannot be negative")
        if set(self.assume) & set(self.withdraw):
            raise ValueError("cannot both grant and withdraw the same gate")
        return self


class RouteImpact(Model):
    """Effect on one of the original sufficient conditions, which can overlap."""

    condition: Condition
    status: Literal["lost", "survives", "weakened"]
    remaining: Condition | None = None


class Branch(Model):
    input_revision: str
    target: str
    assume: list[str]
    withdraw: list[str]
    label: Label
    changed_claims: dict[str, Label]
    changed_steps: dict[str, Label]
    supporting_steps: list[str]
    active_objections: list[str]
    support_trace: dict[str, list[str]]
    direct_support: list[str]
    admissible: bool
    coverage: Coverage = "unknown"
    witnesses: dict[Label, Scenario] = Field(default_factory=dict)
    required: Condition | None = None
    routes: list[RouteImpact] | None = None
    unnecessary: list[str] | None = None

    def replay(self, engine: Analyzer) -> Report:
        """Replay the immediate answer with the other unresolved choices still off."""
        if self.input_revision != engine._fingerprint:
            raise ValueError("the inputs or review options have changed since this plan")
        report = engine.evaluate(assume=self.assume, withdraw=self.withdraw, explore=False)
        if self.target not in report.claims or report.claims[self.target].label != self.label:
            raise ValueError("answer label did not survive replay")
        return report


class Impact(Model):
    id: str
    check: ProposedCheck
    outcomes: dict[Answer, Branch]
    changes_target: bool
    distinguishes_routes: bool
    changed_supports: list[str]
    affected: list[str]
    within_budget: bool | None
    required_answer: Literal["favorable", "unfavorable"] | None = None
    can_change_target: bool | None = None
    decision_witness: dict[Answer, Scenario] | None = None


class ReviewQuestion(Model):
    """A judgment for the reviewer. These entries never authorize a grant."""

    target: str
    issue: str
    question: str
    withheld: bool


class Plan(Model):
    query: PlanQuery
    target: str
    baseline: Label
    baseline_admissible: bool
    shared_inputs: dict[str, list[str]]
    live_objections: list[str]
    possibilities: ScenarioResult
    withdrawals: ScenarioResult | None
    required_on: list[str] | None
    required_off: list[str] | None
    review_questions: list[ReviewQuestion]
    checks: list[Impact]
    complete: bool
    partial: list[str]
    solver_checks: int
    elapsed_ms: int


def _judgments(space: Space, objections: list[str]) -> list[ReviewQuestion]:
    engine = space.engine
    audit = engine._audit
    questions = []
    for key in sorted(space.relevant):
        if key in engine._inferences:
            for issue in engine._inferences[key].issues:
                questions.append(
                    ReviewQuestion(
                        target=key,
                        issue=issue.code,
                        question=issue.question,
                        withheld=issue.severity in ("withhold", "reject"),
                    )
                )
        elif audit.grounding[key].blocked:
            questions.append(
                ReviewQuestion(
                    target=key,
                    issue="grounding_conflict",
                    withheld=True,
                    question="Which reading preserves the source's meaning in context?",
                )
            )
        elif audit.sources and key in audit.sources.blocked_claims:
            questions.append(
                ReviewQuestion(
                    target=key,
                    issue="source",
                    withheld=audit.options.enforces("sources"),
                    question="Which source passage establishes this claim in context?",
                )
            )
    for oid in sorted(objections):
        decision = audit.objections[oid]
        if decision.status in ("unreviewed", "open", "unavailable"):
            obj = engine._arg.objections[oid]
            questions.append(
                ReviewQuestion(
                    target=oid,
                    issue=f"objection_{decision.status}",
                    withheld=not decision.enabled,
                    question=f"Why does {obj.by} justify this {obj.kind} against {obj.target}?",
                )
            )
    return questions


def _checks(space: Space, spec: PlanQuery) -> dict[str, ProposedCheck]:
    engine = space.engine
    checks = {k: check.model_copy() for k, check in spec.checks.items()}
    if not checks:
        for k in sorted(space.relevant.union(space.candidates)):
            if (
                k == space.target
                or f"c:{k}" in engine._disabled
                or (k not in space.candidates and engine._gates[k] in space.disabled)
            ):
                continue
            kind: CheckKind
            if k in engine._arg.steps:
                step = engine._arg.steps[k]
                question = questions_for(step)[0]
                kind = (
                    "value"
                    if step.scheme.upper() in {"POSITIVE_VALUES", "PRACTICAL_REASONING"}
                    else "warrant"
                )
            else:
                claim = engine._arg.claims[k]
                question = (
                    claim.question
                    or f"What evidence establishes this claim? {claim.proposition}"
                )
                kind = (
                    "value"
                    if claim.kind in {"normative", "value", "recommendation"}
                    else "measurement"
                )
            checks[k] = ProposedCheck(
                question=question,
                kind=kind,
                favorable=Change(assume=[k] if k in space.candidates else []),
                unfavorable=Change(withdraw=[k]),
            )
    if extra := spec.feasible.keys() - checks.keys():
        raise ValueError(f"unknown check in feasible: {sorted(extra)}")
    if extra := spec.costs.keys() - checks.keys() - set(space.candidates):
        raise ValueError(f"unknown switch or check in costs: {sorted(extra)}")
    for k, check in checks.items():
        if check.cost is None:
            check.cost = spec.costs.get(k)
        if k in spec.feasible:
            check.feasible = spec.feasible[k]
    return checks


def _trace(
    space: Space, labels: dict[str, Label], disabled: set[str], parents: dict[str, list[str]]
) -> tuple[dict[str, list[str]], list[str]]:
    """Trace the live supports and defenses of an accepted target.

    An accepted node needs every attacker out. A rejected node only needs its
    live attackers. A disabled node needs no defense, even if some attack it.
    """
    live: set[str] = set()
    todo = [space.node] if labels[space.node] == "in" else []
    while todo:
        node = todo.pop()
        if node in live or node in disabled:
            continue
        live.add(node)
        todo.extend(p for p in parents[node] if labels[node] == "in" or labels[p] == "in")
    trace = {
        k: [s for s in space.engine._incoming[k] if labels[f"s:{s}"] == "in"]
        for k in space.engine._arg.claims
        if f"c:{k}" in live and labels[f"c:{k}"] == "in"
    }
    return trace, sorted(k for k in trace if labels[f"b:{k}"] == "in")


def _immediate(
    space: Space,
    name: str,
    change: Change,
    objections: list[str],
    parents: dict[str, list[str]],
) -> Branch:
    engine = space.engine
    grant = set(change.assume) | space.grants
    engine._validate_grants(grant)
    if space.target in grant:
        raise ValueError("cannot grant the query target")
    if set(change.assume) & space.withdraw:
        raise ValueError(f"cannot grant a fixed withdrawal in check {name}")
    removed = set(change.withdraw) | space.withdraw
    if not removed <= engine._gates.keys():
        raise ValueError(f"unknown withdrawal in check {name}")
    disabled = (engine._disabled - {engine._gates[k] for k in grant}) | {
        engine._gates[k] for k in removed
    }
    labels = engine._labels(disabled)
    trace, basis = _trace(space, labels, disabled, parents)
    return Branch(
        input_revision=engine._fingerprint,
        target=space.target,
        assume=sorted(grant),
        withdraw=sorted(removed),
        label=labels[space.node],
        changed_claims={
            k: labels[f"c:{k}"]
            for k in engine._arg.claims
            if k in space.relevant and labels[f"c:{k}"] != space.baseline[f"c:{k}"]
        },
        changed_steps={
            k: labels[f"s:{k}"]
            for k in engine._arg.steps
            if k in space.relevant and labels[f"s:{k}"] != space.baseline[f"s:{k}"]
        },
        supporting_steps=trace.get(space.target, []),
        active_objections=[k for k in objections if engine._objection_label(k, labels) == "in"],
        support_trace=trace,
        direct_support=basis,
        admissible=all(c.matches(grant - removed) for c in space.query.clauses),
    )


def _impact(
    space: Space,
    name: str,
    check: ProposedCheck,
    objections: list[str],
    budget: Number | None,
    parents: dict[str, list[str]],
) -> Impact:
    outcomes: dict[Answer, Branch] = {
        "favorable": _immediate(space, name, check.favorable, objections, parents),
        "unfavorable": _immediate(space, name, check.unfavorable, objections, parents),
        "unresolved": _immediate(space, name, check.unresolved, objections, parents),
    }
    branches = outcomes.values()
    claims = {k for b in branches for k in b.support_trace}
    changes = [
        k
        for k in sorted(claims)
        if len({(tuple(b.support_trace.get(k, [])), k in b.direct_support) for b in branches})
        > 1
    ]
    return Impact(
        id=name,
        check=check,
        outcomes=outcomes,
        affected=sorted({k for b in branches for k in (*b.changed_claims, *b.changed_steps)}),
        changes_target=len({b.label for b in branches}) > 1,
        distinguishes_routes=bool(changes),
        changed_supports=changes,
        within_budget=(
            exact(check.cost) <= exact(budget)
            if check.cost is not None and budget is not None
            else None
        ),
    )


@dataclass
class _Case:
    branch: Branch
    on: set[str]
    off: set[str]
    allowed: z3.BoolRef
    yes: z3.BoolRef
    no: z3.BoolRef


class _Completions:
    """Compile once, then fix the edited gates separately for each answer.

    Each free variable denotes the same outstanding choice across all answers.
    Auxiliary variables let checks also withdraw already accepted inputs.
    """

    def __init__(self, space: Space, impacts: list[Impact], budget: Budget):
        self.space, self.budget = space, budget
        self.choices = set(space.candidates)
        engine = space.engine
        keys = {
            k for i in impacts for b in i.outcomes.values() for k in (*b.assume, *b.withdraw)
        }
        self.auxiliary = keys - self.choices
        self.sym = Symbolic(
            engine._graph,
            space.node,
            space.disabled,
            space.switches | {k: engine._gates[k] for k in sorted(self.auxiliary)},
            space.query.clauses,
            budget,
        )
        self.solver = z3.Solver(ctx=self.sym.ctx)
        self.cases: dict[tuple[tuple[str, ...], tuple[str, ...]], _Case] = {}

    def _case(self, b: Branch) -> _Case:
        on = self.choices.intersection(b.assume)
        off = self.choices.intersection(b.withdraw)
        # Candidates always start disabled. Auxiliary gates may start enabled.
        fixed = dict.fromkeys(self.auxiliary, False)
        for k in self.auxiliary.intersection(set(b.assume) | set(b.withdraw)):
            enabled = self.space.engine._gates[k] not in self.space.disabled
            fixed[k] = enabled != (k not in b.withdraw)
        fixed.update({k: k in on for k in on | off})
        pairs = [
            (self.sym.vars[k], self.sym.true if v else self.sym.false) for k, v in fixed.items()
        ]

        def replace(term: z3.BoolRef) -> z3.BoolRef:
            return z3.simplify(z3.substitute(term, *pairs)) if pairs else term

        return _Case(
            b,
            on,
            off,
            replace(self.sym.allowed),
            replace(self.sym.predicates["in"]),
            replace(self.sym.predicates["out"]),
        )

    def _witness(self, case: _Case) -> Scenario:
        free = self.choices - case.on - case.off
        on = case.on | (free & set(self.sym.active(self.solver.model())))
        engine = self.space.engine
        changed = {engine._gates[k] for k in (*case.branch.assume, *on)}
        removed = {engine._gates[k] for k in case.branch.withdraw}
        label = engine._labels((engine._disabled - changed) | removed)[self.space.node]
        if not all(c.matches(on) for c in self.space.query.clauses):
            raise RuntimeError("inadmissible planning witness")
        return Scenario(
            input_revision=engine._fingerprint,
            target=self.space.target,
            on=sorted(on),
            assume=sorted(on.union(case.branch.assume)),
            withdraw=case.branch.withdraw,
            label=label,
            cost=sum(self.space.costs[k] for k in on),
        )

    def _coverage(self, case: _Case) -> None:
        b = case.branch
        predicates: dict[Label, z3.BoolRef] = {
            "in": case.yes,
            "out": case.no,
            "undecided": z3.Not(z3.Or(case.yes, case.no)),
        }
        for label, predicate in predicates.items():
            if self.budget.check(self.solver, case.allowed, predicate):
                witness = self._witness(case)
                if witness.label != label:
                    raise RuntimeError("planning witness failed grounded replay")
                b.witnesses[label] = witness
        if not b.witnesses:
            b.coverage = "inconsistent"
        elif "in" not in b.witnesses:
            b.coverage = "no"
        elif len(b.witnesses) == 1:
            b.coverage = "every"
        else:
            b.coverage = "some"

    def assess(self, impact: Impact) -> None:
        cases: dict[Answer, _Case] = {}
        for answer, branch in impact.outcomes.items():
            key = (tuple(branch.assume), tuple(branch.withdraw))
            if key not in self.cases:
                self.cases[key] = self._case(branch)
                self._coverage(self.cases[key])
            cases[answer] = self.cases[key]
            impact.outcomes[answer] = self.cases[key].branch
        positive = impact.outcomes["favorable"].coverage
        negative = impact.outcomes["unfavorable"].coverage
        if positive in ("some", "every") and negative == "no":
            impact.required_answer = "favorable"
        if negative in ("some", "every") and positive == "no":
            impact.required_answer = "unfavorable"
        for (a, x), (b, y) in combinations(cases.items(), 2):
            if x is y:
                continue
            differs = z3.Or(x.yes != y.yes, x.no != y.no)
            if self.budget.check(self.solver, x.allowed, y.allowed, differs):
                first, second = self._witness(x), self._witness(y)
                if first.label == second.label:
                    raise RuntimeError("planning comparison failed grounded replay")
                impact.decision_witness = {a: first, b: second}
                impact.can_change_target = True
                break
        else:
            impact.can_change_target = False

    def _required(self, case: _Case, free: set[str]) -> Condition:
        on = set(case.branch.witnesses["in"].on)
        possible = free.copy()
        while possible:
            differs = self.sym.any(
                z3.Not(self.sym.vars[k]) if k in on else self.sym.vars[k]
                for k in sorted(possible)
            )
            if not self.budget.check(self.solver, case.allowed, case.yes, differs):
                break
            possible -= on ^ set(self.sym.active(self.solver.model()))
        return Condition(on=sorted(on & possible), off=sorted(possible - on))

    def _route(self, case: _Case, c: Condition) -> RouteImpact:
        lost = RouteImpact(condition=c, status="lost")
        if case.off.intersection(c.on) or case.on.intersection(c.off):
            return lost
        remaining = Condition(on=sorted(set(c.on) - case.on), off=sorted(set(c.off) - case.off))
        condition = self.sym.all(
            [
                *(self.sym.vars[k] for k in remaining.on),
                *(z3.Not(self.sym.vars[k]) for k in remaining.off),
            ]
        )
        if not self.budget.check(self.solver, case.allowed, condition, case.yes):
            return lost
        if self.budget.check(self.solver, case.allowed, condition, z3.Not(case.yes)):
            return RouteImpact(condition=c, status="weakened")
        return RouteImpact(condition=c, status="survives", remaining=remaining)

    def detail(self, case: _Case, conditions: list[Condition] | None) -> None:
        b = case.branch
        if b.coverage == "inconsistent":
            return
        free = self.choices - case.on - case.off
        if conditions is not None:
            b.routes = [self._route(case, c) for c in conditions]
        if "in" in b.witnesses:
            b.required = self._required(case, free)
        if b.coverage in ("every", "no"):
            b.unnecessary = sorted(free)
        elif not self.space.query.clauses:
            # Under constraints, even a switch absent from the formula might reveal
            # a linked choice. Avoid singling it out as safe to skip in that case.
            irrelevant = []
            for k in sorted(free):
                x = self.sym.vars[k]
                yes = z3.substitute(case.yes, (x, self.sym.true))
                no = z3.substitute(case.yes, (x, self.sym.false))
                if not self.budget.check(self.solver, yes != no):
                    irrelevant.append(k)
            b.unnecessary = irrelevant


def plan_checks(
    engine: Analyzer, query: PlanQuery | dict[str, Any] | None = None, **kwargs: Any
) -> Plan:
    """Rank checks using present labels and possible completions of a fixed switch set."""
    if query is not None and kwargs:
        raise ValueError("supply a plan query or keywords")
    spec = PlanQuery.model_validate(kwargs if query is None else query)
    budget = Budget(spec.timeout_ms or engine._timeout_ms)
    q = ScenarioQuery(
        target=spec.target,
        assume=spec.assume,
        withdraw=spec.withdraw,
        candidates=spec.candidates,
        clauses=spec.clauses,
        limit=spec.limit,
        timeout_ms=spec.timeout_ms,
    )
    space = Space(engine, q)
    checks = _checks(space, spec)
    q.costs = {k: v for k, v in spec.costs.items() if k in space.candidates}
    space.costs.update(q.costs)
    result = engine.robust(q)
    baseline = space.baseline[space.node]
    uses: dict[str, list[str]] = {}
    for sid, step in engine._arg.steps.items():
        if sid in space.relevant:
            for cid in step.inputs:
                uses.setdefault(cid, []).append(sid)
    objections = [k for k, o in engine._arg.objections.items() if o.target in space.relevant]
    for oid in objections:
        uses.setdefault(engine._arg.objections[oid].by, []).append(oid)
    parents = engine._graph.attackers()
    impacts = [
        _impact(space, name, check, objections, spec.budget, parents)
        for name, check in checks.items()
    ]
    partial = [f"possibilities: {reason}" for reason in result.partial]
    withdrawals = None
    section = "check coverage"
    if not result.context.incomplete_checks:
        try:
            if impacts:
                budget.remaining()
                calc = _Completions(space, impacts, budget)
                for impact in impacts:
                    calc.assess(impact)
                section = "remaining routes and questions"
                for case in calc.cases.values():
                    calc.detail(case, result.conditions)
            if baseline == "in":
                section = "withdrawals"
                withdrawals = engine.robust(
                    target=space.target,
                    assume=spec.assume,
                    withdraw=spec.withdraw,
                    candidates=[],
                    goal="not_in",
                    limit=spec.limit,
                    withdraw_candidates=sorted(
                        k for k in space.relevant if engine._gates[k] not in space.disabled
                    ),
                    timeout_ms=budget.remaining(),
                )
                partial.extend(f"withdrawals: {reason}" for reason in withdrawals.partial)
        except BudgetExceeded:
            partial.append(f"solver budget exhausted during {section}")
    required = result.mandatory
    indispensable = set(required.on + required.off) if required else set()

    def priority(i: Impact) -> tuple[Any, ...]:
        positive, negative = i.check.favorable, i.check.unfavorable
        differs = (set(positive.assume) ^ set(negative.assume)) | (
            set(positive.withdraw) ^ set(negative.withdraw)
        )
        # A raw label change that violates the clauses cannot justify urgent work.
        admissible = [b for b in i.outcomes.values() if b.admissible]
        immediate = len({b.label for b in admissible}) > 1
        required_switch = bool(differs & indispensable) and i.required_answer is not None
        viable = all(
            i.outcomes[a].coverage != "inconsistent" for a in ("favorable", "unfavorable")
        )
        return (
            i.check.feasible is False,
            i.within_budget is False,
            not viable,
            not immediate,
            not required_switch,
            i.required_answer is None,
            not i.distinguishes_routes,
            i.can_change_target is not True,
            i.check.cost is None,
            exact(i.check.cost or 0),
            -len(i.affected),
            i.id,
        )

    impacts.sort(key=priority)
    return Plan(
        query=spec,
        target=space.target,
        baseline=baseline,
        baseline_admissible=all(c.matches(set()) for c in q.clauses),
        shared_inputs={k: sorted(v) for k, v in uses.items() if len(v) > 1},
        live_objections=[
            k for k in objections if engine._objection_label(k, space.baseline) == "in"
        ],
        possibilities=result,
        withdrawals=withdrawals,
        required_on=required.on if required else None,
        required_off=required.off if required else None,
        review_questions=_judgments(space, objections),
        checks=impacts,
        complete=not partial,
        partial=partial,
        solver_checks=budget.checks
        + result.solver_checks
        + (withdrawals.solver_checks if withdrawals else 0),
        elapsed_ms=budget.elapsed_ms,
    )
