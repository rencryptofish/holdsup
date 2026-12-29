"""Compare a frozen set of readings with the separately obtained microtexts corpus.

Run with a local checkout. No passages or reference annotations are distributed.
Numbers are one-based discourse units. > means support, ! rebuttal, ~ undercut
of the move originating at that unit, + links jointly required premises.
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
from xml.etree import ElementTree

from holdsup import Analyzer, Argument

HERE = Path(__file__).resolve().parent


def reference(root):
    unit = {
        e.get("trg"): e.get("src")[1:] for e in root.findall("edge") if e.get("type") == "seg"
    }
    edges = {e.get("id"): e.attrib for e in root.findall("edge") if e.get("type") != "seg"}
    (thesis,) = set(unit.values()) - {unit[e["src"]] for e in edges.values()}
    moves = {}
    additional = defaultdict(list)
    for e in edges.values():
        if e["type"] == "add":
            additional[e["trg"]].append(unit[e["src"]])
    for name, e in edges.items():
        if e["type"] == "add":
            continue
        kind = {"sup": ">", "exa": ">", "reb": "!", "und": "~"}[e["type"]]
        target = e["trg"]
        dest = unit[edges[target]["src"]] if kind == "~" else unit[target]
        sources = tuple(sorted([unit[e["src"]], *additional[name]]))
        moves[sources] = kind, dest
    return thesis, moves


def predicted(text):
    thesis, *links = text.split()
    moves = {}
    for link in links:
        src, kind, target = re.split("([>!~])", link)
        sources = tuple(sorted(src.split("+")))
        if sources in moves:
            raise ValueError("duplicate predicted move")
        moves[sources] = kind, target
    return thesis, moves


def signature(moves):
    sources = {key: src for src in moves for key in src}
    return {
        (src, kind, sources[dest] if kind == "~" else (dest,))
        for src, (kind, dest) in moves.items()
    }


def unit_symbols(units, document="passage"):
    """Preserve atomic segment identity for the structure-only comparison.

    An EDU can be half a sentence. Reassembling fragments as complete claims
    would introduce unrelated context checks when the task fixes all spans.
    """
    return {k: f"{document} segment {k}." for k in units}


def as_argument(units, thesis, moves):
    """Represent attacks on attacks by requiring an explicit defeater inference."""
    claims = {k: {"proposition": text, "quote": text} for k, text in units.items()}
    steps, objections = {}, {}
    # Ground each move in the segment IDs, independent of submission order.
    names = {k: "move_" + "_".join(src) for src in moves for k in src}
    if (
        set(names) != units.keys() - {thesis}
        or sum(map(len, moves)) != len(names)
        or thesis not in units
    ):
        raise ValueError("a reading must assign exactly one move per non-thesis unit")
    targets = {k: dest for src, (_, dest) in moves.items() for k in src}
    for k in targets:
        seen = set()
        while k != thesis:
            if k in seen or k not in targets:
                raise ValueError("every move must reach the thesis")
            seen.add(k)
            k = targets[k]
    for sources, (kind, dest) in moves.items():
        if dest not in units or (kind == "~" and dest not in names):
            raise ValueError("invalid target")
        i = "_".join(sources)
        key = names[sources[0]]
        if kind == ">":
            steps[key] = {"premises": list(sources), "conclusion": dest}
        else:
            defeat = f"defeat_{i}"
            claims[defeat] = {
                "origin": "reconstructed",
                "proposition": f"Move {i} establishes a defeater.",
            }
            steps[key] = {"premises": list(sources), "conclusion": defeat}
            objections[f"objection_{i}"] = {
                "by": defeat,
                "via": key,
                "kind": "rebut" if kind == "!" else "undercut",
                "target": dest if kind == "!" else names[dest],
            }
    return Argument.from_extraction(
        {"thesis": thesis, "claims": claims, "steps": steps, "objections": objections},
        source=" ".join(units.values()),
    )


def compile_reading(units, thesis, moves):
    argument = as_argument(unit_symbols(units), thesis, moves)
    return Analyzer(argument, {"assumptions": list(argument.steps)})


def compare(path, submission):
    root = ElementTree.parse(path).getroot()
    units = {e.get("id")[1:]: e.text for e in root.findall("edu")}
    gold_thesis, gold = reference(root)
    answer_thesis, answer = predicted(submission)
    engine = compile_reading(units, gold_thesis, gold)
    candidate = compile_reading(units, answer_thesis, answer)
    count = Counter(passages=1, correct_theses=int(gold_thesis == answer_thesis))
    expected, observed = signature(gold), signature(answer)
    count["exact_structures"] = int(gold_thesis == answer_thesis and expected == observed)
    for name, test in [
        ("moves", lambda m: True),
        ("supports", lambda m: m[1] == ">"),
        ("attacks", lambda m: m[1] != ">"),
        ("linked", lambda m: len(m[0]) > 1),
    ]:
        ref = {m for m in expected if test(m)}
        pred = {m for m in observed if test(m)}
        count[f"reference_{name}"] += len(ref)
        count[f"predicted_{name}"] += len(pred)
        count[f"matched_{name}"] += len(pred & ref)
    # Hold inference gates open. Vary direct support only on common leaf units.
    nonleaves = {
        dest for graph in (gold, answer) for kind, dest in graph.values() if kind == ">"
    }
    leaves = sorted(units.keys() - nonleaves - {gold_thesis, answer_thesis})
    for mask in product((False, True), repeat=len(leaves)):
        grants = [key for key, enabled in zip(leaves, mask, strict=True) if enabled]
        labels = [
            e.evaluate(assume=grants, explore=False).claims[gold_thesis].label
            for e in (engine, candidate)
        ]
        count["scenarios"] += 1
        count["matched_labels"] += int(labels[0] == labels[1])
        count["reference_in"] += int(labels[0] == "in")
        count["predicted_in"] += int(labels[1] == "in")
        count["matched_in"] += int(labels[0] == labels[1] == "in")
    return count


def run(corpus, submission):
    predictions = json.loads(submission.read_text(encoding="utf-8"))
    totals = Counter()
    for key, text in predictions.items():
        if not re.fullmatch(r"[bkd]\d{2,3}", key):
            raise ValueError("invalid document ID")
        totals.update(compare(corpus / "corpus" / "en" / f"micro_{key}.xml", text))
    return dict(sorted(totals.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--submission", type=Path, default=HERE / "microtexts.predictions.json")
    args = parser.parse_args()
    print(json.dumps(run(args.corpus, args.submission), indent=2))
