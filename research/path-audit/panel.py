"""Blind source judgments on ambiguous local roles. No scoring during collection."""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path

from path_inputs import CHOICES, HERE, PANEL_GROUPS, apply, digest, dump, inputs, read, sites

SEEDS = {"one": 4571, "two": 6301, "three": 1979}


def questions(data):
    for batch in PANEL_GROUPS:
        for key, g in sorted(data[batch].graphs.items()):
            for site in sites(g):
                yield (batch, key, site), site.question(g)


def packet(data, reader):
    tasks = list(questions(data))
    random.Random(SEEDS[reader]).shuffle(tasks)
    ids = {f"{idx:03d}": pair for idx, pair in enumerate(tasks, start=1)}
    messages = "".join(
        json.dumps({"ticket": i, **body}, ensure_ascii=False) + "\n"
        for i, (_, body) in ids.items()
    )
    instructions = (HERE / "panel.txt").read_text()
    files = {"instructions.txt": instructions, "questions.jsonl": messages}
    return ids, files


def prepare(data, folder):
    for reader in SEEDS:
        _, files = packet(data, reader)
        path = folder / reader
        path.mkdir(mode=0o700)
        for key, body in files.items():
            (path / key).write_text(body)
    print(len(list(questions(data))), "tasks per reader")


def validate(items, answers):
    if items.keys() != answers.keys():
        raise ValueError("Tickets changed")
    for ticket, (_, task) in items.items():
        choice, flag, cue = answers[ticket]
        if choice not in CHOICES[task["task"]] or flag not in {"ambiguous", "clear"}:
            raise ValueError(f"Invalid response to {ticket}")
        if not cue.strip() or cue not in task["passage"]:
            raise ValueError(f"Unanchored cue for {ticket}")


def collect(data, folder):
    out = {}
    for reader in SEEDS:
        ids, files = packet(data, reader)
        path = folder / reader
        if any((path / key).read_text() != body for key, body in files.items()):
            raise ValueError("Changed panel questions")
        answers = read(path / "answers.json")
        validate(ids, answers)
        out[reader] = {"input_sha256": digest(dump(files).encode()), "answers": answers}
    return out


def judgments(data, archive):
    votes = {addr: {} for addr, _ in questions(data)}
    for reader in SEEDS:
        ids, files = packet(data, reader)
        if archive[reader]["input_sha256"] != digest(dump(files).encode()):
            raise ValueError(f"Panel input drift for {reader}")
        answers = archive[reader]["answers"]
        validate(ids, answers)
        for ticket, (addr, _) in ids.items():
            votes[addr][reader] = answers[ticket]
    return votes


def alternatives(data, votes, batch):
    for method in [*SEEDS, "majority"]:
        out = {}
        for key, g in data[batch].graphs.items():
            choices = {}
            for site in sites(g):
                rows = votes[batch, key, site]
                majority = Counter(r[0] for r in rows.values()).most_common(1)[0][0]
                choices[site] = majority if method == "majority" else rows[method][0]
            out[key] = apply(g, choices)
        yield method, out


def local_reference(batch, key, site):
    """For descriptive comparisons only. Require a unique match to the local relation."""
    from holdsup.extraction import _measure

    draft = batch.graphs[key]
    ref = batch.suite.cases[key].reference
    m = _measure(key, "primary", ref, draft, [], {})
    if site.kind in {"R", "B"}:
        step = draft.steps[site.item]
        pool = [s for s in ref.steps.values() if s.conclusion == m.claims[step.conclusion]]
        claim = m.claims[site.link]
        if site.kind == "R":
            options = [
                "input" if claim in s.inputs else "warrant"
                for s in pool
                if (claim in s.inputs) != (s.warrant_quote == step.warrant_quote)
            ]
        else:
            options = [
                "backing" if claim in s.backing else "premise"
                for s in pool
                if claim in s.inputs
            ]
    else:
        obj = draft.objections[site.item]
        target = (m.steps | m.claims)[obj.target]
        pool = [
            o
            for o in ref.objections.values()
            if o.by == m.claims[obj.by] and o.target == target
        ]
        if site.kind == "V":
            options = ["gated" if o.via else "open" for o in pool]
        else:
            options = [o.kind for o in pool]
    return options[0] if len(options) == 1 else None


def summarize(data, votes):
    by_batch = {}
    for (group, key, site), answers in votes.items():
        vs = Counter(v[0] for v in answers.values())
        choice, count = vs.most_common(1)[0]
        row = by_batch.setdefault(group, {}).setdefault(site.kind, Counter())
        expected = local_reference(data[group], key, site)
        row["total"] += 1
        row["unanimous"] += count == len(SEEDS)
        row["ambiguous_majority"] += sum(v[1] == "ambiguous" for v in answers.values()) >= 2
        row["comparable"] += expected is not None
        row["match_draft"] += site.current == expected
        row["match_majority"] += choice == expected
        row["unanimous_disagreement"] += (
            expected is not None and choice != expected and count == len(SEEDS)
        )
        row["chosen_" + choice] += 1
        if expected is not None:
            row["reference_" + expected] += 1
    return by_batch


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "collect"])
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(inputs(), args.workspace)
    else:
        with (HERE / "panel-answers.json").open("x") as f:
            f.write(dump(collect(inputs(), args.workspace)))
