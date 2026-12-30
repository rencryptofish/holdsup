"""Frozen, independently reviewed questions about paired evidence changes.

A question can be labeled without a full author graph. The paired score then
measures surviving sufficient sets of starting facts. When reviewers supply
a graph as well, the original v1 path and meaning checks also have to pass.
"""

from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from . import contrast_review as _review
from ._counterfactual import FidelityState
from .contrast import ContrastInput, ContrastSession
from .contrast_review import (
    BlindClaim,
    BlindQuestion,
    ContrastAnswer,
    ContrastBallot,
    ContrastPacket,
    EndpointAnswer,
    _stamp,
    validate_ballot,
)
from .extraction import Split
from .fidelity import (
    FidelityCase,
    FidelityProbe,
    FidelityRate,
    FidelityTrial,
    _evaluate_case,
    _rate,
)
from .models import Argument, ById, Id, Model, Source, Text

QuestionKind = Literal["solver", "independent", "audit"]
_READER = "candidate"


class ContrastInterpretation(Model):
    """A complete, named reading approved before inspecting any submission."""

    reviewer: Text
    rationale: Text
    answers: ById[ContrastAnswer] = Field(min_length=1)
    reference: Argument | None = None


class ContrastAnnotationCase(Model):
    split: Split
    article: Text
    author: Text | None = None
    packet: ContrastPacket
    kinds: ById[QuestionKind] = Field(min_length=1)
    ballots: list[ContrastBallot] = Field(min_length=2, max_length=2)
    adjudicator: ContrastBallot | None = None
    reference: Argument | None = None
    alternatives: ById[ContrastInterpretation] = Field(default_factory=dict)


class ContrastStudy(Model):
    name: Id
    provenance: Text
    synthetic: bool = False
    max_subsets: int = Field(default=256, ge=1, le=65536)
    cases: ById[ContrastAnnotationCase] = Field(min_length=1)


class ContrastBenchmark(ContrastStudy):
    """A versioned study with complete review records. Share only passages with extractors."""

    protocol: Literal["contrast_benchmark_v1"] = "contrast_benchmark_v1"
    revision: Text

    def select(self, split: Split) -> dict[str, ContrastAnnotationCase]:
        items = {k: c for k, c in self.cases.items() if c.split == split}
        if not items:
            raise ValueError(f"no cases in split {split!r}")
        return items

    def passages(self, split: Split = "held_out") -> dict[str, Source]:
        return {
            k: case.packet.source.model_copy(deep=True)
            for k, case in self.select(split).items()
        }

    @model_validator(mode="after")
    def verify_freeze(self) -> Self:
        if self.revision != _stamp(self.model_dump(exclude={"revision"})):
            raise ValueError("contrast benchmark revision changed")
        _validate_study(self)
        return self


class ContrastSubmission(Model):
    """Extractor responses only. Malformed graphs stay in the denominator."""

    predictions: ById[Any] = Field(default_factory=dict)
    abstentions: list[Id] = Field(default_factory=list)
    uncertain: ById[list[Id]] = Field(default_factory=dict)
    benchmark_revision: Text | None = None

    @model_validator(mode="after")
    def check_ids(self) -> Self:
        if len(self.abstentions) != len(set(self.abstentions)):
            raise ValueError("duplicate abstention")
        if set(self.abstentions) & self.predictions.keys():
            raise ValueError("do not submit a graph and abstain on the same passage")
        if self.uncertain.keys() - self.predictions.keys():
            raise ValueError("uncertainty must refer to a submitted graph")
        if any(len(ids) != len(set(ids)) for ids in self.uncertain.values()):
            raise ValueError("duplicate uncertain claim")
        return self


class ContrastPrediction(Model):
    revision: str
    answers: ById[ContrastAnswer]
    unanswered: ById[str]


class ContrastTrial(Model):
    kind: QuestionKind
    expected: ContrastAnswer
    observed: ContrastAnswer | None
    graded: bool
    issue: str | None
    verdicts: bool
    grounds: bool
    route_required: bool
    route: FidelityTrial | None
    passed: bool
    false_supports: int
    negative_endpoints: int


