"""Print the experimental reader prompt. No provider calls or scoring."""

from __future__ import annotations

import sys
from pathlib import Path

from holdsup import Source, extract_passage, load_fidelity_suite


def role_prompt(source: Source | str) -> str:
    """Same six demonstrations and role instructions used in both fresh studies."""
    examples = [row.reference for row in load_fidelity_suite().select("development").values()]
    prompt = extract_passage(source, examples=examples).pending["D"]
    head, tail = prompt.split("\n\nStudy how these separate worked examples", 1)
    start = head.index("Give an explicit rule")
    end = head.index("Never invent claims", start)
    instruction = Path(__file__).with_name("contrasts").joinpath("roles.txt").read_text()
    return (
        head[:start]
        + instruction
        + head[end:]
        + "\n\nStudy how these separate worked examples"
        + tail
    )


if __name__ == "__main__":
    print(role_prompt(sys.stdin.read()))
