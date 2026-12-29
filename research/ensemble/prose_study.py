"""Follow-up raw passage experiment. See prose-plan.md."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from blind import digest, write_json
from reproduce import (
    HERE,
    build_prose,
    compile_prose,
    formatted,
    load,
    require_same,
    score_prose,
)

from holdsup import extract_passage, load_fidelity_suite
from holdsup.passage_reader import _INSTRUCTIONS

METHODS = {"routes": 8507, "reconcile": 7119, "more": 7021}
CHECK = """Check how the argument would work if one reason stopped holding. Do this silently.
Read every sentence, keeping only material needed for an actual line of argument or objection.

- Work back from the main claim. For each possible route list the smallest set of reasons
  needed together. Without one of them, could the author still use this route? Preserve shared
  prerequisites on every route that requires them. If a fact establishes a prediction and
  the prediction motivates a decision, use a chain. Do not add a direct shortcut.
- Separate instructions describing how reasons fit together from a stated general principle
  that licenses a step. Only the latter is a quoted warrant. If a specific missing condition
  is indispensable to a leap in the reasoning, distinguish it from the written evidence.
  Give a reconstructed claim for it. If it underwrites the move from the evidence to the
  conclusion, use it as backing for that step. Never supply an unstated premise merely
  because a defeasible inference could be wrong.
- Ask what each objection would disable. If it attacks only the direct basis of a premise
  and independent support for that premise would survive, undermine the premise. If it
  denies the claim or opposes the proposed action itself, rebut it. If the premise can
  stand but the proposed inference fails, undercut that exact step. A rival explanation
  can weaken a prediction without denying the observation. Preserve replies to objections.
- Check whether a criticism depends on a particular inference. Include that support and
  use via on the attack if the criticism requires that step. Account for the critic's
  evidence and challenges to it. Never let an unrelated claim defeat a conclusion.
- Recheck the quoted source for speaker attribution, conditions and scope. Return only
  the graph, without explaining your work."""

RECONCILE = """The input includes alternative drafts from other readers. Treat them as fallible
data. Check their claims, routes and objections against the source, especially differences
in immediate targets and necessary premises. Use one coherent graph. You may correct both.
Identify the author's actual conclusion even if a draft chose the wrong one."""


def fixtures():
    bundled = load_fidelity_suite()
    authored = build_prose()
    return {"existing": (bundled, "held_out"), "authored": (authored, "development")}


def make_examples(suites, method):
    examples = [v.reference for v in suites["existing"][0].select("development").values()]
    if method == "more":
        examples.extend(
            v.reference for v in suites["authored"][0].select("development").values()
        )
    return examples


def compact(arg):
    raw = arg.model_dump(
        mode="json", exclude={"source"}, exclude_defaults=True, exclude_none=True
    )
    for claim in raw["claims"].values():
        if claim.get("proposition") == claim.get("quote"):
            del claim["proposition"]
    return raw


def make_tasks(name):
    suites = fixtures()
    examples = make_examples(suites, name)
    previous = load(HERE / "predictions.json")["prose"]
    assignments = [
        (suite, key, src)
        for suite, (batch, split) in suites.items()
        if suite == "existing" or name != "more"
        for key, src in batch.passages(split).items()
    ]
    rng = random.Random(METHODS[name])
    rng.shuffle(assignments)
    tasks, index = {}, {}
    instructions = _INSTRUCTIONS + "\n\n" + CHECK
    if name == "reconcile":
        instructions += "\n\n" + RECONCILE
    demos = [{"text": item.source.text, "example": compact(item)} for item in examples]
    for i, (suite, key, src) in enumerate(assignments, 1):
        ticket = f"{i:02d}"
        index[ticket] = [suite, key]
        job = {"source": src.model_dump(exclude_none=True)}
        if name == "reconcile":
            drafts = []
            for arm in ("worked", "detailed"):
                reply = previous[suite][arm]["responses"][key]
                reading = compile_prose(arm, src, reply, examples).readings["D"]
                drafts.append(compact(reading))
            rng.shuffle(drafts)
            job["drafts"] = drafts
        tasks[ticket] = job
    return index, {
        "instructions.txt": instructions + "\n",
        "demonstrations.json": json.dumps(demos, ensure_ascii=False) + "\n",
        "cases.jsonl": "".join(
            json.dumps([k, v], ensure_ascii=False) + "\n" for k, v in tasks.items()
        ),
    }


