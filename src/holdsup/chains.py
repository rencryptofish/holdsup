"""Check shared quantities along compatible paths without conjoining rival arguments."""

from __future__ import annotations

import ast
import re
from collections import defaultdict
from collections.abc import Iterator
from graphlib import TopologicalSorter
from math import ceil
from time import monotonic
from typing import Literal

import z3
from pydantic import Field

from .logic import _Translator
from .models import (
    Argument,
    BooleanBinding,
    FormalCheck,
    Interval,
    Model,
    Proposition,
    QuantityBinding,
)


class PathCheck(Model):
    required: list[str]
    status: Literal["compatible", "incompatible", "unknown"]
    reason: str | None = None
    refinements: list[str] = Field(default_factory=list)


class ChainResult(Model):
    paths: list[PathCheck] = Field(default_factory=list)
    complete: bool = True
    covers_subsets: bool = False

    @property
    def compatible(self) -> list[list[str]]:
        return [path.required for path in self.paths if path.status == "compatible"]


def _canonical(term: z3.ArithRef, binding: QuantityBinding, ctx: z3.Context) -> z3.ArithRef:
    rule = binding.conversion
    if rule:
        return term * z3.RealVal(rule.factor, ctx=ctx) + z3.RealVal(rule.offset, ctx=ctx)
    return term


def _has_value(meaning: Proposition | None) -> bool:
    if meaning is None:
        return False
    value = meaning.value
    return isinstance(value, (int, float, Interval)) or (
        isinstance(value, str) and bool(re.fullmatch(r"-?\d+(?:\.\d+)?", value))
    )


def _value_test(term: z3.ArithRef, meaning: Proposition, ctx: z3.Context) -> z3.BoolRef | None:
    value = meaning.value
    result = None
    if isinstance(value, Interval):
        tests = []
        if value.lower is not None:
            low = z3.RealVal(str(value.lower), ctx=ctx)
            tests.append(term >= low if value.lower_inclusive else term > low)
        if value.upper is not None:
            high = z3.RealVal(str(value.upper), ctx=ctx)
            tests.append(term <= high if value.upper_inclusive else term < high)
        result = z3.And(*tests)
    elif _has_value(meaning) and not isinstance(value, bool):
        target = z3.RealVal(str(value), ctx=ctx)
        relation = (meaning.relation or "equals").casefold()
        if relation in {"equals", "=", "==", "is"}:
            result = term == target
        elif relation in {"at least", ">="}:
            result = term >= target
        elif relation in {"at most", "<="}:
            result = term <= target
        elif relation in {"<", "less than"}:
            result = term < target
        elif relation in {">", "greater than"}:
            result = term > target
    if result is not None and meaning.polarity == "negative":
        return z3.Not(result)
    return result


