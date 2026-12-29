"""Finite, explicit translations to Z3. No execution of user-provided code."""

from __future__ import annotations

import ast
import operator
import re
from math import ceil
from time import monotonic
from typing import Any, Literal

import z3
from pydantic import Field

from .models import FormalCheck, Model

LogicStatus = Literal["entailed", "counterexample", "inconsistent", "vacuous", "unknown"]
Feasibility = Literal["required", "possible_either_way", "ruled_out", "inconsistent", "unknown"]
Witness = dict[str, bool | int | str]


class DomainWithdrawal(Model):
    """A minimal set of background formulas whose removal admits a counterexample."""

    indices: list[int]
    formulas: list[str]
    counterexample: Witness


class DomainAudit(Model):
    status: Literal["independent", "reviewed", "conditional", "incomplete"]
    complete: bool
    withdrawals: list[DomainWithdrawal] = Field(default_factory=list)
    material: list[int] = Field(default_factory=list)
    unreviewed: list[int] = Field(default_factory=list)
    empirical: list[int] = Field(default_factory=list)
    counterexample: Witness | None = None
    reason: str | None = None


class LogicResult(Model):
    status: LogicStatus
    reason: str
    feasibility: Feasibility = "unknown"
    domain_only: bool = False
    domain_audit: DomainAudit | None = None
    repeated_inputs: list[str] = Field(default_factory=list)
    witness: Witness | None = None
    counterexample: Witness | None = None
    core: list[str] = Field(
        default_factory=list, description="One sufficient set of premise IDs"
    )
    warnings: list[str] = Field(default_factory=list)


_COMPARISONS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


def _literal(node: ast.expr) -> bool:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        node = node.operand
    return isinstance(node, ast.Constant) and type(node.value) in (int, float)


def _require(test: bool, message: str) -> None:
    if not test:
        raise ValueError(message)


class _Translator:
    def __init__(self, spec: FormalCheck, ctx: z3.Context, prefix: str = ""):
        self.ctx = ctx
        constructors = {"bool": z3.Bool, "int": z3.Int, "real": z3.Real}
        self.symbols = {
            name: constructors[sort](prefix + name, ctx=ctx)
            for name, sort in sorted(spec.symbols.items())
        }

    def expression(self, text: str) -> z3.ExprRef:
        self.text = text.strip()
        _require(len(text) <= 2048, "formula too long")
        _require(self.text.isascii(), "formulas use ASCII symbols and operators")
        _require("#" not in self.text, "formula comments are unsupported")
        try:
            root = ast.parse(self.text, mode="eval").body
        except (SyntaxError, RecursionError) as exc:
            raise ValueError(f"invalid formula {self.text!r}") from exc
        _require(sum(1 for _ in ast.walk(root)) <= 256, "formula has too many operations")
        return self._translate(root)

    def predicate(self, text: str) -> z3.BoolRef:
        result = self.expression(text)
        _require(z3.is_bool(result), "a formula must yield a Boolean")
        return result

    def witness(self, model: z3.ModelRef) -> Witness:
        return {
            name: _value(model.eval(term, model_completion=True))
            for name, term in self.symbols.items()
        }

    def _translate(self, node: ast.expr) -> z3.ExprRef:
        if isinstance(node, ast.Name):
            if node.id not in self.symbols:
                raise ValueError(f"undeclared symbol {node.id!r}")
            return self.symbols[node.id]
        if isinstance(node, ast.Constant):
            if type(node.value) is bool:
                return z3.BoolVal(node.value, ctx=self.ctx)
            raw = ast.get_source_segment(self.text, node) or ""
            _require(
                bool(re.fullmatch(r"[0-9]{1,64}(\.[0-9]{1,64})?", raw)),
                "only plain integer and decimal literals are supported",
            )
            # Use the original digits, never the rounded float stored by Python's AST.
            ctor = z3.RealVal if "." in raw else z3.IntVal
            return ctor(raw, ctx=self.ctx)
        if isinstance(node, ast.BoolOp):
            terms = [self._translate(v) for v in node.values]
            _require(all(z3.is_bool(t) for t in terms), "and/or require Boolean inputs")
            return z3.And(*terms) if isinstance(node.op, ast.And) else z3.Or(*terms)
        if isinstance(node, ast.UnaryOp):
            term = self._translate(node.operand)
            if isinstance(node.op, ast.Not):
                _require(z3.is_bool(term), "not requires a Boolean")
                return z3.Not(term)
            _require(z3.is_arith(term), "unary signs require a number")
            if isinstance(node.op, ast.USub):
                return -term
            if isinstance(node.op, ast.UAdd):
                return term
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "implies"
        ):
            _require(len(node.args) == 2 and not node.keywords, "implies needs two arguments")
            left, right = (self._translate(arg) for arg in node.args)
            _require(z3.is_bool(left) and z3.is_bool(right), "implies requires Boolean inputs")
            return z3.Implies(left, right)
        if isinstance(node, ast.Compare):
            _require(len(node.ops) == 1, "split chained comparisons with 'and'")
            op = type(node.ops[0])
            _require(op in _COMPARISONS, "unsupported comparison")
            left, right = self._translate(node.left), self._translate(node.comparators[0])
            if z3.is_bool(left) or z3.is_bool(right):
                _require(
                    z3.is_bool(left) and z3.is_bool(right) and op in (ast.Eq, ast.NotEq),
                    "Boolean comparisons require == or != between two Booleans",
                )
            return _COMPARISONS[op](left, right)
        if isinstance(node, ast.BinOp):
            left, right = self._translate(node.left), self._translate(node.right)
            _require(z3.is_arith(left) and z3.is_arith(right), "arithmetic requires numbers")
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                _require(
                    _literal(node.left) or _literal(node.right), "nonlinear multiplication"
                )
                return left * right
            if isinstance(node.op, ast.Div):
                _require(_literal(node.right), "division needs a numeric literal denominator")
                _require(not z3.is_true(z3.simplify(right == 0)), "division by zero")
                return left / (z3.ToReal(right) if z3.is_int(right) else right)
        raise ValueError(f"unsupported expression: {ast.get_source_segment(self.text, node)!r}")


