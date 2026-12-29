"""Value judgments and the expected value of the information from a test."""

from __future__ import annotations

from fractions import Fraction
from itertools import combinations
from typing import Any, Self

from pydantic import Field, model_validator

from .models import ById, Model, Text
from .rates import Number, Probability, exact


class Action(Model):
    payoffs: ById[Number]
    rationale: Text
    feasible: bool = True


class Test(Model):
    """Map each state to P(test outcome | state), including inconclusive outcomes."""

    likelihoods: ById[ById[Probability]]
    cost: Number
    description: Text
    feasible: bool = True


class Decision(Model):
    goals: list[Text] = Field(min_length=1)
    affected: list[Text] = Field(min_length=1)
    utility_unit: Text
    states: ById[Probability] = Field(min_length=2)
    actions: ById[Action] = Field(min_length=2)
    tests: ById[Test] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_model(self) -> Self:
        if sum(map(exact, self.states.values())) != 1:
            raise ValueError("state probabilities must sum to one")
        if not any(action.feasible for action in self.actions.values()):
            raise ValueError("no feasible actions")
        for name, action in self.actions.items():
            if self.states.keys() != action.payoffs.keys():
                raise ValueError(f"payoffs for {name} must cover exactly the supplied states")
        for key, study in self.tests.items():
            if exact(study.cost) < 0:
                raise ValueError(f"test {key} needs a nonnegative cost")
            if study.likelihoods.keys() != self.states.keys():
                raise ValueError(
                    f"likelihoods for {key} must cover exactly the supplied states"
                )
            for row in study.likelihoods.values():
                if sum(map(exact, row.values())) != 1:
                    raise ValueError(
                        f"outcome probabilities for {key} must sum to one in each state"
                    )
        return self


class Choice(Model):
    best: list[str]
    utility: str
    by_action: dict[str, str]


class Response(Model):
    probability: str
    posterior: dict[str, str] | None
    choice: Choice | None


class TestValue(Model):
    name: str
    feasible: bool
    responses: dict[str, Response]
    information_value: str
    cost: str
    net_value: str


class Threshold(Model):
    state: str
    probability: str
    below: list[str]
    tied: list[str]
    above: list[str]


class DecisionResult(Model):
    decision: Decision
    prior: Choice
    thresholds: list[Threshold]
    tests: list[TestValue]
    worthwhile: list[str]


def _choice(actions: dict[str, Action], prior: dict[str, Fraction]) -> Choice:
    utilities = {
        k: sum((exact(a.payoffs[s]) * p for s, p in prior.items()), Fraction(0))
        for k, a in actions.items()
        if a.feasible
    }
    highest = max(utilities.values())
    return Choice(
        best=sorted(key for key, u in utilities.items() if u == highest),
        utility=str(highest),
        by_action={k: str(v) for k, v in utilities.items()},
    )


def _thresholds(decision: Decision) -> list[Threshold]:
    """Switch points on the upper envelope of binary-state utilities."""
    if len(decision.states) != 2:
        return []
    event, alternative = sorted(decision.states)
    lines = []
    for action in decision.actions.values():
        if action.feasible:
            intercept = exact(action.payoffs[alternative])
            lines.append((exact(action.payoffs[event]) - intercept, intercept))
    points = {Fraction(0), Fraction(1)}
    for (a, b), (c, d) in combinations(lines, 2):
        if a != c and 0 < (d - b) / (a - c) < 1:
            points.add((d - b) / (a - c))
    ordered = sorted(points)

    def best(p: Fraction) -> list[str]:
        return _choice(decision.actions, {event: p, alternative: 1 - p}).best

    output = []
    for i, p in enumerate(ordered[1:-1], start=1):
        below, above = best((ordered[i - 1] + p) / 2), best((ordered[i + 1] + p) / 2)
        if below != above:
            output.append(
                Threshold(
                    state=event, probability=str(p), below=below, tied=best(p), above=above
                )
            )
    return output


def evaluate_decision(decision: Decision | dict[str, Any]) -> DecisionResult:
    """Rank single tests by expected gain after optimal response, less test cost."""
    spec = Decision.model_validate(decision)
    prior = {s: exact(p) for s, p in spec.states.items()}
    start = _choice(spec.actions, prior)
    tests = []
    for key, test in spec.tests.items():
        outcomes = sorted({o for row in test.likelihoods.values() for o in row})
        expected = Fraction(0)
        responses = {}
        for outcome in outcomes:
            joint = {
                s: p * exact(test.likelihoods[s].get(outcome, 0)) for s, p in prior.items()
            }
            mass = sum(joint.values(), Fraction(0))
            if not mass:
                responses[outcome] = Response(probability="0", posterior=None, choice=None)
                continue
            posterior = {s: p / mass for s, p in joint.items()}
            choice = _choice(spec.actions, posterior)
            expected += mass * exact(choice.utility)
            responses[outcome] = Response(
                probability=str(mass),
                posterior={s: str(p) for s, p in posterior.items()},
                choice=choice,
            )
        improvement = expected - exact(start.utility)
        tests.append(
            TestValue(
                name=key,
                feasible=test.feasible,
                responses=responses,
                information_value=str(improvement),
                cost=str(exact(test.cost)),
                net_value=str(improvement - exact(test.cost)),
            )
        )
    tests.sort(key=lambda t: (not t.feasible, -exact(t.net_value), t.name))
    return DecisionResult(
        decision=spec,
        prior=start,
        thresholds=_thresholds(spec),
        tests=tests,
        worthwhile=[test.name for test in tests if test.feasible and exact(test.net_value) > 0],
    )