def _path(
    argument: Argument,
    checks: dict[str, FormalCheck],
    sid: str,
    required: list[str],
    deadline: float,
) -> PathCheck:
    """Check scoped handoffs, then consistency of all translated premises on one route."""
    ids = [sid, *(node[2:] for node in required if node[:2] == "s:" and node[2:] in checks)]
    outputs = {argument.steps[name].conclusion for name in ids}
    refinements: set[str] = set()
    ctx = z3.Context()
    solver = z3.Solver(ctx=ctx)
    quantities: dict[str, tuple[tuple[str | None, str, str], z3.ExprRef]] = {}
    terms: dict[tuple[str, str], z3.ExprRef] = {}
    bound: dict[tuple[str, str], set[str]] = defaultdict(set)
    formulas: dict[tuple[str, str], z3.BoolRef] = {}
    domains: dict[str, list[z3.BoolRef]] = {}
    unknown = PathCheck(
        required=required, status="unknown", reason="Chain solver budget exhausted."
    )

    def reject(reason: str) -> PathCheck:
        return PathCheck(required=required, status="incompatible", reason=reason)

    def query(engine: z3.Solver) -> z3.CheckSatResult:
        remaining = ceil((deadline - monotonic()) * 1000)
        if remaining <= 0:
            return z3.unknown
        engine.set(timeout=remaining)
        return engine.check()

    equalities: list[z3.BoolRef] = []
    joint: list[z3.BoolRef] = []
    for name in ids:
        check = checks[name]
        step = argument.steps[name]
        translator = _Translator(check, ctx, f"{name}:")
        domains[name] = [translator.predicate(expr) for expr in check.domain]
        joint.extend(domains[name])
        expressions = {**check.premises, step.conclusion: check.conclusion}
        bindings = {b.claim for b in check.bindings.values()}
        for cid, expr in expressions.items():
            if cid not in bindings and _has_value(argument.claims[cid].meaning):
                return reject(f"{name} needs a binding for the structured value of {cid}.")
            formulas[name, cid] = translator.predicate(expr)
            joint.append(formulas[name, cid])
        for symbol, binding in check.bindings.items():
            cid = binding.claim
            key = (
                binding.atom if isinstance(binding, BooleanBinding) else binding.quantity
            ) or cid
            used = {
                n.id
                for n in ast.walk(ast.parse(expressions[cid].strip(), mode="eval"))
                if isinstance(n, ast.Name)
            }
            if symbol not in used:
                return reject(f"{name} does not use {symbol} to translate {cid}.")
            bound[name, cid].add(key)
            term = (
                translator.symbols[symbol]
                if isinstance(binding, BooleanBinding)
                else _canonical(translator.symbols[symbol], binding, ctx)
            )
            if (name, key) in terms:
                return reject(f"{name} binds {key} to multiple local symbols.")
            terms[name, key] = term
            if key in quantities:
                scope, reference = quantities[key]
                if scope != binding.scope:
                    return reject(
                        f"{key} has incompatible units, period or scenario. Supply a conversion."
                    )
                equalities.append(term == reference)
            else:
                quantities[key] = (binding.scope, term)
            meaning = argument.claims[cid].meaning
            if meaning:
                for expected, actual in zip(
                    (meaning.unit, meaning.period, meaning.scenario), binding.scope, strict=True
                ):
                    if expected is not None and expected != actual:
                        return reject(f"{name} disagrees with the scope of {cid}.")
                if isinstance(binding, BooleanBinding):
                    test = term == meaning.value if isinstance(meaning.value, bool) else None
                    if test is not None and meaning.polarity == "negative":
                        test = z3.Not(test)
                else:
                    test = _value_test(term, meaning, ctx)
                if test is None and _has_value(meaning):
                    return reject(f"{name} cannot interpret the value or relation of {cid}.")
                if test is not None:
                    # A producer must establish the advertised value. A consumer
                    # may rely only on what that value guarantees unless a
                    # specific stronger producer survives on this same path.
                    local = z3.Solver(ctx=ctx)
                    predicate = formulas[name, cid]
                    producer = cid == step.conclusion
                    premise, goal = (predicate, test) if producer else (test, predicate)
                    local.add(*domains[name], premise, z3.Not(goal))
                    joint.append(test)
                    state = query(local)
                    if state == z3.unknown:
                        return unknown
                    if state != z3.unsat:
                        if not producer and cid in outputs:
                            refinements.add(cid)
                            continue
                        if not producer:
                            return reject(
                                f"{name} assumes more than the structured value of {cid}."
                            )
                        return reject(
                            f"{name} does not preserve the structured value of {cid}."
                        )
    solver.add(*equalities, *joint)
    state = query(solver)
    if state == z3.unknown:
        return unknown
    if state == z3.unsat:
        return reject("The scoped formulas on this path are jointly inconsistent.")
    for parent in ids:
        cid = argument.steps[parent].conclusion
        for child in ids:
            if cid not in checks[child].premises:
                continue
            if not bound[parent, cid] or bound[parent, cid] != bound[child, cid]:
                return reject(
                    f"{parent} and {child} need matching quantity bindings for {cid}."
                )
            # Consistency alone could allow a consumer to strengthen an interval.
            entailment = z3.Solver(ctx=ctx)
            entailment.add(
                *(terms[parent, key] == terms[child, key] for key in bound[parent, cid]),
                *domains[parent],
                formulas[parent, cid],
                z3.Not(formulas[child, cid]),
            )
            state = query(entailment)
            if state == z3.unknown:
                return unknown
            if state != z3.unsat:
                return reject(f"{child} assumes more about {cid} than {parent} supplies.")
    return PathCheck(required=required, status="compatible", refinements=sorted(refinements))


