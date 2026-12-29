"""Prospective binary-event scoring, independent of argument acceptance."""

from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from .models import ById, Day, Modality, Model, Text
from .rates import Probability, exact


class Event(Model):
    definition: Text
    deadline: Day
    protocol: Text
    resolution_source: Text
    modality: Modality | None = None


class Resolution(Model):
    resolved_on: Day
    occurred: bool
    observation: Text
    event_on: Day | None = None


class Forecast(Model):
    event: Event
    evidence_cutoff: Day
    issued_on: Day
    probability: Probability
    baseline: Probability
    resolution: Resolution | None = None

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        if not self.evidence_cutoff <= self.issued_on < self.event.deadline:
            raise ValueError("forecast needs cutoff <= issue < deadline")
        r = self.resolution
        if r:
            if r.resolved_on <= self.issued_on:
                raise ValueError("resolution must follow the forecast")
            if not r.occurred and r.resolved_on < self.event.deadline:
                raise ValueError("cannot resolve non-occurrence before the deadline")
            if r.event_on and (
                not r.occurred
                or not self.issued_on < r.event_on <= min(r.resolved_on, self.event.deadline)
            ):
                raise ValueError(
                    "event date must be after issue and within the resolution window"
                )
        return self


class ForecastStudy(Model):
    """The registration date applies to the held-out split and baseline rule."""

    baseline_rule: Text
    registered_on: Day
    holdout_from: Day
    as_of: Day
    forecasts: ById[Forecast] = Field(min_length=1)
    bins: int = Field(default=10, ge=2, le=50)
    training_through: Day | None = None

    @model_validator(mode="after")
    def prospective(self) -> Self:
        if not self.registered_on < self.holdout_from <= self.as_of:
            raise ValueError("register the baseline before the held-out issuance dates")
        if self.training_through and self.training_through >= self.holdout_from:
            raise ValueError("training must precede the held-out forecasts")
        return self


class RegisteredEvent(Model):
    event: Event
    baseline: Probability


class ForecastRegistration(Model):
    """An independently archived design for a fixed set of held-out events."""

    baseline_rule: Text
    registered_on: Day
    holdout_from: Day
    events: ById[RegisteredEvent] = Field(min_length=1)
    bins: int = Field(default=10, ge=2, le=50)
    training_through: Day | None = None

    def check(self, study: ForecastStudy) -> None:
        for field in (
            "baseline_rule",
            "registered_on",
            "holdout_from",
            "training_through",
            "bins",
        ):
            if getattr(self, field) != getattr(study, field):
                raise ValueError(f"{field} differs from the registered design")
        scheduled = {
            k: v for k, v in study.forecasts.items() if v.issued_on >= study.holdout_from
        }
        if self.events.keys() != scheduled.keys():
            raise ValueError("held-out event IDs differ from the registered design")
        for key, forecast in scheduled.items():
            record = self.events[key]
            if record.event != forecast.event or exact(record.baseline) != exact(
                forecast.baseline
            ):
                raise ValueError(
                    f"event definition or baseline for {key} differs from registration"
                )


class CalibrationBin(Model):
    index: int
    count: int
    mean_prediction: float
    observed_frequency: float


class Scores(Model):
    brier: float
    calibration: list[CalibrationBin]


class ForecastResult(Model):
    interpretation: Literal["event_forecast"] = "event_forecast"
    scored: list[str]
    excluded: dict[str, str]
    model: Scores | None
    baseline: Scores | None
    brier_improvement: float | None
    holdout_from: Day
    as_of: Day
    baseline_rule: str
    bins: int
    registration: Literal["declared", "matched"]
    registered_on: Day


def _scores(rows: list[tuple[Fraction, bool]], bins: int) -> Scores:
    groups: dict[int, list[tuple[Fraction, bool]]] = defaultdict(list)
    loss = Fraction(0)
    for probability, actual in rows:
        loss += (probability - int(actual)) ** 2
        groups[min(int(probability * bins), bins - 1)].append((probability, actual))
    return Scores(
        brier=float(loss / len(rows)),
        calibration=[
            CalibrationBin(
                index=index,
                count=len(values),
                mean_prediction=float(sum(p for p, _ in values) / len(values)),
                observed_frequency=sum(y for _, y in values) / len(values),
            )
            for index, values in sorted(groups.items())
        ],
    )


