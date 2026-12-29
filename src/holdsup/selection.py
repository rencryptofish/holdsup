"""Reader disagreement and intervention-based prioritization with no reference data."""

from __future__ import annotations

import random
from collections.abc import Iterator, Sequence
from fractions import Fraction
from functools import cache, lru_cache
from statistics import mean
from typing import Literal, Self, TypeVar

from pydantic import Field, model_validator

from ._counterfactual import observed, trace
from .analysis import Analyzer
from .models import Argument, Model, Text
from .provenance import _digest
from .relations import (
    Group,
    Move,
    RelationGraph,
    Unit,
    Units,
    check_cue,
    parse_relations,
    validate_edit,
)

SelectorPolicy = Literal["first", "links", "verdict", "path"]
QuestionPolicy = Literal["combined", "disagreement", "impact", "random"]
Endpoint = tuple[str, tuple[str, ...]]
Panel = list[tuple[int, int]]
Results = tuple[tuple[Endpoint, Endpoint], ...]


class LinkQuestion(Model):
    sources: list[Unit] = Field(min_length=1)
    revision: str


class LinkAnswer(Model):
    kind: Literal[">", "!", "~", "unclear", "wrong_group"]
    target: list[Unit] = Field(default_factory=list)
    cue: Text | None = None

    @model_validator(mode="after")
    def complete(self) -> Self:
        if self.kind in {"unclear", "wrong_group"}:
            if self.target:
                raise ValueError("abstention must not provide a target")
        elif self.cue is None or not self.target:
            raise ValueError("provide the target and a cue for a specific answer")
        return self


class MoveImpact(Model):
    sources: list[Unit]
    votes_against: int
    illegal_changes: int
    disagreement: float
    verdict_impact: float
    path_impact: float
    uniform_impact: float | None
    example: list[list[int]] | None = Field(min_length=2, max_length=2)


class RelationReview(Model):
    selected: str
    selections: dict[str, str]
    indices: dict[str, int]
    moves: list[MoveImpact]
    questions: dict[str, LinkQuestion]
    interventions: int
    sampled: bool
    readers: int
    impact_truncated: bool = False
    alternatives_checked: int = 0