class ContrastCaseScore(Model):
    status: Literal["scored", "missing", "invalid", "abstained"]
    error: str | None
    interpretation: Id
    alternatives: ById[FidelityRate]
    trials: ById[ContrastTrial]
    ambiguous: list[Id]
    adjudicated: list[Id]
    agreement: FidelityRate
    ambiguity_hits: int
    ambiguity_targets: int
    flagged_targets: int


class ContrastSummary(Model):
    score: float
    verdict_score: float
    arguments: int
    missing: list[Id]
    invalid: list[Id]
    abstained: list[Id]
    probes: FidelityRate
    verdicts: FidelityRate
    grounds: FidelityRate
    routes: FidelityRate
    coverage: FidelityRate
    label_coverage: FidelityRate
    false_support: FidelityRate
    agreement: FidelityRate
    ambiguity_recall: FidelityRate
    ambiguity_precision: FidelityRate
    by_kind: ById[FidelityRate]


class ContrastScore(Model):
    protocol: Literal["contrast_benchmark_v1"] = "contrast_benchmark_v1"
    suite: Id
    suite_revision: str
    prediction_revision: str
    synthetic: bool
    split: Split
    summary: ContrastSummary
    cases: ById[ContrastCaseScore]


def prepare_contrast_packet(
    *,
    solver: ContrastPacket | None = None,
    independent: ContrastPacket | None = None,
    audit: ContrastPacket | None = None,
    panel: ContrastInput | dict[str, Any] | None = None,
    max_subsets: int = 256,
) -> tuple[ContrastPacket, dict[str, QuestionKind]]:
    """Mix paired questions under neutral names. Keep the returned kind map private.

    Audit questions must elicit the same complete support and minimal-reason
    answers from every discovery reading. This checks agreement, not correctness.
    """
    packets: dict[QuestionKind, ContrastPacket | None] = {
        "solver": solver,
        "independent": independent,
        "audit": audit,
    }
    source = None
    rows = []
    for kind, raw in packets.items():
        if raw is None:
            continue
        part = ContrastPacket.model_validate(raw)
        if source is not None and part.source != source:
            raise ValueError("all questions must use the same source revision")
        source = part.source
        _validate_pairs(part)
        if kind == "audit":
            if panel is None:
                raise ValueError("audit questions require a discovery panel")
            signatures = set()
            for graph in ContrastInput.model_validate(panel).readings.values():
                if graph.source != source:
                    raise ValueError("audit panel has a different source revision")
                reply = predict_contrasts(part, graph, max_subsets=max_subsets)
                if reply.unanswered:
                    raise ValueError(
                        "every audit question needs a complete answer from each reading"
                    )
                signatures.add(
                    tuple(_signature(reply.answers[k]) for k in sorted(reply.answers))
                )
            if len(signatures) != 1:
                raise ValueError("discovery readings disagree on an audit question")
        for q in part.questions.values():
            assert q.before is not None
            order = sorted(q.facts, key=lambda k: _occurrence(q.facts[k]))
            names = {k: f"f{i}" for i, k in enumerate(order, 1)}
            neutral = BlindQuestion(
                target=q.target,
                facts={names[k]: q.facts[k] for k in order},
                before=[names[k] for k in order if k in q.before],
                after=[names[k] for k in order if k in q.after],
            )
            rows.append((_stamp(neutral.model_dump()), kind, neutral))
    if source is None:
        raise ValueError("supply at least one question packet")
    rows.sort(key=lambda item: item[0])
    packet = _review.make_packet(source, {f"q{i}": q for i, (_, _, q) in enumerate(rows, 1)})
    _validate_pairs(packet)
    return packet, {f"q{i}": kind for i, (_, kind, _) in enumerate(rows, 1)}


def freeze_contrast_benchmark(study: ContrastStudy | dict[str, Any]) -> ContrastBenchmark:
    """Resolve independent votes and bind the questions, answers and split to one revision."""
    data = ContrastStudy.model_validate(study).model_dump()
    data["protocol"] = "contrast_benchmark_v1"
    return ContrastBenchmark.model_validate({**data, "revision": _stamp(data)})


