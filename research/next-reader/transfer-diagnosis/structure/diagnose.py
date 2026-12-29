"""Retrospective v1 support diagnostics. Read only archived graphs, write only here."""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path

from holdsup import Argument, score_fidelity
from holdsup.extraction import _measure, _structure
from holdsup.grounding import check_warrants

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from attacks.archive import raw_trials  # noqa: E402
from reader_study import BASE, combine, dump, graph_runs, read, summarize  # noqa: E402


def archives():
    for trial in raw_trials():
        yield "roles", trial.label.split("-")[-1], trial.suite, trial.run, trial.graphs
    for path in ("focused", "transfer/roles", "transfer/focused"):
        for group, suite, run, readings, _ in graph_runs(BASE / path):
            yield path.split("/")[-1], group, suite, run, readings["M"]


def inventory(graph):
    """Measure the support task itself before looking at any predictions."""
    dests = Counter(s.conclusion for s in graph.steps.values())
    implicit = {k for k, c in graph.claims.items() if c.origin == "reconstructed"}
    return Counter(
        graphs=1,
        claims=len(graph.claims),
        steps=len(graph.steps),
        implicit=len(implicit),
        implicit_premises=sum(
            len(implicit.intersection(s.premises)) for s in graph.steps.values()
        ),
        implicit_backing=sum(
            len(implicit.intersection(s.backing)) for s in graph.steps.values()
        ),
        stated_warrants=sum(bool(s.warrant_quote) for s in graph.steps.values()),
        linked_steps=sum(len(s.premises) > 1 for s in graph.steps.values()),
        parallel_conclusions=sum(n > 1 for n in dests.values()),
    )


def trim_labels(original):
    """Only strip a turn label when another claim names that speaker and both spans are unique."""
    graph = original.model_copy(deep=True)
    speakers = {c.speaker for c in graph.claims.values() if c.speaker}
    for sid, entry in check_warrants(graph).items():
        step = graph.steps[sid]
        q = step.warrant_quote
        if not q or step.warrant != q or step.warrant_selector or entry.location != "unique":
            continue
        label, _, content = q.partition(": ")
        if label not in speakers or not content:
            continue
        step.warrant = step.warrant_quote = content
        new = check_warrants(graph)[sid]
        if new.location != "unique" or new.source_speaker != label or new.end != entry.end:
            step.warrant = step.warrant_quote = q
    return Argument.model_validate(graph.model_dump())


def sites(graph):
    """Identify the role of each assumption by its single use and quoted neighbors."""
    for cid, c in graph.claims.items():
        if c.origin != "reconstructed" or cid == graph.thesis:
            continue
        if any(o.by == cid for o in graph.objections.values()):
            continue
        if any(s.conclusion == cid for s in graph.steps.values()):
            continue
        steps = [sid for sid, s in graph.steps.items() if cid in s.inputs]
        if len(steps) != 1:
            continue
        sid = steps[0]
        s = graph.steps[sid]
        leaves = tuple(sorted(graph.claims[i].quote for i in s.inputs if graph.claims[i].quote))
        if not leaves or not graph.claims[s.conclusion].quote:
            continue
        yield cid, sid, (cid in s.backing, leaves, graph.claims[s.conclusion].quote)


def explicit_steps(graph):
    """Identify single steps whose entire input and output consist of stated quotes."""
    for step in graph.steps.values():
        inputs = [graph.claims[cid] for cid in step.inputs]
        goal = graph.claims[step.conclusion]
        if goal.quote and all(c.origin == "stated" and c.quote for c in inputs):
            yield tuple(sorted(c.quote for c in inputs)), goal.quote


