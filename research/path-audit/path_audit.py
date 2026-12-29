"""Reproduce the post-hoc path audit, keeping v1 and all earlier scores fixed."""

from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean

import contrast_scores
import panel
import raw_scores
from behavior import correspondence, enumerate_batch
from explorer import html
from invariance import check_identifiers
from path_inputs import (
    CHOICES,
    HERE,
    PANEL_GROUPS,
    TREATMENTS,
    digest,
    dump,
    inputs,
    read,
    sites,
    switches,
)

from holdsup import score_fidelity


def combinations_of_edits():
    return [
        "".join(row)
        for size in range(len(TREATMENTS) + 1)
        for row in combinations(TREATMENTS, size)
    ]


def trials(score):
    return {(k, i): t for k, r in score.cases.items() for i, t in r.trials.items()}


def metrics(score, baseline):
    summary = score.summary
    before = trials(baseline)
    after = trials(score)
    assert before.keys() == after.keys() and not (summary.invalid or summary.missing)

    def transition(field):
        pairs = [(getattr(before[i], field), getattr(row, field)) for i, row in after.items()]
        return [pairs.count((False, True)), pairs.count((True, False))]

    diff = [c.passed.count - baseline.cases[k].passed.count for k, c in score.cases.items()]
    return {
        "macro": summary.score,
        "macro_verdict": summary.verdict_score,
        "macro_path": mean(
            sum(x.paths for x in r.trials.values()) / r.passed.total
            for r in score.cases.values()
        ),
        "probes": summary.probes.total,
        "passes": summary.probes.count,
        "verdicts": summary.verdicts.count,
        "paths": summary.paths.count,
        "meaning": summary.source_fidelity.count,
        "right_verdict_wrong_path": summary.correct_verdict_wrong_path,
        "false_acceptances": summary.false_support.count,
        "negatives": summary.false_support.total,
        "decisive_correct": summary.decisive_recall.count,
        "decisive": summary.decisive_recall.total,
        "unassessed": summary.unassessed.count,
        "pass_gains_losses": transition("passed"),
        "verdict_gains_losses": transition("verdicts"),
        "path_gains_losses": transition("paths"),
        "passages_won_tied_lost": [
            sum(x > 0 for x in diff),
            diff.count(0),
            sum(x < 0 for x in diff),
        ],
    }


def matrix(batch):
    """Apply every uniform switch to every passage. Retain every combination."""
    seen = {}
    table = {}
    for active in combinations_of_edits():
        changed = {key: switches(graph, active) for key, graph in batch.graphs.items()}
        # Other suites lack some editable sites. Do not rerun identical v1 calls.
        token = tuple((key, g.model_dump_json()) for key, g in changed.items())
        if token not in seen:
            seen[token] = batch.score(changed) if active else batch.baseline
        table[active] = seen[token]
    return table


def attribute(batch, table):
    """Compute the inclusion-minimal sets for both exact traces, no sequential allocation."""
    buckets = defaultdict(Counter)
    cases = {}
    counts = Counter()
    rates = defaultdict(float)
    raw = trials(batch.baseline)
    paths = {
        name: {i for i, t in trials(rep).items() if t.paths and t.verdicts}
        for name, rep in table.items()
    }
    for (key, i), trial in raw.items():
        working = [ops for ops, matched in paths.items() if (key, i) in matched]
        minima = [ops for ops in working if not any(set(alt) < set(ops) for alt in working)]
        [needed] = minima
        assert all(
            ((key, i) in matched) == (set(needed) <= set(ops)) for ops, matched in paths.items()
        )
        outcome = (
            "pass"
            if trial.passed
            else "verdict"
            if not trial.verdicts
            else "path"
            if not trial.paths
            else "meaning"
        )
        counts[outcome] += 1
        rates[outcome] += 1 / (len(batch.graphs) * batch.baseline.cases[key].passed.total)
        if needed:
            buckets[needed][outcome] += 1
            buckets[needed]["meaning_also"] += not trial.meaning
        cases.setdefault(key, {})[i] = {
            "needs": needed,
            "outcome": outcome,
            "meaning_issues": trial.meaning_issues,
        }
    return {"counts": counts, "macro_share": rates, "joint": buckets, "cases": cases}