def predict_contrasts(
    packet: ContrastPacket | dict[str, Any],
    graph: Argument | dict[str, Any],
    *,
    max_subsets: int = 256,
) -> ContrastPrediction:
    """Replay a fresh graph under a blind packet without using its answer key."""
    public = ContrastPacket.model_validate(packet)
    return _Candidate(public, graph, max_subsets).prediction


def score_contrast_benchmark(
    benchmark: ContrastBenchmark | dict[str, Any],
    submission: ContrastSubmission | dict[str, Any],
    *,
    split: Split = "held_out",
) -> ContrastScore:
    """Score one split with a single coherent reference interpretation per passage."""
    data = ContrastBenchmark.model_validate(benchmark)
    selected = data.select(split)
    bundle = ContrastSubmission.model_validate(submission)
    if bundle.benchmark_revision is not None and bundle.benchmark_revision != data.revision:
        raise ValueError("submission refers to a different benchmark revision")
    if extra := (bundle.predictions.keys() | set(bundle.abstentions)) - selected.keys():
        raise ValueError(f"unexpected predictions or abstentions for {split}: {sorted(extra)}")
    scores = {
        key: _score_case(case, key, bundle, data.max_subsets) for key, case in selected.items()
    }
    return ContrastScore(
        suite=data.name,
        suite_revision=data.revision,
        prediction_revision=_stamp(bundle.model_dump(mode="json")),
        synthetic=data.synthetic,
        split=split,
        summary=_aggregate(scores),
        cases=scores,
    )


class _Candidate:
    """Bind the whole set of inputs first. Never drop a poorly aligned grant."""

    def __init__(
        self, packet: ContrastPacket, graph: Argument | dict[str, Any], max_subsets: int
    ):
        if type(max_subsets) is not int or not 1 <= max_subsets <= 65536:
            raise ValueError("max_subsets must be an integer in [1, 65536]")
        self.max_subsets = max_subsets
        raw = graph.model_dump() if isinstance(graph, Argument) else graph
        self.graph = Argument.from_extraction(raw, source=packet.source)
        self.session = ContrastSession.single(_READER, self.graph)
        index = self.index = _review.BlindClaimIndex(self.session)
        claims = index.claims
        self.targets: dict[str, str] = {}
        self.facts: dict[str, dict[str, str]] = {}
        answers = {}
        unanswered = {}
        for ticket, q in packet.questions.items():
            target = index.match(_READER, q.target)
            if not target or _READER not in claims[target].derived:
                unanswered[ticket] = "Target missing, mismatched or not derived."
                continue
            self.targets[ticket] = claims[target].ids[_READER]
            bindings: dict[str, str] = {}
            for name, fact in q.facts.items():
                key = index.match(_READER, fact)
                if not key or _READER not in claims[key].roots:
                    unanswered[ticket] = (
                        f"Fact {name} is missing, mismatched or not an eligible root."
                    )
                    break
                bindings[name] = key
            if ticket in unanswered:
                continue
            self.facts[ticket] = {
                name: claims[key].ids[_READER] for name, key in bindings.items()
            }
            answer = ContrastAnswer(
                before=self._answer(target, bindings, q.before)
                if q.before is not None
                else None,
                after=self._answer(target, bindings, q.after, question=q),
                rationale="Grounded replay of a submitted graph under temporary inputs.",
            )
            answers[ticket] = answer
            if (
                q.intermediates is not None
                and answer.after.support == "yes"
                and not answer.after.direct
            ):
                unanswered[ticket] = "The active final inference cannot be aligned completely."
            elif not _definite(answer):
                unanswered[ticket] = "Undecided endpoint or incomplete minimal-reason search."
        self.prediction = ContrastPrediction(
            revision=packet.revision, answers=answers, unanswered=unanswered
        )

    def _answer(
        self,
        target: str,
        bindings: dict[str, str],
        grants: list[str],
        *,
        question: BlindQuestion | None = None,
    ) -> EndpointAnswer:
        active = {k: bindings[k] for k in grants}
        state = self.session.replay([_READER], target, active.values())
        label = _review.outcome_label(state.outcomes[_READER])
        if label != "yes":
            return EndpointAnswer(support="abstain" if label == "undecided" else "no")
        groups = _review.minimal_reasons(
            self.session, _READER, target, active, max_subsets=self.max_subsets
        )
        direct = (
            self.index.direct(_READER, target, question, state.outcomes[_READER])
            if question
            else None
        )
        return EndpointAnswer(support="yes", reasons=groups, direct=direct)


