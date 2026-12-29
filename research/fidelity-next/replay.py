"""Verify saved prediction digests and recompute scores without a model or private logs."""

import argparse
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree

from compare import compare, outcomes
from contrast import guardrails
from pairs import measure
from prose import build
from score import corpus_paths, corpus_slice, evaluate, run

from holdsup import audit_fidelity, load_fidelity_suite, score_fidelity
from holdsup.models import _parse_json

HERE = Path(__file__).parent
PRIMARY = {
    "authored": ("passages", "targeted"),
    "existing": ("existing-direct", "existing-targeted"),
    "transfer": ("part2-explicit", "part2-descriptive"),
    "development": ("guided", "descriptive"),
}


def check_equal(expected, actual, field):
    if expected != actual:
        raise ValueError(f"{field} did not match the archive")


def verify(records, predictions, *, first=None, second=None):
    """Corpus-free by default. Always verify the stored hashes, even for skipped slices."""
    sources = {
        "authored": (build(), "development"),
        "existing": (load_fidelity_suite(), "held_out"),
    }
    roots = {}
    if first:
        roots["development"] = {
            k: ElementTree.parse(p).getroot()
            for k, p in corpus_paths(first, "development").items()
        }
    if second:
        roots["transfer"] = corpus_slice(second)
    hashes = arms = 0
    check_equal(
        records["plan_sha256"],
        hashlib.sha256((HERE / "transfer-plan.md").read_bytes()).hexdigest(),
        "transfer plan",
    )
    check_equal(predictions.keys(), records["runs"].keys(), "run roster")
    replayed = {}
    direct = {}
    primary_audits = {}
    for name, record in records["runs"].items():
        kind = record["dataset"]
        replayed[name] = {}
        if predictions[name].keys() != record["submissions"].keys():
            raise ValueError("incomplete prediction roster")
        for arm, expected in record["submissions"].items():
            raw = predictions[name][arm]
            payload = (
                json.dumps(raw, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
            ).encode()
            check_equal(expected, hashlib.sha256(payload).hexdigest(), f"{name}/{arm} digest")
            hashes += 1
            if kind == "pairs":
                check_equal(record["arms"][arm], measure(raw), f"{name}/{arm} pair agreement")
                arms += 1
                continue
            if kind in sources:
                suite, split = sources[kind]
                report = score_fidelity(suite, raw, split=split)
                audit = audit_fidelity(suite, raw, split=split)
                for field in [
                    "mean_source_coverage",
                    "normalized_scheme_fidelity",
                    "passages_with_additions",
                ]:
                    check_equal(
                        record["arms"][arm][field],
                        getattr(audit, field),
                        f"{name}/{arm} {field}",
                    )
                if arm == "D":
                    primary_audits[name] = audit
            elif kind in roots:
                report = (
                    run(roots[kind], raw)
                    if kind == "transfer"
                    else evaluate(roots[kind], raw, "development")
                )
            else:
                continue
            check_equal(
                record["suite_revision"], report.suite_revision, f"{name} suite revision"
            )
            for field, value in outcomes(report).items():
                check_equal(record["arms"][arm][field], value, f"{name}/{arm} {field}")
            replayed[name][arm] = report.summary.score
            if arm == "D":
                direct[name] = report
            arms += 1
    checked = []
    for kind, (left, right) in PRIMARY.items():
        if left not in direct or right not in direct:
            continue
        a, b = direct[left], direct[right]
        if kind in sources:
            suite, split = sources[kind]
            groups = {k: case.topic for k, case in suite.select(split).items()}
        else:
            groups = {
                k: (g.get("topic_id") if kind == "transfer" else k)
                for k, g in roots[kind].items()
            }
        stats = compare(a, b, groups, 1789)
        saved = records["comparisons"][kind]
        for field in ["gain_points", "wins", "losses", "ties", "paired_95_interval_points"]:
            check_equal(saved[field], stats[field], f"{kind} {field}")
        audits = [primary_audits.get(k) for k in (left, right)]
        check_equal(saved["guardrails"], guardrails(a, b, groups, audits), f"{kind} guardrails")
        checked.append(kind)
    return {
        "prediction_files_verified": hashes,
        "scores_recomputed": arms,
        "paired_comparisons": checked,
        "corpora_skipped": [k for k in ["development", "transfer"] if k not in roots],
        "scores": {k: v for k, v in replayed.items() if v},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=Path, help="pinned Part 1 corpus")
    parser.add_argument("--second", type=Path, help="pinned Part 2 corpus")
    args = parser.parse_args()
    try:
        records = _parse_json((HERE / "reader-results.json").read_bytes())
        predictions = _parse_json((HERE / "reader-predictions.json").read_bytes())
        print(
            json.dumps(
                verify(records, predictions, first=args.first, second=args.second),
                indent=2,
                sort_keys=True,
            )
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
