"""Compare explanations with outcomes on the authored and enlarged evidence spaces."""

from __future__ import annotations

import itertools
import re
from collections import Counter, defaultdict
from dataclasses import replace

from path_inputs import CHOICES, sites, switches

from holdsup._counterfactual import FidelityState, observed, reference_frame, trace
from holdsup.analysis import Analyzer
from holdsup.extraction import _measure, _structure
from holdsup.grounding import check_grounding


def correspondence(key, ref, draft):
    """For the 24 only. Pair roles independently of the names of edges in v1."""
    measured = _measure(key, "primary", ref, draft, [], {})
    ids = dict(measured.claims)
    assert ids[draft.thesis] == ref.thesis
    assert ref.claims.keys() <= set(ids.values())
    assert len(set(ids.values())) == len(ids)
    for g in (ref, draft):
        shapes = _structure(g, {i: i for i in g.claims})
        assert len(set(shapes.values())) == len(shapes)
    source = check_grounding(ref)
    seen = check_grounding(draft)
    for i, label in ids.items():
        if label in ref.claims and ref.claims[label].origin == "stated":
            left, right = source[label], seen[i]
            assert left.location == right.location == "unique"
            assert (left.start, left.end) == (right.start, right.end)
            assert ref.claims[label].speaker == draft.claims[i].speaker
            assert (
                ref.claims[label].quote == draft.claims[i].quote == draft.claims[i].proposition
            )
    used = {draft.thesis}
    for sid, s in draft.steps.items():
        used.update([s.conclusion, *s.inputs])
        links = {ids[c] for c in s.inputs}
        links.update(
            ids[site.link] for site in sites(draft) if site.kind == "R" and site.item == sid
        )
        [target] = [
            i
            for i, t in ref.steps.items()
            if (t.conclusion, t.scheme, t.force, set(t.inputs))
            == (ids[s.conclusion], s.scheme, s.force, links)
        ]
        ids[sid] = target
    assert {ids[i] for i in draft.steps} == ref.steps.keys()
    for i, o in draft.objections.items():
        used.update([o.by, o.target])
        [target] = [
            j
            for j, t in ref.objections.items()
            if (t.by, t.target) == (ids[o.by], ids[o.target])
        ]
        ids[i] = target
    assert {ids[i] for i in draft.objections} == ref.objections.keys()
    assert len(ids) == len(set(ids.values()))
    extra = sorted(i for i in draft.claims if ids[i] not in ref.claims)
    assert not used.intersection(extra)
    return ids, measured, extra


def states(keys):
    for values in itertools.product(range(3), repeat=len(keys)):
        yield FidelityState(
            grants=[i for i, v in zip(keys, values, strict=True) if v == 1],
            contradicts=[i for i, v in zip(keys, values, strict=True) if v == 2],
        )


def engine_frame(g, st):
    evidence = [
        {"claim": i, "stance": "contradicts", "source": "Hypothetical reversal"}
        for i in st.contradicts
    ]
    engine = Analyzer(g, {"evidence": evidence})
    offered = set(st.grants) | set(g.steps)
    assert offered <= engine._eligible
    frame = observed(engine.evaluate(assume=offered, explore=False))
    return replace(frame, supports={k: sorted(v) for k, v in frame.supports.items()})


def local_diffs(before, after):
    return {
        "states": 1,
        "verdict": before.verdict != after.verdict,
        "labels": before.labels != after.labels,
        "basis": before.bases != after.bases,
        "supports": before.supports != after.supports,
        "any": before != after,
    }


def referent_diffs(ref, labels, rev, expected, draft):
    fields = {"verdict": expected.verdict != draft.verdict}
    for name, group in (
        ("claims", ref.claims),
        ("steps", ref.steps),
        ("attacks", ref.objections),
    ):
        fields[name] = any(expected.labels[x] != draft.labels[rev[x]] for x in group)
    fields["supports"] = any(
        set(expected.supports[x]) != {labels[i] for i in draft.supports[rev[x]]}
        for x in ref.claims
    )
    fields["basis"] = expected.bases != {labels[x] for x in draft.bases}
    fields["denied"] = expected.denied != {labels[x] for x in draft.denied}
    fields["any"] = any(fields.values())
    return fields