def _ends(answer: ContrastAnswer) -> list[EndpointAnswer]:
    return [answer.after] if answer.before is None else [answer.before, answer.after]


def _definite(answer: ContrastAnswer) -> bool:
    return all(
        not e.missing and (e.support == "no" or (e.support == "yes" and bool(e.reasons)))
        for e in _ends(answer)
    )


def _grounds(answer: EndpointAnswer) -> frozenset[frozenset[str]]:
    return frozenset(frozenset(g) for g in answer.reasons or [])


def _signature(answer: ContrastAnswer) -> tuple[tuple[str, frozenset[frozenset[str]]], ...]:
    return tuple((e.support, _grounds(e)) for e in _ends(answer))


def _route(
    ticket: str, question: BlindQuestion, ref: _Candidate, candidate: _Candidate
) -> FidelityTrial:
    """Use the existing v1 semantics on this question's target, even below the thesis."""
    assert question.before is not None
    cases = {"left": question.before, "right": question.after}
    original = ref.graph.model_copy(update={"thesis": ref.targets[ticket]})
    submitted = candidate.graph.model_copy(update={"thesis": candidate.targets[ticket]})
    probe = FidelityCase(
        split="held_out",
        genre="contrast",
        topic="contrast",
        rationale="Reviewed graph of a paired evidence change.",
        reference=original,
        states={
            key: FidelityState(grants=[ref.facts[ticket][k] for k in ids])
            for key, ids in cases.items()
        },
        probes={"pair": FidelityProbe(kind="contrast", before="left", after="right")},
    )
    run = _evaluate_case(ticket, probe, submitted, {}, False, "passage")
    return run.trials["pair"]


def _clean(text: str) -> str:
    return " ".join(text.casefold().split())


def _validate_study(data: ContrastStudy) -> None:
    seen: set[str] = set()
    splits: dict[tuple[str, str], Split] = {}
    for name, case in data.cases.items():
        source = case.packet.source
        normalized = _clean(source.text)
        if normalized in seen:
            raise ValueError("duplicate passage in contrast benchmark")
        seen.add(normalized)
        for field, value in (
            ("article", case.article),
            ("author", case.author),
            ("url", source.url),
        ):
            if value and splits.setdefault((field, _clean(value)), case.split) != case.split:
                raise ValueError(f"{field} leakage between benchmark splits")
        reviewers = case.ballots + ([case.adjudicator] if case.adjudicator else [])
        if not data.synthetic and any(b.kind != "human" for b in reviewers):
            raise ValueError("model reviews require an explicitly synthetic study")
        if len({_clean(b.reviewer) for b in reviewers}) != len(reviewers):
            raise ValueError("use distinct independent reviewers and a separate adjudicator")
        if any(b.answers.keys() != case.packet.questions.keys() for b in case.ballots):
            raise ValueError(f"{name} requires complete independent ballots")
        if case.packet.questions.keys() != case.kinds.keys():
            raise ValueError("assign a question kind to each and only each packet ticket")
        _validate_pairs(case.packet)
        interpretations = _interpretations(case)
        _validate_interpretations(case, interpretations, data.max_subsets)


def _occurrence(claim: BlindClaim) -> tuple[int, int]:
    return claim.start, claim.end


