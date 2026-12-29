"""Freeze independently authored passage keys and prepare blinded source reviews.

The caller controls who prepares the annotations. Separate files and opaque
tickets prevent accidental mixing, but cannot certify human independence.
"""

import argparse
import json
import re
import secrets
from collections import Counter
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

from pydantic import Field

from holdsup import (
    AdditionAssessment,
    Adjudications,
    ExtractionDecision,
    FidelitySubmission,
    FidelitySuite,
    audit_fidelity,
    score_fidelity,
)
from holdsup.extraction import _measure
from holdsup.models import ById, Day, Model, Text, _parse_json
from holdsup.provenance import _digest


class Origin(Model):
    author: Text
    family: Text
    event: Text | None = None
    transcript: Text | None = None
    ambiguous: bool
    rationale: Text
    reasons: ById[list[Text]]


class Registry(Model):
    first: Text
    second: Text
    adjudicator: Text
    reviewed_on: Day
    cases: ById[Origin]


def freeze(first, second, agreed, registry):
    """Check source separation, pre-resolution agreement and independent path labels."""
    identity = [registry.first, registry.second, registry.adjudicator]
    if len({v.strip().casefold() for v in identity}) != 3:
        raise ValueError("two independent readers and a third adjudicator are required")
    if registry.cases.keys() != agreed.cases.keys():
        raise ValueError("supply source metadata and path labels for every case")
    for version in (first, second, agreed):
        if version.scope != "passage" or version.cases.keys() != agreed.cases.keys():
            raise ValueError("use three passage suites with matching IDs")
        for k, c in version.cases.items():
            gold = agreed.cases[k]
            if (c.split, c.genre, c.reference.source) != (
                gold.split,
                gold.genre,
                gold.reference.source,
            ):
                raise ValueError("annotators must receive the same sources")
    seen = {}
    texts = {}
    for k, case in agreed.cases.items():
        record = registry.cases[k]
        for field in ("author", "family", "event", "transcript"):
            val = getattr(record, field)
            if (
                val
                and seen.setdefault((field, val.strip().casefold()), case.split) != case.split
            ):
                raise ValueError(f"shared {field} across splits")
        texts[k] = re.findall(r"\w+", case.reference.source.text.casefold())
    similar = []
    for a, b in combinations(sorted(texts), 2):
        ratio = SequenceMatcher(None, texts[a], texts[b], autojunk=False).ratio()
        if ratio >= 0.85:
            if agreed.cases[a].split != agreed.cases[b].split:
                raise ValueError(f"possible near duplicate across splits: {a} and {b}")
            similar.append([a, b, ratio])
    stats = Counter()
    revisions = {}
    for split in sorted({c.split for c in agreed.cases.values()}):
        report = score_fidelity(agreed, split=split, baseline="reference")
        if report.summary.score != 1:
            raise ValueError("reference replay did not reproduce every probe")
        revisions[split] = report.suite_revision
        for k, case in report.cases.items():
            declared = registry.cases[k].reasons
            if declared.keys() != case.expected.keys() or any(
                sorted(declared[name]) != sorted(trace.reasons)
                for name, trace in case.expected.items()
            ):
                raise ValueError(f"independent path labels disagree at {k}")
            a, b = first.cases[k].reference, second.cases[k].reference
            comparison = _measure(k, "primary", a, b, [], {})
            stats["same_thesis"] += comparison.claims[b.thesis] == a.thesis
            stats["same_structure"] += comparison.score.structure_exact
            stats["same_coverage"] += comparison.score.coverage_exact
            stats["same_meaning"] += comparison.score.meaning_status == "equivalent"
            stats["ambiguous"] += registry.cases[k].ambiguous
    return {
        "sources": len(texts),
        "agreement_counts": dict(stats),
        "within_split_near_duplicates": similar,
        "suite_revisions": revisions,
        "digests": {
            k: _digest(v)
            for k, v in zip(
                ("first", "second", "agreed", "registry"),
                (first, second, agreed, registry),
                strict=True,
            )
        },
    }


class Judgment(Model):
    equivalent: bool
    reason: Text


class Return(Model):
    ticket: Text
    reviewer: Text
    reviewed_on: Day
    reason: Text
    unsupported: list[Text]
    wording: dict[str, Judgment] = Field(default_factory=dict)


