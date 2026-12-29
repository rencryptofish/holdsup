"""Combine independent readings even when their theses and premise groups differ."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self

from pydantic import Field, model_validator

from .models import Model, Text
from .provenance import _digest
from .relations import Move, RelationGraph, Unit, Units, parse_relations
from .selection import _grants, _panel, _replay


class RelationPanel(Model):
    units: dict[str, Text]
    readings: list[Text] = Field(min_length=1)
    weights: list[Unit] | None = None
    node_budget: Unit = 50_000
    max_new_acceptance: float | None = Field(default=None, ge=0, le=1)
    max_pairs: Unit = 96
    seed: int = 1789

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.weights is not None and len(self.weights) != len(self.readings):
            raise ValueError("supply one positive integer weight per reading")
        return self


class RelationVote(Model):
    """One proposal. Reader indices are zero-based. A thesis has no target."""

    choice: str
    target: list[int]
    readers: list[int]
    weight: int
    selected: bool


class AcceptanceCheck(Model):
    """Effect of changing the first reading on a common panel of withdrawals."""

    limit: float
    endpoints: int
    added: int
    lost: int
    rate: float | None
    sampled: bool
    thesis_changed: bool
    retained_first: bool
    witness: list[int] | None = None


class RelationConsensus(Model):
    revision: str
    selected: str
    proposed: str
    proposed_score: int
    acceptance: AcceptanceCheck | None = None
    best_input: int
    matches: list[int]
    score: int
    best_input_score: int
    total: int
    votes: dict[str, list[RelationVote]]
    explored: int
    truncated: bool


@dataclass(frozen=True)
class _Pick:
    graph: RelationGraph
    score: int
    matches: tuple[int, ...]

    @property
    def rank(self) -> tuple[int, tuple[int, ...]]:
        return self.score, self.matches


def _choice(move: Move | None) -> str:
    return "thesis" if move is None else move.code()


def _compare_acceptance(
    first: RelationGraph, proposed: RelationGraph, limit: float, max_pairs: int, seed: int
) -> AcceptanceCheck:
    # A different thesis asks a different question. Require review in that case.
    if first.thesis != proposed.thesis or first == proposed:
        changed = first.thesis != proposed.thesis
        return AcceptanceCheck(
            limit=limit,
            endpoints=0,
            added=0,
            lost=0,
            rate=None,
            sampled=False,
            thesis_changed=changed,
            retained_first=changed,
        )
    leaves = sorted(set(first.by_source) - {m.target[0] for m in first.moves if m.kind == ">"})
    pairs, sampled = _panel(leaves, max_pairs, seed)
    before = _replay(first, leaves, pairs)
    after = _replay(proposed, leaves, pairs)
    added = lost = 0
    witness = None
    for masks, left, right in zip(pairs, before, after, strict=True):
        for mask, old, new in zip(masks, left, right, strict=True):
            if old[0] != "conditional" and new[0] == "conditional":
                added += 1
                if witness is None:
                    witness = _grants(mask, leaves)
            if old[0] == "conditional" and new[0] != "conditional":
                lost += 1
    total = 2 * len(pairs)
    rate = added / total if total else None
    return AcceptanceCheck(
        limit=limit,
        endpoints=total,
        added=added,
        lost=lost,
        rate=rate,
        sampled=sampled,
        thesis_changed=False,
        retained_first=rate is None or rate > limit,
        witness=witness,
    )


def consensus_relations(
    units: Units,
    readings: Sequence[str],
    *,
    weights: Sequence[int] | None = None,
    node_budget: int = 50_000,
    max_new_acceptance: float | None = None,
    max_pairs: int = 96,
    seed: int = 1789,
) -> RelationConsensus:
    """Maximize exact per-unit agreements over feasible combinations of witnessed moves.

    A unit agrees only if the complete source group, type and complete target agree,
    or both graphs use it as the thesis. Break ties by per-reader agreement in input
    order. If the budget runs out, propose the best complete input and flag the cutoff.
    With a limit, keep the first reading if the proposal exceeds its permitted share
    of newly accepted endpoints or changes the thesis. This is a sensitivity test,
    not a measure of false support or truth.
    """
    if isinstance(readings, (str, bytes)):
        raise ValueError("supply an ordered sequence of readings")
    panel = RelationPanel(
        units=dict(units),
        readings=list(readings),
        weights=None if weights is None else list(weights),
        node_budget=node_budget,
        max_new_acceptance=max_new_acceptance,
        max_pairs=max_pairs,
        seed=seed,
    )
    graphs = [parse_relations(panel.units, value) for value in panel.readings]
    importance = panel.weights or [1] * len(graphs)
    ids = sorted(int(k) for k in panel.units)
    ballots: dict[int, dict[Move | None, list[int]]] = {i: {} for i in ids}
    for j, graph in enumerate(graphs):
        for i, move in [(graph.thesis, None), *graph.by_source.items()]:
            ballots[i].setdefault(move, []).append(j)
    scores = {
        i: {m: sum(importance[j] for j in voters) for m, voters in options.items()}
        for i, options in ballots.items()
    }

    def measure(g: RelationGraph) -> _Pick:
        matches = [0] * len(graphs)
        for i, m in [(g.thesis, None), *g.by_source.items()]:
            for j in ballots[i][m]:
                matches[j] += 1
        return _Pick(
            g, sum(a * b for a, b in zip(matches, importance, strict=True)), tuple(matches)
        )

    direct = list(map(measure, graphs))
    base = max(range(len(graphs)), key=lambda j: direct[j].rank)
    initial = best = direct[base]
    explored = 0
    # A relaxed upper bound ignores coverage, undercut targets and cycles.
    ceiling = {i: max(options.values()) for i, options in scores.items()}
    options = {
        i: sorted(
            (m for m in ballots[i] if m is not None),
            key=lambda m: (-scores[i][m], ballots[i][m][0], m),
        )
        for i in ids
    }
    pending: list[tuple[int, set[int], tuple[Move, ...], int]] = [
        (t, set(ids) - {t}, (), scores[t][None])
        for t in sorted(
            {g.thesis for g in graphs},
            key=lambda t: (scores[t][None], -ballots[t][None][0]),
        )
    ]
    while pending and explored < node_budget:
        root, remaining, moves, score = pending.pop()
        explored += 1
        if score + sum(ceiling[i] for i in remaining) < best.score:
            continue
        if remaining:
            for move in reversed(options[min(remaining)]):
                if not remaining.issuperset(move.sources):
                    continue
                if move.kind == "~" and root in move.target:
                    continue
                pending.append(
                    (
                        root,
                        remaining.difference(move.sources),
                        (*moves, move),
                        score + len(move.sources) * scores[move.sources[0]][move],
                    )
                )
            continue
        try:
            candidate = measure(RelationGraph(root, moves))
        except ValueError:
            # Incompatible undercuts or cycles can arise only after combining readings.
            continue
        if candidate.rank > best.rank or (
            candidate.rank == best.rank and candidate.graph.code() < best.graph.code()
        ):
            best = candidate
    if pending:
        best = initial
    proposed = best
    check = None
    if panel.max_new_acceptance is not None:
        check = _compare_acceptance(
            graphs[0], proposed.graph, panel.max_new_acceptance, panel.max_pairs, panel.seed
        )
        if check.retained_first:
            best = direct[0]
    selected = best.graph.by_source
    votes = {
        str(i): [
            RelationVote(
                choice=_choice(m),
                target=list(m.target) if m else [],
                readers=voters,
                weight=scores[i][m],
                selected=selected.get(i) == m,
            )
            for m, voters in sorted(rows.items(), key=lambda item: -scores[i][item[0]])
        ]
        for i, rows in ballots.items()
    }
    return RelationConsensus(
        revision=_digest(
            [
                panel.units,
                [g.code() for g in graphs],
                importance,
                node_budget,
                panel.max_new_acceptance,
                panel.max_pairs,
                panel.seed,
            ]
        ),
        proposed=proposed.graph.code(),
        proposed_score=proposed.score,
        acceptance=check,
        selected=best.graph.code(),
        best_input=base,
        matches=list(best.matches),
        score=best.score,
        best_input_score=initial.score,
        total=len(ids) * sum(importance),
        votes=votes,
        explored=explored,
        truncated=bool(pending),
    )
