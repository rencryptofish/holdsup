"""Optional incremental JSON constraints for readers that can restrict decoding.

The generator yields allowed text fragments at a time. The model selects one
and sends it back. It never sees document IDs, expert links, probes or scores.
"""

from __future__ import annotations

import json
from collections.abc import Generator, Iterable, Iterator
from itertools import combinations

from .relations import (
    Group,
    Move,
    RelationGraph,
    Units,
    unit_ids,
    validate_edit,
)
from .selection import _substitutions

Choices = Generator[tuple[str, ...], str, None]


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _cues(units: Units) -> tuple[str, ...]:
    spans = {"implicit"}
    for unit in units.values():
        words = unit.split()
        for start in range(len(words)):
            for length in range(1, 5):
                text = " ".join(words[start : start + length])
                if text in unit:
                    spans.add(text)
    return tuple(sorted(map(_json, spans)))


def _regroup(graph: RelationGraph) -> Iterator[RelationGraph]:
    def replace(old: set[Move], new: list[Move]) -> Iterator[RelationGraph]:
        try:
            candidate = RelationGraph(
                graph.thesis, tuple([m for m in graph.moves if m not in old] + new)
            )
            validate_edit(graph, candidate, "group")
            yield candidate
        except ValueError:
            return

    for a, b in combinations(graph.moves, 2):
        if a[1:] == b[1:]:
            yield from replace(
                {a, b}, [a._replace(sources=tuple(sorted(a.sources + b.sources)))]
            )
    for m in graph.moves:
        if len(m.sources) > 12:
            raise ValueError("group too large for enumerated split choices")
        for n in range(len(m.sources) - 1):
            for extra in combinations(m.sources[1:], n):
                left = (m.sources[0], *extra)
                right = tuple(i for i in m.sources if i not in left)
                yield from replace({m}, [m._replace(sources=left), m._replace(sources=right)])


def local_changes(initial: RelationGraph, task: str) -> Iterator[RelationGraph]:
    """Canonical, legal one-edit menus, always including 'keep'."""
    yield initial
    if task == "G":
        yield from _regroup(initial)
        return
    if task not in ("F", "T"):
        raise ValueError("expected a fixed, target or group edit")
    for current in initial.moves:
        for candidate in _substitutions(initial, current):
            if (
                task == "F"
                and candidate.by_source[current.sources[0]].target[0] != current.target[0]
            ):
                continue
            yield candidate


def change_menu(
    initial: RelationGraph, task: str, limit: int
) -> dict[tuple[str, tuple[str, ...]], RelationGraph]:
    """Describe only the new moves. No menus depend on text labels or scoring."""
    menu: dict[tuple[str, tuple[str, ...]], RelationGraph] = {}
    for candidate in local_changes(initial, task):
        if len(menu) > limit:
            raise ValueError("review exceeds the alternative budget")
        added = tuple(m.describe() for m in candidate.moves if m not in initial.moves)
        if not added:
            action = "keep"
        elif task != "G":
            action = "replace"
        else:
            action = "split" if len(added) > 1 else "merge"
        menu[action, added] = candidate
    return menu


def edit_choices(
    units: Units, menu: dict[tuple[str, tuple[str, ...]], RelationGraph]
) -> Choices:
    yield tuple(
        _json({"action": action, "moves": moves})[:-1] + ',"cue":' for action, moves in menu
    )
    yield _cues(units)
    yield ("}",)


def _groups(start: int, rest: Iterable[int], limit: int) -> Iterator[Group]:
    others = sorted(set(rest) - {start})
    for size in range(min(limit, len(others) + 1)):
        for extra in combinations(others, size):
            yield tuple(sorted((start, *extra)))


def _links(
    src: Group, ids: set[int], root: int, *, targets: Iterable[Group] = ()
) -> Iterator[Move]:
    for target in sorted(ids - set(src)):
        yield Move(src, ">", (target,))
        yield Move(src, "!", (target,))
    for group in targets:
        if root not in group and set(src).isdisjoint(group):
            yield Move(src, "~", group)


def _would_cycle(move: Move, parents: dict[int, int]) -> bool:
    target = move.target[0]
    while target in parents:
        target = parents[target]
    return target in move.sources


