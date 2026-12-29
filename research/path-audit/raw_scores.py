"""Run the preregistered exploratory reread without selecting a winning draw."""

from __future__ import annotations

import argparse
import random
from collections import Counter, defaultdict
from math import fsum
from pathlib import Path
from statistics import mean

from behavior import correspondence
from path_inputs import digest, dump, inputs, read, sites, switches
from raw_study import ARMS, DEST, SEEDS, collections, unpack

from holdsup import FidelitySubmission, extract_passage, score_fidelity
from holdsup.extraction import _measure
from holdsup.fidelity_audit import negative_counts


def summarize(score):
    s = score.summary
    all_negative, answered, false = negative_counts(score)
    return {
        "macro": s.score,
        "macro_verdict": s.verdict_score,
        "macro_path": mean(
            sum(t.paths for t in row.trials.values()) / row.passed.total
            for row in score.cases.values()
        ),
        "probes": s.probes.total,
        "passed": s.probes.count,
        "verdicts": s.verdicts.count,
        "paths": s.paths.count,
        "meaning": s.source_fidelity.count,
        "unassessed": s.unassessed.count,
        "decisive_correct": s.decisive_recall.count,
        "decisive": s.decisive_recall.total,
        "false_accepts": false,
        "negatives": all_negative,
        "answered": answered,
        "right_verdict_wrong_path": s.correct_verdict_wrong_path,
    }


def roles(key, graph, anchors):
    """Count original local relationships in the re-read. Never used to select a graph."""
    ref = anchors.suite.cases[key].reference
    original = anchors.graphs[key]
    names = correspondence(key, ref, original)[0]
    counts = Counter()
    if graph is not None:
        m = _measure(key, "primary", ref, graph, [], {})
        links = m.claims | m.steps
    for site in sites(original):
        if graph is None:
            counts[site.kind + "_invalid"] += 1
        elif site.kind in "RB":
            rule = names[site.link]
            goal = names[original.steps[site.item].conclusion]
            candidates = [s for s in graph.steps.values() if links[s.conclusion] == goal]
            linked = any(rule in {links[i] for i in s.inputs} for s in candidates)
            quoted = any(
                ref.claims[rule].quote and s.warrant_quote == ref.claims[rule].quote
                for s in candidates
            )
            label = (
                ("both" if linked else "warrant")
                if quoted
                else ("input" if linked else "other")
            )
            counts[site.kind + "_" + label] += 1
        else:
            obj = original.objections[site.item]
            matches = [
                o
                for o in graph.objections.values()
                if (links[o.by], links[o.target]) == (names[obj.by], names[obj.target])
            ]
            label = "unpaired"
            if len(matches) == 1:
                chosen = matches[0]
                label = chosen.kind if site.kind == "L" else ("gated" if chosen.via else "open")
            counts[site.kind + "_" + label] += 1
    return counts


def combine(runs):
    return {
        key: (mean if key.startswith("macro") else sum)(row[key] for row in runs)
        for key in runs[0]
    }


def paired(records, order):
    # Each passage contributes once after averaging its three within-run differences.
    differences = {
        k: mean((rows["roles"][k] - rows["stock"][k]) / rows["count"][k] for rows in records)
        for k in order
    }
    rng = random.Random(1789)
    values = list(differences.values())
    draws = sorted(fsum(rng.choices(values, k=len(values))) / len(values) for _ in range(10000))
    return {
        "deltas": differences,
        "mean": mean(values),
        "passage_resampling": [draws[249], draws[9749]],
        "won_tied_lost": [
            sum(x > 0 for x in values),
            values.count(0),
            sum(x < 0 for x in values),
        ],
    }


def materialize(graph, ops):
    """Widen R to quoted rules without a separate claim. This diagnostic can add nodes."""
    from holdsup import Argument, Claim
    from holdsup.grounding import check_warrants

    result = switches(graph, ops)
    if "A" not in ops:
        return result
    for sid, w in check_warrants(result).items():
        step = result.steps[sid]
        if (
            w.location != "unique"
            or step.warrant_quote != step.warrant
            or not step.warrant_quote
        ):
            continue
        if any(c.quote == step.warrant_quote for c in result.claims.values()):
            continue
        key = "added_rule_" + sid
        if key in result.claims.keys() | result.steps.keys() | result.objections.keys():
            raise ValueError("Duplicate ID for new claim")
        result.claims[key] = Claim(
            quote=step.warrant_quote,
            proposition=step.warrant_quote,
            speaker=w.source_speaker,
            selector=step.warrant_selector,
        )
        step.premises.append(key)
        step.warrant_origin = "reconstructed"
        step.warrant = step.warrant_quote = step.warrant_selector = None
    return Argument.model_validate(result)


