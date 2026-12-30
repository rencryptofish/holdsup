"""Blind batches for the 24 raw passages. Check only against source and schema."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

from prepare import HERE, WORK, prepare, read, save

from holdsup import FidelitySuite, extract_contrasts
from holdsup.models import _parse_json

ROLES = ["inventory", "reading_1", "reading_2", "reading_3"]


def suite():
    return FidelitySuite.from_json((HERE.parent / "ensemble/natural.json").read_bytes())


def roster():
    items = sorted(suite().passages("held_out").items())
    random.Random(1789).shuffle(items)
    return {f"p{i:02}": v for i, v in enumerate(items, start=1)}


def batch(items, number):
    return sorted(items)[(number - 1) * 8 : number * 8]


def collect(folder, keys, role):
    packed = _parse_json((folder / f"{role}.json").read_bytes())
    if set(packed) != set(keys):
        raise ValueError("submit the complete set of anonymous task IDs")
    return packed


def task(work, role, number, *, record):
    folder = work / "prose" / "batches" / str(number)
    sources = roster()
    keys = batch(sources, number)
    inv = {} if role == "inventory" else collect(folder, keys, "inventory")
    answers = collect(folder, keys, role) if record else {}
    previous = None
    for key in keys:
        request = {"source": sources[key][1]}
        if inv:
            request["responses"] = {"inventory": inv[key]}
        draft = extract_contrasts(request)
        intro, body = draft.pending[role].rsplit("\n\n", 1)
        if not record:
            if previous != intro:
                print(intro)
                print("Submit one object per ticket, keyed by the anonymous ticket ID.")
                if inv:
                    print("Omit revision. The transport copies that ID exactly.")
                previous = intro
            print("\n", key, body)
            continue
        answer = answers[key]
        if inv:
            answer.setdefault("revision", draft.revision)
        request.setdefault("responses", {})[role] = answer
        run = extract_contrasts(request)
        if run.status == "invalid":
            raise ValueError((key, [c.error for c in run.calls if c.error]))
    if record:
        print(f"Verified {role} for {len(keys)} tasks.")


def archive_batches(work):
    rows = {}
    items = roster()
    for number in (1, 2, 3):
        folder = work / "prose" / "batches" / str(number)
        keys = batch(items, number)
        responses = {role: collect(folder, keys, role) for role in ROLES}
        for key in keys:
            source = items[key][1]
            raw = {r: data[key] for r, data in responses.items()}
            draft = extract_contrasts(
                {"source": source, "responses": {"inventory": raw["inventory"]}}
            )
            for role in ROLES[1:]:
                raw[role].setdefault("revision", draft.revision)
            run = extract_contrasts({"source": source, "responses": raw})
            run.panel()
            rows[key] = {
                "prompt_sha256": {c.task: c.prompt_sha256 for c in run.calls},
                "responses": raw,
            }
    return rows


def plans(work, archive):
    rows = {}
    items = roster()
    assert items.keys() == archive.keys()
    for ticket, (_, source) in items.items():
        data = archive[ticket]
        extraction = extract_contrasts({"source": source, "responses": data["responses"]})
        assert {c.task: c.prompt_sha256 for c in extraction.calls} == data["prompt_sha256"]
        panel = extraction.panel()
        rows[ticket] = prepare(work / "prose", ticket, panel.readings, both=True)
    save(work / "prose/prepared.json", rows)
    print(len(rows), "panels,", sum(r["questions"] for r in rows.values()), "questions.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["show", "check", "prepare", "replay"])
    parser.add_argument("role", nargs="?", choices=ROLES)
    parser.add_argument("batch", nargs="?", type=int, choices=(1, 2, 3))
    parser.add_argument("--work", type=Path, default=WORK)
    opts = parser.parse_args()
    if opts.mode in ("show", "check"):
        task(opts.work, opts.role, opts.batch, record=opts.mode == "check")
    else:
        if opts.mode == "prepare":
            data = archive_batches(opts.work)
            path = opts.work / "prose/responses.json"
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            print("Response SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            data = read(HERE / "prose.responses.json")
        plans(opts.work, data)


if __name__ == "__main__":
    main()