def _draft(
    ids: set[int],
    initial: RelationGraph | None,
    fixed_groups: bool,
    limit: int,
    descriptive: bool,
    classify_sides: bool,
) -> Choices:
    yield ('{"thesis":',)
    root = int(
        (yield tuple(f"{k}," for k in sorted(ids if initial is None else {initial.thesis})))[
            :-1
        ]
    )
    remaining = ids - {root}
    sides = {root: '"for"'}
    if classify_sides:
        yield ('"sides":{',)
        for index, i in enumerate(sorted(remaining)):
            yield (("," if index else "") + _json(str(i)) + ":",)
            sides[i] = yield ('"for"', '"against"')
        yield ("},",)
    yield ('"moves":[',)
    parents: dict[int, int] = {}
    first = True
    while remaining:
        start = min(remaining)
        if fixed_groups and initial is not None:
            allowed: Iterable[Group] = [initial.by_source[start].sources]
            targets = [m.sources for m in initial.moves]
        else:
            allowed = list(_groups(start, remaining, limit))
            targets = [(i,) for i in sorted(ids - {root})]
        options = {
            _json(m.describe() if descriptive else m.code()): m
            for group in allowed
            for m in _links(group, ids, root, targets=targets)
            if not classify_sides
            or all((sides[i] == sides[m.target[0]]) == (m.kind == ">") for i in group)
            if not _would_cycle(m, parents)
        }
        if not first:
            yield (",",)
        first = False
        selected = options[(yield tuple(options))]
        parents.update(dict.fromkeys(selected.sources, selected.target[0]))
        remaining.difference_update(selected.sources)
    yield ('],"cue":',)


def _ranked(graph: RelationGraph, cues: tuple[str, ...], limit: int) -> Choices:
    ids = set(graph.by_source) | {graph.thesis}
    targets = {m.sources for m in graph.moves} | {(i,) for i in graph.by_source}
    yield ('{"choices":{',)
    for index, src in enumerate(sorted(graph.by_source)):
        yield (("," if index else "") + _json(str(src)) + ":[",)
        groups = set(_groups(src, graph.by_source, limit)) | {graph.by_source[src].sources}
        options = [
            _json({"sources": m.sources, "kind": m.kind, "target": m.target})[:-1] + ',"cue":'
            for group in sorted(groups)
            for m in _links(group, ids, graph.thesis, targets=sorted(targets))
        ]
        for rank in range(min(2, len(options))):
            if rank:
                yield (",",)
            pick = yield tuple(options)
            options.remove(pick)
            yield cues
            yield ("}",)
        yield ("]",)
    yield ("}}",)


def relation_choices(
    task: str,
    units: Units,
    initial: RelationGraph | None = None,
    *,
    highlighted: Group | None = None,
    max_group: int = 3,
    descriptive: bool = False,
    classify_sides: bool = False,
) -> Choices:
    """Generate an explicit reading, two ranked proposals or a single answer.

    Intended for small numbered texts. Only new groups are limited. Larger
    existing groups remain available for review and ordinary parsing is unrestricted.
    """
    ids = unit_ids(units)
    if classify_sides and (task != "D" or not descriptive):
        raise ValueError("side classification applies to descriptive drafts only")
    if not (1 <= max_group <= 4) or len(ids) > 16:
        raise ValueError("guided menus require at most 16 units and group size 1..4")
    if task not in {"D", "U_free"} and initial is None:
        raise ValueError("supply the starting graph for reviews")
    if initial is not None and ids != set(initial.by_source) | {initial.thesis}:
        raise ValueError("initial graph and units disagree")
    cues = _cues(units)
    if task == "J" and initial:
        yield from _ranked(initial, cues, max_group)
        return
    if task.startswith("Q_") and initial and highlighted:
        if highlighted not in {m.sources for m in initial.moves}:
            raise ValueError("unknown highlighted group")
        # The respondent sees only groups and thesis. The post-check handles
        # cycles without revealing which links other readers chose.
        choices = [
            _json({"kind": m.kind, "target": m.target})[:-1] + ',"cue":'
            for m in _links(
                highlighted, ids, initial.thesis, targets=[s.sources for s in initial.moves]
            )
        ]
        abstentions = ['{"kind":"unclear"}', '{"kind":"wrong_group"}']
        if (yield tuple(choices + abstentions)) in abstentions:
            return
    elif task in {"F", "T", "G"} and initial:
        yield tuple(
            _json(
                {
                    "thesis": g.thesis,
                    "moves": [m.describe() if descriptive else m.code() for m in g.moves],
                }
            )[:-1]
            + ',"cue":'
            for g in local_changes(initial, task)
        )
    elif task in {"D", "B", "I1", "I2", "U", "U_free"}:
        yield from _draft(
            ids,
            None if task in {"D", "U_free"} else initial,
            task in {"I1", "I2", "U"},
            max_group,
            descriptive,
            classify_sides,
        )
    else:
        raise ValueError("unknown guided task or missing highlighted group")
    yield cues
    yield ("}",)
