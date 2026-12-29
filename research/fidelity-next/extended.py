"""Separate, harder Part 2 slices. Never expose the supplied implicit thesis to a reader."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

from compare import outcomes
from transfer import compatible, corpus_all, run

from holdsup.models import Day, Model, Text, _parse_json
from holdsup.provenance import _digest


class ThesisAnswer(Model):
    reading: Text
    thesis_text: Text


class ThesisDecision(Model):
    revision: Text
    equivalent: bool
    reviewer: Text
    reviewed_on: Day
    reason: Text


def visible(root):
    """Expose every visible text segment, including unassigned context, in document order."""
    rows = [e for e in root.findall("edu") if e.get("implicit") != "true"]
    return {str(i): e.text for i, e in enumerate(rows, 1)}


def align(root):
    """Collapse all spans of an argument unit in source order. Number an implicit unit last."""
    mapping = {
        e.get("src"): e.get("trg") for e in root.findall("edge") if e.get("type") == "seg"
    }
    spans = defaultdict(list)
    hidden = []
    for edu in root.findall("edu"):
        group = mapping.get(edu.get("id"))
        if edu.get("implicit") == "true":
            hidden.append((group, edu.text))
        elif group is not None:
            spans[group].append(edu.text)
    if hidden:
        if len(hidden) != 1 or hidden[0][0] in spans:
            raise ValueError("expected one separate implicit unit")
        spans[hidden[0][0]].append(hidden[0][1])
    if spans.keys() != {a.get("id") for a in root.findall("adu")}:
        raise ValueError("incomplete span mapping")
    graph = ET.Element("arggraph", root.attrib)
    for i, (key, values) in enumerate(spans.items(), 1):
        attrs = {"id": f"e{i}"}
        if hidden and i == len(spans):
            attrs["implicit"] = "true"
        ET.SubElement(graph, "edu", attrs).text = " ".join(values)
        ET.SubElement(graph, "adu", {"id": key})
        ET.SubElement(
            graph, "edge", {"id": f"align_{i}", "src": f"e{i}", "type": "seg", "trg": key}
        )
    for edge in root.findall("edge"):
        if edge.get("type") != "seg":
            ET.SubElement(graph, "edge", edge.attrib)
    if hidden and any(e.get("src") == hidden[0][0] for e in graph.findall("edge")):
        raise ValueError("implicit unit is not the main claim")
    return graph


def subset(corpus, group):
    chosen = {
        k: g
        for k, g in corpus_all(corpus).items()
        if not compatible(g)
        and (g.find("edu[@implicit='true']") is not None) == (group == "implicit")
    }
    if len(chosen) != {"multiple": 23, "implicit": 34}[group]:
        raise ValueError("unexpected extra slice")
    return chosen


def prepare(roots, data, decisions=None):
    """Build a private reviewer packet and optionally apply external decisions."""
    if not isinstance(data, dict) or data.keys() - roots.keys():
        raise ValueError("expected a mapping of supplied IDs")
    if decisions is not None and not isinstance(decisions, dict):
        raise ValueError("expected separate thesis decisions")
    answers, packet = {}, {}
    for k, value in data.items():
        if value is None:
            continue
        try:
            answer = ThesisAnswer.model_validate(value)
        except ValueError:
            answers[k] = "invalid"
            continue
        gold = roots[k].find("edu[@implicit='true']").text
        source = visible(roots[k])
        revision = _digest([k, source, gold, answer])
        packet[k] = {
            "visible": source,
            "reference": gold,
            "proposed": answer.thesis_text,
            "revision": revision,
        }
        if decisions is not None and k in decisions:
            decision = ThesisDecision.model_validate(decisions[k])
            if decision.revision != revision:
                raise ValueError("stale thesis decision")
            if decision.equivalent:
                answers[k] = answer.reading
    if decisions is not None and (
        not isinstance(decisions, dict) or decisions.keys() - packet.keys()
    ):
        raise ValueError("unexpected decisions")
    return answers, packet


def evaluate(roots, kind, submission=None):
    rationale = (
        "Implicit thesis, meaning reviewed separately, supplied segmentation."
        if kind == "implicit"
        else "Explicit thesis, multiple or unassigned source spans, supplied segmentation."
    )
    return run(roots, submission, name=f"microtexts_part2_{kind}_v1", rationale=rationale)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--slice", choices=["implicit", "multiple"], required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--raw", action="store_true")
    action.add_argument("--export", action="store_true")
    action.add_argument("--reference", action="store_true")
    action.add_argument(
        "--packet", type=Path, help="sealed predictions for private thesis review"
    )
    action.add_argument("--submission", type=Path)
    parser.add_argument("--decisions", type=Path)
    args = parser.parse_args()
    try:
        originals = subset(args.corpus, args.slice)
        roots = {k: align(g) for k, g in originals.items()}
        if args.raw or args.export:
            data = {k: visible(g) for k, g in (originals if args.raw else roots).items()}
        elif args.packet:
            if args.slice != "implicit":
                raise ValueError("thesis review is for implicit texts")
            _, data = prepare(roots, _parse_json(args.packet.read_bytes()))
        else:
            guesses = None
            if args.submission:
                guesses = _parse_json(args.submission.read_bytes())
                if not isinstance(guesses, dict):
                    raise ValueError("expected a submission object")
                if args.slice == "implicit":
                    if not args.decisions:
                        raise ValueError(
                            "supply separate dated decisions for reconstructed theses"
                        )
                    guesses, _ = prepare(
                        roots, guesses, _parse_json(args.decisions.read_bytes())
                    )
            report = evaluate(roots, args.slice, guesses)
            data = {
                "run": report.run,
                "suite": report.suite,
                "suite_revision": report.suite_revision,
                "arguments": len(roots),
                "probes": report.summary.probes.total,
                "topics": len({g.get("topic_id") for g in roots.values()}),
                **outcomes(report),
            }
        print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
