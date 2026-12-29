"""Pinned passage readings and the decisions available from a draft alone."""

from __future__ import annotations

import hashlib
import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from holdsup import Argument, FidelityResult, FidelitySubmission, FidelitySuite, score_fidelity

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ARCHIVE = HERE.parent / "ensemble"
PANEL_GROUPS = ("natural", "existing", "authored")
TREATMENTS = "RVLB"
CHOICES = {
    "R": ("input", "warrant"),
    "V": ("open", "gated"),
    "L": ("undermine", "rebut"),
    "B": ("premise", "backing"),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def dump(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


@dataclass
class Batch:
    suite: FidelitySuite
    split: str
    submission: FidelitySubmission
    graphs: dict[str, Argument]
    baseline: FidelityResult

    def score(self, graphs):
        return score_fidelity(self.suite, {"predictions": graphs}, split=self.split)


def inputs():
    # Use the earlier study's prompt hashes and parser, including its failure policy.
    sys.path.insert(0, str(ARCHIVE))
    try:
        from patch_study import project, studies
    finally:
        sys.path.pop(0)
    suites = studies()
    archive = read(ARCHIVE / "patch-predictions.json")
    saved = read(ARCHIVE / "patch-results.json")
    out = {}
    for batch in ("fresh", "history"):
        columns = project(suites, archive, batch)[0]
        for group in columns:
            name = "previous" if group == "existing" and batch == "history" else group
            suite, split = suites[group]
            sub = FidelitySubmission.model_validate(columns[group]["M"])
            score = score_fidelity(suite, sub, split=split)
            old = saved[batch][group]
            if (
                score.suite_revision != old["suite_revision"]
                or score.prediction_revision != old["readers"]["M"]["prediction_revision"]
            ):
                raise ValueError(f"Revision drift for {name}")
            if name in {"natural", "previous"}:
                label = "natural" if name == "natural" else "focused"
                fixed = ROOT / "benchmarks" / f"fidelity.{label}.json"
                if sub != FidelitySubmission.from_json(fixed.read_bytes()):
                    raise ValueError(f"Saved benchmark disagrees for {name}")
            graphs = {
                k: Argument.from_extraction(item, source=suite.cases[k].reference.source)
                for k, item in sub.predictions.items()
            }
            if (
                sub.decisions
                or set(graphs) != set(suite.select(split))
                or score.summary.invalid
            ):
                raise ValueError(
                    "This audit requires one valid unadjudicated draft per passage"
                )
            out[name] = Batch(suite, split, sub, graphs, score)
    return {k: out[k] for k in (*PANEL_GROUPS, "previous")}


@dataclass(frozen=True)
class Site:
    kind: str
    item: str
    link: str
    current: str

    def question(self, graph):
        def claim(key):
            return graph.claims[key].proposition

        def route(sid):
            step = graph.steps[sid]
            return {
                "reasons": [claim(x) for x in step.inputs if x != self.link],
                "conclusion": claim(step.conclusion),
            }

        if self.kind in {"R", "B"}:
            local = {"statement": claim(self.link), **route(self.item)}
        else:
            attack = graph.objections[self.item]
            target = route(attack.target) if attack.kind == "undercut" else claim(attack.target)
            local = {"challenge": claim(attack.by), "target": target}
            if self.kind == "V":
                local["argument_for_challenge"] = route(self.link)
        return {"task": self.kind, "passage": graph.source.text, **local}


def sites(graph):
    """Only inspect the submitted graph. Skip ambiguous quoted anchors and duplicates in use."""
    incoming = defaultdict(list)
    used = {graph.thesis}
    for sid, s in graph.steps.items():
        incoming[s.conclusion].append(sid)
        used.update([s.conclusion, *s.inputs])
    for obj in graph.objections.values():
        used.update([obj.by, obj.target])
    for sid, s in graph.steps.items():
        if (
            s.warrant_origin == "stated"
            and s.warrant
            and s.warrant_quote == s.warrant
            and graph.source.text.count(s.warrant) == 1
        ):
            matches = [
                c
                for c, q in graph.claims.items()
                if q.origin == "stated" and q.quote == q.proposition == s.warrant
            ]
            if len(matches) == 1 and matches[0] not in used:
                yield Site("R", sid, matches[0], "warrant")
        for c in s.inputs:
            if graph.claims[c].origin == "reconstructed":
                yield Site("B", sid, c, "backing" if c in s.backing else "premise")
    for oid, o in graph.objections.items():
        if len(incoming[o.by]) == 1:
            yield Site("V", oid, incoming[o.by][0], "gated" if o.via else "open")
        if (
            o.kind in {"rebut", "undermine"}
            and not incoming[o.target]
            and o.target != graph.thesis
        ):
            yield Site("L", oid, o.target, o.kind)


def apply(graph, choices, control=None):
    """Change submitted fields only. Controls keep the quotation or drop it without linking."""
    out = graph.model_copy(deep=True)
    if control not in {None, "retain", "drop"}:
        raise ValueError("Unknown rule control")
    for site, choice in choices.items():
        if choice not in CHOICES[site.kind]:
            raise ValueError("Unknown answer")
        if choice == site.current:
            continue
        key, link = site.item, site.link
        if site.kind == "R":
            s = out.steps[key]
            if control != "drop":
                s.premises.append(link)
            if control != "retain":
                s.warrant = s.warrant_quote = s.warrant_selector = None
                s.warrant_origin = "reconstructed"
        elif site.kind == "V":
            out.objections[key].via = link if choice == "gated" else None
        elif site.kind == "L":
            out.objections[key].kind = choice
        else:
            s = out.steps[key]
            old, new = (
                (s.backing, s.premises) if choice == "premise" else (s.premises, s.backing)
            )
            old.remove(link)
            new.append(link)
    return Argument.model_validate(out)


def switches(graph, active, control=None):
    return apply(
        graph,
        {site: CHOICES[site.kind][0] for site in sites(graph) if site.kind in active},
        control,
    )