def packets(suite, submissions, split):
    """One randomized reviewer batch per system. Separate systems within a passage."""
    if not submissions:
        raise ValueError("at least one submission is required")
    cases = suite.select(split)
    bundles = [[] for _ in submissions]
    key = {}
    prepared = []
    for data in submissions:
        audit = audit_fidelity(suite, data, split=split)
        result = score_fidelity(suite, data, split=split)
        prepared.append((audit, result))
    rng = secrets.SystemRandom()
    for k, case in cases.items():
        order = list(range(len(submissions)))
        rng.shuffle(order)
        for batch, index in enumerate(order):
            audit, result = prepared[index]
            row = audit.passages[k]
            if row.status != "scored":
                continue
            reading = result.cases[k].reading
            ticket = secrets.token_hex(12)
            eligible = {}
            if reading:
                for target, items in [("claim", reading.claims), ("warrant", reading.warrants)]:
                    for item, status in items.items():
                        if (
                            status.status != "unassessed"
                            or status.comparison.method == "missing"
                        ):
                            continue
                        if any(e.item == item and e.kind == "anchor" for e in reading.errors):
                            continue
                        eligible[f"{target} {item}"] = {
                            "target": target,
                            "item": item,
                            "revision": status.revision,
                        }
            key[ticket] = {
                "batch": batch,
                "system": index,
                "passage": k,
                "revision": row.revision,
                "eligible": eligible,
            }
            candidate = submissions[index].predictions[k]
            if isinstance(candidate, Model):
                candidate = candidate.model_dump(mode="json", exclude_none=True)
            bundles[batch].append(
                {
                    "ticket": ticket,
                    "source": case.reference.source.model_dump(exclude_none=True),
                    "reference": case.reference.model_dump(
                        exclude={"source"}, exclude_none=True
                    ),
                    "candidate": {k: v for k, v in candidate.items() if k != "source"},
                    "wording_items": sorted(eligible),
                }
            )
    for batch in bundles:
        rng.shuffle(batch)
    return {
        "suite": _digest(suite),
        "submissions": [_digest(s) for s in submissions],
        "split": split,
        "tickets": key,
    }, bundles


def collect(suite, submissions, key, returned):
    """Import independently filled tickets. Recheck every revision in the package."""
    if key["suite"] != _digest(suite) or key["submissions"] != [
        _digest(s) for s in submissions
    ]:
        raise ValueError("the original suite or predictions changed")
    pending = key["tickets"].copy()
    reviewers = set()
    decisions = [Adjudications() for _ in submissions]
    for row in returned:
        r = Return.model_validate(row)
        item = pending.pop(r.ticket, None)
        if not item:
            raise ValueError("unknown or repeated ticket")
        passage = item["passage"]
        assigned = (passage, r.reviewer.casefold().strip())
        if assigned in reviewers:
            raise ValueError("one person cannot see two systems for the same passage")
        reviewers.add(assigned)
        doc = decisions[item["system"]]
        common = {"passage": passage, "reviewer": r.reviewer, "reviewed_on": r.reviewed_on}
        doc.assessments.append(
            AdditionAssessment(
                **common, revision=item["revision"], reason=r.reason, unsupported=r.unsupported
            )
        )
        for label, judgment in r.wording.items():
            if label not in item["eligible"]:
                raise ValueError("unknown or ineligible wording item")
            doc.decisions.append(
                ExtractionDecision(
                    **common,
                    reading="primary",
                    **item["eligible"][label],
                    **judgment.model_dump(),
                )
            )
    if pending:
        raise ValueError("unreturned tickets remain")
    for submission, review in zip(submissions, decisions, strict=True):
        audit_fidelity(
            suite,
            submission,
            split=key["split"],
            decisions=review.decisions,
            assessments=review.assessments,
        )
    return decisions


def save(path, content):
    with path.open("x") as stream:
        print(json.dumps(content, indent=2, ensure_ascii=False), file=stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    lock = sub.add_parser("freeze")
    for name in ("first", "second", "agreed", "registry"):
        lock.add_argument(name, type=Path)
    for job in ["pack", "collect"]:
        command = sub.add_parser(job)
        command.add_argument("suite", type=Path)
        command.add_argument("out", type=Path)
        command.add_argument("submissions", type=Path, nargs="+")
        if job == "pack":
            command.add_argument(
                "--split", choices=["development", "held_out"], default="held_out"
            )
        else:
            command.add_argument("--key", type=Path, required=True)
            command.add_argument("--returns", type=Path, nargs="+", required=True)
    args = parser.parse_args()
    try:
        if args.action == "freeze":
            result = freeze(
                *(
                    FidelitySuite.from_json(p.read_bytes())
                    for p in (args.first, args.second, args.agreed)
                ),
                Registry.from_json(args.registry.read_bytes()),
            )
            print(json.dumps(result, indent=2))
            return
        suite = FidelitySuite.from_json(args.suite.read_bytes())
        data = [FidelitySubmission.from_json(p.read_bytes()) for p in args.submissions]
        if args.action == "pack":
            key, bundles = packets(suite, data, args.split)
            args.out.mkdir(mode=0o700)
            save(args.out / "private-key.json", key)
            for i, batch in enumerate(bundles):
                save(args.out / f"packet-{i}.json", batch)
        else:
            submissions = collect(
                suite,
                data,
                _parse_json(args.key.read_bytes()),
                [r for path in args.returns for r in _parse_json(path.read_bytes())],
            )
            args.out.mkdir(mode=0o700)
            for i, doc in enumerate(submissions):
                save(args.out / f"adjudications-{i}.json", doc.model_dump(mode="json"))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
