"""Make a standalone case explorer from exact v1 replays of the saved answers."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from ablate import short_runs
from attacks.archive import raw_trials
from blend_study import generate as blend_runs
from checked_study import ROOT, readings
from reader_study import BASE, graph_runs, read, summarize

from holdsup import score_fidelity, suggest_passage_edits
from holdsup.extraction import _measure


def shape(graph):
    """Store original IDs and dependencies so users can trace an interpretation offline."""
    return {
        "thesis": graph.thesis,
        "claims": {
            k: [
                v.proposition,
                v.origin == "reconstructed",
                v.speaker,
                v.meaning.modality if v.meaning else None,
            ]
            for k, v in graph.claims.items()
        },
        "steps": {
            k: [v.premises, v.conclusion, v.backing, v.warrant] for k, v in graph.steps.items()
        },
        "attacks": {k: [v.by, v.kind, v.target, v.via] for k, v in graph.objections.items()},
    }


def reference(case, scored):
    return {
        "topic": case.topic,
        "genre": case.genre,
        "text": case.reference.source.text,
        "rationale": case.rationale,
        "thesis": case.reference.thesis,
        "graph": shape(case.reference),
        "claims": {k: c.proposition for k, c in case.reference.claims.items()},
        "probes": {
            k: [t.before, t.after, t.changed_inputs, t.decisive]
            for k, t in scored.trials.items()
        },
        "states": {
            k: [s.verdict, s.reasons, case.states[k].grants, case.states[k].contradicts]
            for k, s in scored.expected.items()
        },
        "arms": defaultdict(list),
    }


def detail(key, ref, graph, scored):
    # v1 records exact reason strings in the reference vocabulary, which lets
    # the viewer show the actual differences without recreating the solver.
    observed = {}
    for name, trace in scored.observed.items():
        correct = scored.expected[name]
        new, old = set(trace.reasons), set(correct.reasons)
        if trace.verdict != correct.verdict or new != old:
            observed[name] = [trace.verdict, sorted(old - new), sorted(new - old)]
    result = {
        "trials": {
            k: [t.verdicts, t.paths, t.meaning_issues, t.false_supports, t.negative_endpoints]
            for k, t in scored.trials.items()
        },
        "changed": observed,
        "status": scored.status,
    }
    if graph is not None:
        result["graph"] = shape(graph)
        m = _measure(key, "primary", ref, graph, [], {})
        result["extra"] = {
            m.claims[k]: c.proposition
            for k, c in graph.claims.items()
            if m.claims[k] not in ref.claims
            or (
                c.origin == "reconstructed"
                and c.proposition != ref.claims[m.claims[k]].proposition
            )
        }
        result["notes"] = sorted(
            set(
                f"{e.item} · {e.detail}"
                for e in scored.reading.errors
                if e.category in ("meaning", "coverage")
            )
        )
    return result


def campaigns(choice):
    for t in raw_trials():
        yield "roles", t.label.split("-")[-1], t.suite, t.run, t.graphs, None
    for folder, readers in (
        ("", ("focused", choice)),
        ("transfer", ("roles", "focused", choice)),
        ("validation", ("roles", choice)),
        ("prospective", ("roles",)),
        ("routing", (choice,)),
    ):
        for reader in dict.fromkeys(readers):
            archive = BASE / folder / reader
            if not (archive / "results.json").exists():
                raise ValueError(f"missing {archive}")
            scores = read(archive / "results.json")
            for group, suite, n, graphs, _ in graph_runs(archive):
                yield reader, group, suite, n, graphs["M"], scores[group]["runs"][n - 1]
                if group == "prospective" and reader == "roles":
                    options = read(archive.parent / "suggestions.json")["options"]
                    for option in ("metadata", "rules"):
                        saved = options[option]["runs"][n - 1]
                        changed = {
                            k: suggest_passage_edits(
                                g, include_rules=option == "rules"
                            ).argument
                            for k, g in graphs["M"].items()
                            if g
                        }
                        yield (
                            option,
                            group,
                            suite,
                            n,
                            changed,
                            {"M_revision": saved["revision"], "M": saved["summary"]},
                        )
    combined = read(BASE / "blend" / "known" / "results.json")
    for group, suite, n, graphs, _, _ in blend_runs("known"):
        row = combined[group]["runs"][n - 1]
        yield (
            "blend",
            group,
            suite,
            n,
            graphs,
            {"M_revision": row["revision"], "M": row["summary"]},
        )
    for collection in ("known", "transfer", "validation", "prospective"):
        saved = read(ROOT / collection / "results.json")
        for group, suite, n, stages, _ in readings(collection):
            row = saved[group]["final"]["runs"][n - 1]
            yield (
                "checked",
                group,
                suite,
                n,
                stages["final"],
                {"M_revision": row["revision"], "M": row["summary"]},
            )
    for group in ("validation", "prospective"):
        simple = read(BASE / "ablation" / group / "results.json")["no_tests"]["runs"]
        for n, suite, graphs, _ in short_runs(group):
            row = simple[n - 1]
            yield (
                "short",
                group,
                suite,
                n,
                graphs,
                {"M_revision": row["revision"], "M": row["summary"]},
            )


def compile_data(choice):
    out = defaultdict(dict)
    for reader, group, suite, n, graphs, stored in campaigns(choice):
        report = score_fidelity(suite, {"predictions": graphs})
        if stored:
            assert report.prediction_revision == stored["M_revision"]
            assert summarize(report) == stored["M"]
        for k, row in report.cases.items():
            original = suite.cases[k]
            item = out[group].setdefault(k, reference(original, row))
            assert item["text"] == original.reference.source.text
            arm = item["arms"][reader]
            assert len(arm) == n - 1
            arm.append(detail(k, original.reference, graphs.get(k), row))
    flags = read(BASE / "triage" / "results.json")["readings"]
    route = read(BASE / "routing" / "results.json")["selection"]
    for name, group in out.items():
        for key, row in group.items():
            assert all(len(arm) == 3 for arm in row["arms"].values())
            triple = [
                x["triple"] for x in flags if x["collection"] == name and x["case"] == key
            ]
            assert len(triple) == 3 and len(set(triple)) == 1
            row["agreement"] = triple[0]
            row["routes"] = {
                mode: [key in item["switches"][mode] for item in route[name]]
                for mode in ("match", "always")
            }
    return {"selected": choice, "corpora": out}


def render(data):
    source = (BASE / "explorer.html").read_text()
    # Ensure no passage, claim or model output can close the data element.
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    return source.replace("__PAYLOAD__", encoded)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--output", default=BASE / "report.html", type=Path)
    args = cli.parse_args()
    choice = read(BASE / "final-selection.json")["profile"]
    page = render(compile_data(choice))
    if args.check:
        if page != args.output.read_text():
            raise SystemExit(f"Stale explorer {args.output}")
    else:
        args.output.write_text(page)
