"""Counterfactual fidelity of an extraction under paired evidence changes."""

from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from importlib.resources import files
from typing import Any, Literal, Self

from pydantic import Field, ValidationError, model_validator

from ._counterfactual import FidelityState, FidelityTrace, observed, reference_frame, trace
from .analysis import Analyzer
from .extraction import ExtractionDecision, ReadingScore, Split, _Decisions, _measure
from .models import Argument, ById, Id, Model, Source, Text
from .provenance import _digest

Baseline = Literal["reference", "unchanged"]
Scope = Literal["passage", "relations"]


class FidelityProbe(Model):
    """Two situations from the same argument. The category is for diagnostics."""

    kind: Id
    before: Id
    after: Id


class FidelityCase(Model):
    split: Split
    genre: Id
    topic: Id
    rationale: Text
    reference: Argument
    states: ById[FidelityState] = Field(min_length=2)
    probes: ById[FidelityProbe] = Field(min_length=1)

    @model_validator(mode="after")
    def check_case(self) -> Self:
        arg = self.reference
        if arg.source is None:
            raise ValueError("a benchmark reference requires the original passage")
        if any(step.force != "defeasible" for step in arg.steps.values()):
            raise ValueError("the benchmark policy grants only defeasible inferences")
        if len({s.key for s in self.states.values()}) != len(self.states):
            raise ValueError("duplicate situations would change the weighting")
        for key, state in self.states.items():
            invalid = set(state.grants + state.contradicts) - (arg.claims.keys() - {arg.thesis})
            if invalid:
                raise ValueError(f"{key} needs non-thesis claim IDs, got {sorted(invalid)}")
        pairs: set[frozenset[str]] = set()
        for key, probe in self.probes.items():
            pair = frozenset((probe.before, probe.after))
            if len(pair) != 2 or not pair <= self.states.keys():
                raise ValueError(f"{key} needs two different known situations")
            if pair in pairs:
                raise ValueError(f"duplicate intervention {key}")
            pairs.add(pair)
        if self.states.keys() - set().union(*pairs):
            raise ValueError("every situation must be tested")
        return self


class FidelitySuite(Model):
    name: Id
    provenance: Text
    scope: Scope = "passage"
    cases: ById[FidelityCase] = Field(min_length=1)

    @model_validator(mode="after")
    def check_split(self) -> Self:
        seen: set[str] = set()
        topics: dict[str, str] = {}
        for case in self.cases.values():
            source = case.reference.source
            assert source is not None
            normalized = " ".join(source.text.casefold().split())
            if normalized in seen:
                raise ValueError("duplicate passage in benchmark")
            seen.add(normalized)
            if self.scope == "passage":
                if topics.setdefault(case.topic, case.split) != case.split:
                    raise ValueError("topic leakage between splits")
                if any(s.expected is None for s in case.states.values()):
                    raise ValueError("provide independently specified endpoint verdicts")
        return self

    def select(self, split: Split) -> dict[str, FidelityCase]:
        cases = {k: v for k, v in self.cases.items() if v.split == split}
        if not cases:
            raise ValueError(f"no cases in split {split!r}")
        return cases

    def passages(self, split: Split = "held_out") -> dict[str, Source]:
        """Supply only the sources to an extractor, never the graphs or interventions."""
        return {
            k: v.reference.source
            for k, v in self.select(split).items()
            if v.reference.source is not None
        }


class FidelitySubmission(Model):
    # Parse candidate graphs separately so one malformed extraction cannot
    # disappear from the denominator or abort the rest of a complete batch.
    predictions: ById[Any]
    decisions: list[ExtractionDecision] = Field(default_factory=list)


class FidelityRate(Model):
    count: int
    total: int
    rate: float | None


class FidelityTrial(Model):
    kind: str
    before: str
    after: str
    observed_after: str
    changed_inputs: list[str]
    decisive: bool
    meaning: bool
    verdicts: bool
    paths: bool
    unassessed: bool
    passed: bool
    meaning_issues: list[str]
    false_supports: int
    negative_endpoints: int


class FidelityArgument(Model):
    genre: str
    passed: FidelityRate
    status: Literal["scored", "missing", "invalid"]
    error: str | None = None
    trials: dict[str, FidelityTrial]
    expected: dict[str, FidelityTrace]
    observed: dict[str, FidelityTrace]
    reading: ReadingScore | None = None


class FidelitySummary(Model):
    score: float
    verdict_score: float
    arguments: int
    missing: list[str]
    invalid: list[str]
    probes: FidelityRate
    source_fidelity: FidelityRate | None
    unit_identity: FidelityRate | None
    correct_verdict_wrong_path: int
    verdicts: FidelityRate
    paths: FidelityRate
    false_support: FidelityRate
    unassessed: FidelityRate
    decisive_recall: FidelityRate
    by_kind: dict[str, FidelityRate]
    by_genre: dict[str, float]
    by_effect: dict[str, FidelityRate]


