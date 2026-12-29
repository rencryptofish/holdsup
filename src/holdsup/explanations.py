"""Compare declared predictions against independently reviewed observations."""

from __future__ import annotations

from collections.abc import Mapping
from itertools import combinations
from typing import TYPE_CHECKING, Any, Literal, Self

from pydantic import Field, model_validator

from .models import ById, Id, Model, Text
from .rates import Number, exact
from .report import ClaimResult, EvidenceStatus, Verdict
from .reviewing import QueryContext

if TYPE_CHECKING:
    from .analysis import Analyzer

Prediction = Literal["present", "absent"]
ObservationState = Literal[
    "present",
    "absent",
    "missing",
    "conflicting",
    "withheld",
    "conditional",
    "derived",
    "undecided",
]


class Explanation(Model):
    """An alternative and its explicit predictions about observable claim IDs."""

    description: Text
    claim: Id | None = None
    predictions: ById[Prediction] = Field(min_length=1)


class ObservationTest(Model):
    question: Text
    cost: Number | None = None
    feasible: bool | None = None

    @model_validator(mode="after")
    def check_cost(self) -> Self:
        if self.cost is not None and exact(self.cost) < 0:
            raise ValueError("cost cannot be negative")
        return self


class ExplanationQuery(Model):
    explanations: ById[Explanation] = Field(min_length=2)
    tests: ById[ObservationTest] = Field(default_factory=dict)
    assume: list[Id] = Field(default_factory=list)
    withdraw: list[Id] = Field(default_factory=list)
    budget: Number | None = None

    @model_validator(mode="after")
    def validate_comparison(self) -> Self:
        if self.budget is not None and exact(self.budget) < 0:
            raise ValueError("budget cannot be negative")
        observations = {k for e in self.explanations.values() for k in e.predictions}
        if extra := self.tests.keys() - observations:
            raise ValueError(f"test without a prediction: {sorted(extra)}")
        claims = [e.claim for e in self.explanations.values() if e.claim is not None]
        if len(set(claims)) != len(claims):
            raise ValueError("each alternative needs a distinct hypothesis claim")
        if (set(claims) | self.explanations.keys()) & observations:
            raise ValueError("a hypothesis claim cannot also be an observation")
        signatures = {
            (e.description.strip(), e.claim, tuple(sorted(e.predictions.items())))
            for e in self.explanations.values()
        }
        if len(signatures) < len(self.explanations):
            raise ValueError("duplicate explanation")
        if set(self.assume) & set(self.withdraw):
            raise ValueError("cannot both grant and withdraw the same gate")
        return self


class Observation(Model):
    proposition: str
    graph_status: Verdict
    evidence_status: EvidenceStatus
    state: ObservationState
    findings: list[str]
    excluded_findings: dict[str, str]
    families: list[str]
    predicts_present: list[str]
    predicts_absent: list[str]
    unspecified: list[str]


class Fit(Model):
    """Compatibility with observations, distinct from the graph verdict on a hypothesis."""

    graph_status: Verdict | None
    matches: list[str]
    mismatches: list[str]
    conflicting: list[str]
    unresolved: list[str]
    unspecified: list[str]


class Pair(Model):
    left: str
    right: str
    shared: list[str]
    opposed: list[str]
    missing_prediction: list[str]
    favors_left: list[str]
    favors_right: list[str]
    unresolved: list[str]


class TestImpact(Model):
    observation: str
    test: ObservationTest
    purpose: Literal["measure", "reconcile", "verify"]
    within_budget: bool | None
    separates: list[list[str]]
    if_present: list[str]
    if_absent: list[str]
    if_unresolved: list[str]


class ExplanationResult(Model):
    context: QueryContext
    query: ExplanationQuery
    observations: dict[str, Observation]
    shared_observations: list[str]
    shared_families: dict[str, list[str]]
    fits: dict[str, Fit]
    pairs: list[Pair]
    compatible: list[str]
    status: Literal["none_compatible", "single_compatible", "underdetermined"]
    tests: list[TestImpact]
    limits: list[str]

    def replay(self, engine: Analyzer) -> ExplanationResult:
        if engine._fingerprint != self.context.input_revision:
            raise ValueError("the inputs or review options have changed since this comparison")
        result = compare_explanations(engine, self.query)
        if result != self:
            raise ValueError("comparison did not survive replay")
        return result


