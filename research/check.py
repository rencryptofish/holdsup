# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = [
#   "arguebuf==4.1.3",
#   "python-argumentation==2.0.2",
#   "z3-solver==5.5.0.0",
#   "pyyaml==6.0.5",
# ]
# ///
"""Run a fixed example of argument checking with uv run research/check.py."""

import argparse
import json
import shutil
import subprocess
from graphlib import TopologicalSorter
from itertools import product
from pathlib import Path

import arguebuf as ag
import yaml
from py_arg.algorithms.semantics.get_grounded_extension import get_grounded_extension
from py_arg.aspic_classes.argumentation_system import ArgumentationSystem
from py_arg.aspic_classes.argumentation_theory import ArgumentationTheory
from py_arg.aspic_classes.defeasible_rule import DefeasibleRule
from py_arg.aspic_classes.literal import Literal
from z3 import Ints, Not, Solver, sat, unsat

# Two analyst-supplied inputs for this illustration. The sources report the
# schedule and the Sunday statistic. The script does not fetch or assess them.
REPORTED = {
    "expanded": "https://blogs.tpl.ca/news-releases/2025/10/all-100-toronto-public-library-branches-now-open-sundays/",
    "sundays": "https://tpl.ca/news/city-council-approves-2026-budget-to-expand-library-hours-and-services/",
}


def argument_map(doc):
    """Check the extraction and keep the source JSON for metadata AIF may omit."""
    claims, steps = doc["claims"], doc["steps"]
    if not claims.keys().isdisjoint(steps) or doc["thesis"] not in claims:
        raise ValueError("Overlapping IDs or unknown thesis")
    draft = ag.GraphDraft()
    support = TopologicalSorter()
    for name, claim in claims.items():
        quote = claim["quote"]
        if not quote or quote not in doc["source"]["text"]:
            raise ValueError(f"Missing source quote for {name}")
        draft.add_node(ag.AtomNode(claim["proposition"], id=name, userdata=claim))
    for name, step in steps.items():
        inputs, output = step["premises"], step["conclusion"]
        if not inputs or not set(inputs) <= claims.keys() or output not in claims:
            raise ValueError(f"Invalid claim references in {name}")
        if len(inputs) != len(set(inputs)):
            raise ValueError(f"Duplicate premise in {name}")
        if step["warrant_origin"] == "stated":
            quote = step.get("warrant_quote")
            if not quote or quote not in doc["source"]["text"]:
                raise ValueError(f"Missing warrant quote for {name}")
        support.add(output, *inputs)
        node = ag.SchemeNode(ag.Support[step["scheme"]], id=name, userdata=step)
        draft.add_node(node)
        draft.connect(inputs, node, output)
    support.prepare()  # Flag cycles for review in this example's support graph only.
    draft.major_claim = doc["thesis"]
    return draft


def check_growth(*, other_days_steady=False):
    """Can Sunday visits rise by half without an increase in all visits?"""
    before, after, rest_before, rest_after = Ints("sun0 sun1 other0 other1")
    solver = Solver()
    solver.add(before > 0, 2 * after == 3 * before, rest_before >= 0, rest_after >= 0)
    if other_days_steady:
        solver.add(rest_after == rest_before)
    if solver.check() != sat:
        raise ValueError("Premise consistency was not established")
    solver.add(Not(after + rest_after > before + rest_before))
    result = solver.check()
    if result == unsat:
        return "entailed"
    if result != sat:
        raise ValueError("Solver returned unknown")
    # Pick an easy-to-read witness after the general test. These are invented counts.
    solver.add(before == 100, rest_before == 900, rest_after == 850)
    if solver.check() != sat:
        raise ValueError("Illustrative counts are no longer a counterexample")
    m = solver.model()
    print(
        f"Possible counts: Sundays {m[before]} -> {m[after]}, "
        f"other days {m[rest_before]} -> {m[rest_after]}. Total unchanged."
    )
    return "counterexample"


def reasons(doc, *, objection, access, independent_total, grant_cause):
    """Ask which arguments survive, conditional on granting the two policy warrants."""
    atoms = {name: Literal(name) for name in doc["claims"]}
    # We model reliance on each proposed step as defeasible. Z3, separately,
    # tests the columnist's claim that the Sunday numbers *guarantee* growth.
    rules = [
        DefeasibleRule(name, {atoms[p] for p in step["premises"]}, atoms[step["conclusion"]])
        for name, step in doc["steps"].items()
        if name != "attribution" or grant_cause
    ]
    system = ArgumentationSystem(atoms, {}, [], rules)
    accepted_inputs = list(REPORTED)
    if objection:
        accepted_inputs.append("-scope")  # Challenges this use of the Sunday count.
    if access:
        accepted_inputs.append("access")
    if independent_total:
        accepted_inputs.append("total")  # A different justification for the same claim.
    theory = ArgumentationTheory(system, [], [system.language[k] for k in accepted_inputs])
    af = theory.create_abstract_argumentation_framework("Sunday opening")
    accepted = get_grounded_extension(af)
    # Distinct derivations of total can feed the same policy reason.
    return sorted({a.top_rule.id_str for a in accepted if a.conclusion == atoms[doc["thesis"]]})