def _validate_pairs(packet: ContrastPacket) -> None:
    if not packet.questions:
        raise ValueError("a benchmark needs at least one paired question")
    identities: dict[tuple[int, int], BlindClaim] = {}
    seen = set()
    for ticket, q in packet.questions.items():
        if q.before is None or set(q.before) == set(q.after):
            raise ValueError(f"{ticket} must pair two different situations")
        if set(q.before) | set(q.after) != q.facts.keys():
            raise ValueError(f"{ticket} has unused facts")
        for claim in [q.target, *q.facts.values()]:
            if identities.setdefault(_occurrence(claim), claim) != claim:
                raise ValueError("a repeated source occurrence has inconsistent fields")
        pair = frozenset(
            frozenset(_occurrence(q.facts[f]) for f in ids) for ids in (q.before, q.after)
        )
        identity = _occurrence(q.target), pair
        if identity in seen:
            raise ValueError(
                "duplicate intervention including renamed facts or reversed endpoints"
            )
        seen.add(identity)


def _interpretations(case: ContrastAnnotationCase) -> dict[str, ContrastInterpretation]:
    result = _review.reconcile_ballots(case.packet, case.ballots, adjudicator=case.adjudicator)
    if result.unresolved or result.answers.keys() != case.packet.questions.keys():
        raise ValueError(f"unresolved review tickets: {result.unresolved}")
    if not case.alternatives:
        return {
            "agreed": ContrastInterpretation(
                reviewer="review panel",
                rationale="Use the reconciled paired judgments for this passage.",
                answers=result.answers,
                reference=case.reference,
            )
        }
    if case.reference is not None or len(case.alternatives) < 2:
        raise ValueError(
            "supply either one reference or at least two whole-passage alternatives"
        )
    for reading in case.alternatives.values():
        if reading.answers.keys() != result.answers.keys():
            raise ValueError("every alternative must address the entire packet")
        validate_ballot(
            case.packet,
            ContrastBallot(
                revision=case.packet.revision,
                reviewer=reading.reviewer,
                kind="model" if case.ballots[0].kind == "model" else "human",
                answers=reading.answers,
            ),
        )
        for ticket, answer in reading.answers.items():
            for base, proposed in zip(
                _ends(result.answers[ticket]), _ends(answer), strict=True
            ):
                if proposed.support == "abstain":
                    raise ValueError("alternatives may not add abstentions")
                if base.support not in {"ambiguous", "cumulative"} and (
                    base.support != proposed.support
                    or _grounds(base) != _grounds(proposed)
                    or base.missing != proposed.missing
                ):
                    raise ValueError(
                        "alternatives may only fill explicitly ambiguous or cumulative labels"
                    )
    return case.alternatives


_Span = tuple[int, int]
_Grants = frozenset[_Span]


def _validate_states(
    case: ContrastAnnotationCase, reading: ContrastInterpretation, budget: int
) -> None:
    """A repeated situation cannot have incompatible answers under one reading.

    A minimal sufficient group must work by itself. A superset may still fail
    because it introduces an objection.
    """
    states: dict[tuple[_Span, _Grants], str] = {}
    minimal: dict[_Span, set[_Grants]] = defaultdict(set)
    positives: dict[tuple[_Span, _Grants], set[_Grants]] = {}
    for ticket, answer in reading.answers.items():
        q = case.packet.questions[ticket]
        target = _occurrence(q.target)
        for ids, end in zip((q.before, q.after), _ends(answer), strict=True):
            if end.support not in {"yes", "no"} or end.missing:
                continue
            grants = frozenset(_occurrence(q.facts[k]) for k in ids or [])
            key = target, grants
            if states.setdefault(key, end.support) != end.support:
                raise ValueError(f"inconsistent answer for repeated situation in {ticket}")
            if end.reasons:
                if _definite(answer) and len(grants) >= budget.bit_length():
                    raise ValueError(f"raise max_subsets for the positive endpoint in {ticket}")
                groups = {
                    frozenset(_occurrence(q.facts[k]) for k in group) for group in end.reasons
                }
                if positives.setdefault(key, groups) != groups:
                    raise ValueError(f"inconsistent reasons for repeated situation in {ticket}")
                minimal[target].update(groups)
    for (target, grants), label in states.items():
        groups = minimal[target]
        if label == "no" and grants in groups:
            raise ValueError("a claimed sufficient group fails when granted by itself")
        if label == "yes" and any(grants < g for g in groups):
            raise ValueError("a claimed minimal group contains a smaller sufficient set")
        known = positives.get((target, grants))
        if known and known != {g for g in groups if g <= grants}:
            raise ValueError("inconsistent minimal groups across paired questions")