def _state(claim: ClaimResult, withheld: bool) -> ObservationState:
    # Closed-world negation would turn every missing or defeated observation into a
    # successful negative prediction. Only an explicit adverse finding can do that.
    if withheld:
        return "withheld"
    if claim.status == "conflicting":
        return "conflicting"
    if claim.status == "contradicted":
        return "absent"
    if claim.status == "undecided":
        return "undecided"
    if claim.status == "conditional":
        return "conditional"
    if claim.status == "supported":
        return "present" if claim.direct_basis == "evidence" else "derived"
    if claim.status == "defeated" or claim.evidence_status == "supported":
        return "withheld"
    return "missing"


def _pair(left: str, right: str, spec: ExplanationQuery, obs: dict[str, Observation]) -> Pair:
    a, b = spec.explanations[left].predictions, spec.explanations[right].predictions
    both = sorted(a.keys() & b.keys())
    opposed = [k for k in both if a[k] != b[k]]
    return Pair(
        left=left,
        right=right,
        shared=[k for k in both if a[k] == b[k]],
        opposed=opposed,
        missing_prediction=sorted(a.keys() ^ b.keys()),
        favors_left=[k for k in opposed if obs[k].state == a[k]],
        favors_right=[k for k in opposed if obs[k].state == b[k]],
        unresolved=[k for k in opposed if obs[k].state not in ("present", "absent")],
    )


