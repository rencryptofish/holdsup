"""Build a separate, authored 30-passage stress suite. No human validation claimed.

Every endpoint below has an authored verdict, independent of the engine.
The builder has no model access. The reader may receive only the export.
"""

import argparse
import json
from pathlib import Path

from holdsup import (
    Argument,
    Claim,
    FidelityCase,
    FidelityProbe,
    FidelityState,
    FidelitySuite,
    Objection,
    Source,
    Step,
    score_fidelity,
)

HERE = Path(__file__).parent
# Each row is a list of (positive inputs, expected verdict) pairs. Probe
# endpoints are indices into that list, never computed from the submission.
C, U, D = "conditional", "unsupported", "defeated"
PATTERNS = {
    "both": ([("ab", C), ("a", U), ("b", U), ("", U)], [(0, 1), (0, 2), (1, 3)]),
    "either": ([("ab", C), ("a", C), ("b", C), ("", U)], [(0, 1), (0, 2), (0, 3), (1, 3)]),
    "rebut": ([("ab", D), ("a", C), ("b", D), ("", U)], [(0, 1), (0, 2), (2, 3)]),
    "undercut": ([("ab", U), ("a", C), ("b", U), ("", U)], [(0, 1), (0, 2), (1, 3)]),
    "undermine": ([("ab", U), ("a", C), ("b", U), ("", U)], [(0, 1), (0, 2), (1, 3)]),
    "chain": ([("ab", C), ("a", C), ("b", C), ("", U)], [(0, 1), (0, 2), (1, 3)]),
    "shared": (
        [("abc", C), ("ab", C), ("ac", C), ("bc", U), ("a", U)],
        [(0, 1), (0, 2), (0, 3), (0, 4)],
    ),
    "hidden": ([("ab", C), ("a", U), ("b", U), ("", U)], [(0, 1), (0, 2), (2, 3)]),
    "exception": ([("abc", C), ("ab", D), ("ac", C), ("bc", U)], [(0, 1), (0, 2), (0, 3)]),
    "rule": ([("a", C), ("", U)], [(0, 1)]),
}
RATIONALES = {
    "both": "Both arrangements are prerequisites.",
    "either": "Each reason independently suffices.",
    "rebut": "An objection to the thesis can defeat the offered reason.",
    "undercut": "A qualification challenges relevance while leaving the reported fact intact.",
    "undermine": "The source of the direct premise is disputed.",
    "chain": "The intermediate result depends on the first reason, and can also be granted directly.",
    "shared": "Both independent routes require the same enabling condition.",
    "hidden": "The justification needs a reconstructed assumption, absent from the text.",
    "exception": "A later contribution challenges the objection itself.",
    "rule": "The explicit generalization is a warrant for applying the fact to this case.",
}


def case(genre, data):
    topic, pattern, *parts = data
    hidden = pattern == "hidden"

    def decode(line):
        speaker, sep, text = line.partition("|")
        return (speaker, text) if sep else (None, line)

    def claim(line):
        speaker, text = decode(line)
        return Claim(proposition=text, quote=text, speaker=speaker)

    lines = parts[:-1] if hidden else parts.copy()
    # Vary position of the main claim while preserving turn order in debates.
    if genre == "article" and pattern in ("both", "shared", "chain", "rule", "either"):
        lines.append(lines.pop(0))
    if genre == "essay" and pattern in ("both", "shared", "chain", "rule", "either", "hidden"):
        lines.insert(len(lines) - 1 if len(lines) > 2 else len(lines), lines.pop(0))
    source = Source(
        text=("\n" if genre == "debate" else " ").join(s.replace("|", ": ", 1) for s in lines)
    )
    claims = {"main": claim(parts[0]), "a": claim(parts[1])}
    if pattern == "hidden":
        claims["b"] = Claim(proposition=parts[2], origin="reconstructed")
    elif pattern != "rule":
        claims["b"] = claim(parts[2])
    if pattern in ("shared", "exception"):
        claims["c"] = claim(parts[3])

    def route(inputs, *, conclusion="main", rule=None):
        if rule:
            return Step(
                premises=list(inputs),
                conclusion=conclusion,
                warrant=rule,
                warrant_quote=rule,
                warrant_origin="stated",
            )
        return Step(premises=list(inputs), conclusion=conclusion)

    steps = {"s": route("a")}
    objections = {}
    if pattern in ("both", "hidden"):
        steps = {"s": route("ab")}
    elif pattern == "shared":
        steps = {"s": route("ab"), "t": route("ac")}
    elif pattern == "either":
        steps["t"] = route("b")
    elif pattern == "chain":
        steps = {"s": route("a", conclusion="b"), "t": route("b")}
    elif pattern == "rule":
        steps = {"s": route("a", rule=decode(parts[2])[1])}
    else:
        target = {"undercut": "s", "undermine": "a"}.get(pattern, "main")
        kind = "rebut" if pattern == "exception" else pattern
        objections["challenge"] = Objection(by="b", kind=kind, target=target)
        if pattern == "exception":
            objections["answer"] = Objection(by="c", kind="rebut", target="b")
    reference = Argument(
        thesis="main", source=source, claims=claims, steps=steps, objections=objections
    )
    states, pairs = PATTERNS[pattern]
    return FidelityCase(
        split="development",
        genre=genre,
        topic=topic,
        rationale=RATIONALES[pattern],
        reference=reference,
        states={
            f"s{i}": FidelityState(grants=list(inputs), expected=verdict)
            for i, (inputs, verdict) in enumerate(states)
        },
        probes={
            f"p{i}": FidelityProbe(kind=pattern, before=f"s{a}", after=f"s{b}")
            for i, (a, b) in enumerate(pairs)
        },
    )


def build():
    data = json.loads((HERE / "prose_cases.json").read_text())
    return FidelitySuite(
        name="everyday_authored_pilot",
        scope="passage",
        provenance="Thirty authored short English passages with templated reasoning patterns. No independent human adjudication. Development only.",
        cases={row[0]: case(genre, row) for genre, rows in data.items() for row in rows},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--export", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args()
    suite = build()
    if args.export:
        obj = {
            k: v.model_dump(exclude_none=True) for k, v in suite.passages("development").items()
        }
    elif args.check:
        report = score_fidelity(suite, split="development", baseline="reference")
        obj = report.summary.model_dump()
        if report.summary.score != 1:
            raise ValueError("reference replay mismatch")
    else:
        obj = suite.model_dump(exclude_none=True)
    print(json.dumps(obj, indent=2, ensure_ascii=False))