def _value(term: z3.ExprRef) -> int | bool | str:
    if z3.is_bool(term):
        return bool(z3.is_true(term))
    if z3.is_int_value(term):
        return int(term.as_long())
    return str(term)  # preserve exact rational values, e.g. "1/3"


def _audit_domain(
    spec: FormalCheck,
    translator: _Translator,
    domain: list[z3.BoolRef],
    premises: list[z3.BoolRef],
    conclusion: z3.BoolRef,
    deadline: float,
) -> DomainAudit | None:
    """Enumerate maximal consistent subsets of the domain with a false conclusion.

    Each complement is a minimal withdrawal. Blocking its supersets avoids a
    powerset scan. An independent check first tests the *whole* untrusted set
    so even a truncated enumeration can never hide an empirical dependency.
    """
    if not domain:
        return None
    solver = z3.Solver(ctx=translator.ctx)
    solver.add(*premises, z3.Not(conclusion))
    tags = [z3.Bool(f"@d{i}", ctx=translator.ctx) for i in range(len(domain))]
    for tag, predicate in zip(tags, domain, strict=True):
        solver.add(z3.Implies(tag, predicate))
    reviews = {row.formula: row.kind for row in spec.domain_reviews or []}
    kinds = [reviews.get(expr) for expr in spec.domain]
    trusted = {i for i, kind in enumerate(kinds) if kind in {"definition", "invariant"}}
    result = DomainAudit(status="incomplete", complete=False)

    def query(indices: set[int]) -> z3.CheckSatResult:
        remaining = ceil((deadline - monotonic()) * 1000)
        if remaining <= 0:
            return z3.unknown
        solver.set(timeout=remaining)
        return solver.check(*(tags[i] for i in sorted(indices)))

    def finish(reason: str | None = None) -> DomainAudit:
        result.complete = reason is None
        result.reason = reason
        result.withdrawals.sort(key=lambda w: (len(w.indices), w.indices))
        result.material = sorted({i for group in result.withdrawals for i in group.indices})
        result.unreviewed = [i for i in result.material if kinds[i] is None]
        result.empirical = [i for i in result.material if kinds[i] == "empirical"]
        if result.counterexample is not None:
            result.status = "conditional"
            # Prefer a witness that also satisfies as many of the *other*
            # background formulas as possible, such as percentage bounds.
            for row in result.withdrawals:
                if trusted.isdisjoint(row.indices):
                    result.counterexample = row.counterexample
                    break
        elif result.complete:
            result.status = "reviewed" if result.material else "independent"
        return result

    timeout = "Domain dependency search exceeded the remaining solver budget."
    safe = query(trusted)
    if safe == z3.unknown:
        return finish(timeout)
    if safe == z3.sat:
        result.counterexample = translator.witness(solver.model())
    elif not trusted:
        return finish()
    while True:
        state = query(set())
        if state == z3.unknown:
            return finish(timeout)
        if state == z3.unsat:
            return finish()
        if len(result.withdrawals) >= 64:
            return finish("Only the first 64 minimal domain withdrawals were enumerated.")
        model = solver.model()
        keep = {
            i
            for i, expr in enumerate(domain)
            if z3.is_true(model.eval(expr, model_completion=True))
        }
        for i in range(len(domain)):
            if i in keep:
                continue
            state = query(keep | {i})
            if state == z3.unknown:
                return finish(timeout)
            if state == z3.sat:
                model = solver.model()
                keep.add(i)
        removed = sorted(set(range(len(domain))) - keep)
        if not removed:
            raise RuntimeError("domain witness violates the original proof")
        result.withdrawals.append(
            DomainWithdrawal(
                indices=removed,
                formulas=[spec.domain[i] for i in removed],
                counterexample=translator.witness(model),
            )
        )
        solver.add(z3.Or(*(tags[i] for i in removed)))


