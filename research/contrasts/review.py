"""Prepare conflict-only packets, freeze redacted votes and replay all decisions."""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter
from pathlib import Path

from prepare import HERE, WORK, read, save

from holdsup import (
    ContrastBallot,
    ContrastPacket,
    ContrastPlan,
    ContrastSession,
    contrast_prompt,
    make_packet,
    reconcile_ballots,
    resolve_contrasts,
    validate_ballot,
)
from holdsup.contrast_review import _normalized


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _public(vote):
    # Preserve decisions and equality of named missing reasons. Never publish text
    # from a source or a rationale, including fragments that quote the corpus.
    redacted = vote.model_copy(deep=True)
    for a in redacted.answers.values():
        a.rationale = "sha256-" + _digest(a.rationale)
        for endpoint in (a.before, a.after):
            if endpoint:
                endpoint.missing = [
                    "sha256-" + _digest(_normalized(line)) for line in endpoint.missing
                ]
    return redacted.model_dump(exclude_none=True, exclude_defaults=True)


def _read_vote(folder, key, reviewer, packet):
    ballot = ContrastBallot.from_json(
        (folder / "ballots" / reviewer / f"{key}.json").read_bytes()
    )
    if (
        ballot.reviewer != reviewer
        or ballot.kind != "model"
        or ballot.answers.keys() != packet.questions.keys()
    ):
        raise ValueError(f"{key} incomplete or incorrectly attributed {reviewer} ballot")
    return validate_ballot(packet, ballot)


def collect(folder, *, prepare_only):
    counts = Counter()
    rows = {}
    for key, meta in read(folder / "prepared.json").items():
        if meta["questions"] == 0:
            continue
        obj = read(folder / "private" / (key + ".json"))
        plan = ContrastPlan.model_validate(obj["plan"])
        packet = plan.packet
        votes = [_read_vote(folder, key, k, packet) for k in ("first", "second")]
        resolution = reconcile_ballots(packet, votes)
        row = {"plan": plan.revision, "ballots": [_public(v) for v in votes]}
        counts["all"] += len(packet.questions)
        counts["first_agree"] += len(resolution.agreed)
        if resolution.conflicts:
            counts["conflicts"] += len(resolution.conflicts)
            subset = make_packet(
                packet.source, {k: packet.questions[k] for k in resolution.conflicts}
            )
            path = folder / "adjudication" / "blind" / f"{key}.txt"
            if prepare_only:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(contrast_prompt(subset))
            else:
                third = _read_vote(folder / "adjudication", key, "third", subset)
                # Third saw precisely the disputed questions from the same source.
                # Verify that subset revision before associating it with the original.
                row["dispute_packet"] = subset.revision
                row["adjudicator"] = _public(
                    third.model_copy(update={"revision": packet.revision})
                )
        rows[key] = row
    print(dict(counts))
    if not prepare_only:
        save(folder / "ballots.json", rows)


def _replay(session, plan, record, *, direct):
    if record["plan"] != plan.revision:
        raise ValueError("stale plan")
    votes = [ContrastBallot.model_validate(v) for v in record["ballots"]]
    third = (
        ContrastBallot.model_validate(record["adjudicator"])
        if "adjudicator" in record
        else None
    )
    if third is not None:
        prev = reconcile_ballots(plan.packet, votes)
        subset = make_packet(
            plan.packet.source, {k: plan.packet.questions[k] for k in prev.conflicts}
        )
        if (
            subset.revision != record["dispute_packet"]
            or third.answers.keys() != subset.questions.keys()
        ):
            raise ValueError("incorrect conflict projection")
    if not direct:
        for vote in [*votes, *([third] if third else [])]:
            for answer in vote.answers.values():
                answer.after.direct = None
        if third:
            conflicts = set(reconcile_ballots(plan.packet, votes).conflicts)
            third.answers = {k: v for k, v in third.answers.items() if k in conflicts}
    return resolve_contrasts(session, plan, votes, adjudicator=third)


def replay(folder, ballots, study):
    meta = read(folder / "prepared.json")
    if set(ballots) != {k for k, row in meta.items() if row["questions"]}:
        raise ValueError("missing or extra ballot sets")
    rows = {}
    statuses, counts = Counter(), Counter()
    for key, info in meta.items():
        row = {"readings": info["readings"], "questions": info["questions"]}
        rows[key] = row
        for field in (
            "available",
            "aligned",
            "cases",
            "complete",
            "with_witnesses",
            "prompt_sha256",
            "comparison",
        ):
            if field in info:
                row[field] = info[field]
        status = "identical" if len(info["readings"]) == 1 else "no_questions"
        choice, ablation = None, None
        if info["questions"]:
            raw = read(folder / "private" / f"{key}.json")
            session = ContrastSession(raw["request"])
            plan = ContrastPlan.model_validate(raw["plan"])
            # Public JSON keeps the order the readers saw. The private archive
            # sorts object keys, which can change serialized question order.
            original = (folder / "blind" / f"{key}.txt").read_text()
            public = ContrastPacket.from_json(original.rsplit("\n\n", 1)[1])
            if (
                public != plan.packet
                or _digest(contrast_prompt(public)) != info["prompt_sha256"]
                or original != contrast_prompt(public)
            ):
                raise ValueError("changed public prompt")
            first = _replay(session, plan, ballots[key], direct=True)
            direct = any(q.intermediates is not None for q in plan.packet.questions.values())
            second = _replay(session, plan, ballots[key], direct=False) if direct else first
            resolution = first.resolution
            choice, ablation = first.selected, second.selected
            status = first.status
            row.update(
                agreed=len(resolution.agreed),
                adjudicated=len(resolution.adjudicated),
                unruled=len(resolution.unresolved),
                remaining=first.remaining,
                remaining_without_direct=second.remaining,
                selected=choice,
                selected_without_direct=ablation,
                direct=sum(q.intermediates is not None for q in plan.packet.questions.values()),
                determinate=sum(
                    all(
                        x.support in ("yes", "no") and not x.missing
                        for x in (a.after, a.before)
                        if x
                    )
                    for a in resolution.answers.values()
                ),
                excluded=first.excluded,
                skipped=first.skipped,
            )
        if study in ("micro", "second", "merged"):
            row.update(
                choice=choice or "ensemble", choice_without_direct=ablation or "ensemble"
            )
        row["status"] = status
        if key not in {"example", "fresh"}:
            statuses[status] += 1
            counts.update(
                {
                    field: row.get(field, 0)
                    for field in (
                        "questions",
                        "agreed",
                        "adjudicated",
                        "unruled",
                        "direct",
                        "determinate",
                    )
                }
            )
    results = {"totals": dict(counts), "statuses": dict(statuses), "rows": rows}
    save(folder / "review.json", results)
    print(results["totals"], results["statuses"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "study",
        choices=["micro", "essays", "intro-anchor", "prose", "anchor", "second", "merged"],
    )
    parser.add_argument("action", choices=["disputes", "freeze", "replay"])
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--ballots", type=Path)
    args = parser.parse_args()
    folder = args.work / args.study
    if args.action == "replay":
        replay(folder, read(args.ballots or HERE / (args.study + ".ballots.json")), args.study)
    else:
        collect(folder, prepare_only=args.action == "disputes")
        if args.action == "freeze":
            replay(folder, read(folder / "ballots.json"), args.study)
