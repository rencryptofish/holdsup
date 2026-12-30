"""Run HoldsUp's assumption reviewer against a copy of the first series graph."""

from __future__ import annotations

import argparse

from archive import canonical, decode, encode
from cached import memoize_locations
from packets import EFFORT, MODEL, issue
from sources import HERE, PRIVATE, digest, read, save, source
from stress import stress

from holdsup import Analyzer, extract_passage
from holdsup.models import _parse_json


def run(mode):
    article = source("series")
    data = read(HERE / "readings" / "series-A.json")
    row = data["requests"]["R"]
    draft = decode(row["answer"]["graph"], article.text)
    work = PRIVATE / "bridges"
    public = HERE / "assumptions.json"
    replies = {"D": draft}
    if mode == "capture":
        replies["A"] = _parse_json((work / "answer.json").read_bytes())
    elif mode == "verify":
        replies["A"] = decode(read(public)["answer"], article.text)
    case = extract_passage(article, strategy="standard", reviews=["A"], responses=replies)
    if mode == "prepare":
        print(issue(work, case.pending["A"], article.text))
        return
    call = case.calls[-1]
    if call.error:
        raise RuntimeError(call.error)
    if mode == "capture" and call.prompt_sha256 != digest((work / "prompt.txt").read_bytes()):
        raise ValueError("Changed prompt")
    record = {
        "model": MODEL,
        "reasoning_effort": EFFORT,
        "inputs": "series-A selected graph",
        "draft_sha256": digest(canonical(draft)),
        "prompt_sha256": call.prompt_sha256,
        "answer_sha256": digest(call.completion.text),
        "answer": encode(replies["A"], article.text),
    }
    graph = case.readings["A"]
    engine = Analyzer(graph, timeout_ms=60000)
    extra = sorted(replies["A"].get("assumptions", {}))
    if graph.claims.keys() - case.readings["D"].claims.keys() != set(extra):
        raise RuntimeError("Different patch")
    record["additional"] = extra
    record["targets"] = {}
    for target in ("agi", "decade", "super", "realism"):
        result = stress(graph, engine, target)
        required = (
            sorted(set(extra).intersection(result["mandatory"]["on"]))
            if "mandatory" in result
            else None
        )
        restored = engine.robust(
            target=target,
            candidates=sorted(set(result["roots"]) - set(extra)),
            assume=sorted(graph.steps),
            explain=False,
            timeout_ms=60000,
        )
        if not restored.complete:
            raise RuntimeError(restored.partial)
        for witness in restored.witnesses.values():
            witness.replay(engine)
        record["targets"][target] = {
            "minimum": result.get("minimum"),
            "required_extra": required,
            "coverage_without_extra": restored.coverage,
            "coverage": result["coverage"],
        }
        print(target, len(result.get("minimum", [])), required, restored.coverage, flush=True)
    if mode == "capture":
        save(public, record)
    elif read(public) != record:
        raise ValueError("Replay changed")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=["prepare", "capture", "verify"])
    with memoize_locations():
        run(cli.parse_args().mode)
