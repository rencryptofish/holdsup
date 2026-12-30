"""Ask only distinct public questions on three draws of three existing readers."""

from __future__ import annotations

import argparse
import hashlib
import sys
from collections import Counter, defaultdict
from pathlib import Path

from prepare import HERE, WORK, read, save
from review import _public, _read_vote

from holdsup import (
    ContrastBallot,
    ContrastInput,
    ContrastPacket,
    ContrastPlan,
    contrast_plan,
    contrast_prompt,
    dispute_packet,
    guard_paths,
    make_packet,
    queue_contrasts,
    reconcile_ballots,
    resolve_contrasts,
    validate_ballot,
)
from holdsup.contrast_review import _stamp

sys.path.insert(0, str(HERE.parent / "next-reader"))
from route_rules import batches

BASE = "checked"
SCOPES = ("same_roots", "shared_roots")


def name(group, key):
    return "t" + hashlib.sha256(f"{group}/{key}".encode()).hexdigest()[:10]


def prepare(folder):
    questions, sources = defaultdict(dict), {}
    catalog = {}
    plans = {}
    for group, _, n, methods in batches():
        for key in sorted(methods[BASE]):
            code = name(group, key)
            readings = {r: v[key] for r, v in methods.items()}
            trial = f"{code}_{n}"
            meta = catalog[trial] = {"group": group, "draw": n, "passage": key, "ids": {}}
            if any(v is None for v in readings.values()):
                meta["incomplete"] = True
                continue
            job = ContrastInput(readings=readings, both_directions=True)
            plan = contrast_plan(job, limit=3)
            plans[trial] = plan
            meta["plan"] = plan.revision
            meta["candidates"] = plan.candidate_count
            if not plan.packet.questions:
                continue
            assert plan.complete
            assert sources.setdefault(code, plan.packet.source) == plan.packet.source
            save(
                folder / "private" / (trial + ".json"),
                {"request": job.model_dump(), "plan": plan.model_dump()},
            )
            for ticket, q in plan.packet.questions.items():
                label = "q_" + _stamp(q.model_dump())
                assert questions[code].setdefault(label, q) == q
                meta["ids"][ticket] = label
        print(group, n, len(catalog), flush=True)
    assert len(catalog) == 504 and len({k[:-2] for k in catalog}) == 168
    # Run the operational queue on all private plans. No votes or labels enter it.
    queue = queue_contrasts({"plans": plans, "by_source": True})
    if set(plans) == set(catalog):
        assert set(queue.questioned) == {k for k, v in catalog.items() if v["ids"]}
        flagged = {k[:-2] for k in queue.questioned}
        assert set(queue.related) | set(queue.questioned) == {
            key for key in catalog if key[:-2] in flagged
        }
    save(folder / "queue.json", queue.model_dump())
    for key, group in sorted(questions.items()):
        packet = make_packet(sources[key], dict(sorted(group.items())))
        path = folder / "blind" / f"{key}.txt"
        path.parent.mkdir(exist_ok=True)
        path.write_text(contrast_prompt(packet))
    save(folder / "catalog.json", catalog)
    print(
        "Unique questions",
        sum(map(len, questions.values())),
        "on",
        len(questions),
        "sources for",
        sum(bool(j["ids"]) for j in catalog.values()),
        "draws",
    )


def collect(folder, catalog, *, stage):
    store = {}
    archive = read(HERE / "strong.ballots.json") if stage == "replay" else None
    for name in sorted({k[:-2] for k, v in catalog.items() if v["ids"]}):
        text = (folder / "blind" / f"{name}.txt").read_text()
        packet = ContrastPacket.from_json(text.rsplit("\n\n", 1)[1])
        assert contrast_prompt(packet) == text
        if archive:
            entry = archive[name]
            votes = [validate_ballot(packet, raw) for raw in entry["ballots"]]
        else:
            votes = [_read_vote(folder, name, who, packet) for who in ("first", "second")]
        subset = dispute_packet(packet, votes)
        row = store[name] = {
            "prompt": hashlib.sha256(text.encode()).hexdigest(),
            "ballots": [
                v.model_dump(exclude_none=True, exclude_defaults=True)
                if archive
                else _public(v)
                for v in votes
            ],
        }
        if not subset.questions:
            continue
        target = folder / "adjudication"
        prompt = contrast_prompt(subset)
        if stage == "disputes":
            (target / "blind").mkdir(exist_ok=True, parents=True)
            (target / "blind" / f"{name}.txt").write_text(prompt)
        else:
            third = (
                validate_ballot(subset, entry["third"])
                if archive
                else _read_vote(target, name, "third", subset)
            )
            row["third"] = (
                third.model_dump(exclude_none=True, exclude_defaults=True)
                if archive
                else _public(third)
            )
            row["third_prompt"] = hashlib.sha256(prompt.encode()).hexdigest()
    if stage == "disputes":
        print(
            "Blind adjudication packets",
            len(list((folder / "adjudication/blind").glob("*.txt"))),
        )
        return None
    if archive is not None:
        assert store == archive
    save(folder / "ballots.json", store)
    return store


def project(packet, ids, raw):
    whole = ContrastBallot.model_validate(raw)
    return ContrastBallot(
        reviewer=whole.reviewer,
        kind=whole.kind,
        revision=packet.revision,
        answers={t: whole.answers[v] for t, v in ids.items() if v in whole.answers},
    )


def decide(folder, catalog, store):
    counts = Counter()
    for rec in store.values():
        counts["questions"] += len(rec["ballots"][0]["answers"])
        counts["disputes"] += len(rec.get("third", {}).get("answers", {}))
    results = {}
    for trial, meta in catalog.items():
        row = results[trial] = {"review": BASE, **dict.fromkeys(SCOPES, BASE)}
        if not meta["ids"]:
            row["status"] = "missing_candidate" if meta.get("incomplete") else "no_questions"
            continue
        private = read(folder / "private" / f"{trial}.json")
        plan = ContrastPlan.model_validate(private["plan"])
        assert plan.revision == meta["plan"]
        record = store[trial[:-2]]
        for ticket, label in meta["ids"].items():
            assert "q_" + _stamp(plan.packet.questions[ticket].model_dump()) == label
        ballots = [project(plan.packet, meta["ids"], v) for v in record["ballots"]]
        assert all(v.answers.keys() == plan.packet.questions.keys() for v in ballots)
        conflicts = reconcile_ballots(plan.packet, ballots).conflicts
        third = project(plan.packet, meta["ids"], record["third"]) if conflicts else None
        review = {
            "request": private["request"],
            "plan": plan,
            "ballots": ballots,
            "adjudicator": third,
        }
        decision = resolve_contrasts(**review)
        row["status"] = decision.status
        row["review"] = decision.selected or BASE
        assert not decision.resolution.unresolved
        if row["review"] == BASE:
            continue
        for scope in SCOPES:
            guard = guard_paths({"baseline": BASE, "review": review, "scope": scope})
            row[scope] = guard.reading
    output = {"totals": dict(counts), "cases": results}
    save(folder / "choices.json", output)
    print(counts, Counter(x["status"] for x in results.values()))
    for mode in ("review", *SCOPES):
        print(mode, Counter(x[mode] for x in results.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["prepare", "disputes", "freeze", "replay"])
    parser.add_argument("--work", default=WORK, type=Path)
    options = parser.parse_args()
    root = options.work / "strong"
    if options.stage == "prepare":
        prepare(root)
    else:
        catalog = read(root / "catalog.json")
        records = collect(root, catalog, stage=options.stage)
        if records is not None:
            decide(root, catalog, records)
