"""Reproduce a secondary blinded wording check without modifying any submitted graph."""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

from holdsup import Claim, Source, audit_fidelity, score_fidelity, wording_questions

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from checked_study import readings  # noqa: E402
from reader_study import combine, digest, dump, read, summarize, unique  # noqa: E402

SEEDS = (6219, 5821, 3354)
CONTROLS = [
    (
        "We voted to use the far entrance until June.",
        "The far entrance will be used until June.",
        "Until June, the far entrance will be used.",
        "equivalent",
    ),
    (
        "Al said the route ought to change.",
        "Al recommends changing the route.",
        "Al recommends keeping the route.",
        "different",
    ),
    (
        "Only pupils attending evening classes may park here.",
        "All pupils may park here.",
        "Only evening students may park here.",
        "different",
    ),
    (
        "I left the spare key in my neighbour Jo's letterbox.",
        "The writer put the spare key in Jo's letterbox.",
        "Jo's letterbox is where the author placed the spare key.",
        "equivalent",
    ),
]


def cases():
    questions = {}
    batches = []
    for _g, suite, n, stages, _ in readings("validation"):
        graphs = stages["final"]
        submission = {"predictions": graphs}
        pairs = wording_questions(suite, submission)
        for q in pairs:
            questions[n, q.revision] = q
        batches.append((suite, n, submission, pairs))
    assert len(questions) == 21
    return questions, batches


def packet(questions, seed):
    rng = random.Random(seed)
    rows = [(key, q.source, q.left, q.right) for key, q in questions.items()]
    for i, (text, first, second, _) in enumerate(CONTROLS):
        rows.append(
            (
                i,
                Source(text=text),
                Claim(origin="reconstructed", proposition=first),
                Claim(origin="reconstructed", proposition=second),
            )
        )
    rng.shuffle(rows)
    tickets = {}
    payload = {}
    for i, (key, source, left, right) in enumerate(rows, 1):
        t = f"{i:02d}"
        tickets[t] = key
        if rng.randrange(2):
            left, right = right, left
        payload[t] = {
            "source": source.text,
            "left": left.model_dump(exclude_none=True, exclude_defaults=True),
            "right": right.model_dump(exclude_none=True, exclude_defaults=True),
        }
    return tickets, {
        "instructions.txt": (HERE / "instructions.txt").read_text(),
        "pairs.json": dump(payload),
    }


def evaluate(questions, batches, root=None):
    votes = {k: [] for k in questions}
    controls = []
    for i, seed in enumerate(SEEDS, 1):
        tickets, files = packet(questions, seed)
        if root:
            folder = root / str(i)
            if any((folder / k).read_text() != v for k, v in files.items()):
                raise ValueError("altered inputs")
            raw = json.loads((folder / "answers.json").read_bytes(), object_pairs_hook=unique)
            archive = {"answers": raw, "hash": digest(dump(files).encode())}
            with (HERE / f"judge{i}.json").open("x") as out:
                out.write(dump(archive))
        saved = read(HERE / f"judge{i}.json")
        assert saved["hash"] == digest(dump(files).encode())
        answers = saved["answers"]
        assert tickets.keys() == answers.keys()
        control = 0
        for t, key in tickets.items():
            choice = answers[t]
            assert choice.keys() == {"verdict", "reason"} and choice["reason"].strip()
            assert choice["verdict"] in ("equivalent", "different", "unresolved")
            if isinstance(key, int):
                control += choice["verdict"] == CONTROLS[key][-1]
            else:
                votes[key].append(choice)
        controls.append(control)
    eligible = all(correct == len(CONTROLS) for correct in controls)
    status = Counter()
    rows = []
    for key, q in questions.items():
        verdicts = [c["verdict"] for c in votes[key]]
        choice = verdicts[0] if len(set(verdicts)) == 1 else "split"
        status[choice] += 1
        rows.append(
            {
                "run": key[0],
                "question": q.model_dump(exclude_none=True),
                "verdicts": verdicts,
                "choice": choice,
            }
        )
    original = []
    reviewed = []
    records = []
    for suite, n, submission, pairs in batches:
        decisions = []
        if eligible:
            for q in pairs:
                choices = votes[n, q.revision]
                verdicts = {c["verdict"] for c in choices}
                if len(verdicts) == 1 and "unresolved" not in verdicts:
                    decisions.append(
                        q.decision(
                            equivalent="equivalent" in verdicts,
                            reviewer="3 unanimous GPT-6.3 Astra reviewers",
                            reviewed_on="2026-12-29",
                            reason=" / ".join(c["reason"] for c in choices),
                        )
                    )
        audit = audit_fidelity(suite, submission, decisions=decisions)
        before = score_fidelity(suite, submission)
        after = score_fidelity(suite, submission | {"decisions": decisions})
        assert audit.automatic_fidelity == before.summary.score
        if decisions:
            assert audit.reviewed_fidelity == after.summary.score
        assert all(c.observed == after.cases[k].observed for k, c in before.cases.items())
        original.append(summarize(before))
        reviewed.append(summarize(after))
        records.append(
            {
                "run": n,
                "automatic": before.summary.score,
                "reviewed": after.summary.score if eligible else None,
                "decisions": [x.model_dump() for x in decisions],
            }
        )
    result = {
        "controls": controls,
        "status": dict(status),
        "automatic": combine(original),
        "reviewed": combine(reviewed) if eligible else None,
        "per_run": records,
        "pairs": rows,
    }
    print("Controls", controls, "unanimous", dict(status), flush=True)
    print(
        "automatic",
        result["automatic"]["macro"],
        "reviewed",
        result["reviewed"]["macro"] if eligible else None,
    )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--prepare", type=Path)
    group.add_argument("--seal", type=Path)
    group.add_argument("--check", action="store_true")
    opts = cli.parse_args()
    questions, batches = cases()
    if opts.prepare:
        for i, seed in enumerate(SEEDS, 1):
            tickets, files = packet(questions, seed)
            folder = opts.prepare / str(i)
            folder.mkdir(mode=0o700, parents=True)
            for k, v in files.items():
                (folder / k).write_text(v)
            print(i, len(tickets))
    else:
        data = evaluate(questions, batches, opts.seal)
        target = HERE / "results.json"
        if opts.check:
            if read(target) != data:
                raise SystemExit("Different wording results")
        else:
            with target.open("x") as out:
                out.write(dump(data))
