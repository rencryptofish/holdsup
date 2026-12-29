"""Differential tests against PyArg, which is not a runtime dependency."""

from itertools import product

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from py_arg.abstract_argumentation_classes.abstract_argumentation_framework import (
    AbstractArgumentationFramework,
)
from py_arg.abstract_argumentation_classes.argument import Argument as AbstractArgument
from py_arg.abstract_argumentation_classes.defeat import Defeat
from py_arg.algorithms.semantics.get_grounded_extension import get_grounded_extension

from holdsup import Framework, analyze


def reference(vertices, attacks):
    args = {name: AbstractArgument(name) for name in vertices}
    graph = AbstractArgumentationFramework(
        "reference", list(args.values()), [Defeat(args[a], args[b]) for a, b in attacks]
    )
    accepted = {arg.name for arg in get_grounded_extension(graph)}
    defeated = {b for a, b in attacks if a in accepted}
    return {
        node: "in" if node in accepted else "out" if node in defeated else "undecided"
        for node in vertices
    }


def test_every_three_vertex_framework_including_self_defeats():
    vertices = ["a", "b", "c"]
    edges = list(product(vertices, repeat=2))
    for bits in range(1 << len(edges)):
        selected = [edge for i, edge in enumerate(edges) if bits & (1 << i)]
        assert Framework(vertices, selected).grounded() == reference(vertices, selected)


def test_disabling_reinstates_defeated_nodes():
    framework = Framework(["a", "b", "c"], [("a", "b"), ("a", "b"), ("b", "c")])
    assert framework.grounded() == {"a": "in", "b": "out", "c": "in"}
    assert framework.grounded(["a"]) == {"a": "out", "b": "in", "c": "out"}
    assert framework.grounded()["a"] == "in"
    with pytest.raises(ValueError, match="unknown"):
        framework.grounded(["missing"])
    with pytest.raises(ValueError, match="unknown"):
        Framework(["a"], [("a", "missing")])


def expanded_labels(claims, steps, facts, objections):
    """Slow independent oracle: enumerate proof trees including all subarguments.

    An attack on any piece of a tree defeats the whole tree. A claim survives
    when at least one derivation survives. No gate compilation is used here.
    """
    roots = {key: [] for key in claims}
    targets = {}

    def add(root, pieces):
        name = f"tree_{len(targets)}"
        roots[root].append(name)
        targets[name] = pieces | {("rebut", root)}

    for cid in claims:  # generator emits claims in topological order
        if cid in facts:
            add(cid, {("undermine", cid)})
        for sid, step in steps.items():
            if cid != step["conclusion"]:
                continue
            for premises in product(*(roots[p] for p in step["premises"])):
                pieces = {("undercut", sid)}
                for sub in premises:
                    pieces.update(targets[sub])
                add(cid, pieces)

    attacks = {
        (attacker, target)
        for obj in objections.values()
        for attacker in roots[obj["by"]]
        for target, pieces in targets.items()
        if (obj["kind"], obj["target"]) in pieces
    }
    labels = reference(targets, attacks)
    order = {"out": 0, "undecided": 1, "in": 2}
    return {
        cid: max((labels[t] for t in trees), key=order.get, default="out")
        for cid, trees in roots.items()
    }


@settings(max_examples=250, deadline=None, derandomize=True)
@given(data=st.data())
def test_compact_graph_matches_expanded_argument_trees(data):
    names = list("abcde")
    claims = {name: {"proposition": name} for name in names}
    facts = data.draw(st.sets(st.sampled_from(names)))
    steps = {}
    for i in (1, 2, 3, 4, 4):
        inputs = data.draw(
            st.lists(st.sampled_from(names[:i]), min_size=1, max_size=2, unique=True)
        )
        steps[f"step{len(steps)}"] = {"premises": inputs, "conclusion": names[i]}
    objections = {}
    for i in range(data.draw(st.integers(0, 7))):
        kind = data.draw(st.sampled_from(["undercut", "undermine", "rebut"]))
        targets = list(steps) if kind == "undercut" else names
        objections[f"obj{i}"] = {
            "kind": kind,
            "target": data.draw(st.sampled_from(targets)),
            "by": data.draw(st.sampled_from(names)),
        }
    expected = expanded_labels(claims, steps, facts, objections)
    result = analyze(
        {"thesis": "e", "claims": claims, "steps": steps, "objections": objections},
        {"evidence": [{"claim": k, "stance": "supports", "source": k} for k in facts]},
        assume=steps.keys(),
        explore=False,
    )
    assert {cid: claim.label for cid, claim in result.claims.items()} == expected
