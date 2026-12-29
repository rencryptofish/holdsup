"""Load the archived unedited graph submissions and compare with v1 offline."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from holdsup import Argument, FidelitySuite, extract_passage, score_fidelity

AUDIT = Path(__file__).resolve().parents[2] / "path-audit"
sys.path.insert(0, str(AUDIT))


@dataclass
class Trial:
    label: str
    run: int
    suite: FidelitySuite
    graphs: dict[str, Argument]
    split: str = "held_out"

    def score(self, graphs):
        return score_fidelity(self.suite, {"predictions": graphs}, split=self.split)


def raw_trials(archive="gpt-6.3", arm="roles"):
    from path_inputs import read
    from raw_study import SEEDS, collections, unpack

    root = AUDIT / archive
    suites = collections()
    drafts = unpack(suites, "D", read(root / "drafts.json"))
    reviews = unpack(suites, "M", read(root / "reviews.json"), drafts)
    saved = read(root / "results.json")
    for group, suite in suites.items():
        for run in range(1, len(SEEDS) + 1):
            graphs = {}
            for k, text in suite.passages("held_out").items():
                loc = (run, arm, (group, k))
                responses = {"D": drafts[loc], "M": reviews[loc]}
                readings = extract_passage(text, reviews=["M"], responses=responses).readings
                graphs[k] = readings["M"] or readings["D"]
            batch = Trial(f"{archive}-{arm}-{group}", run, suite, graphs)
            assert (
                batch.score(graphs).prediction_revision
                == saved[group]["runs"][run - 1][arm]["M_revision"]
            )
            yield batch


def authored_trials():
    from path_inputs import inputs

    b = inputs()["authored"]
    yield Trial("authored", 1, b.suite, b.graphs, b.split)


def controlled_trials(arm="roles"):
    from contrasts import FOLDER, SEEDS, fingerprint, jobs, make_suite
    from path_inputs import read

    suite = make_suite()
    saved = read(FOLDER / "manifest.json")
    archive = read(FOLDER / "responses.json")
    packets = list(jobs(suite))
    for run in range(1, len(SEEDS) + 1):
        graphs = {}
        for name, ids, files in packets:
            if name[0] != str(run) or not name.endswith(arm):
                continue
            assert saved[name] == fingerprint(ids, files)
            for ticket, k in ids.items():
                source = suite.cases[k].reference.source
                raw = archive[name][ticket]
                graphs[k] = extract_passage(source, responses={"D": raw}).readings["D"]
        assert graphs.keys() == suite.cases.keys()
        yield Trial(f"contrasts-{arm}", run, suite, graphs)
