"""Batch transport. Preserve question ordering, source data and exact revision stamps."""

from __future__ import annotations

import argparse
from pathlib import Path

from holdsup import ContrastBallot, ContrastPacket, validate_ballot
from holdsup.models import _parse_json

WORK = Path(__file__).resolve().parents[2] / ".holdsup-runs" / "contrast-study"


def packets(folder, keys):
    root = folder / "blind"
    paths = [root / f"{k}.txt" for k in keys] if keys else sorted(root.glob("*.txt"))
    for path in paths:
        instructions, packet = path.read_text().rsplit("\n\n", 1)
        yield path.stem, instructions, ContrastPacket.from_json(packet)


def show(folder, keys, reviewer):
    previous = None
    for key, instructions, packet in packets(folder, keys):
        if previous != instructions:
            print(instructions)
            print(
                f"Reviewer {reviewer}. Use one ordered list of complete answers per document."
            )
            print("The transport handles the revision, reviewer, kind=model and question keys.")
            previous = instructions
        print(f"\nDocument {key}")
        print(packet.model_dump_json(exclude_none=True))


def record(folder, keys, reviewer, path):
    raw = _parse_json(path.read_bytes())
    output = {}
    for key, _, packet in packets(folder, keys):
        rows = raw.pop(key)
        if not isinstance(rows, list) or len(rows) != len(packet.questions):
            raise ValueError(f"wrong number of ordered answers for {key}")
        vote = ContrastBallot.model_validate(
            {
                "revision": packet.revision,
                "reviewer": reviewer,
                "kind": "model",
                "answers": dict(zip(packet.questions, rows, strict=True)),
            }
        )
        validate_ballot(packet, vote)
        output[key] = vote
    if raw:
        raise ValueError(f"unexpected documents {list(raw)}")
    target = folder / "ballots" / reviewer
    target.mkdir(parents=True, exist_ok=True)
    for key, vote in output.items():
        (target / f"{key}.json").write_text(vote.model_dump_json(indent=2) + "\n")
    print(
        "Validated",
        len(output),
        "ballots,",
        sum(len(x.answers) for x in output.values()),
        "answers",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["show", "record"])
    parser.add_argument(
        "study",
        choices=[
            "micro",
            "essays",
            "intro-anchor",
            "prose",
            "anchor",
            "strong",
            "second",
            "merged",
            "extra",
        ],
    )
    parser.add_argument("reviewer", choices=["first", "second", "third"])
    parser.add_argument("keys", nargs="*")
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--batch", type=int, help="one-based group of 15 documents")
    parser.add_argument("--work", type=Path, default=WORK)
    args = parser.parse_args()
    folder = args.work / args.study
    if args.reviewer == "third":
        folder = folder / "adjudication"
    if args.batch is not None:
        if args.batch < 1 or args.keys:
            parser.error("use either an explicit list or a one-based batch number")
        names = sorted(p.stem for p in (folder / "blind").glob("*.txt"))
        args.keys = names[(args.batch - 1) * 15 : args.batch * 15]
        if not args.keys:
            parser.error("empty batch")
    if args.mode == "show":
        show(folder, args.keys, args.reviewer)
    elif args.answers:
        record(folder, args.keys, args.reviewer, args.answers)
    else:
        parser.error("--answers required to record a ballot")
