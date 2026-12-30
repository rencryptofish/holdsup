"""Run the predeclared extra-direction follow-up without re-asking old questions."""

from __future__ import annotations

import argparse
from pathlib import Path

from contrast_scores import score
from prepare import HERE, WORK, microtexts, prepare, read, save
from review import _public, _read_vote, replay

from holdsup import (
    ContrastPlan,
    contrast_prompt,
    make_packet,
    reconcile_ballots,
    validate_ballot,
)


def _plan(folder, key):
    return ContrastPlan.model_validate(read(folder / "private" / (key + ".json"))["plan"])


def _old(old, new):
    if old.packet.source != new.packet.source:
        raise ValueError("source mismatch")
    return {
        k: token
        for k, q in new.packet.questions.items()
        for token, question in old.packet.questions.items()
        if q == question
    }


def _write(folder, name, packet):
    path = folder / "blind" / f"{name}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contrast_prompt(packet))


def _project(packet, keys):
    return make_packet(packet.source, {k: packet.questions[k] for k in keys})


def run(work, stage):
    root, addition = work / "both", work / "extra"
    oldvotes = read(HERE / "micro.ballots.json")
    if stage == "prepare":
        save(
            root / "prepared.json",
            {k: prepare(root, k, g, both=True) for k, g in microtexts(work / "arg-microtexts")},
        )
    if stage == "score":
        save(root / "scores.json", score(root / "review.json", work / "arg-microtexts"))
        return
    rows, allvotes = {}, {}
    archived = read(HERE / "both.extras.json") if stage == "replay" else {}
    for key, info in read(root / "prepared.json").items():
        if not info["questions"]:
            continue
        prior = _plan(work / "micro", key)
        current = _plan(root, key)
        old = _old(prior, current)
        packet = current.packet
        new = sorted(packet.questions.keys() - old.keys())
        smaller = _project(packet, new)
        prev = oldvotes.get(key)
        if old:
            assert prev["plan"] == prior.revision
        if new:
            print(key, "reused", len(old), "new", len(new))
            if stage == "prepare":
                _write(addition, key, smaller)
        if stage == "prepare":
            continue
        extra_votes = {}
        if new:
            if stage == "replay":
                if archived[key]["packet"] != smaller.revision:
                    raise ValueError("extra questions changed")
                extra_votes = archived[key]["votes"]
            else:
                for role in ("first", "second"):
                    extra_votes[role] = _public(_read_vote(addition, key, role, smaller))

        def merged(
            role, target, previous=prev, reused=old, small=extra_votes, current_packet=packet
        ):
            source = {v["reviewer"]: v for v in previous["ballots"]} if previous else {}
            if previous and previous.get("adjudicator"):
                source["third"] = previous["adjudicator"]
            answers = {}
            for k in target:
                if k in reused:
                    answers[k] = source[role]["answers"][reused[k]]
                else:
                    answers[k] = small[role]["answers"][k]
            return validate_ballot(
                current_packet,
                {
                    "reviewer": role,
                    "kind": "model",
                    "revision": current_packet.revision,
                    "answers": answers,
                },
            )

        votes = [merged(role, packet.questions) for role in ("first", "second")]
        conflicts = reconcile_ballots(packet, votes).conflicts
        disputes = [k for k in conflicts if k in new]
        subset = _project(packet, disputes)
        if disputes:
            print(key, "new disputes", len(disputes))
            if stage == "disputes":
                _write(addition / "adjudication", key, subset)
            elif stage == "freeze":
                extra_votes["third"] = _public(
                    _read_vote(addition / "adjudication", key, "third", subset)
                )
        if stage in ("freeze", "replay"):
            if new:
                for role, vote in extra_votes.items():
                    validate_ballot(subset if role == "third" else smaller, vote)
            row = {"plan": current.revision, "ballots": [v.model_dump() for v in votes]}
            if conflicts:
                row["adjudicator"] = merged("third", conflicts).model_dump()
                row["dispute_packet"] = _project(packet, conflicts).revision
            if new:
                rows[key] = {"packet": smaller.revision, "votes": extra_votes}
            allvotes[key] = row
    if stage in ("freeze", "replay"):
        if stage == "replay" and rows != archived:
            raise ValueError("extra question coverage changed")
        save(root / "extras.json", rows)
        save(root / "ballots.json", allvotes)
        replay(root, allvotes, "micro")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["prepare", "disputes", "freeze", "replay", "score"])
    parser.add_argument("--work", type=Path, default=WORK)
    args = parser.parse_args()
    run(args.work, args.stage)
