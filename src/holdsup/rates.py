"""Exact input rates shared by scenario, forecast and decision queries."""

from fractions import Fraction
from typing import Annotated

from pydantic import AfterValidator, StringConstraints

RatioText = Annotated[
    str, StringConstraints(pattern=r"^-?\d{1,64}(\.\d{1,64}|/[1-9]\d{0,63})?$")
]
Number = RatioText | int | float


def exact(value: Number) -> Fraction:
    return Fraction(str(value))


def _probability(value: Number) -> Number:
    if not 0 <= exact(value) <= 1:
        raise ValueError("probability must be between zero and one")
    return value


Probability = Annotated[Number, AfterValidator(_probability)]
