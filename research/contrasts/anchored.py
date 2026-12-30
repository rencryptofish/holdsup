"""Independently generate a dependencies draft and new readers of its stated inventory."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from prepare import HERE, WORK, prepare, read, save
from prose_batch import batch, collect, roster

from holdsup import extract_contrasts

ROLES = ["D", "M", "reading_2", "reading_3"]


def extract(src, answers):
    result = extract_contrasts(
        {"source": src, "strategy": "dependencies", "responses": answers}
    )
    if result.status == "invalid":
        raise ValueError(
            (result.anchor_error, [(c.task, c.error) for c in result.calls if c.error])
        )
    return result


def task(work, role, number, *, check):
    folder = work / "anchor" / "batches" / str(number)
    items = roster()
    keys = batch(items, number)
    prior = {k: collect(folder, keys, k) for k in ROLES[: min(2, ROLES.index(role))]}
    responses = collect(folder, keys, role) if check else {}
    previous = None
    for key in keys:
        src = items[key][1]
        seen = {k: values[key] for k, values in prior.items()}
        draft = extract(src, seen)
        if check:
            answer = responses[key]
            if role.startswith("reading"):
                answer.setdefault("revision", draft.revision)
            extract(src, {**seen, role: answer})
            continue
        right = draft.pending[role].rsplit("\n\n", 2 if role == "D" else 1)
        head, body = right[:2]
        if previous != head:
            print(head)
            print("Submit one answer object per ticket, keyed by anonymous ticket ID.")
            if role.startswith("reading"):
                print("Omit the revision. The transport copies it exactly.")
            previous = head
        print("\n", key, body)
    if check:
        print(f"Verified {role} for {len(keys)} tasks.")
    if not check and role == "D":
        print(right[-1])


def archive_batches(folder):
    saved = {}
    items = roster()
    for number in (1, 2, 3):
        keys = batch(items, number)
        inputs = {r: collect(folder / "batches" / str(number), keys, r) for r in ROLES}
        for key in keys:
            src = items[key][1]
            responses = {k: v[key] for k, v in inputs.items()}
            draft = extract(src, {k: responses[k] for k in ("D", "M")})
            for role in ROLES[2:]:
                responses[role].setdefault("revision", draft.revision)
            run = extract(src, responses)
            run.panel()
            saved[key] = {
                "prompt_sha256": {c.task: c.prompt_sha256 for c in run.calls},
                "responses": responses,
            }
    path = folder / "responses.json"
    path.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n")
    print("Response SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    return saved


def panels(work, *, replay):
    folder = work / "anchor"
    items = roster()
    rows = {}
    archive = read(HERE / "anchor.responses.json") if replay else archive_batches(folder)
    assert items.keys() == archive.keys()
    for ticket, (_, src) in items.items():
        record = archive[ticket]
        result = extract(src, record["responses"])
        assert {c.task: c.prompt_sha256 for c in result.calls} == record["prompt_sha256"]
        rows[ticket] = prepare(folder, ticket, result.panel().readings, both=True)
    save(folder / "prepared.json", rows)
    print(len(rows), "panels", sum(r["questions"] for r in rows.values()), "questions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["show", "check", "prepare", "replay"])
    parser.add_argument("role", nargs="?", choices=ROLES)
    parser.add_argument("batch", nargs="?", type=int, choices=[1, 2, 3])
    parser.add_argument("--work", type=Path, default=WORK)
    opts = parser.parse_args()
    if opts.mode in ("show", "check"):
        task(opts.work, opts.role, opts.batch, check=opts.mode == "check")
    else:
        panels(opts.work, replay=opts.mode == "replay")