def _validate_interpretations(
    case: ContrastAnnotationCase, readings: dict[str, ContrastInterpretation], budget: int
) -> None:
    scope: set[str] | None = None
    distinct = set()
    if len({r.reference is None for r in readings.values()}) != 1:
        raise ValueError("supply a reference graph for all alternatives or none")
    for reading in readings.values():
        graded = {k for k, a in reading.answers.items() if _definite(a)}
        if not graded:
            raise ValueError("each passage needs a scorable pair with known reasons")
        if scope is not None and scope != graded:
            raise ValueError("every interpretation must grade the same questions")
        questions = [case.packet.questions[k] for k in graded]
        targets = {_occurrence(q.target) for q in questions}
        grants = {_occurrence(f) for q in questions for f in q.facts.values()}
        if targets & grants:
            raise ValueError("a graded target cannot also be a starting fact")
        scope = graded
        _validate_states(case, reading, budget)
        graph = reading.reference
        identity = (
            tuple((k, _signature(reading.answers[k])) for k in sorted(graded)),
            _stamp(graph.model_dump()) if graph is not None else None,
        )
        if identity in distinct:
            raise ValueError("duplicate interpretation")
        distinct.add(identity)
        if graph is None:
            continue
        if graph.source and graph.source != case.packet.source:
            raise ValueError("reference graph embeds a different source revision")
        ref = _Candidate(case.packet, graph, budget)
        for ticket in sorted(graded):
            expected = reading.answers[ticket]
            observed = ref.prediction.answers.get(ticket)
            if observed is None or _signature(expected) != _signature(observed):
                raise ValueError(f"reference graph contradicts the reviewed pair {ticket}")
            if not _route(ticket, case.packet.questions[ticket], ref, ref).passed:
                raise ValueError(f"reference path or meaning is not verifiable for {ticket}")


def _trial(
    case: ContrastAnnotationCase,
    ticket: str,
    answer: ContrastAnswer,
    ref: _Candidate | None,
    candidate: _Candidate | None,
) -> ContrastTrial:
    graded = _definite(answer)
    observed = candidate.prediction.answers.get(ticket) if candidate else None
    issue = (
        candidate.prediction.unanswered.get(ticket) if candidate else "No usable submission."
    )
    if not graded:
        issue = "Reference support or minimal reasons are underdetermined."
    route = None
    if graded and ref and candidate and observed:
        route = _route(ticket, case.packet.questions[ticket], ref, candidate)
    ends = list(zip(_ends(answer), _ends(observed), strict=True)) if graded and observed else []
    negatives = [b for a, b in ends if a.support == "no" and b.support in {"yes", "no"}]
    verdicts = bool(ends) and all(a.support == b.support for a, b in ends)
    grounds = verdicts and all(_grounds(a) == _grounds(b) for a, b in ends)
    return ContrastTrial(
        kind=case.kinds[ticket],
        expected=answer,
        observed=observed,
        issue=issue,
        graded=graded,
        verdicts=verdicts,
        grounds=grounds,
        route_required=ref is not None,
        route=route,
        passed=grounds and (ref is None or (route is not None and route.passed)),
        false_supports=sum(e.support == "yes" for e in negatives),
        negative_endpoints=len(negatives),
    )


