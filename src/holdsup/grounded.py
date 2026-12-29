"""Grounded labelling on a finite attack graph, reusable across scenarios."""

from collections import deque
from collections.abc import Iterable
from typing import Literal

from .models import Argument

Label = Literal["in", "out", "undecided"]


class Framework:
    """Each edge is (attacker, target). Edges represent successful defeats."""

    def __init__(self, arguments: Iterable[str], defeats: Iterable[tuple[str, str]]) -> None:
        self._outgoing: dict[str, set[str]] = {key: set() for key in arguments}
        self._counts = dict.fromkeys(self._outgoing, 0)
        for source, target in defeats:
            if source not in self._outgoing or target not in self._outgoing:
                raise ValueError(f"unknown argument in defeat {source!r} -> {target!r}")
            if target not in self._outgoing[source]:
                self._outgoing[source].add(target)
                self._counts[target] += 1

    @property
    def size(self) -> int:
        return len(self._counts) + sum(self._counts.values())

    def attackers(self) -> dict[str, list[str]]:
        """Return a copy for target slicing and symbolic queries."""
        incoming: dict[str, list[str]] = {key: [] for key in self._counts}
        for source, targets in self._outgoing.items():
            for target in targets:
                incoming[target].append(source)
        return incoming

    def grounded(self, disabled: Iterable[str] = ()) -> dict[str, Label]:
        """Label every argument once. Forcing a node out is equivalent to an
        extra unattacked argument defeating it. It cannot defeat its targets.
        """
        counts = self._counts.copy()
        labels: dict[str, Label] = dict.fromkeys(counts, "undecided")
        todo: deque[str] = deque()
        for node in set(disabled):
            if node not in counts:
                raise ValueError(f"unknown disabled argument {node!r}")
            labels[node] = "out"
            todo.append(node)
        for node, count in counts.items():
            if count == 0 and labels[node] == "undecided":
                labels[node] = "in"
                todo.append(node)

        while todo:
            node = todo.popleft()
            for target in self._outgoing[node]:
                if labels[target] != "undecided":
                    continue
                if labels[node] == "in":
                    labels[target] = "out"
                else:
                    counts[target] -= 1
                    if counts[target]:
                        continue
                    labels[target] = "in"
                todo.append(target)
        return labels


def compile_argument(
    argument: Argument,
    routes: dict[str, list[list[str]]] | None = None,
    *,
    inactive_objections: Iterable[str] = (),
    optional_objections: Iterable[str] = (),
) -> Framework:
    """Encode AND premises, OR justifications and targeted attacks as NOR nodes.

    An argument is IN iff every attacker is OUT. A single incoming edge is
    therefore a negation. Shared claims stay shared even with many derivations.
    See docs/semantics.md for the equations and treatment of undecided inputs.
    """
    nodes: list[str] = []
    edges: list[tuple[str, str]] = []
    for cid in argument.claims:
        # b = direct basis, m = missing support, c = claim, n = negated gate.
        nodes.extend([f"b:{cid}", f"m:{cid}", f"c:{cid}", f"n:{cid}"])
        edges.extend(
            [
                (f"b:{cid}", f"m:{cid}"),
                (f"m:{cid}", f"c:{cid}"),
                (f"c:{cid}", f"n:{cid}"),
            ]
        )
    for sid, step in argument.steps.items():
        nodes.append(f"s:{sid}")
        edges.extend((f"n:{cid}", f"s:{sid}") for cid in step.inputs)
        edges.append((f"s:{sid}", f"m:{step.conclusion}"))
    prefix = {"undermine": "b", "undercut": "s", "rebut": "c"}
    inactive = set(inactive_objections)
    optional = set(optional_objections)
    for oid, objection in argument.objections.items():
        if oid in inactive:
            continue
        attack = f"c:{objection.by}"
        if objection.via:
            attack = f"o:{oid}"
            missing = f"v:{oid}"
            nodes.extend([attack, missing])
            edges.extend(
                [
                    (f"s:{objection.via}", missing),
                    (missing, attack),
                    (f"n:{objection.by}", attack),
                ]
            )
        elif oid in optional:
            attack = f"o:{oid}"
            nodes.append(attack)
            edges.append((f"n:{objection.by}", attack))
        edges.append((attack, f"{prefix[objection.kind]}:{objection.target}"))
    # A formal step may need a particular consistent set of upstream derivations.
    # NOR of the successful routes means that no such derivation is present.
    for sid, choices in (routes or {}).items():
        incompatible = f"missing:{sid}"
        nodes.append(incompatible)
        edges.append((incompatible, f"s:{sid}"))
        for i, required in enumerate(choices):
            route = f"route:{sid}:{i}"
            nodes.append(route)
            edges.append((route, incompatible))
            for gate in required:
                absent = f"absent:{gate}"
                nodes.append(absent)
                edges.extend([(gate, absent), (absent, route)])
    return Framework(nodes, edges)