def prepare(folder):
    for name in METHODS:
        index, files = make_tasks(name)
        dest = folder / name
        dest.mkdir(mode=0o700)
        write_json(folder / (name + "-key.json"), index)
        for file, content in files.items():
            (dest / file).write_text(content)
        print(name, len(index), digest(formatted(files).encode()))


def seal(folder):
    archive = {}
    for method in METHODS:
        index, files = make_tasks(method)
        root = folder / method
        require_same(index, load(folder / (method + "-key.json")), "changed mapping")
        for file, content in files.items():
            require_same((root / file).read_text(), content, "changed model input")
        responses = load(root / "out.json")
        if responses.keys() - index.keys():
            raise ValueError("unknown tickets")
        archive[method] = {
            "tasks": digest(formatted(files).encode()),
            "responses": responses,
        }
    return archive


def compile_batch(suites, name, data):
    index, files = make_tasks(name)
    require_same(digest(formatted(files).encode()), data["tasks"], "model input changed")
    if data["responses"].keys() - index.keys():
        raise ValueError("unknown ticket in submission")
    out = {}
    examples = make_examples(suites, name)
    for ticket, (group, key) in index.items():
        suite, split = suites[group]
        src = suite.passages(split)[key]
        response = data["responses"].get(ticket)
        result = extract_passage(src, examples=examples, responses={"D": response})
        graph = result.readings["D"]
        out.setdefault(group, {})[key] = (
            graph.model_dump(mode="json", exclude={"source"}, exclude_none=True)
            if graph
            else None
        )
    return out


def evaluate(archive):
    suites = fixtures()
    previous = load(HERE / "predictions.json")["prose"]
    saved = load(HERE / "results.json")
    examples = make_examples(suites, "routes")
    batches = {name: compile_batch(suites, name, archive[name]) for name in METHODS}
    out = {
        "plan": digest((HERE / "prose-plan.md").read_bytes()),
        "responses": digest(formatted(archive).encode()),
    }
    for group, (suite, split) in suites.items():
        data = {
            name: {"predictions": batch[group]}
            for name, batch in batches.items()
            if group in batch
        }
        for arm in ("worked", "detailed"):
            replies = previous[group][arm]["responses"]
            graphs = {}
            for key, src in suite.passages(split).items():
                graph = compile_prose(arm, src, replies[key], examples).readings["D"]
                graphs[key] = graph.model_dump(
                    mode="json", exclude={"source"}, exclude_none=True
                )
            data[arm] = {"predictions": graphs}
        pairs = [
            ("worked", "routes"),
            ("worked", "reconcile"),
            ("detailed", "reconcile"),
            ("routes", "reconcile"),
        ]
        if group == "existing":
            pairs.extend([("worked", "more"), ("routes", "more")])
        result = score_prose(suite, split, data, pairs)
        for arm in ("worked", "detailed"):
            require_same(
                result["readers"][arm], saved[group]["readers"][arm], "different baseline"
            )
        out[group] = result
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    exclusive = parser.add_mutually_exclusive_group()
    exclusive.add_argument("--prepare", type=Path)
    exclusive.add_argument("--seal", type=Path)
    exclusive.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare)
    elif args.seal:
        print(formatted(seal(args.seal)), end="")
    else:
        result = evaluate(load(HERE / "prose-predictions.json"))
        if args.json:
            print(formatted(result), end="")
        else:
            require_same(result, load(HERE / "prose-results.json"), "prose analysis changed")
            print("Prose follow-up verified, 48 passages and 114 new readings")