def compare_explanations(
    engine: Analyzer, query: ExplanationQuery | dict[str, Any] | None = None, **kwargs: Any
) -> ExplanationResult:
    """Compare explicit binary predictions using the analyzer's effective review.

    An omitted prediction is unconstrained. Matching a shared prediction cannot
    separate its authors. Hypothetical and inferred observations remain open.
    """
    if query is not None and kwargs:
        raise ValueError("supply an explanation query or keywords")
    spec = ExplanationQuery.model_validate(kwargs if query is None else query)
    alternatives = spec.explanations
    names = sorted(alternatives)
    ids = sorted({k for e in alternatives.values() for k in e.predictions})
    claims = set(ids) | {e.claim for e in alternatives.values() if e.claim is not None}
    if unknown := claims - engine._arg.claims.keys():
        raise ValueError(f"unknown or unavailable observation or hypothesis: {sorted(unknown)}")
    report = engine.evaluate(assume=spec.assume, withdraw=spec.withdraw, explore=False)
    relevant = {key for cid in claims for key in engine._ancestors(cid)}
    context = engine._context(relevant)
    observations: dict[str, Observation] = {}
    families: dict[str, list[str]] = {}
    for k in ids:
        claim = report.claims[k]
        links = [link for link in report.audit.findings if link.finding.claim == k]
        sources = report.audit.sources
        withheld_source = bool(
            sources and report.audit.options.enforces("sources") and k in sources.blocked_claims
        )
        state = _state(
            claim, k in spec.withdraw or report.audit.grounding[k].blocked or withheld_source
        )
        obs = Observation(
            proposition=claim.proposition,
            graph_status=claim.status,
            evidence_status=claim.evidence_status,
            state=state,
            findings=[link.id for link in links if link.used],
            excluded_findings={
                link.id: link.reason or "excluded" for link in links if not link.used
            },
            families=sorted({e.lineage for e in claim.evidence}),
            predicts_present=[
                i for i in names if alternatives[i].predictions.get(k) == "present"
            ],
            predicts_absent=[
                i for i in names if alternatives[i].predictions.get(k) == "absent"
            ],
            unspecified=[i for i in names if k not in alternatives[i].predictions],
        )
        observations[k] = obs
        for family in obs.families:
            families.setdefault(family, []).append(k)

    fits: dict[str, Fit] = {}
    for name in names:
        e = alternatives[name]
        predictions = sorted(e.predictions)
        fits[name] = Fit(
            graph_status=report.claims[e.claim].status if e.claim else None,
            matches=[k for k in predictions if observations[k].state == e.predictions[k]],
            mismatches=[
                k
                for k in predictions
                if observations[k].state in ("present", "absent")
                and observations[k].state != e.predictions[k]
            ],
            conflicting=[k for k in predictions if observations[k].state == "conflicting"],
            unresolved=[
                k
                for k in predictions
                if observations[k].state not in ("present", "absent", "conflicting")
            ],
            unspecified=sorted(observations.keys() - e.predictions.keys()),
        )
    compatible = [i for i in names if not fits[i].mismatches]
    pairs = [_pair(a, b, spec, observations) for a, b in combinations(names, 2)]
    tests: list[TestImpact] = []
    for k, obs in observations.items():
        if obs.state in ("present", "absent"):
            continue
        purpose: Literal["measure", "reconcile", "verify"]
        if obs.state == "conflicting":
            purpose = "reconcile"
            prompt = "Can independent evidence resolve the conflict over this observation?"
        elif obs.state == "missing":
            purpose = "measure"
            prompt = "Is this observation established?"
        else:
            purpose = "verify"
            prompt = "What independent, admissible evidence would settle this observation?"
        test = spec.tests.get(k) or ObservationTest(
            question=report.claims[k].question or f"{prompt} {obs.proposition}"
        )
        if_present = [i for i in compatible if i not in obs.predicts_absent]
        if_absent = [i for i in compatible if i not in obs.predicts_present]
        tests.append(
            TestImpact(
                observation=k,
                test=test,
                purpose=purpose,
                within_budget=(
                    exact(test.cost) <= exact(spec.budget)
                    if test.cost is not None and spec.budget is not None
                    else None
                ),
                separates=[
                    [p.left, p.right]
                    for p in pairs
                    if p.left in compatible and p.right in compatible and k in p.opposed
                ],
                if_present=if_present,
                if_absent=if_absent,
                if_unresolved=compatible,
            )
        )
    tests.sort(
        key=lambda t: (
            t.test.feasible is False,
            t.within_budget is False,
            -len(t.separates),
            t.test.cost is None,
            exact(t.test.cost or 0),
            t.observation,
        )
    )
    shared_families = {k: v for k, v in families.items() if len(v) > 1}
    limits = [
        "Compatibility concerns only the declared predictions. Alternatives may coexist or be missing.",
        "No probability or causal identification follows from a match.",
    ]
    if any(o.unspecified for o in observations.values()):
        limits.append("An omitted prediction permits either outcome.")
    if shared_families:
        limits.append("Some observations use the same evidence family.")
    if any(p.left in compatible and p.right in compatible and not p.opposed for p in pairs):
        limits.append("At least one compatible pair has no opposing prediction.")
    if context.incomplete_checks:
        limits.append("A relevant formal check is incomplete.")
    return ExplanationResult(
        context=context,
        query=spec,
        observations=observations,
        shared_observations=[
            k
            for k, o in observations.items()
            if len(o.predicts_present) == len(names) or len(o.predicts_absent) == len(names)
        ],
        shared_families=shared_families,
        fits=fits,
        pairs=pairs,
        compatible=compatible,
        status=(
            "none_compatible"
            if not compatible
            else "single_compatible"
            if len(compatible) == 1
            else "underdetermined"
        ),
        tests=tests,
        limits=limits,
    )


class ExplanationComparison(Model):
    """Repeated tests of one prediction table, one complete review at a time."""

    results: dict[str, ExplanationResult]
    changed_observations: list[str]
    changed_compatibility: list[str]
    changed_claims: list[str]


def compare_explanation_readings(
    readings: Mapping[str, Analyzer], query: ExplanationQuery | dict[str, Any]
) -> ExplanationComparison:
    """Keep evidence separate and flag changed meanings behind reused IDs."""
    if len(readings) < 2:
        raise ValueError("supply at least two readings")
    spec = ExplanationQuery.model_validate(query)
    results = {k: compare_explanations(engine, spec) for k, engine in readings.items()}
    observations = sorted(next(iter(results.values())).observations)
    claims = set(observations) | {
        e.claim for e in spec.explanations.values() if e.claim is not None
    }
    return ExplanationComparison(
        results=results,
        changed_observations=[
            k
            for k in observations
            if len({r.observations[k].state for r in results.values()}) > 1
        ],
        changed_compatibility=[
            k
            for k in sorted(spec.explanations)
            if len({k in r.compatible for r in results.values()}) > 1
        ],
        changed_claims=[
            k
            for k in sorted(claims)
            if len({e._arg.claims[k].model_dump_json() for e in readings.values()}) > 1
        ],
    )