def enumerate_batch(batch):
    stats = defaultdict(Counter)
    frames = defaultdict(Counter)
    witnesses = {}
    per_case = {}
    for key, g in batch.graphs.items():
        case = batch.suite.cases[key]
        report = batch.baseline.cases[key]
        ref = case.reference
        names, measure, _ = correspondence(key, ref, g)
        rev = {j: i for i, j in names.items()}
        edits = sorted(
            {site.kind for site in sites(g) if site.current != CHOICES[site.kind][0]}
        )
        changes = {op: switches(g, op) for op in edits}
        rules = {s.link for s in sites(g) if s.kind == "R"}
        attackers = {o.by for o in g.objections.values() if o.via}
        wanted = {st.key: label for label, st in case.states.items()}
        raw = {}
        local = defaultdict(Counter)
        best = {}
        for st in states(sorted(ref.claims.keys() - {ref.thesis})):
            given = FidelityState(
                grants=[rev[x] for x in st.grants], contradicts=[rev[x] for x in st.contradicts]
            )
            state = wanted.get(st.key)
            expected = reference_frame(ref, st)
            draft = reference_frame(g, given)
            delta = referent_diffs(ref, names, rev, expected, draft)
            local["all_reference"].update(states=1, **delta)
            if state:
                assert engine_frame(ref, st) == replace(
                    expected, supports={i: sorted(v) for i, v in expected.supports.items()}
                )
                assert engine_frame(g, given) == replace(
                    draft, supports={i: sorted(v) for i, v in draft.supports.items()}
                )
                left = report.expected[state]
                right = report.observed[state]
                assert left == trace(ref, expected, {i: i for i in rev})
                assert right == trace(g, draft, measure.claims | measure.steps)
                delta["path"] = left.reasons != right.reasons
                delta["matches_without_via"] = (
                    sorted(re.sub(r" via [^ ]+ ->", " ->", r) for r in right.reasons)
                    == left.reasons
                )
                raw[state] = delta
                local["given_reference"].update(states=1, **delta)
            offered = set(given.grants)
            for op, other in changes.items():
                candidate = reference_frame(other, given)
                diff = local_diffs(draft, candidate)
                if op == "L":
                    assert not (diff["labels"] or diff["verdict"] or diff["supports"])
                if (
                    op == "B"
                    or (op == "V" and not offered & attackers)
                    or (op == "R" and rules <= offered)
                ):
                    assert not diff["any"]
                local["all_" + op].update(diff)
                if state:
                    local["given_" + op].update(diff)
                if diff["verdict"]:
                    rank = (
                        int(
                            (draft.verdict == "conditional")
                            == (candidate.verdict == "conditional")
                        ),
                        len(st.grants) + len(st.contradicts),
                        len(st.contradicts),
                    )
                    if op not in best or rank < best[op]:
                        best[op] = rank
                        witnesses.setdefault(key, {})[op] = {
                            "grants": st.grants,
                            "contradicts": st.contradicts,
                            "draft": draft.verdict,
                            "edit": candidate.verdict,
                        }
        assert set(raw) == case.states.keys()
        for t in report.trials.values():
            pair = raw[t.before], raw[t.after]
            union = {f: any(x[f] for x in pair) for f in pair[0] if f != "matches_without_via"}
            assert t.verdicts == (not union["verdict"]) and t.paths == (not union["path"])
            group = (
                "verdict_miss"
                if not t.verdicts
                else "path_miss"
                if not t.paths
                else "path_match"
            )
            frames[group].update(
                pairs=1,
                via_only_text=not t.paths and all(x["matches_without_via"] for x in pair),
                **union,
            )
        for name, count in local.items():
            stats[name].update(count)
        per_case[key] = local
    return {"totals": stats, "pairs": frames, "witnesses": witnesses, "cases": per_case}