class FidelityResult(Model):
    protocol: Literal["counterfactual_fidelity_v1"] = "counterfactual_fidelity_v1"
    suite: str
    suite_revision: str
    prediction_revision: str
    scope: Scope
    split: Split
    run: Literal["reference", "unchanged", "submission"]
    summary: FidelitySummary
    cases: dict[str, FidelityArgument]


def load_fidelity_suite() -> FidelitySuite:
    """Load the versioned, original English cases shipped with the wheel."""
    return FidelitySuite.from_json(
        files("holdsup").joinpath("data", "fidelity.json").read_bytes()
    )


def _rate(count: int, total: int) -> FidelityRate:
    return FidelityRate(count=count, total=total, rate=count / total if total else None)


def _aggregate(cases: dict[str, FidelityArgument], scope: Scope) -> FidelitySummary:
    rows = [row for case in cases.values() for row in case.trials.values()]
    n = len(rows)
    flips = [row for row in rows if row.decisive]
    groups: dict[str, list[FidelityTrial]] = defaultdict(list)
    effects: dict[str, list[FidelityTrial]] = defaultdict(list)
    for row in rows:
        groups[row.kind].append(row)
        effects["changes_acceptance" if row.decisive else "preserves_acceptance"].append(row)

    def counts(items: list[FidelityTrial]) -> FidelityRate:
        return _rate(sum(row.passed for row in items), len(items))

    fractions = [Fraction(c.passed.count, c.passed.total) for c in cases.values()]
    genres: dict[str, list[Fraction]] = defaultdict(list)
    for case, value in zip(cases.values(), fractions, strict=True):
        genres[case.genre].append(value)
    fidelity = _rate(sum(r.meaning for r in rows), n)
    return FidelitySummary(
        score=float(sum(fractions) / len(fractions)),
        verdict_score=float(
            sum(
                Fraction(sum(t.verdicts for t in c.trials.values()), c.passed.total)
                for c in cases.values()
            )
            / len(cases)
        ),
        arguments=len(cases),
        missing=sorted(k for k, v in cases.items() if v.status == "missing"),
        invalid=sorted(k for k, v in cases.items() if v.status == "invalid"),
        probes=counts(rows),
        source_fidelity=fidelity if scope == "passage" else None,
        unit_identity=fidelity if scope == "relations" else None,
        correct_verdict_wrong_path=sum(r.verdicts and not r.paths for r in rows),
        verdicts=_rate(sum(r.verdicts for r in rows), n),
        paths=_rate(sum(r.paths for r in rows), n),
        false_support=_rate(
            sum(r.false_supports for r in rows), sum(r.negative_endpoints for r in rows)
        ),
        unassessed=_rate(sum(r.unassessed for r in rows), n),
        decisive_recall=counts(flips),
        by_kind={k: counts(v) for k, v in sorted(groups.items())},
        by_genre={k: float(sum(v) / len(v)) for k, v in sorted(genres.items())},
        by_effect={k: counts(v) for k, v in sorted(effects.items())},
    )


def _expected(key: str, case: FidelityCase) -> dict[str, FidelityTrace]:
    ref = case.reference
    names = {k: k for k in [*ref.claims, *ref.steps]}
    result = {}
    for name, state in case.states.items():
        frame = reference_frame(ref, state)
        if state.expected is not None and state.expected != frame.verdict:
            raise ValueError(
                f"reference disagreement at {key}/{name}: expected {state.expected}, "
                f"independent evaluation returned {frame.verdict}"
            )
        result[name] = trace(ref, frame, names)
    return result


def _replay(
    case: FidelityCase, arg: Argument, names: dict[str, str]
) -> dict[str, FidelityTrace]:
    # All scenarios are specified in the *reference* vocabulary. Dropping an
    # inconvenient claim cannot change which interventions are administered.
    engines: dict[tuple[str, ...], Analyzer] = {}
    results = {}
    for name, state in case.states.items():
        denied = tuple(sorted(k for k in arg.claims if names[k] in state.contradicts))
        if denied not in engines:
            evidence = [
                {"claim": k, "stance": "contradicts", "source": "Hypothetical reversal"}
                for k in denied
            ]
            engines[denied] = Analyzer(arg, {"evidence": evidence})
        engine = engines[denied]
        offered = {k for k in arg.claims if names[k] in state.grants}
        grants = engine._eligible & (offered | arg.steps.keys())
        report = engine.evaluate(assume=grants, explore=False)
        results[name] = trace(arg, observed(report), names)
    return results


def _meaning(
    reading: ReadingScore | None,
    claims: set[str],
    steps: set[str],
) -> tuple[list[str], bool]:
    if reading is None:
        return ["no usable extraction"], True
    reasons = {
        f"{e.kind} {e.item}"
        for e in reading.errors
        if e.kind == "thesis"
        or (e.category in {"meaning", "coverage"} and e.item in claims | steps)
    }
    unknown = False
    for key in claims | steps:
        row = reading.claims.get(key) if key in claims else reading.warrants.get(key)
        if row and row.status != "equivalent":
            reasons.add(f"{row.status} {key}")
            unknown |= row.status == "unassessed"
    return sorted(reasons), unknown


