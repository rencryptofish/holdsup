"""Verify the separation of writers and interpreters in the final comparison."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(FOLDER.parent))

from authoring import build, unique  # noqa: E402


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def assemble():
    rows = [FOLDER / f"author{n}.json" for n in range(1, 7)]
    for i, path in enumerate(rows):
        texts = read(path)
        genre = ("article", "essay", "debate")[i % 3]
        want = Counter(article=2, essay=2, debate=2)
        want[genre] += 1
        if Counter(t["genre"] for t in texts) != want:
            raise ValueError(f"genre assignment changed for {path}")
        if i < 3:
            prose = read(FOLDER / f"prose{i + 1}.json")
            for original, record in zip(prose, texts, strict=True):
                joiner = "\n" if record["genre"] == "debate" else " "
                restored = joiner.join(record["lines"].values())
                if original != {
                    "topic": record["topic"],
                    "genre": record["genre"],
                    "text": restored,
                }:
                    raise ValueError(f"text or metadata changed in {path}")
    suite = build(rows, name="validation", prefix="v")
    if len({src.text for src in suite.passages().values()}) != 42:
        raise ValueError("passages must be distinct")
    return suite.model_dump_json(indent=2, exclude_none=True, exclude_defaults=True) + "\n"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    data = assemble()
    target = FOLDER.parent / "validation.json"
    if cli.parse_args().check:
        if target.read_text() != data:
            raise SystemExit("suite mismatch")
    else:
        with target.open("x") as file:
            file.write(data)
