"""Typed readings for numbered argumentative units.

Only this adapter assumes a single outgoing move per non-thesis unit. Ordinary
Argument graphs remain free to reuse a premise. An undercut targets a *move*,
so its target is always a complete source group, even when the wire format
uses just one of its members.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Annotated, Literal, NamedTuple, cast

from pydantic import Field, model_validator

from .models import Argument, Claim, Model, Objection, Source, Step, Text
from .provenance import _digest

Group = tuple[int, ...]
RelationKind = Literal[">", "!", "~"]
Edit = Literal["generic", "fixed", "target", "group", "independent"]
Unit = Annotated[int, Field(gt=0)]
Units = Mapping[str, str]


class Move(NamedTuple):
    sources: Group
    kind: RelationKind
    target: Group

    def code(self) -> str:
        return "+".join(map(str, self.sources)) + self.kind + str(self.target[0])

    def describe(self) -> str:
        return (
            "+".join(map(str, self.sources))
            + " "
            + VERBS[self.kind]
            + " "
            + str(self.target[0])
        )


VERBS = {">": "supports", "!": "opposes", "~": "undercuts"}


def unit_ids(units: Units) -> set[int]:
    if not units or any(
        not isinstance(key, str)
        or not re.fullmatch("[1-9][0-9]{0,95}", key)
        or not isinstance(text, str)
        or not text.strip()
        for key, text in units.items()
    ):
        raise ValueError("supply numbered, nonempty units with positive IDs of up to 96 digits")
    return {int(key) for key in units}


def check_cue(units: Units, cue: str) -> None:
    if cue != "implicit" and (not cue.strip() or not any(cue in t for t in units.values())):
        raise ValueError("cue must be an exact phrase in one unit or 'implicit'")


def _check_move(move: Move, ids: set[int], thesis: int) -> None:
    src, kind, dest = move
    if kind not in (">", "!", "~"):
        raise ValueError("unknown relation type")
    for group in (src, dest):
        if (
            not group
            or any(type(i) is not int for i in group)
            or tuple(sorted(set(group))) != group
            or not set(group) <= ids
        ):
            raise ValueError("use distinct known unit numbers in each group")
    if thesis in src or not set(src).isdisjoint(dest):
        raise ValueError("a move cannot originate at the thesis or point to itself")
    if kind == "~":
        if thesis in dest:
            raise ValueError("an undercut must point to a move, never the thesis")
    elif len(dest) != 1:
        raise ValueError("support and rebuttal target one statement")


@dataclass(frozen=True)
class RelationGraph:
    thesis: int
    moves: tuple[Move, ...]

    def __post_init__(self) -> None:
        if type(self.thesis) is not int or self.thesis < 1:
            raise ValueError("invalid thesis number")
        parents: dict[int, Group] = {}
        for move in self.moves:
            for i in move.sources:
                if type(i) is not int or i < 1 or i in parents:
                    raise ValueError("a source occurs more than once or has an invalid ID")
                parents[i] = move.sources
        ids = set(parents) | {self.thesis}
        outgoing: dict[Group, int] = {}
        for move in self.moves:
            _check_move(move, ids, self.thesis)
            if move.kind == "~" and parents.get(move.target[0]) != move.target:
                raise ValueError("an undercut must name the exact target group")
            outgoing[move.sources] = move.target[0]
        done = {self.thesis}
        for start in parents:
            seen: set[int] = set()
            node = start
            while node not in done:
                if node in seen:
                    raise ValueError("every move must reach the thesis, no cycles")
                seen.add(node)
                node = outgoing[parents[node]]
            done.update(seen)
        object.__setattr__(self, "moves", tuple(sorted(self.moves)))

    @property
    def by_source(self) -> dict[int, Move]:
        return {i: move for move in self.moves for i in move.sources}

    def code(self) -> str:
        return " ".join([str(self.thesis), *(move.code() for move in self.moves)])

    def replace(self, move: Move) -> RelationGraph:
        if move.sources not in {m.sources for m in self.moves}:
            raise ValueError("cannot replace a missing source group")
        return RelationGraph(
            self.thesis, tuple(move if m.sources == move.sources else m for m in self.moves)
        )

    def argument(self, units: Units) -> Argument:
        """Compile into a regular graph. A derived defeater supports attacks on attacks."""
        if unit_ids(units) != set(self.by_source) | {self.thesis}:
            raise ValueError("graph must cover the supplied units exactly")
        claims = {k: Claim(proposition=t, quote=t) for k, t in units.items()}
        steps: dict[str, Step] = {}
        objections: dict[str, Objection] = {}
        # Keep readable IDs for small groups. Large joint premises can exceed
        # the 96-character ID limit. Always use the same name for an undercut
        # target as for its step, including when a different member was named.
        suffixes = {}
        for move in self.moves:
            name = "_".join(map(str, move.sources))
            if len("objection_" + name) > 96:
                name = "group_" + _digest(list(move.sources))
            suffixes[move.sources] = name
        for sources, kind, target in self.moves:
            suffix = suffixes[sources]
            key = f"move_{suffix}"
            conclusion = str(target[0])
            if kind != ">":
                conclusion = f"defeat_{suffix}"
                claims[conclusion] = Claim(
                    origin="reconstructed", proposition=f"Move {suffix} establishes a defeater."
                )
                objections[f"objection_{suffix}"] = Objection(
                    by=conclusion,
                    via=key,
                    kind="rebut" if kind == "!" else "undercut",
                    target=str(target[0]) if kind == "!" else "move_" + suffixes[target],
                )
            steps[key] = Step(premises=list(map(str, sources)), conclusion=conclusion)
        return Argument(
            source=Source(text=" ".join(units[i] for i in sorted(units, key=int))),
            thesis=str(self.thesis),
            claims=claims,
            steps=steps,
            objections=objections,
        )


def parse_relations(units: Units, reading: str) -> RelationGraph:
    """Parse '1 2+3>1 4~3'. The canonical version ends in '4~2'."""
    ids = unit_ids(units)
    parts = reading.split() if isinstance(reading, str) else []
    if not parts or parts[0] not in units:
        raise ValueError("start the reading with the thesis number")
    thesis = int(parts[0])
    links: list[tuple[Group, RelationKind, int]] = []
    owner: dict[int, Group] = {}
    for token in parts[1:]:
        match = re.fullmatch(r"([1-9][0-9]*(?:\+[1-9][0-9]*)*)([>!~])([1-9][0-9]*)", token)
        if match is None:
            raise ValueError("expected a numbered move such as 2+3>1")
        group = tuple(sorted(map(int, match[1].split("+"))))
        links.append((group, cast(RelationKind, match[2]), int(match[3])))
        for i in group:
            if i in owner:
                raise ValueError("duplicate source unit")
            owner[i] = group
    if owner.keys() != ids - {thesis}:
        raise ValueError("assign exactly one move to every non-thesis unit")
    return RelationGraph(
        thesis,
        tuple(
            Move(src, kind, owner.get(dest, (dest,)) if kind == "~" else (dest,))
            for src, kind, dest in links
        ),
    )


def _partition(whole: set[Move], parts: set[Move]) -> bool:
    if len(whole) != 1 or len(parts) != 2:
        return False
    combined = next(iter(whole))
    return all(m[1:] == combined[1:] for m in parts) and (
        {i for m in parts for i in m.sources} == set(combined.sources)
    )


def validate_edit(initial: RelationGraph, result: RelationGraph, policy: Edit) -> None:
    """Enforce the actual edit budget independently of the reader's explanation."""
    before, after = initial.by_source, result.by_source
    if initial.thesis != result.thesis or before.keys() != after.keys():
        raise ValueError("review must preserve thesis and unit roster")
    if policy == "generic":
        return
    removed, added = (
        set(initial.moves) - set(result.moves),
        set(result.moves) - set(initial.moves),
    )
    if policy == "group":
        if removed and not (_partition(removed, added) or _partition(added, removed)):
            raise ValueError("only one split or merge with identical outgoing links is allowed")
        return
    if policy not in ("independent", "fixed", "target"):
        raise ValueError("unknown review policy")
    if any(m.sources != after[i].sources for i, m in before.items()):
        raise ValueError("review must keep the premise groups")
    if policy != "independent" and len(removed) > 1:
        raise ValueError("review may change at most one move")
    if policy == "fixed" and any(m.target[0] != after[i].target[0] for i, m in before.items()):
        raise ValueError("fixed-target review changed a destination")