def check_chains(
    argument: Argument,
    checks: dict[str, FormalCheck],
    *,
    direct: set[str],
    timeout_ms: int,
    max_paths: int = 256,
) -> tuple[dict[str, ChainResult], dict[str, list[list[str]]]]:
    """Compile consistent upstream step/basis choices to gates for the grounded solver."""
    if not checks:
        return {}, {}
    producers: dict[str, list[str]] = defaultdict(list)
    for sid, step in argument.steps.items():
        producers[step.conclusion].append(sid)
    dag = TopologicalSorter(
        {
            sid: [
                p for cid in argument.steps[sid].inputs for p in producers[cid] if p in checks
            ]
            for sid in checks
        }
    )
    audits: dict[str, ChainResult] = {}
    routes: dict[str, list[list[str]]] = {}
    inputs = {
        sid: [
            cid
            for cid in argument.steps[sid].inputs
            if any(p in checks for p in producers[cid])
        ]
        for sid in checks
    }

    def enumerate_routes(sid: str) -> Iterator[tuple[list[str], bool]]:
        # Choose one justification per intermediate claim, even if several
        # branches share it. Try the actual formal derivations before optional
        # direct grants. A stack avoids recursion and a large Cartesian product.
        pending: list[tuple[list[str], dict[str, str], bool]] = [(inputs[sid], {}, True)]
        while pending:
            todo, chosen, unique = pending.pop()
            while todo and todo[-1] in chosen:
                todo = todo[:-1]
            if not todo:
                yield sorted(chosen.values()), unique
                continue
            cid = todo[-1]
            formal = [p for p in producers[cid] if p in checks]
            for parent in [*reversed([p for p in producers[cid] if p not in checks]), None]:
                if parent is None and cid not in direct:
                    continue
                node = f"s:{parent}" if parent else f"b:{cid}"
                pending.append((todo[:-1], {**chosen, cid: node}, False))
            for parent in reversed(formal):
                pending.append(
                    (
                        todo[:-1] + inputs[parent],
                        {**chosen, cid: f"s:{parent}"},
                        unique and len(formal) == 1,
                    )
                )

    for sid in dag.static_order():
        step = argument.steps[sid]
        if (
            not inputs[sid]
            and not checks[sid].bindings
            and not any(
                _has_value(argument.claims[cid].meaning)
                for cid in [*step.inputs, step.conclusion]
            )
        ):
            continue
        audit = ChainResult()
        audits[sid] = audit
        deadline = monotonic() + timeout_ms / 1000
        for i, (required, unique) in enumerate(enumerate_routes(sid)):
            if i >= max_paths or monotonic() >= deadline:
                audit.complete = False
                break
            result = _path(argument, checks, sid, required, deadline)
            audit.paths.append(result)
            if result.status == "unknown":
                audit.complete = False
                break
            if unique and result.status == "compatible" and not result.refinements:
                # Each formal input has exactly one formal producer and we
                # checked all of them together. A direct or non-formal basis
                # can only drop formulas. Pairwise implications were proved
                # independently of third-party bindings, so they remain valid.
                audit.covers_subsets = bool(required)
                break
        accepted = audit.compatible
        if not audit.complete or not audit.paths or len(accepted) != len(audit.paths):
            routes[sid] = accepted
    return audits, routes
