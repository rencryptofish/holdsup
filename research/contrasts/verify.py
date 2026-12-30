"""Reproduce archived choices and scores, with no network or model calls."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from prepare import HERE, ROOT, WORK


def verify(work: Path, group: str) -> None:
    work = work.resolve()
    if not __debug__:
        raise ValueError("run with Python assertions enabled")

    def run(script, *args):
        print(f"\nRunning {script}", *args, flush=True)
        subprocess.run(
            [sys.executable, HERE / (script + ".py"), *args, "--work", work],
            cwd=ROOT,
            check=True,
        )

    def match(generated, frozen):
        if (work / generated).read_bytes() != (HERE / frozen).read_bytes():
            raise ValueError(f"differs from {frozen}")
        print("Verified", frozen, flush=True)

    if group in ("microtexts", "all"):
        corpus = work / "arg-microtexts"
        run("prepare", "micro", "--corpus", corpus)
        run("review", "micro", "replay")
        match("micro/review.json", "micro.review.json")
        run("contrast_scores", "--corpus", corpus)
        match("micro/scores.json", "micro.scores.json")
        run("both", "prepare")
        run("both", "replay")
        match("both/extras.json", "both.extras.json")
        match("both/review.json", "both.review.json")
        run("both", "score")
        match("both/scores.json", "both.scores.json")
        run("second", "prepare")
        run("review", "second", "replay")
        match("second/review.json", "second.review.json")
        run("roles", "replay")
        match("roles/predictions.json", "roles.predictions.json")
        run("roles", "score")
        match("roles/scores.json", "roles.scores.json")
        run("second", "score")
        match("second/scores.json", "second.scores.json")
        run("second", "prepare", "--merged")
        run("review", "merged", "replay")
        match("merged/review.json", "merged.review.json")
        run("paths", "freeze")
        match("paths.json", "paths.json")
        run("paths", "score")
        match("paths.scores.json", "paths.scores.json")

    if group in ("prose", "all"):
        for study, script, flags in (
            ("prose", "prose_batch", ()),
            ("anchor", "anchored", ("--anchor",)),
        ):
            run(script, "replay")
            run("review", study, "replay")
            match(f"{study}/review.json", f"{study}.review.json")
            run("prose_results", "seal", *flags)
            match(f"{study}/choices.json", f"{study}.choices.json")
            run("prose_results", "score", *flags)
            match(f"{study}/scores.json", f"{study}.scores.json")
    if group in ("strong", "all"):
        run("strong", "prepare")
        match("strong/queue.json", "strong.queue.json")
        run("strong", "replay")
        match("strong/ballots.json", "strong.ballots.json")
        match("strong/choices.json", "strong.choices.json")
        run("strong_score")
        match("strong/scores.json", "strong.scores.json")
        run("triage")
        match("strong/triage.json", "triage.json")
        run("attack_probe")
        match("attack_probe.json", "attack_probe.json")
    if group in ("prose", "all"):
        run("report")
        match("report.html", "report.html")
    if group in ("essays", "all"):
        run("fresh", "--anchor")
        run("review", "intro-anchor", "replay")
        match("intro-anchor/review.json", "intro-anchor.review.json")
        run("fresh")
        run("prepare", "essays", "--fresh", work / "intro-fresh/panel.json")
        run("review", "essays", "replay")
        match("essays/review.json", "essays.review.json")
        run("repair", "replay")
        match("essays/control/results.json", "essays.control.json")
        run("repair", "replay", "--all-labels")
        match("essays/fit/results.json", "essays.fit.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=["microtexts", "essays", "prose", "strong", "all"])
    parser.add_argument("--work", type=Path, default=WORK)
    opt = parser.parse_args()
    verify(opt.work, opt.group)