def _score_case(
    case: ContrastAnnotationCase, key: str, bundle: ContrastSubmission, budget: int
) -> ContrastCaseScore:
    status: Literal["missing", "abstained", "invalid", "scored"] = "missing"
    candidate = None
    uncertain = set(bundle.uncertain.get(key, []))
    error = None
    if key in bundle.abstentions:
        status = "abstained"
    elif key in bundle.predictions:
        try:
            candidate = _Candidate(case.packet, bundle.predictions[key], budget)
            if uncertain - candidate.graph.claims.keys():
                raise ValueError("uncertain targets must name claims in the submitted graph")
        except ValueError as exc:
            candidate = None
            status = "invalid"
            error = str(exc).splitlines()[0]
        else:
            status = "scored"

    rates = {}
    options = {}
    for name, reading in _interpretations(case).items():
        ref = _Candidate(case.packet, reading.reference, budget) if reading.reference else None
        rows = {k: _trial(case, k, a, ref, candidate) for k, a in reading.answers.items()}
        rates[name] = _rate(
            sum(t.passed for t in rows.values()), sum(t.graded for t in rows.values())
        )
        options[name] = rows
    chosen = min(rates, key=lambda name: (-rates[name].count, name))
    votes = _review.reconcile_ballots(case.packet, case.ballots, adjudicator=case.adjudicator)
    ambiguous = [
        k
        for k, a in votes.answers.items()
        if any(e.support in {"ambiguous", "cumulative"} for e in _ends(a))
    ]
    targets = {k: _occurrence(q.target) for k, q in case.packet.questions.items()}
    truth = {targets[k] for k in ambiguous}
    flagged = (
        {targets[k] for k, v in candidate.targets.items() if v in uncertain}
        if candidate
        else set()
    )
    return ContrastCaseScore(
        status=status,
        error=error,
        interpretation=chosen,
        alternatives=rates,
        trials=options[chosen],
        ambiguous=ambiguous,
        adjudicated=votes.adjudicated,
        agreement=_rate(len(votes.agreed), len(votes.answers)),
        ambiguity_hits=len(truth & flagged),
        ambiguity_targets=len(truth),
        flagged_targets=len(flagged),
    )


def _aggregate(scores: dict[str, ContrastCaseScore]) -> ContrastSummary:
    cases = list(scores.values())
    groups = [[t for t in case.trials.values() if t.graded] for case in cases]
    rows = [t for group in groups for t in group]
    routes = [t for t in rows if t.route_required]
    by_kind: dict[str, FidelityRate] = {}
    for kind in ("solver", "independent", "audit"):
        selected = [t for t in rows if t.kind == kind]
        by_kind[kind] = _rate(sum(t.passed for t in selected), len(selected))
    hits = sum(c.ambiguity_hits for c in cases)
    total = sum(len(c.trials) for c in cases)
    return ContrastSummary(
        score=float(
            sum(Fraction(sum(t.passed for t in group), len(group)) for group in groups)
            / len(cases)
        ),
        verdict_score=float(
            sum(Fraction(sum(t.verdicts for t in group), len(group)) for group in groups)
            / len(cases)
        ),
        arguments=len(cases),
        missing=sorted(k for k, c in scores.items() if c.status == "missing"),
        invalid=sorted(k for k, c in scores.items() if c.status == "invalid"),
        abstained=sorted(k for k, c in scores.items() if c.status == "abstained"),
        probes=_rate(sum(t.passed for t in rows), len(rows)),
        verdicts=_rate(sum(t.verdicts for t in rows), len(rows)),
        grounds=_rate(sum(t.grounds for t in rows), len(rows)),
        routes=_rate(sum(t.route is not None and t.route.passed for t in routes), len(routes)),
        coverage=_rate(sum(t.issue is None for t in rows), len(rows)),
        label_coverage=_rate(len(rows), total),
        false_support=_rate(
            sum(t.false_supports for t in rows), sum(t.negative_endpoints for t in rows)
        ),
        agreement=_rate(sum(c.agreement.count for c in cases), total),
        ambiguity_recall=_rate(hits, sum(c.ambiguity_targets for c in cases)),
        ambiguity_precision=_rate(hits, sum(c.flagged_targets for c in cases)),
        by_kind=by_kind,
    )
