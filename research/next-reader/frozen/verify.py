"""Check historical fingerprints against the exact sources used in the two experiments."""

import hashlib
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
BASE = FOLDER.parent
ROOT = BASE.parents[1]


def verify():
    for study in ("prospective", "self-check"):
        for line in (BASE / study / "method.sha256").read_text().splitlines():
            expected, name = line.split("  ", 1)
            original = ROOT / name
            if original.name in ("passage_checks.py", "passage_suggestions.py", "grounding.py"):
                original = FOLDER / (original.name + ".txt")
            if hashlib.sha256(original.read_bytes()).hexdigest() != expected:
                raise ValueError(f"method fingerprint differs at {name}")


if __name__ == "__main__":
    verify()
    print("Original methods verified")