def score_forecasts(
    study: ForecastStudy | dict[str, Any],
    *,
    registration: ForecastRegistration | dict[str, Any] | None = None,
) -> ForecastResult:
    spec = ForecastStudy.model_validate(study)
    if registration is not None:
        ForecastRegistration.model_validate(registration).check(spec)
    excluded = {}
    selected = []
    forecasts = []
    baselines = []
    for name, row in spec.forecasts.items():
        if row.issued_on < spec.holdout_from:
            excluded[name] = "before holdout"
        elif row.issued_on > spec.as_of:
            excluded[name] = "not yet issued"
        elif not row.resolution or row.resolution.resolved_on > spec.as_of:
            excluded[name] = "unresolved at cutoff"
        else:
            selected.append(name)
            forecasts.append((exact(row.probability), row.resolution.occurred))
            baselines.append((exact(row.baseline), row.resolution.occurred))
    model = _scores(forecasts, spec.bins) if selected else None
    baseline = _scores(baselines, spec.bins) if selected else None
    return ForecastResult(
        registration="matched" if registration is not None else "declared",
        registered_on=spec.registered_on,
        scored=selected,
        excluded=excluded,
        model=model,
        baseline=baseline,
        brier_improvement=baseline.brier - model.brier if baseline and model else None,
        holdout_from=spec.holdout_from,
        as_of=spec.as_of,
        baseline_rule=spec.baseline_rule,
        bins=spec.bins,
    )


def calibration_svg(result: ForecastResult) -> str:
    """Self-contained reliability diagram. Titles carry the exact bin counts."""
    if not result.model or not result.baseline:
        raise ValueError("no held-out resolved forecasts to plot")
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 554" role="img" aria-labelledby="title desc">',
        '<title id="title">Calibration of held-out binary forecasts</title>',
        f'<desc id="desc">Observed share against predicted probability for {len(result.scored)} events. The diagonal shows perfect calibration. Marker area increases with event count.</desc>',
        '<rect width="640" height="554" fill="white"/>',
        '<g fill="#1b3036" font-family="system-ui, sans-serif" font-size="14">',
        '<text x="28" y="32" font-size="21" font-weight="600">Held-out forecast calibration</text>',
        f'<text x="28" y="55">{len(result.scored)} resolved events · {result.holdout_from} to {result.as_of}</text>',
        '<text x="270" y="535" text-anchor="middle">Mean predicted probability</text>',
        '<text transform="translate(23 288) rotate(-90)" text-anchor="middle">Observed frequency</text>',
    ]
    for i in range(6):
        x, y = 80 + i * 76, 478 - i * 76
        lines.extend(
            [
                f'<path d="M{x} 98V478 M80 {y}H460" fill="none" stroke="#d9e2e5"/>',
                f'<text x="{x}" y="501" text-anchor="middle">{i * 20}%</text>',
                f'<text x="68" y="{y + 5}" text-anchor="end">{i * 20}%</text>',
            ]
        )
    lines.append('<path d="M80 478L460 98" stroke="#557079" stroke-dasharray="5 5"/>')
    for i, (series, scores, color) in enumerate(
        [("Baseline", result.baseline, "#ac490d"), ("Model", result.model, "#006979")]
    ):
        ly = 128 + i * 82
        lines.extend(
            [
                f'<text x="495" y="{ly}" font-weight="600" fill="{color}">{series}</text>',
                f'<text x="495" y="{ly + 22}">Brier {scores.brier:.4f}</text>',
            ]
        )
        for point in [None, *scores.calibration]:
            if point:
                cx, cy = 80 + 380 * point.mean_prediction, 478 - 380 * point.observed_frequency
                radius = 4 + 7 * (point.count / len(result.scored)) ** 0.5
                title = f"{series}, n={point.count}, predicted {point.mean_prediction:.1%}, observed {point.observed_frequency:.1%}"
            else:
                cx, cy, radius = 480, ly - 5, 6
                title = series
            if i:
                shape = f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="{color}" fill-opacity=".8">'
                end = "circle"
            else:
                shape = f'<rect x="{cx - radius}" y="{cy - radius}" width="{2 * radius}" height="{2 * radius}" stroke="{color}" stroke-width="2" fill="none">'
                end = "rect"
            lines.append(shape + f"<title>{title}</title></{end}>")
    lines.extend(
        [
            '<text x="480" y="314" font-size="13">Larger markers</text>',
            '<text x="480" y="332" font-size="13">mean more events.</text>',
            "</g></svg>",
        ]
    )
    return "\n".join(lines)
