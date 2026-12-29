"""Explicit numerical queries on a local translation."""

from __future__ import annotations

from math import ceil
from time import monotonic
from typing import Any, Literal

import z3
from pydantic import Field

from .logic import LogicResult, Witness, _require, _Translator, check_entailment
from .models import ById, FormalCheck, Formula, Id, Model


class Endpoint(Model):
    value: str
    attained: bool
    witness: Witness | None = None


class Bounds(Model):
    expression: str
    status: Literal["bounded", "unbounded", "inconsistent", "unknown"]
    minimum: Endpoint | None = None
    maximum: Endpoint | None = None


class BoundQuery(Model):
    check: FormalCheck
    expression: Formula
    given: list[Formula] = Field(default_factory=list, max_length=128)
    require_conclusion: bool = False


def bounds(
    check: FormalCheck | dict[str, Any],
    expression: str,
    *,
    given: list[str] | None = None,
    require_conclusion: bool = False,
    timeout_ms: int = 2000,
) -> Bounds:
    """Exact extrema under premises and any explicit additional conditions."""
    _require(
        type(timeout_ms) is int and 1 <= timeout_ms <= 60000, "timeout_ms must be 1 to 60000"
    )
    spec = BoundQuery(
        check=FormalCheck.model_validate(check),
        expression=expression,
        given=given if given is not None else [],
        require_conclusion=require_conclusion,
    )
    ctx = z3.Context()
    translate = _Translator(spec.check, ctx)
    terms = [
        translate.predicate(expr)
        for expr in [*spec.check.domain, *spec.check.premises.values(), *spec.given]
    ]
    conclusion = translate.predicate(spec.check.conclusion)
    if spec.require_conclusion:
        terms.append(conclusion)
    number = translate.expression(expression)
    _require(z3.is_arith(number), "bounds require a numerical expression")
    deadline = monotonic() + timeout_ms / 1000
    result = Bounds(status="unknown", expression=expression)
    infinite = False
    for direction in ("minimum", "maximum"):
        solver = z3.Optimize(ctx=ctx)
        solver.add(*terms)
        handle = solver.minimize(number) if direction == "minimum" else solver.maximize(number)
        remaining = ceil((deadline - monotonic()) * 1000)
        if remaining <= 0:
            return result
        solver.set(timeout=remaining)
        state = solver.check()
        if state == z3.unknown:
            return result
        if state == z3.unsat:
            return Bounds(status="inconsistent", expression=expression)
        infinity, value, epsilon = (
            handle.lower_values() if direction == "minimum" else handle.upper_values()
        )
        if str(infinity) != "0":
            endpoint = Endpoint(
                value="-infinity" if direction == "minimum" else "+infinity", attained=False
            )
            infinite = True
        else:
            attained = str(epsilon) == "0"
            endpoint = Endpoint(value=str(value), attained=attained)
            if attained:
                model = solver.model()
                if not z3.is_true(
                    z3.simplify(model.eval(number, model_completion=True) == value)
                ):
                    return result
                endpoint.witness = translate.witness(model)
        if direction == "minimum":
            result.minimum = endpoint
        else:
            result.maximum = endpoint
    result.status = "unbounded" if infinite else "bounded"
    return result


class PrecisionQuery(Model):
    check: FormalCheck
    premise: Id
    readings: ById[Formula] = Field(min_length=2)


class PrecisionResult(Model):
    readings: dict[str, str]
    results: dict[str, LogicResult]
    sensitive: bool | None


def compare_precision(
    check: FormalCheck | dict[str, Any],
    premise: str,
    readings: dict[str, str],
    *,
    timeout_ms: int = 2000,
) -> PrecisionResult:
    """Replace one premise with each explicitly supplied precision or rounding choice."""
    query = PrecisionQuery(
        check=FormalCheck.model_validate(check), premise=premise, readings=readings
    )
    if premise not in query.check.premises:
        raise ValueError(f"unknown premise {premise!r}")
    results = {}
    for key, value in query.readings.items():
        variant = query.check.model_copy(deep=True)
        variant.premises[premise] = value
        results[key] = check_entailment(variant, timeout_ms=timeout_ms)
    states = {r.feasibility for r in results.values()}
    return PrecisionResult(
        readings=query.readings,
        results=results,
        sensitive=None if "unknown" in states or "inconsistent" in states else len(states) > 1,
    )