def reduce_assumptions(original, mode, site_counts, explicit_counts):
    """Ablations on *copies*. Redirect challenges to the single affected inference."""
    graph = original.model_copy(deep=True)
    for cid, sid, site in sites(original):
        obj = [o for o in graph.objections.values() if o.target == cid]
        if mode == "singleton" and site_counts[site] > 1:
            continue
        if mode == "two_explicit":
            peers = explicit_counts[site[1:]] - int(site[1:] in set(explicit_steps(original)))
            if peers < 2:
                continue
        if mode == "disputed_sample":
            if not site[0] or "representative" not in graph.claims[cid].proposition.casefold():
                continue
            if not any(o.target == a.by for o in graph.objections.values() for a in obj):
                continue
        step = graph.steps[sid]
        if step.premises == [cid]:
            continue
        for attack in obj:
            attack.kind, attack.target = "undercut", sid
        (step.backing if site[0] else step.premises).remove(cid)
        del graph.claims[cid]
    return Argument.model_validate(graph.model_dump())


def shape(graph, ids):
    return Counter(_structure(graph, ids).values())


def category(reference, graph, match):
    """Exclusive support differences on these transfer archives, independent of scores."""
    assert set(reference.claims) <= set(match.claims.values())
    assert match.claims[graph.thesis] == reference.thesis
    if any(c.origin == "reconstructed" for c in graph.claims.values()):
        assert not any(c.origin == "reconstructed" for c in reference.claims.values())
        return (
            "added_backing" if any(s.backing for s in graph.steps.values()) else "added_premise"
        )
    warrants = {s.warrant_quote for s in reference.steps.values() if s.warrant_quote}
    if any(graph.claims[i].quote in warrants for s in graph.steps.values() for i in s.inputs):
        return "warrant_as_premise"
    if trim_labels(graph) != graph:
        return "warrant_turn_label"
    if shape(reference, {i: i for i in reference.claims}) == shape(graph, match.claims):
        return None
    if len(graph.steps) > len(reference.steps):
        inputs = Counter(match.claims[i] for s in graph.steps.values() for i in s.inputs)
        target = Counter(i for s in reference.steps.values() for i in s.inputs)
        return "split_linked" if inputs == target else "extra_step"
    if len(graph.steps) < len(reference.steps):
        return "merged_routes"
    return "attachment"


def oracle(reference, original, match, kind):
    """Transfer-only diagnostic. Replace just the support pattern, retaining claims and attacks."""
    if kind.startswith("added_"):
        return reduce_assumptions(original, "all", {}, {})
    if kind == "warrant_turn_label":
        return trim_labels(original)
    graph = original.model_copy(deep=True)
    rev = {v: k for k, v in match.claims.items()}

    def destination(sid):
        # Only move a step-targeting objection when the intended destination is unique.
        if match.steps[sid] in reference.steps:
            return "support_" + match.steps[sid]
        conclusion = match.claims[original.steps[sid].conclusion]
        (target,) = [k for k, step in reference.steps.items() if step.conclusion == conclusion]
        return "support_" + target

    for obj in graph.objections.values():
        if obj.kind == "undercut":
            obj.target = destination(obj.target)
        if obj.via:
            obj.via = destination(obj.via)
    graph.steps = {}
    for sid, step in reference.steps.items():
        new = step.model_copy(deep=True)
        new.premises = [rev[i] for i in step.premises]
        new.backing = [rev[i] for i in step.backing]
        new.conclusion = rev[step.conclusion]
        graph.steps["support_" + sid] = new
    return Argument.model_validate(graph.model_dump())


def impact(before, after):
    out = {}
    for attr in ("passed", "paths", "verdicts"):
        pairs = [
            (getattr(t, attr), getattr(after.trials[i], attr)) for i, t in before.trials.items()
        ]
        out[attr + "_gained"] = pairs.count((False, True))
        out[attr + "_lost"] = pairs.count((True, False))
    return out


