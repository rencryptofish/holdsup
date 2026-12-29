"""Rebuild the untouched test of suggestions directly from all six authors."""

from __future__ import annotations

import argparse
import hashlib
import sys
from collections import Counter
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(FOLDER.parent))

from authoring import build  # noqa: E402
from reader_study import pools  # noqa: E402


def assemble():
    rows = [FOLDER / f"author{n}.json" for n in range(1, 7)]
    suite = build(rows, name="prospective", prefix="p")
    known = {
        tuple(src.text.casefold().split())
        for name in ["known", "transfer", "validation"]
        for data in pools(name).values()
        for src in data.passages().values()
    }
    assert len(known) == 126
    assert not known.intersection(
        tuple(s.text.casefold().split()) for s in suite.passages().values()
    )
    for index in range(6):
        section = [c for k, c in suite.cases.items() if int(k[1]) == index + 1]
        want = Counter(article=2, essay=2, debate=2)
        want[("article", "essay", "debate")[index % 3]] += 1
        assert Counter(c.genre for c in section) == want
        assert all(
            sum(q.origin == "reconstructed" for q in c.reference.claims.values()) <= 1
            for c in section
        )
    encoded = suite.model_dump_json(indent=2, exclude_none=True, exclude_defaults=True) + "\n"
    files = {
        p.name: p.read_bytes() for p in [FOLDER / "plan.md", FOLDER / "method.sha256", *rows]
    }
    files["../prospective.json"] = encoded.encode()
    checksums = "".join(f"{hashlib.sha256(b).hexdigest()}  {k}\n" for k, b in files.items())
    return encoded, checksums


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    suite, fingerprint = assemble()
    for name, out in [("../prospective.json", suite), ("inputs.sha256", fingerprint)]:
        dest = FOLDER / name
        if args.check:
            if dest.read_text() != out:
                raise SystemExit(f"{dest} has changed")
        else:
            with dest.open("x") as stream:
                stream.write(out)
