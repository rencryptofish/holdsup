"""Describe how well the sealed solver questions locate checked-reader v1 failures.

Each draw uses its own question flag. The passage comparison instead retains all
three draws if any one had a question. Neither comparison switches readers.
"""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from prepare import HERE, WORK, read, save
from strong import BASE, name
from strong_score import assess, prior

from holdsup import ContrastQueue


@dataclass(frozen=True)
class Draw:
    passage: str
    status: str
    score: dict[str, int]
    queue: str
    repeated_disagreement: bool

    @property
    def questioned(self):
        # No panel in the sealed comparison was missing a candidate.
        return self.status != "no_questions"


def replay(choices):
    prior.verify_inputs()
    controls = read(prior.HERE / "results.json")["selection"]
    pending = dict(choices["cases"])
    queue = ContrastQueue.from_json((HERE / "strong.queue.json").read_bytes())
    assert queue.by_source and not queue.audit and not queue.needs_packet
    routes = {
        key: status
        for status in ("questioned", "incomplete", "related", "unflagged")
        for key in getattr(queue, status)
    }
    assert routes.keys() == pending.keys() == queue.plan_revisions.keys()
    # A separate retrospective union with the historical three-draw comparison.
    history = read(HERE.parent / "next-reader/triage/results.json")["readings"]
    prior_flags = {(r["collection"], r["case"], r["run"]): r for r in history}
    groups = defaultdict(list)
    for group, suite, n, methods in prior.batches():
        control = controls[group][n - 1]
        checked = assess(suite, methods[BASE], (control["suite"], control["revisions"][BASE]))
        for key, score in checked.items():
            ticket = f"{name(group, key)}_{n}"
            status = pending.pop(ticket)["status"]
            assert status != "missing_candidate"
            old = prior_flags.pop((group, key, n))
            for field in ("passed", "total", "paths", "verdicts", "false_accepts"):
                assert old[field] == score[field]
            draw = Draw(
                f"{group}/{key}", status, score, routes[ticket], old["triple"] != "agree"
            )
            assert draw.questioned == (draw.queue == "questioned")
            groups["all"].append(draw)
            groups[group].append(draw)
            # This subset overlaps validation and is counted only once in all.
            if group == "validation" and key.startswith(("v1_", "v2_", "v3_")):
                groups["validation_separate"].append(draw)
    counts = Counter(d.passage for d in groups["all"])
    assert (
        not pending and not prior_flags and len(counts) == 168 and set(counts.values()) == {3}
    )
    return groups


def verify_checked(draws, expected):
    """Check the entire unfiltered baseline against the archived strong study."""
    rows = [d.score for d in draws]
    summary = prior.aggregate(rows)
    summary.update(
        passages=len({d.passage for d in draws}),
        draws=len(draws),
        changed=0,
        different_graphs=0,
        passages_changed=0,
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
    assert summary == expected, "checked v1 aggregate differs from strong.scores.json"


def summarize(draws, baseline):
    """Shares use all probes or failures in the current group as denominators."""
    scores = prior.aggregate([d.score for d in draws])
    failed = scores["total"] - scores["passed"]
    misses = [d.passage for d in draws if d.score["passed"] < d.score["total"]]
    return {
        "passages": len({d.passage for d in draws}),
        "draws": len(draws),
        "passages_with_failures": len(set(misses)),
        "draws_with_failures": len(misses),
        "total": scores["total"],
        "passed": scores["passed"],
        "failed": failed,
        "probe_share": scores["total"] / baseline["total"],
        "failure_share": failed / (baseline["total"] - baseline["passed"]),
        "macro_passed": scores["macro_passed"],
        "false_accepts": scores["false_accepts"],
        "negative_endpoints": scores["negative_endpoints"],
        "unassessed": scores["unassessed"],
        "wrong_path": scores["wrong_path"],
    }


def compare(draws, baseline):
    verify_checked(draws, baseline)
    flagged = {d.passage for d in draws if d.questioned}
    return {
        "statuses": dict(Counter(d.status for d in draws)),
        "baseline": summarize(draws, baseline),
        "by_draw": {
            "with_questions": summarize([d for d in draws if d.questioned], baseline),
            "no_questions": summarize([d for d in draws if not d.questioned], baseline),
        },
        "by_passage": {
            "ever_questioned": summarize([d for d in draws if d.passage in flagged], baseline),
            "never_questioned": summarize(
                [d for d in draws if d.passage not in flagged], baseline
            ),
        },
        "source_queue": {
            "flagged": summarize([d for d in draws if d.queue != "unflagged"], baseline),
            "unflagged": summarize([d for d in draws if d.queue == "unflagged"], baseline),
        },
    }


def evaluate():
    if not __debug__:
        raise ValueError("run with Python assertions enabled")
    frozen = read(HERE / "strong.scores.json")
    path = HERE / "strong.choices.json"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == frozen["choices_sha256"]
    groups = replay(read(path))
    assert groups.keys() == frozen["table"].keys()
    table = {
        group: compare(draws, frozen["table"][group][BASE]["summary"])
        for group, draws in groups.items()
    }
    assert table["all"]["statuses"] == frozen["statuses"]
    draws = groups["all"]
    silent = {d.passage for d in draws} - {d.passage for d in draws if d.questioned}
    return {
        "choices_sha256": frozen["choices_sha256"],
        "queue_sha256": hashlib.sha256((HERE / "strong.queue.json").read_bytes()).hexdigest(),
        "plus_repeated_disagreement": summarize(
            [d for d in draws if d.queue != "unflagged" or d.repeated_disagreement],
            table["all"]["baseline"],
        ),
        "incomplete": summarize(
            [d for d in draws if d.queue == "incomplete"], table["all"]["baseline"]
        ),
        "table": table,
        "by_status": {
            status: summarize(
                [d for d in draws if d.status == status], table["all"]["baseline"]
            )
            for status in frozen["statuses"]
        },
        "never_questioned_zero_passes": sorted(
            silent - {d.passage for d in draws if d.score["passed"]}
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=WORK)
    folder = parser.parse_args().work / "strong"
    results = evaluate()
    save(folder / "triage.json", results)
    for group, row in results["table"].items():
        for mode, part in (("by_draw", "with_questions"), ("by_passage", "ever_questioned")):
            s = row[mode][part]
            print(
                group,
                mode,
                f"{s['failure_share']:.2%} failures on {s['probe_share']:.2%} probes",
            )
