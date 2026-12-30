"""Make independent, source-only requests through the installed HoldsUp reader."""

from __future__ import annotations

import argparse
from pathlib import Path

from cached import memoize_locations
from sources import HERE, NAMES, PRIVATE, digest, read, save, source

from holdsup import extract_passage, extract_with_checks
from holdsup.models import _parse_json

ARMS = ("A", "B", "C", "dependencies")
MODEL = "gpt-6.3-astra"
EFFORT = "high"


def folder(key, arm, task):
    return PRIVATE / "packets" / f"{key}-{arm}-{task}"


def issue(where: Path, prompt, text):
    where.mkdir(exist_ok=True, mode=0o700, parents=True)
    for name, content in (("prompt.txt", prompt), ("source.txt", text)):
        file = where / name
        if file.exists():
            if file.read_text() != content:
                raise ValueError(f"Changed prompt {where}")
        else:
            file.write_text(content)
    return digest(prompt)


def ask(key, arm, replies):
    src = source(key)
    if arm == "dependencies":
        return extract_passage(src, strategy="dependencies", reviews=["M"], responses=replies)
    return extract_with_checks(src, responses=replies)


def load(key, arm, additional=True):
    path = folder(key, arm, "D")
    replies = {"D": _parse_json((path / "answer.json").read_bytes())}
    task = "M" if arm == "dependencies" else "R"
    follow = folder(key, arm, task) / "answer.json"
    if additional and follow.exists():
        replies[task] = _parse_json(follow.read_bytes())
    return replies


def prepare():
    settings = {
        "model": MODEL,
        "reasoning_effort": EFFORT,
        "runner": "Codex subagents",
        "fork_turns": "none",
        "drafts": {},
    }
    for key in NAMES:
        for arm in ARMS:
            p = folder(key, arm, "D")
            task = ask(key, arm, {})
            settings["drafts"][p.name] = issue(p, task.pending["D"], source(key).text)
    path = HERE / "settings.json"
    if path.exists():
        if read(path) != settings:
            raise ValueError("Different settings or requests")
    else:
        save(path, settings)


def combined():
    key = "series"
    p = folder(key, "A", "D")
    request = ask(key, "A", {}).pending["D"]
    record = {
        "model": MODEL,
        "reasoning_effort": EFFORT,
        "runner": "Codex subagent",
        "fork_turns": "none",
        "pages": NAMES,
        "source_sha256": digest(source(key).text),
        "prompt_sha256": issue(p, request, source(key).text),
    }
    for arm in ("B", "C"):
        if issue(folder(key, arm, "D"), request, source(key).text) != record["prompt_sha256"]:
            raise ValueError("Different joint request")
    path = HERE / "series.json"
    if path.exists():
        if read(path) != dict(record, pages=list(NAMES)):
            raise ValueError("Combined request changed")
    else:
        save(path, record)


def inspect(only):
    for key in (*NAMES, "series"):
        for arm in ARMS if key != "series" else ARMS[:3]:
            p = folder(key, arm, "D")
            if only and p.name not in only:
                continue
            if not (p / "answer.json").exists():
                continue
            reply = load(key, arm)
            result = ask(key, arm, reply)
            task = "M" if arm == "dependencies" else "R"
            if task in result.pending:
                issue(folder(key, arm, task), result.pending[task], source(key).text)
            if arm == "dependencies":
                graph = result.readings.get("M") or result.readings.get("D")
                issues = []
            else:
                graph = result.argument
                issues = result.readings[result.selected].issues if result.selected else []
            print(
                p.name,
                len(graph.claims) if graph else "-",
                len(graph.steps) if graph else "-",
                len(graph.objections) if graph else "-",
                "pending",
                list(result.pending),
                "issues",
                issues,
                "errors",
                [c.error[:130] for c in result.calls if c.error],
                flush=True,
            )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("mode", choices=["prepare", "inspect"])
    cli.add_argument("names", nargs="*")
    args = cli.parse_args()
    if args.mode == "prepare":
        prepare()
        combined()
    else:
        with memoize_locations():
            inspect(args.names)
