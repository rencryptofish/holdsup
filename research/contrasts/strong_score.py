"""Replay the sealed whole-graph choices against the 168-passage v1 study."""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from prepare import HERE, WORK, read, save
from strong import BASE, SCOPES, name

from holdsup import score_fidelity
from holdsup.fidelity_audit import _audit_one, negative_counts

# strong imports the same historical study adapter used to prepare the packets.
import route_rules as prior  # isort: skip

READERS = (BASE, "grounded", "roles")
POLICIES = ("review", *SCOPES)
MODES = (*READERS, "match", *POLICIES, "oracle_if_question", "oracle")


def assess(suite, graphs, control):
    """Use the unmodified v1 intervention score and its whole-source audit."""
    report = score_fidelity(
        suite, {"predictions": {k: g for k, g in graphs.items() if g is not None}}
    )
    if (report.suite_revision, report.prediction_revision) != control:
        raise ValueError("the benchmark or one of the candidate graphs changed")
    rows = prior.measure(report)
    for k, case in report.cases.items():
        arg = graphs[k] if case.status == "scored" else None
        audit = _audit_one(k, suite.cases[k].reference, arg, report)
        rows[k].update(
            valid=int(case.status == "scored"),
            expected_claims=audit.expected_claims,
            matched_claims=audit.matched_claims,
            expected_objections=audit.expected_objections,
            matched_objections=audit.matched_objections,
            unassessed=sum(t.unassessed for t in case.trials.values()),
            wrong_path=sum(t.verdicts and not t.paths for t in case.trials.values()),
            # The historical "negatives" count includes only answered endpoints.
            negative_endpoints=sum(
                case.expected[endpoint].verdict != "conditional"
                for t in case.trials.values()
                for endpoint in (t.before, t.after)
            ),
        )
    assert negative_counts(report) == tuple(
        sum(row[k] for row in rows.values())
        for k in ("negative_endpoints", "negatives", "false_accepts")
    )
    return rows


def draw(group, suite, n, methods, control, choices):
    """Only retrospective upper bounds may inspect scores when choosing a graph."""
    _, flags = prior.selections(methods)
    if flags != control["switches"]:
        raise ValueError("the historical quoted-rule policy changed")
    scores = {
        r: assess(suite, methods[r], (control["suite"], control["revisions"][r]))
        for r in READERS
    }
    rows = {mode: {} for mode in MODES}
    for k in sorted(methods[BASE]):
        ticket = f"{name(group, k)}_{n}"
        vote = choices.pop(ticket)
        selected = {r: r for r in READERS}
        selected["match"] = "grounded" if k in flags["match"] else BASE
        for mode in POLICIES:
            reader = selected[mode] = vote[mode]
            if reader not in READERS or reader not in (BASE, vote["review"]):
                raise ValueError(f"{ticket} has an invalid choice for {mode}")
            if reader != BASE and (
                vote["status"] != "selected" or any(methods[r][k] is None for r in READERS)
            ):
                raise ValueError(f"{ticket} switches without a complete reviewed panel")
        # All candidates for a passage face the same probes. Resolve tied
        # counts in the fixed order checked, dependencies, roles.
        selected["oracle"] = max(READERS, key=lambda r: scores[r][k]["passed"])
        selected["oracle_if_question"] = (
            BASE
            if vote["status"] in ("no_questions", "missing_candidate")
            else selected["oracle"]
        )
        for mode, reader in selected.items():
            rows[mode][k] = {
                **scores[reader][k],
                "changed": int(reader != BASE),
                "different_graphs": int(methods[reader][k] != methods[BASE][k]),
            }
    return rows


def summarize(group, draws, reference=None):
    """Resample whole passages after averaging the three paired differences."""
    table = {}
    for mode in MODES:
        runs = [{"passages": d[mode]} for d in draws]
        assert len(runs) == 3
        rows = [row for run in runs for row in run["passages"].values()]
        summary = prior.aggregate(rows)
        summary.update(
            passages=len(rows) // 3,
            draws=len(rows),
            passages_changed=sum(
                any(d[mode][k]["changed"] for d in draws) for k in draws[0][mode]
            ),
            answered_negatives=summary["negatives"],
            negative_coverage=summary["negatives"] / summary["negative_endpoints"],
            decisive_recall=summary["decisive_correct"] / summary["decisive"],
            macro_claim_coverage=mean(r["matched_claims"] / r["expected_claims"] for r in rows),
            macro_source_coverage=mean(
                (r["matched_claims"] + r["matched_objections"])
                / (r["expected_claims"] + r["expected_objections"])
                for r in rows
            ),
        )
        result = table[mode] = {"summary": summary, "runs": runs}
        if mode != BASE:
            result["paired"] = {}
            for metric in prior.METRICS:
                comparison = prior.comparison(
                    {group: table[BASE]}, {group: result}, group, metric
                )
                delta = summary["macro_" + metric] - table[BASE]["summary"]["macro_" + metric]
                assert abs(comparison["mean"] - delta) < 1e-12
                # Keep the paired intervals and win/tie/loss counts. Avoid
                # repeating every source ID and every delta in each summary.
                comparison.pop("deltas")
                result["paired"][metric] = comparison
        if reference and mode in (*READERS, "match"):
            expected = reference[mode]["summary"]
            if any(summary[k] != value for k, value in expected.items()):
                raise ValueError(f"historical outcomes changed for {group}/{mode}")
    for entry in table.values():
        entry.pop("runs")
    return table


def evaluate(sealed):
    prior.verify_inputs()
    reference = read(prior.HERE / "results.json")
    choices = dict(sealed["cases"])
    statuses = Counter(row["status"] for row in choices.values())
    studies = defaultdict(list)
    for group, suite, n, methods in prior.batches():
        assert n == len(studies[group]) + 1
        control = reference["selection"][group][n - 1]
        studies[group].append(draw(group, suite, n, methods, control, choices))
    if choices or sum(statuses.values()) != 504:
        raise ValueError("expected three decisions per passage for all 168 passages")
    pooled = [
        {
            mode: {
                f"{group}-{k}": row
                for group, batches in studies.items()
                for k, row in batches[i][mode].items()
            }
            for mode in MODES
        }
        for i in range(3)
    ]
    table = {
        group: summarize(group, draws, reference["table"][group])
        for group, draws in [("all", pooled), *studies.items()]
    }
    # validation/design.md assigns the first three seven-passage groups to
    # separate annotators. This diagnostic overlaps validation and the pool.
    separate = [
        {
            mode: {k: row for k, row in cases.items() if k.startswith(("v1_", "v2_", "v3_"))}
            for mode, cases in batch.items()
        }
        for batch in studies["validation"]
    ]
    assert all(len(row[BASE]) == 21 for row in separate)
    table["validation_separate"] = summarize("validation_separate", separate)
    return {"totals": sealed["totals"], "statuses": dict(statuses), "table": table}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=WORK)
    folder = parser.parse_args().work / "strong"
    path = HERE / "strong.choices.json"
    choices = read(folder / "choices.json")
    if choices != read(path):
        raise ValueError("the current review differs from the sealed choices")
    results = evaluate(choices)
    results["choices_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    results["plan_sha256"] = hashlib.sha256((HERE / "strong-plan.md").read_bytes()).hexdigest()
    save(folder / "scores.json", results)
    for mode, stats in results["table"]["all"].items():
        s = stats["summary"]
        print(
            mode,
            *(f"{s['macro_' + m]:.2%}" for m in prior.METRICS),
            s["false_accepts"],
            s["decisive_correct"],
            s["unassessed"],
            s["changed"],
        )


if __name__ == "__main__":
    main()