class LinkProposal(Model):
    sources: list[Unit] = Field(min_length=1)
    kind: RelationKind
    target: list[Unit] = Field(min_length=1)
    cue: Text

    def move(self) -> Move:
        return Move(tuple(sorted(self.sources)), self.kind, tuple(sorted(self.target)))


class RankedMoves(Model):
    choices: dict[str, Annotated[list[LinkProposal], Field(min_length=1, max_length=2)]]

    @model_validator(mode="after")
    def check_rankings(self) -> RankedMoves:
        for k, proposals in self.choices.items():
            if not re.fullmatch("[1-9][0-9]*", k) or any(
                int(k) not in p.sources for p in proposals
            ):
                raise ValueError("a ranked move must include the source it is ranked for")
            if len({p.move() for p in proposals}) != len(proposals):
                raise ValueError("duplicate choice for one source")
        return self


class DecodeResult(Model):
    reading: str
    greedy: str
    admissible: int
    explored: int
    truncated: bool
    rank_sum: int
    changed_sources: int
    candidates: list[str] = Field(default_factory=list)


def decode_relations(
    units: Units,
    initial: RelationGraph,
    ranked: RankedMoves,
    *,
    node_budget: int = 50_000,
    keep_candidates: bool = False,
) -> DecodeResult:
    """Exact cover with linked premises, move-level attacks and a bounded search.

    Compare summed ranks (unlisted choices cost three), then changed sources.
    A cutoff returns the incumbent rather than presenting a partial search as optimal.
    """
    ids = unit_ids(units)
    incumbent = initial.by_source
    if ids != set(incumbent) | {initial.thesis} or node_budget < 1:
        raise ValueError("expected the same numbered input and a positive node budget")
    if ranked.choices.keys() != {str(i) for i in incumbent}:
        raise ValueError("provide rankings for every non-thesis unit")
    costs: dict[int, dict[Move, int]] = {}
    pool = set(initial.moves)
    for k, choices in ranked.choices.items():
        costs[int(k)] = {}
        for rank, proposal in enumerate(choices, 1):
            check_cue(units, proposal.cue)
            move = proposal.move()
            _check_move(move, ids, initial.thesis)
            costs[int(k)][move] = rank
            pool.add(move)

    def alternatives(i: int) -> list[Move]:
        return sorted(
            (m for m in pool if i in m.sources),
            key=lambda m: (costs[i].get(m, 3), m != incumbent[i], m),
        )

    eligible = {i: alternatives(i) for i in incumbent}

    def objective(moves: Iterable[Move]) -> tuple[int, int]:
        links = {i: m for m in moves for i in m.sources}
        return (
            sum(costs[i].get(m, 3) for i, m in links.items()),
            sum(incumbent[i] != m for i, m in links.items()),
        )

    best, lowest = initial, objective(initial.moves)
    first: RelationGraph | None = None
    complete: list[str] = []
    count = explored = 0
    # Each expansion covers the first unassigned source, so no partition repeats.
    pending: list[tuple[set[int], tuple[Move, ...]]] = [(set(incumbent), ())]
    while pending and explored < node_budget:
        remaining, chosen = pending.pop()
        explored += 1
        if remaining:
            for option in reversed(eligible[min(remaining)]):
                if remaining.issuperset(option.sources):
                    pending.append((remaining.difference(option.sources), (*chosen, option)))
            continue
        try:
            graph = RelationGraph(initial.thesis, chosen)
        except ValueError:
            continue
        count += 1
        if keep_candidates:
            complete.append(graph.code())
        first = first or graph
        score = objective(chosen)
        if score < lowest:
            best, lowest = graph, score
    if pending:
        best, lowest = initial, objective(initial.moves)
    return DecodeResult(
        reading=best.code(),
        greedy=(first or initial).code(),
        admissible=count,
        explored=explored,
        truncated=bool(pending),
        rank_sum=lowest[0],
        changed_sources=lowest[1],
        candidates=complete,
    )