def check_entailment(
    check: FormalCheck | dict[str, Any],
    *,
    timeout_ms: int = 2000,
) -> LogicResult:
    """Test consistency before entailment. Domain-only proofs cannot pass a step."""
    _require(
        type(timeout_ms) is int and 1 <= timeout_ms <= 60000, "timeout_ms must be 1 to 60000"
    )
    spec = FormalCheck.model_validate(check)
    ctx = z3.Context()
    translator = _Translator(spec, ctx)
    solver = z3.Solver(ctx=ctx)
    domain = [translator.predicate(formula) for formula in spec.domain]
    solver.add(*domain)
    premises = []
    tags = {}
    conclusion = translator.predicate(spec.conclusion)
    repeated = []
    for i, (name, expr) in enumerate(sorted(spec.premises.items())):
        tag = z3.Bool(f"@p{i}", ctx=ctx)
        tags[name] = tag
        predicate = translator.predicate(expr)
        premises.append(predicate)
        if z3.eq(predicate, conclusion):
            repeated.append(name)
        solver.add(z3.Implies(tag, predicate))
    deadline = monotonic() + timeout_ms / 1000

    def query(*assumptions: z3.BoolRef) -> z3.CheckSatResult:
        remaining = ceil((deadline - monotonic()) * 1000)
        if remaining <= 0:
            return z3.unknown
        solver.set(timeout=remaining)
        return solver.check(*assumptions)

    def core() -> list[str]:
        used = set(solver.unsat_core())
        return [name for name, tag in tags.items() if tag in used]

    unknown = LogicResult(status="unknown", reason="No decision within the solver budget.")
    consistent = query(*tags.values())
    if consistent == z3.unknown:
        return unknown
    if consistent == z3.unsat:
        return LogicResult(
            status="inconsistent",
            feasibility="inconsistent",
            core=core(),
            reason="The premises and domain cannot all hold at once.",
        )
    yes = query(*tags.values(), conclusion)
    if yes == z3.unknown:
        return unknown
    witness = translator.witness(solver.model()) if yes == z3.sat else None
    used = core() if yes == z3.unsat else []
    no = query(*tags.values(), z3.Not(conclusion))
    if no == z3.unknown:
        unknown.witness = witness
        return unknown
    counter = translator.witness(solver.model()) if no == z3.sat else None
    if yes == z3.sat and no == z3.sat:
        return LogicResult(
            status="counterexample",
            feasibility="possible_either_way",
            witness=witness,
            counterexample=counter,
            reason="The premises admit both the conclusion and its negation.",
        )
    if no == z3.unsat:
        used = core()
    # With the activation literals free, Z3 may disable every supplied premise.
    independent = query(conclusion if yes == z3.unsat else z3.Not(conclusion))
    if independent == z3.unknown:
        unknown.witness, unknown.counterexample = witness, counter
        return unknown
    if yes == z3.unsat:
        return LogicResult(
            status="counterexample",
            feasibility="ruled_out",
            counterexample=counter,
            domain_only=independent == z3.unsat,
            core=used,
            reason="The conclusion is impossible under the supplied constraints.",
        )
    audit = _audit_domain(spec, translator, domain, premises, conclusion, deadline)
    if independent == z3.unsat:
        return LogicResult(
            status="vacuous",
            feasibility="required",
            domain_only=True,
            domain_audit=audit,
            witness=witness,
            reason="The domain alone implies the conclusion. Review the encoding.",
        )
    warnings = []
    if audit and audit.status == "conditional":
        warnings.append(
            "The proof needs a background assumption. Promote empirical conditions to "
            "named premises or justify definitions and invariants."
        )
    if audit and audit.reason:
        warnings.append(audit.reason)
    if repeated:
        warnings.append(
            f"These premises repeat the conclusion's formula: {', '.join(repeated)}. "
            "Check whether the translation assumes what it needs to prove."
        )
    omitted = sorted(set(tags) - set(used))
    if omitted:
        warnings.append(
            f"The solver found a proof without these inputs: {', '.join(omitted)}. "
            "Check whether every input belongs in this step."
        )
    return LogicResult(
        status="entailed",
        feasibility="required",
        witness=witness,
        domain_audit=audit,
        repeated_inputs=repeated,
        core=used,
        warnings=warnings,
        reason="No counterexample exists under the supplied translation.",
    )