def minimal_support(doc):
    """Find minimal sets of additional assumptions in this tiny example."""
    switches = ("access", "independent_total", "grant_cause")
    successful = []
    for flags in product((False, True), repeat=len(switches)):
        settings = dict(zip(switches, flags, strict=True))
        if reasons(doc, objection=True, **settings):
            successful.append({key for key, on in settings.items() if on})
    return [s for s in successful if not any(t < s for t in successful)]


def compare_carneades(doc):
    """Cross-check the two encodings on the 16 possible settings of four inputs."""
    native = yaml.safe_load(Path(__file__).with_name("library.yml").read_text(encoding="utf-8"))
    switches = ["witness", "access", "total", "causal_ok"]
    constants = ["expanded", "sundays", "usage_value", "access_value"]
    for flags in product((False, True), repeat=4):
        audit, access, total, cause = flags
        native["assumptions"] = constants + [
            k for k, on in zip(switches, flags, strict=True) if on
        ]
        run = subprocess.run(
            ["carneades", "eval", "-t", "yaml"],
            input=yaml.safe_dump(native, allow_unicode=True),
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        if run.stderr:
            raise ValueError(run.stderr)
        result = yaml.safe_load(run.stdout)
        label = result["statements"][doc["thesis"]]["label"]
        paths = reasons(
            doc,
            objection=audit,
            access=access,
            independent_total=total,
            grant_cause=cause,
        )
        # The two independent policy reasons are inclusion and usage.
        expected = (["inclusion"] if access else []) + (
            ["usage"] if (total or not audit) and cause else []
        )
        if paths != expected or label != ("in" if paths else "out"):
            raise ValueError((flags, paths, expected, label))
    print("PyArg and Carneades agree on whether support remains in all 16 scenarios.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--compare", action="store_true", help="Also run the Carneades 4 CLI")
    args = cli.parse_args()
    if args.compare and not shutil.which("carneades"):
        cli.error("--compare needs Carneades 4 on PATH. See research/README.md for setup.")
    doc = json.loads(Path(__file__).with_name("library.json").read_text(encoding="utf-8"))
    draft = argument_map(doc)
    objection = check_growth() == "counterexample"
    additional_support = check_growth(other_days_steady=True) == "entailed"
    assert objection and additional_support
    print("If visits on other days held steady, total growth follows.")

    # A checker-generated objection to one inference, outside the author's text.
    draft.add_node(ag.AtomNode("A full offset on other days is possible.", id="witness"))
    draft.add_node(ag.SchemeNode(ag.Attack.DEFAULT, id="challenge"))
    draft.connect(["witness"], "challenge", "scope")
    graph = draft.freeze()
    restored = ag.load.aif(ag.dump.aif(graph))

    def links(g):
        return {(e.source, e.target) for e in g.edges.values()}

    assert links(graph) == links(restored)
    print(f"AIF round trip preserved {len(links(graph))} links including challenge -> scope.")
    print(
        "Custom warrant metadata preserved:",
        bool(restored.scheme_nodes["scope"].userdata),
    )

    cases = [
        # Description, apply objection, grant access, supply other-day data, grant causation, expected.
        ("As argued, before checks", False, True, False, True, ["inclusion", "usage"]),
        ("Challenge the Sunday inference", objection, True, False, True, ["inclusion"]),
        ("Also withhold the access claim", objection, False, False, True, []),
        (
            "Supply steady other days only",
            objection,
            False,
            additional_support,
            False,
            [],
        ),
        (
            "Also grant the causal link",
            objection,
            False,
            additional_support,
            True,
            ["usage"],
        ),
    ]
    print("\nSurviving reasons to keep Sunday hours, conditional on the policy warrants")
    for label, audit, access, total, cause, expected in cases:
        paths = reasons(
            doc,
            objection=audit,
            access=access,
            independent_total=total,
            grant_cause=cause,
        )
        assert paths == expected, (label, paths)
        print(f"{label:34} {', '.join(paths) or 'none established'}")

    print("\nAfter the scope objection, minimal additional assumptions for support")
    groups = minimal_support(doc)
    assert sorted(groups, key=len) == [{"access"}, {"independent_total", "grant_cause"}]
    for group in sorted(groups, key=len):
        print("  " + " + ".join(sorted(group)))

    if args.compare:
        compare_carneades(doc)


if __name__ == "__main__":
    main()