def _panel(leaves: Sequence[object], limit: int, seed: int) -> tuple[Panel, bool]:
    """Use every single withdrawal on small graphs, otherwise bound the panel."""
    if limit < 1:
        raise ValueError("positive intervention limit required")
    n = len(leaves)
    if n == 0:
        return [], False
    if n * (1 << (n - 1)) <= limit:
        return [
            (bits, bits ^ (1 << i))
            for bits in range(1 << n)
            for i in range(n)
            if bits & (1 << i)
        ], False
    rng = random.Random(seed)
    pairs: dict[tuple[int, int], None] = {}
    for i in range(20 * limit):
        # Include withdrawals from fully granted states as well as partial contexts.
        size = 2 if n > 1 and i % 2 else 1
        drop = sum(1 << k for k in rng.sample(range(n), size))
        before = ((1 << n) - 1) if i < min(limit // 4, n) else rng.getrandbits(n) | drop
        pairs[before, before ^ drop] = None
        if len(pairs) == limit:
            break
    return list(pairs), True


_Leaf = TypeVar("_Leaf")


def _grants(mask: int, leaves: list[_Leaf]) -> list[_Leaf]:
    return [k for i, k in enumerate(leaves) if mask & (1 << i)]


def _replay(graph: RelationGraph, leaves: list[int], pairs: Panel) -> Results:
    # Synthetic symbols avoid treating a supplied half-sentence as a complete
    # grammatical claim. This panel estimates the consequences of links only.
    units = {str(i): f"Segment {i}." for i in [graph.thesis, *graph.by_source]}
    arg = graph.argument(units)
    names = {k: k for k in arg.claims.keys() | arg.steps.keys()}
    return _simulate(arg, names, list(map(str, leaves)), pairs)


def _simulate(arg: Argument, names: dict[str, str], leaves: list[str], pairs: Panel) -> Results:
    engine = Analyzer(arg, {"assumptions": list(arg.steps)})

    @cache
    def evaluate(mask: int) -> Endpoint:
        frame = observed(engine.evaluate(assume=_grants(mask, leaves), explore=False))
        return frame.verdict, tuple(trace(arg, frame, names).reasons)

    return tuple((evaluate(a), evaluate(b)) for a, b in pairs)


def _distance(left: Results, right: Results, paths: bool) -> int:
    return sum(
        a != b if paths else (a[0][0], a[1][0]) != (b[0][0], b[1][0])
        for a, b in zip(left, right, strict=True)
    )


def _substitutions(graph: RelationGraph, current: Move) -> Iterator[RelationGraph]:
    def options() -> Iterator[Move]:
        for dest in sorted({graph.thesis, *graph.by_source} - set(current.sources)):
            yield Move(current.sources, ">", (dest,))
            yield Move(current.sources, "!", (dest,))
        for other in graph.moves:
            if other != current:
                yield Move(current.sources, "~", other.sources)

    for proposal in options():
        if proposal != current:
            try:
                yield graph.replace(proposal)
            except ValueError:
                continue  # cycle


def _question(units: Units, graph: RelationGraph, sources: Group) -> LinkQuestion:
    return LinkQuestion(
        sources=list(sources), revision=_digest([dict(units), graph.code(), list(sources)])
    )


def apply_link_answer(
    units: Units,
    reading: str,
    question: LinkQuestion,
    answer: LinkAnswer,
) -> str:
    graph = parse_relations(units, reading)
    sources = tuple(question.sources)
    if (
        sources not in {m.sources for m in graph.moves}
        or _question(units, graph, sources) != question
    ):
        raise ValueError("question belongs to a different reading or passage")
    if answer.cue is not None:
        check_cue(units, answer.cue)
    if answer.kind == "unclear" or answer.kind == "wrong_group":
        return graph.code()
    return graph.replace(Move(sources, answer.kind, tuple(sorted(answer.target)))).code()


def review_relations(
    units: Units,
    readings: Sequence[str],
    *,
    selector: SelectorPolicy = "first",
    seed: int = 1789,
    max_pairs: int = 128,
    impact_control: bool = False,
    max_alternatives: int = 256,
) -> RelationReview:
    """Select a complete reading, then rank questions about one source group.

    Each submitted draw has one vote, including repeats. A synthetic rewrite
    never becomes an extra voter. Invalid substitutions get zero weight.
    """
    if max_alternatives < 1:
        raise ValueError("a positive alternative limit is required")
    if not readings:
        raise ValueError("provide at least one complete reading")
    graphs = [parse_relations(units, code) for code in readings]
    initial = graphs[0]
    for graph in graphs[1:]:
        validate_edit(initial, graph, "independent")
    leaves = sorted(
        set(initial.by_source) - {m.target[0] for m in initial.moves if m.kind == ">"}
    )
    pairs, sampled = _panel(leaves, max_pairs, seed)

    @lru_cache(maxsize=max(1, len(graphs)))
    def replay(graph: RelationGraph) -> Results:
        return _replay(graph, leaves, pairs)

    results = [replay(g) for g in graphs]
    ids = range(len(graphs))
    indices = {
        "first": 0,
        "links": max(
            ids, key=lambda i: sum(len(set(graphs[i].moves) & set(g.moves)) for g in graphs)
        ),
    }
    for name in ("verdict", "path"):
        losses = [
            sum(_distance(row, other, name == "path") for other in results) for row in results
        ]
        indices[name] = losses.index(min(losses))
    if selector not in indices:
        raise ValueError("unknown selection policy")
    index = indices[selector]
    selected = graphs[index]
    baseline = results[index]
    other_readers = [g.by_source for j, g in enumerate(graphs) if j != index]
    denominator = max(1, len(other_readers))
    rows: list[MoveImpact] = []
    priorities: dict[str, dict[Group, Fraction]] = {
        "combined": {},
        "disagreement": {},
        "impact": {},
        "random": {},
    }
    alternatives = 0
    truncated = False
    eligible = False
    for move in selected.moves:
        group = move.sources
        missing = illegal = changed = verdicts = 0
        example = None
        for other in other_readers:
            alt = other[group[0]]
            if alt == move:
                continue
            missing += 1
            try:
                replacement = selected.replace(alt)
            except ValueError:
                illegal += 1
                continue
            eligible = True
            trial = replay(replacement)
            verdicts += _distance(baseline, trial, False)
            changed += _distance(baseline, trial, True)
            if example is None:
                for (a, b), x, y in zip(pairs, baseline, trial, strict=True):
                    if x != y:
                        example = [_grants(a, leaves), _grants(b, leaves)]
                        break
        combined = Fraction(changed, max(1, len(pairs)) * denominator)
        disagreement = Fraction(missing - illegal, denominator)
        if missing > illegal:
            priorities["combined"][group] = combined
            priorities["disagreement"][group] = disagreement
        priorities["random"][group] = Fraction(0)
        uniform = None
        if impact_control and not truncated:
            counts = []
            for variant in _substitutions(selected, move):
                if alternatives == max_alternatives:
                    # An incomplete menu would favor the earliest source IDs.
                    # Suppress just this control and keep the other policies.
                    truncated = True
                    priorities["impact"].clear()
                    for row in rows:
                        row.uniform_impact = None
                    break
                alternatives += 1
                counts.append(
                    Fraction(_distance(baseline, replay(variant), True), max(1, len(pairs)))
                )
            if counts and not truncated:
                priorities["impact"][group] = mean(counts)
                uniform = float(mean(counts))
        rows.append(
            MoveImpact(
                sources=list(group),
                votes_against=missing,
                illegal_changes=illegal,
                disagreement=float(disagreement),
                path_impact=float(combined),
                verdict_impact=verdicts / (max(1, len(pairs)) * denominator),
                example=example,
                uniform_impact=uniform,
            )
        )
    questions = {}
    for name, weights in priorities.items():
        if eligible and weights:
            high = max(weights.values())
            ties = sorted(k for k, value in weights.items() if value == high)
            questions[name] = _question(units, selected, random.Random(seed).choice(ties))
    return RelationReview(
        selected=selected.code(),
        selections={k: graphs[i].code() for k, i in indices.items()},
        indices=indices,
        moves=rows,
        questions=questions,
        interventions=len(pairs),
        readers=len(graphs),
        sampled=sampled,
        impact_truncated=truncated,
        alternatives_checked=alternatives,
    )
