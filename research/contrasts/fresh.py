"""Verify the introduction's independent inventory and three graph proposals."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from prepare import HERE, WORK, prepare, read, save

from holdsup import extract_contrasts

sys.path.insert(0, str(HERE.parent / "sa-astra-high"))
from archive import decode, encode
from sources import digest, source


def run(work: Path, capture: bool, anchored: bool) -> None:
    folder = work / ("intro-anchor" if anchored else "intro-fresh")
    folder.mkdir(exist_ok=True, parents=True)
    article = source("intro")
    archive = HERE / ("intro-anchor.responses.json" if anchored else "fresh.responses.json")
    if capture:
        if archive.exists():
            raise ValueError("refusing to replace a frozen response")
        tasks = (["D", "M"] if anchored else ["inventory", "reading_1"]) + [
            "reading_2",
            "reading_3",
        ]
        saved = {"source_sha256": digest(article.text), "requests": {}}
        if anchored:
            saved["rejected_M"] = read(folder / "M.first.json")
        for task in tasks:
            data = read(folder / f"{task}.json")
            encoded = encode(data, article.text)
            assert decode(encoded, article.text) == data
            saved["requests"][task] = {
                "prompt_sha256": digest((folder / f"{task}.txt").read_text()),
                "answer_sha256": digest(json.dumps(data, ensure_ascii=False)),
                "answer": encoded,
            }
    else:
        saved = read(archive)
    if saved["source_sha256"] != digest(article.text):
        raise ValueError("the introduction changed")
    requests = saved["requests"]
    answers = {k: decode(v["answer"], article.text) for k, v in requests.items()}
    if anchored:
        failed = extract_contrasts(
            {
                "source": article,
                "strategy": "dependencies",
                "responses": {"D": answers["D"], "M": saved["rejected_M"]},
            }
        )
        if (
            failed.status != "invalid"
            or failed.calls[-1].error
            != "expected one unqualified, matching degree of certainty"
        ):
            raise ValueError("the archived ambiguous certainty reply was not rejected")
    run = extract_contrasts(
        {
            "source": article,
            "responses": answers,
            "strategy": "dependencies" if anchored else "inventory",
        }
    )
    if run.status != "ready" or [call.task for call in run.calls] != list(requests):
        raise ValueError("incomplete inventory or graph proposals")
    for call in run.calls:
        record = requests[call.task]
        if call.prompt_sha256 != record["prompt_sha256"]:
            raise ValueError(f"{call.task} prompt differs")
        if not call.completion or digest(call.completion.text) != record["answer_sha256"]:
            raise ValueError(f"{call.task} response differs")
    if capture:
        archive.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n")
    panel = run.panel()
    (folder / "panel.json").write_text(panel.model_dump_json(indent=2) + "\n")
    if anchored:
        info = prepare(folder, "intro", panel.readings, both=True)
        save(folder / "prepared.json", {"intro": info})
        print("Questions", info["questions"], "of", info["available"])
    print(
        "Replayed inventory and readings", {k: len(g.steps) for k, g in panel.readings.items()}
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--capture", action="store_true")
    cli.add_argument("--anchor", action="store_true")
    cli.add_argument("--work", type=Path, default=WORK)
    opts = cli.parse_args()
    run(opts.work, opts.capture, opts.anchor)
