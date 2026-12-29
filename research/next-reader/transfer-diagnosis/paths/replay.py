"""Paired structural errors and offline interventions on archived readings, scored by v1."""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path

from holdsup import Argument, score_fidelity
from holdsup.extraction import _measure

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from attacks.archive import raw_trials  # noqa: E402
from reader_study import BASE, combine, dump, graph_runs, read, summarize  # noqa: E402


def project(g):
    """Move an answered bias objection off a conjectured sample condition."""
    for key, c in list(g.claims.items()):
        if c.origin != "reconstructed" or "representative" not in c.proposition.lower().split():
            continue
        users = [i for i, s in g.steps.items() if key in s.inputs]
        attacks = [o for o in g.objections.values() if o.target == key]
        if len(users) != 1 or key not in g.steps[users[0]].backing or len(attacks) != 1:
            continue
        if key == g.thesis or any(s.conclusion == key for s in g.steps.values()):
            continue
        if any(o.by == key for o in g.objections.values()):
            continue
        attack = attacks[0]
        if not any(o.target == attack.by for o in g.objections.values()):
            continue
        attack.kind, attack.target = "undercut", users[0]
        g.steps[users[0]].backing.remove(key)
        del g.claims[key]


def propose(graph, policy):
    """Only use the archived argument. Alter no saved answer or reference."""
    if graph is None:
        return None
    g = graph.model_copy(deep=True)
    if "sample" in policy:
        project(g)
    derived = {s.conclusion for s in g.steps.values()}
    for o in g.objections.values():
        if "no_via" in policy:
            o.via = None
        if o.kind != "undermine":
            continue
        disputed = [z for z in graph.objections.values() if z.by == o.target]
        if (
            "all" in policy
            or ("reply" in policy and disputed)
            or (
                "narrow" in policy
                and any(
                    z.kind == "undercut" or (z.kind == "rebut" and z.target in derived)
                    for z in disputed
                )
            )
            or (
                "derived" in policy
                and any(z.kind == "rebut" and z.target in derived for z in disputed)
            )
        ):
            o.kind = "rebut"
    return Argument.model_validate(g.model_dump())


def archived():
    for t in raw_trials():
        yield "roles", t.label.split("-")[-1], t.suite, t.run, t.graphs
    for path in ["focused", "transfer/roles", "transfer/focused"]:
        for group, suite, n, readings, _ in graph_runs(BASE / path):
            yield path.split("/")[-1], group, suite, n, readings["M"]


def trials(report):
    return {(k, p): t for k, case in report.cases.items() for p, t in case.trials.items()}


def transitions(original, changed):
    s = summarize(changed)
    left, right = trials(original), trials(changed)
    assert left.keys() == right.keys()
    for field in ("paths", "verdicts", "passed"):
        delta = [getattr(right[k], field) - getattr(left[k], field) for k in left]
        s[field + "_gains"] = delta.count(1)
        s[field + "_losses"] = delta.count(-1)
    return s


def classify(ref, graph, case):
    """Classify structural discrepancies independently of which pairs went wrong."""
    if graph is None or not case.reading:
        return "missing", {}
    errors = [e for e in case.reading.errors if e.category == "structure"]
    mapped = _measure("align", "primary", ref, graph, [], {})
    names = mapped.claims | mapped.steps
    old = Counter((o.by, o.kind, o.target, o.via) for o in ref.objections.values())
    new = Counter(
        (names[o.by], o.kind, names[o.target], names.get(o.via))
        for o in graph.objections.values()
    )
    diff = {
        "missed": list((old - new).elements()),
        "extra": list((new - old).elements()),
        "steps": [e.item for e in errors if e.kind in ("grouping", "extra_step")],
    }
    by = {o.by for o in ref.objections.values()}

    def supports(g, ids):
        return Counter(
            (
                ids[s.conclusion],
                tuple(sorted(ids[k] for k in s.premises)),
                tuple(sorted(ids[k] for k in s.backing)),
            )
            for s in g.steps.values()
            if ids[s.conclusion] in by
        )

    attack_support = supports(ref, {k: k for k in ref.claims}) != supports(graph, names)
    if attack_support:
        return "attacker_support", diff
    if propose(graph, {"sample"}) != graph:
        return "sample_backing_and_target", diff
    if diff["steps"]:
        return "other_steps_and_attacks" if old != new else "other_steps", diff
    if old == new:
        return "other", diff
    if Counter((b, t, v) for b, _, t, v in old.elements()) == Counter(
        (b, t, v) for b, _, t, v in new.elements()
    ):
        return "kind_only", diff
    if Counter((b, k, t) for b, k, t, _ in old.elements()) == Counter(
        (b, k, t) for b, k, t, _ in new.elements()
    ):
        return "via_only", diff
    return "other_attacks", diff


