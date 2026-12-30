"""An illustrative time budget for the two research assumptions in the full-series graph.

This asks what would have to be true of a fixed research program. It does not
estimate actual autonomy, the availability of compute or discovery rates.
"""

from __future__ import annotations

import argparse
from fractions import Fraction

from sources import HERE, read, save

from holdsup import bounds


def solve(speed, delay, window):
    check = {
        "symbols": {"f": "real", "months": "real"},
        "domain": ["0 <= f and f <= 1"],
        "premises": {"program": f"months == 120 * (f + (1 - f) / {speed}) + {delay}"},
        "conclusion": f"months <= {window}",
    }
    result = bounds(check, "f", require_conclusion=True, timeout_ms=60000)
    expected = Fraction(speed * (window - delay) - 120, 120 * (speed - 1))
    if expected < 0:
        assert result.status == "inconsistent"
        return None
    assert result.status == "bounded" and result.maximum.attained
    assert Fraction(result.maximum.value) == expected
    duration = bounds(
        check,
        "months",
        given=[f"f == {expected.numerator} / {expected.denominator}"],
        timeout_ms=60000,
    )
    assert (
        duration.status == "bounded"
        and Fraction(duration.minimum.value) == Fraction(duration.maximum.value) == window
    )
    return {
        "maximum_fixed_share": result.maximum.value,
        "percentage": round(float(100 * expected), 4),
    }


def calculate():
    return [
        {"window": w, "speed": s, "delay": d, "limit": solve(s, d, w)}
        for w in (12, 24, 36)
        for s in (5, 10, 20, 50, 100, 1000)
        for d in (0, 1, 2, 3, 4, 5, 6, 9, 12)
    ]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = calculate()
    if args.write:
        save(HERE / "schedule.json", result)
    elif read(HERE / "schedule.json") != result:
        raise ValueError("Check timeline analysis")
    print(len(result), "configurations verified")