def _trial(
    case: FidelityCase,
    probe: FidelityProbe,
    expected: dict[str, FidelityTrace],
    actual: dict[str, FidelityTrace],
    reading: ReadingScore | None,
    freeze: bool,
    scope: Scope,
) -> FidelityTrial:
    left, right = case.states[probe.before], case.states[probe.after]
    changed = (set(left.grants) ^ set(right.grants)) | (
        set(left.contradicts) ^ set(right.contradicts)
    )
    a, b = expected[probe.before], expected[probe.after]
    x = actual.get(probe.before)
    y = x if freeze else actual.get(probe.after)
    claims = changed.union(a.claims, b.claims)
    if scope == "relations":
        # Generated defeaters represent links, not additional source units.
        # Grade their effects as part of the path instead of interpreting prose.
        claims = {k for k in claims if case.reference.claims[k].origin == "stated"}
    issues, unknown = _meaning(reading, claims, set(a.steps) | set(b.steps))
    verdicts = (
        x is not None and y is not None and (x.verdict, y.verdict) == (a.verdict, b.verdict)
    )
    paths = x is not None and y is not None and (x.reasons, y.reasons) == (a.reasons, b.reasons)
    negatives = [
        v for v, obs in ((a, x), (b, y)) if v.verdict != "conditional" and obs is not None
    ]
    false = sum(
        ref.verdict != "conditional"
        and obs is not None
        and obs.verdict in {"supported", "conditional"}
        for ref, obs in ((a, x), (b, y))
    )
    return FidelityTrial(
        kind=probe.kind,
        before=probe.before,
        after=probe.after,
        observed_after=probe.before if freeze else probe.after,
        changed_inputs=sorted(changed),
        decisive=(a.verdict == "conditional") != (b.verdict == "conditional"),
        meaning=not issues,
        verdicts=verdicts,
        paths=paths,
        unassessed=unknown,
        passed=not issues and verdicts and paths,
        meaning_issues=issues,
        false_supports=false,
        negative_endpoints=len(negatives),
    )


def _evaluate_case(
    key: str, case: FidelityCase, raw: Any, decisions: _Decisions, freeze: bool, scope: Scope
) -> FidelityArgument:
    expected = _expected(key, case)
    actual: dict[str, FidelityTrace] = {}
    reading = None
    error = None
    status: Literal["scored", "missing", "invalid"] = "missing"
    if raw is not None:
        assert case.reference.source is not None
        try:
            data = raw.model_dump() if isinstance(raw, Argument) else raw
            arg = Argument.from_extraction(data, source=case.reference.source)
        except ValueError as exc:
            if isinstance(exc, ValidationError):
                first = exc.errors(include_input=False, include_url=False)[0]
                field = ".".join(map(str, first["loc"])) or "argument"
                error = f"{field}: {first['msg']}"
            else:
                error = str(exc).splitlines()[0]
            status = "invalid"
        else:
            match = _measure(key, "primary", case.reference, arg, [], decisions)
            reading = match.score
            actual = _replay(case, arg, match.claims | match.steps)
            status = "scored"
    trials = {
        k: _trial(case, p, expected, actual, reading, freeze, scope)
        for k, p in case.probes.items()
    }
    return FidelityArgument(
        genre=case.genre,
        passed=_rate(sum(p.passed for p in trials.values()), len(trials)),
        status=status,
        error=error,
        trials=trials,
        expected=expected,
        observed=actual,
        reading=reading,
    )


def score_fidelity(
    suite: FidelitySuite | dict[str, Any],
    submission: FidelitySubmission | dict[str, Any] | None = None,
    *,
    split: Split = "held_out",
    baseline: Baseline | None = None,
) -> FidelityResult:
    """Score one fixed split, counting every passage equally, including omissions."""
    dataset = FidelitySuite.model_validate(suite)
    cases = dataset.select(split)
    if (baseline is None) == (submission is None):
        raise ValueError("choose either a submission or a baseline")
    if baseline is not None:
        if baseline not in ("reference", "unchanged"):
            raise ValueError("unknown baseline")
        bundle = FidelitySubmission(predictions={k: v.reference for k, v in cases.items()})
    else:
        bundle = FidelitySubmission.model_validate(submission)
    if extra := bundle.predictions.keys() - cases.keys():
        raise ValueError(f"unexpected predictions for {split}: {sorted(extra)}")
    decisions: _Decisions = {
        (d.passage, d.reading, d.target, d.item): d for d in bundle.decisions
    }
    if len(decisions) != len(bundle.decisions):
        raise ValueError("duplicate extraction decision")
    results = {
        k: _evaluate_case(
            k,
            case,
            bundle.predictions.get(k),
            decisions,
            baseline == "unchanged",
            dataset.scope,
        )
        for k, case in cases.items()
    }
    if decisions:
        raise ValueError("decisions must refer to assessed items in this split")
    return FidelityResult(
        suite=dataset.name,
        suite_revision=_digest(dataset),
        prediction_revision=_digest(bundle),
        scope=dataset.scope,
        split=split,
        run=baseline or "submission",
        summary=_aggregate(results, dataset.scope),
        cases=results,
    )
