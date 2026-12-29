"""Prepare anonymized units and archive anonymous responses using a coordinator key."""

import argparse
import hashlib
import json
import random
from pathlib import Path

from holdsup import parse_relations
from holdsup.models import _parse_json


def digest(data):
    return hashlib.sha256(data).hexdigest()


def shuffle(sources, seed):
    rows = [(s, key, g) for s, data in sources.items() for key, g in data.items()]
    random.Random(seed).shuffle(rows)
    keys, lines = {}, []
    for i, (split, k, units) in enumerate(rows, 1):
        key = f"{i:03d}"
        keys[key] = [split, k]
        lines.append(
            key
            + " | "
            + " ".join(
                f"[{n}] {s}" for n, s in sorted(units.items(), key=lambda item: int(item[0]))
            )
        )
    return keys, "\n".join(lines) + "\n"


def collect(sources, key, rows):
    """Convert reader results back to corpus IDs. Never infer a missing prediction."""
    batches = {s: dict.fromkeys(data) for s, data in sources.items()}
    seen, errors = set(), {}
    for line in rows.splitlines():
        if not line.strip():
            continue
        ticket, *reading = line.split()
        if ticket not in key or ticket in seen:
            raise ValueError("unknown or repeated ticket")
        seen.add(ticket)
        s, k = key[ticket]
        try:
            graph = parse_relations(sources[s][k], " ".join(reading))
            batches[s][k] = graph.code()
        except ValueError as exc:
            errors[ticket] = str(exc)
    return batches, {"missing": sorted(key.keys() - seen), "invalid": errors}


def write_json(path, data):
    with path.open("x") as stream:
        print(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False), file=stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["prepare", "seal"])
    parser.add_argument("root", type=Path)
    parser.add_argument("reader")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--splits", nargs="+", default=["old", "new", "extra"])
    args = parser.parse_args()
    w = args.root
    data = {s: _parse_json((w / (s + ".json")).read_bytes()) for s in args.splits}
    folder = w / args.reader
    keys, text = shuffle(data, args.seed)
    path = w / (args.reader + "-key.json")
    if args.operation == "prepare":
        folder.mkdir(mode=0o700)
        write_json(path, keys)
        (folder / "passages.txt").write_text(text)
        return
    if keys != _parse_json(path.read_bytes()) or text != (folder / "passages.txt").read_text():
        raise ValueError("source export or ticket assignment changed")
    raw = (folder / "out.txt").read_bytes()
    batches, errors = collect(data, keys, raw.decode())
    out = w / (args.reader + "-sealed")
    out.mkdir(mode=0o700)
    manifest = {
        "seed": args.seed,
        "input": digest(text.encode()),
        "response": digest(raw),
        "splits": {},
        **errors,
    }
    for name, batch in batches.items():
        dest = out / (name + ".json")
        write_json(dest, batch)
        manifest["splits"][name] = digest(dest.read_bytes())
    write_json(out / "sealed.json", manifest)
    print(json.dumps(manifest))


if __name__ == "__main__":
    main()