def diagnose():
    saved = read(BASE / "diagnostics.json")
    grouped = defaultdict(list)
    for arm, group, suite, run, graphs in archives():
        grouped[group, arm].append((run, suite, graphs))
    output = {}
    for (group, arm), batches in grouped.items():
        print(group, arm, flush=True)
        assert [n for n, _, _ in batches] == [1, 2, 3]
        frequency = defaultdict(Counter)
        explicit = defaultdict(Counter)
        for _, _, graphs in batches:
            for key, graph in graphs.items():
                frequency[key].update({site for _, _, site in sites(graph)})
                explicit[key].update(set(explicit_steps(graph)))
        rollup = defaultdict(list)
        changes = defaultdict(dict)
        kinds = defaultdict(Counter)
        errors = Counter()
        for n, suite, graphs in batches:
            assert all(graphs.values())
            baseline = score_fidelity(suite, {"predictions": graphs})
            tag = "baseline" if arm == "roles" else "candidate"
            assert baseline.prediction_revision == saved[tag][group]["runs"][n - 1]["revision"]
            rollup["archived"].append(summarize(baseline))
            modes = ("all", "singleton", "two_explicit", "disputed_sample")
            variants = {"turn_labels": {}, **{mode: {} for mode in modes}}
            labels = {}
            if group == "transfer":
                variants["oracle_support"] = {}
            for k, graph in graphs.items():
                ref = suite.cases[k].reference
                match = _measure(k, "primary", ref, graph, [], {})
                lost = set(ref.claims) - set(match.claims.values())
                errors.update(
                    missing_stated=sum(ref.claims[i].origin == "stated" for i in lost),
                    missing_implicit=sum(ref.claims[i].origin == "reconstructed" for i in lost),
                    extra_implicit=sum(
                        c.origin == "reconstructed" and match.claims[i].startswith("extra:")
                        for i, c in graph.claims.items()
                    ),
                )
                variants["turn_labels"][k] = trim_labels(graph)
                for mode in modes:
                    variants[mode][k] = reduce_assumptions(
                        graph, mode, frequency[k], explicit[k]
                    )
                if group != "transfer":
                    continue
                kind = category(ref, graph, match)
                if kind:
                    labels[k] = kind
                alt = oracle(ref, graph, match, kind) if kind else graph
                after = _measure(k, "primary", ref, alt, [], {})
                assert shape(ref, {i: i for i in ref.claims}) == shape(alt, after.claims)
                assert not any(e.kind == "warrant" for e in after.score.errors)
                variants["oracle_support"][k] = alt
            for mode in ("two_explicit", "disputed_sample"):
                variants[mode + "_and_labels"] = {
                    k: trim_labels(g) for k, g in variants[mode].items()
                }
            cache = [(graphs, baseline)]
            for name, proposed in variants.items():
                report = next((r for prev, r in cache if prev == proposed), None)
                if report is None:
                    report = score_fidelity(suite, {"predictions": proposed})
                    cache.append((proposed, report))
                rollup[name].append(summarize(report))
                for key, graph in proposed.items():
                    if graph == graphs[key]:
                        continue
                    delta = impact(baseline.cases[key], report.cases[key])
                    changes[name][f"{key}/{n}"] = delta
                    if name == "oracle_support":
                        category_id = labels[key]
                        delta["issue"] = category_id
                        kinds[category_id].update(graphs=1)
                        kinds[category_id].update(
                            {k: v for k, v in delta.items() if k != "issue"}
                        )
            assert (
                score_fidelity(suite, {"predictions": graphs}).prediction_revision
                == baseline.prediction_revision
            )
        count = Counter()
        for case in suite.select("held_out").values():
            count.update(inventory(case.reference))
        data = output.setdefault(group, {"reference": count})
        data[arm] = {"alignment": errors, "variants": {}, "oracle_by_issue": kinds}
        for mode, rows in rollup.items():
            totals = combine(rows)
            fields = [
                "macro",
                "macro_path",
                "macro_verdict",
                "false_accepts",
                "decisive_correct",
                "probes",
                "passed",
                "paths",
                "verdicts",
            ]
            summary = {k: totals[k] for k in fields}
            if mode != "archived":
                summary["changed"] = changes[mode]
            data[arm]["variants"][mode] = summary
            print(mode, len(changes[mode]), *(totals[k] for k in fields[3:]), flush=True)
        for k, v in kinds.items():
            print(k, dict(v), flush=True)
    return output


if __name__ == "__main__":
    (HERE / "results.json").write_text(dump(diagnose()))