def residual(suite, graphs, original, remaining):
    """After scores were unsealed, recheck surviving disagreements on the revised drafts."""

    def all_trials(result):
        return {(k, i): t for k, c in result.cases.items() for i, t in c.trials.items()}

    base = all_trials(original)
    rows = {}
    for op in ("L", "R", "RVLB", "RA", "RAL"):
        new = {key: materialize(g, op) if g else None for key, g in graphs.items()}
        score = score_fidelity(suite, {"predictions": new})
        alt = all_trials(score)
        stats = Counter()
        for i, t in base.items():
            other = alt[i]
            stats.update(
                wrong_verdict=not t.verdicts,
                right_verdict_missed_path=t.verdicts and not t.paths,
                only_meaning=t.verdicts and t.paths and not t.meaning,
                passed=t.passed,
                recovered_right_verdict_missed_path=t.verdicts
                and not t.paths
                and other.paths
                and other.verdicts,
                new_path_miss=t.paths and not other.paths,
                repaired_verdict=not t.verdicts and other.verdicts,
                lost_verdict=t.verdicts and not other.verdicts,
                recovered_pass=not t.passed and other.passed,
                lost_pass=t.passed and not other.passed,
            )
        stats["added_claims"] = sum(
            len(new[k].claims) - len(g.claims) for k, g in graphs.items() if g
        )
        if op == "RAL":
            for k, row in score.cases.items():
                failed = [t for t in row.trials.values() if not (t.verdicts and t.paths)]
                if failed:
                    remaining[k] = {
                        "pairs": len(failed),
                        "wrong_verdict": sum(not t.verdicts for t in failed),
                        "differences": [
                            [e.kind, e.item]
                            for e in row.reading.errors
                            if e.category == "structure" and e.kind != "extra_claim"
                        ]
                        if row.reading
                        else [],
                    }
        rows[op] = dict(stats)
    return rows


def evaluate(*, archive=DEST, export=None):
    suites = collections()
    archived = inputs()["natural"]
    drafts = unpack(suites, "D", read(archive / "drafts.json"))
    reviews = unpack(suites, "M", read(archive / "reviews.json"), drafts)
    result = {}
    for group, suite in suites.items():
        runs = []
        source = suite.passages("held_out")
        assert len({suite.cases[k].topic for k in source}) == len(source)
        per_stage = defaultdict(list)
        for n in range(1, len(SEEDS) + 1):
            summary = {}
            for arm in ARMS:
                cols = {"D": {}, "M": {}}
                edits = Counter()
                fields = Counter()
                for k, text in source.items():
                    address = (n, arm, (group, k))
                    raw = drafts[address]
                    if raw is None:
                        edits["missing_draft"] += 1
                        graph = final = None
                    else:
                        review = reviews.get(address)
                        responses = {"D": raw}
                        if review is not None:
                            responses["M"] = review
                        record = extract_passage(text, reviews=["M"], responses=responses)
                        graph = record.readings["D"]
                        final = record.readings["M"] or graph
                        if graph is None:
                            edits["invalid_draft"] += 1
                        elif review is None:
                            edits["missing_review"] += 1
                        elif record.calls[-1].error is not None:
                            edits["invalid_review"] += 1
                        else:
                            edits["edited" if graph != final else "unchanged"] += 1
                    cols["D"][k] = graph
                    cols["M"][k] = final
                    if group == "natural":
                        fields.update(roles(k, graph, archived))
                row = summary[arm] = {"reviews": edits, "relations": fields}
                for stage, graphs in cols.items():
                    report = score_fidelity(suite, {"predictions": graphs})
                    if export is not None:
                        path = export / f"{group}-{n}-{arm}-{stage}.json"
                        with path.open("x") as stream:
                            submission = FidelitySubmission(predictions=graphs)
                            stream.write(submission.model_dump_json(exclude_none=True))
                    row[stage] = summarize(report)
                    if stage == "M" and arm == "roles":
                        row["remaining"] = {}
                        row["residual"] = residual(suite, graphs, report, row["remaining"])
                    row[stage + "_revision"] = report.prediction_revision
                    if arm == "stock":
                        per_stage[stage].append(
                            {"count": {k: c.passed.total for k, c in report.cases.items()}}
                        )
                    per_stage[stage][-1][arm] = {
                        k: c.passed.count for k, c in report.cases.items()
                    }
            runs.append(summary)
        total = {}
        for arm in ARMS:
            total[arm] = {s: combine([r[arm][s] for r in runs]) for s in ("D", "M")}
            for field in ("reviews", "relations"):
                total[arm][field] = sum((r[arm][field] for r in runs), Counter())
        total["roles"]["residual"] = {
            op: combine([r["roles"]["residual"][op] for r in runs])
            for op in ("L", "R", "RVLB", "RA", "RAL")
        }
        result[group] = {
            "runs": runs,
            "aggregate": total,
            "resampling_order": list(source),
            "per_passage": per_stage,
            "paired": {
                stage: paired(records, list(source)) for stage, records in per_stage.items()
            },
        }
    files = ["drafts.json", "reviews.json", "plan.md"]
    if (archive / "settings.json").exists():
        files.append("settings.json")
    result["checksums"] = {file: digest((archive / file).read_bytes()) for file in files}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEST)
    parser.add_argument("--check", action="store_true", help="Verify without writing results")
    parser.add_argument(
        "--export", type=Path, help="Write CLI submissions to an empty directory"
    )
    args = parser.parse_args()
    if args.export is not None:
        args.export.mkdir(parents=True, exist_ok=True)
        if any(args.export.iterdir()):
            parser.error("--export requires an empty directory")
    output = evaluate(archive=args.archive, export=args.export)
    path = args.archive / "results.json"
    if args.check:
        if read(path) != output:
            raise SystemExit(f"Replay differs from {path}")
        print(f"Verified {path}")
    else:
        path.write_text(dump(output))
    for section in ("natural", "existing"):
        for variant in ARMS:
            row = output[section]["aggregate"][variant]["M"]
            print(
                section,
                variant,
                f"verdicts {row['macro_verdict']:.2%}",
                f"paths {row['macro_path']:.2%}",
                f"full {row['macro']:.2%}",
                f"false accepts {row['false_accepts']}/{row['negatives']}",
            )
