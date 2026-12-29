"""Explicit comparisons and conditional causal estimates, separate from proof."""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Any, Protocol, Self

from pydantic import Field, model_validator

from .models import CausalCheck as CausalCheck
from .models import CausalResult as CausalResult
from .models import Model, Text


class Group(Model):
    definition: Text
    events: int = Field(ge=0)
    observations: int = Field(ge=1)
    families: list[Text] = Field(min_length=1)

    @model_validator(mode="after")
    def possible(self) -> Self:
        if self.events > self.observations:
            raise ValueError("events exceed observations")
        return self


class InductiveCheck(Model):
    outcome: Text
    period: Text
    baseline: Group
    comparison: Group


class InductiveResult(Model):
    check: InductiveCheck
    baseline_rate: str
    comparison_rate: str
    rate_difference: str
    rate_ratio: str | None
    shared_families: list[str]
    repeated_families: list[str]


def compare_rates(check: InductiveCheck | dict[str, Any]) -> InductiveResult:
    """Describe two rates without assuming independent samples or causal direction."""
    spec = InductiveCheck.model_validate(check)
    a, b = spec.baseline, spec.comparison
    base, new = Fraction(a.events, a.observations), Fraction(b.events, b.observations)
    return InductiveResult(
        check=spec,
        baseline_rate=str(base),
        comparison_rate=str(new),
        rate_difference=str(new - base),
        rate_ratio=str(new / base) if base else None,
        shared_families=sorted(set(a.families) & set(b.families)),
        repeated_families=sorted(
            {k for row in (a, b) for k in row.families if row.families.count(k) > 1}
        ),
    )


class CausalModel(Protocol):
    """The small DoWhy-compatible interface needed for a supplied Python model."""

    def identify_effect(self, *, proceed_when_unidentifiable: bool) -> Any: ...
    def estimate_effect(
        self,
        identified_estimand: Any,
        *,
        method_name: str,
        control_value: float,
        treatment_value: float,
    ) -> Any: ...


def check_causal(
    check: CausalCheck | dict[str, Any],
    *,
    model: CausalModel | None = None,
) -> CausalResult:
    """Audit identification first. Only a caller-supplied model can produce an estimate."""
    spec = CausalCheck.model_validate(check)
    missing = spec.missing
    if model is None:
        missing.append("model")
    if spec.temporal_order == "reversed":
        return CausalResult(check=spec, status="temporal_conflict", missing=missing)
    if missing or model is None:
        return CausalResult(check=spec, status="open", missing=missing)
    estimand = model.identify_effect(proceed_when_unidentifiable=False)
    if estimand is None:
        return CausalResult(check=spec, status="not_identified")
    if list(estimand.treatment_variable) != [spec.treatment] or list(
        estimand.outcome_variable
    ) != [spec.outcome]:
        raise ValueError("causal model targets different variables")
    if not estimand.estimands or estimand.estimands.get("backdoor") is None:
        return CausalResult(check=spec, status="not_identified", estimand=str(estimand))
    adjustment = list(estimand.get_backdoor_variables() or [])
    estimate = model.estimate_effect(
        estimand,
        method_name=spec.method,
        control_value=spec.control_value,
        treatment_value=spec.treatment_value,
    )
    if estimate.value is None or not math.isfinite(float(estimate.value)):
        return CausalResult(
            check=spec,
            status="open",
            estimand=str(estimand),
            adjustment=adjustment,
            missing=["finite estimate"],
        )
    return CausalResult(
        check=spec,
        status="estimated",
        estimand=str(estimand),
        adjustment=adjustment,
        estimate=float(estimate.value),
    )