def inventories(batch):
    counts = Counter()
    for key, graph in batch.graphs.items():
        ref = batch.suite.cases[key].reference
        ids, measure, extra = correspondence(key, ref, graph)
        counts.update(
            theses=1,
            reference_claims=len(ref.claims),
            predicted_claims=len(graph.claims),
            unused_extra_claims=len(extra),
            exact_claims=sum(
                graph.claims[i] == ref.claims[ids[i]] for i in graph.claims if i not in extra
            ),
            anchored=sum(c.origin == "stated" for c in ref.claims.values()),
            paired_steps=len(graph.steps),
            strict_steps=sum(x in ref.steps for x in measure.steps.values()),
            paired_objections=len(graph.objections),
            strict_objections=len(graph.objections)
            - sum(e.kind == "missed_objection" for e in measure.score.errors),
        )
        edits = Counter(s.kind for s in sites(graph) if s.current != CHOICES[s.kind][0])
        counts.update({"uses_" + op: n for op, n in edits.items()})
        counts.update({"cases_" + op: 1 for op in edits})
        for obj in graph.objections.values():
            if obj.via:
                assert all(
                    ids[obj.by] not in state.grants
                    for state in batch.suite.cases[key].states.values()
                )
    return counts


def check_table(batch):
    """Check the separate qualitative coding against strict trial outcomes and paired IDs."""
    with (HERE / "cases.csv").open(newline="") as src:
        records = list(csv.DictReader(src))
    assert sorted(row["case_id"] for row in records) == sorted(batch.graphs)
    for row in records:
        k = row["case_id"]
        case = batch.suite.cases[k]
        obs = batch.baseline.cases[k]
        ids, _, extra = correspondence(k, case.reference, batch.graphs[k])
        assert row["genre"] == case.genre and row["topic"] == case.topic
        assert set(row["extra_claims"].split()) == set(extra)
        for key in ("claim_pairs", "step_pairs", "objection_pairs"):
            for item in row[key].split():
                src_id, ref_id = item.split("=")
                assert ids[src_id] == ref_id
        for field, attr in (
            ("both_paths", "paths"),
            ("both_verdicts", "verdicts"),
            ("meaning", "meaning"),
            ("passed", "passed"),
        ):
            assert int(row[field]) == sum(getattr(t, attr) for t in obs.trials.values())
        assert set(row["wrong_states"].split()) == {
            s for s, t in obs.expected.items() if t.verdict != obs.observed[s].verdict
        }
        assert set(row["wrong_verdict_probes"].split()) == {
            s for s, t in obs.trials.items() if not t.verdicts
        }
    return {row["case_id"]: row for row in records}


def run():
    batches = inputs()
    natural = batches["natural"]
    check_table(natural)
    votes = panel.judgments(batches, read(HERE / "panel-answers.json"))
    result = {
        "suites": {},
        "panel_roles": panel.summarize(batches, votes),
        "inventory": inventories(natural),
    }
    details = {}
    for key, batch in batches.items():
        assert (
            score_fidelity(batch.suite, split=batch.split, baseline="reference").summary.score
            == 1
        )
        base = batch.baseline
        table = matrix(batch)
        row = result["suites"][key] = {
            "suite_revision": base.suite_revision,
            "prediction_revision": base.prediction_revision,
            "passages": len(batch.graphs),
            "matrix": {ops or "original": metrics(rep, base) for ops, rep in table.items()},
        }
        if key == "natural":
            result["attribution"] = attribute(batch, table)
            details.update(table)
            result["controls"] = {
                control: metrics(
                    batch.score(
                        {k: switches(g, "R", control) for k, g in batch.graphs.items()}
                    ),
                    base,
                )
                for control in ("drop", "retain")
            }
        if key in PANEL_GROUPS:
            row["panel"] = {}
            for name, changed in panel.alternatives(batches, votes, key):
                rep = batch.score(changed)
                row["panel"][name] = metrics(rep, base)
                if key == "natural" and name == "majority":
                    details[name] = rep
    result["behavior"] = enumerate_batch(natural)
    result["ids"] = check_identifiers(natural)
    result["checksums"] = {
        name: digest((HERE / name).read_bytes())
        for name in ("cases.csv", "panel-answers.json", "panel.txt", "panel-plan.md")
    }
    return result, natural, details


def save(name, body, check):
    dst = HERE / name
    if check:
        if dst.read_text() != body:
            raise ValueError(f"Report drift for {name}")
    else:
        dst.write_text(body)
    print(name, digest(body.encode())[:16])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="verify saved files without overwriting"
    )
    opts = parser.parse_args()
    results, group, details = run()
    matched = contrast_scores.evaluate()
    reread = raw_scores.evaluate()
    save("results.json", dump(results), opts.check)
    save("contrasts/results.json", dump(matched), opts.check)
    save("replay/results.json", dump(reread), opts.check)
    save(
        "report.html",
        html(results, group, details, check_table(group), matched, reread),
        opts.check,
    )