def main():
    diagnostic = read(BASE / "diagnostics.json")
    reports = {}
    scores = defaultdict(lambda: defaultdict(list))
    discrepancies = defaultdict(dict)
    links = defaultdict(Counter)
    for profile, group, suite, n, graphs in archived():
        original = score_fidelity(suite, {"predictions": graphs})
        assert original.protocol == "counterfactual_fidelity_v1"
        arm = "candidate" if profile == "focused" else "baseline"
        saved = diagnostic[arm][group]["runs"][n - 1]
        assert original.prediction_revision == saved["revision"]
        reports[profile, group, n] = trials(original)
        scores[group][profile].append(summarize(original))
        for key, case in original.cases.items():
            g, ref = graphs[key], suite.cases[key].reference
            assert sum(t.paths for t in case.trials.values()) == saved["passages"][key]["paths"]
            if group != "transfer":
                continue
            for side, graph in [
                (profile, g),
                ("reference", ref) if profile == "focused" else ("", None),
            ]:
                if not graph:
                    continue
                by = {o.by for o in graph.objections.values()}
                links[side].update(
                    objections=len(graph.objections),
                    via=sum(o.via is not None for o in graph.objections.values()),
                    support_steps=sum(s.conclusion in by for s in graph.steps.values()),
                )
                links[side].update(o.kind for o in graph.objections.values())
            kind, diff = classify(ref, g, case)
            failed = [p for p, t in case.trials.items() if not t.paths]
            if failed or diff.get("missed") or diff.get("extra") or diff.get("steps"):
                discrepancies[profile][f"{key}/{n}"] = dict(
                    category=kind,
                    missed_paths=failed,
                    missed_verdicts=[p for p, t in case.trials.items() if not t.verdicts],
                    **diff,
                )
        if profile != "focused":
            continue
        for policy in [
            "all",
            "reply",
            "derived",
            "narrow",
            "sample",
            "sample+derived",
            "sample+narrow",
            "no_via",
        ]:
            changed = {k: propose(g, set(policy.split("+"))) for k, g in graphs.items()}
            different = sum(changed[k] != graph for k, graph in graphs.items())
            alt = score_fidelity(suite, {"predictions": changed}) if different else original
            assert alt.summary.invalid == original.summary.invalid
            row = transitions(original, alt)
            row["edited_graphs"] = different
            scores[group][policy].append(row)
    totals = {
        group: {profile: combine(runs) for profile, runs in data.items()}
        for group, data in scores.items()
    }
    for group, rows in totals.items():
        for title, r in rows.items():
            print(
                group,
                title,
                *(f"{r[k]:.2%}" for k in ("macro_path", "macro", "macro_verdict")),
                *(r.get(k, "") for k in ("paths_gains", "paths_losses", "false_accepts")),
            )
    paired = defaultdict(lambda: defaultdict(Counter))
    for profile, readings in discrepancies.items():
        other = "roles" if profile == "focused" else "focused"
        for loc, row in readings.items():
            key, n = loc.split("/")
            left, right = (reports[p, "transfer", int(n)] for p in (profile, other))
            failed = row["missed_paths"]
            delta = [p for p in failed if right[key, p].paths]
            row["other_reader_got"] = delta
            paired[profile][row["category"]].update(
                graphs=1,
                graphs_missing_paths=int(bool(failed)),
                missed_paths=len(failed),
                missed_verdicts=len(row["missed_verdicts"]),
                other_reader_got=len(delta),
                both_readers_missed=len(failed) - len(delta),
                matched_verdict=sum(left[key, p].verdicts for p in failed),
            )
        assert sum(row["missed_paths"] for row in paired[profile].values()) == (
            totals["transfer"][profile]["probes"] - totals["transfer"][profile]["paths"]
        )
        print(profile, dict(paired[profile]))
    return dict(
        scores=totals, transfer_counts=links, transfer_errors=paired, readings=discrepancies
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    path = HERE / "results.json"
    result = main()
    if parser.parse_args().check:
        if dump(result) != path.read_text():
            raise SystemExit("replay differs")
    else:
        path.write_text(dump(result))
