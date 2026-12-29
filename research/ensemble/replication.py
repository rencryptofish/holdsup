"""Regenerate and verify fresh role prompts on both public collections."""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

from blind import digest, write_json
from folds import by_topic, group_folds, label
from reproduce import (
    BASE,
    HERE,
    contrast,
    corpus_paths,
    formatted,
    graph_scores,
    load,
    measure,
    outcomes,
    require_same,
    roots_for,
    segments,
)

from holdsup import EnsembleRequest, extract_ensemble, parse_relations
from holdsup.ensemble import _prompt

DIRECT = ["draft", "analogy", "independent", "skeptic", "dialogue"]
FOLDS = [f"revision-{split}-{i}" for split in ("old", "new") for i in range(4)]
NAMES = [*DIRECT, *FOLDS, "adjudicate"]


def inputs(first, second):
    roots = {"old": roots_for("old", first), "new": roots_for("new", second)}
    demos = []
    for path in corpus_paths(first, "development").values():
        root = ET.parse(path).getroot()
        demos.append({"units": segments(root), "reading": label(root)})
    folds = {}
    for split, folder in (("old", first), ("new", second)):
        _, groups = by_topic(folder, folder, split)
        for i, group in enumerate(group_folds(groups)):
            folds[f"revision-{split}-{i}"] = [(s, k) for s, k in group if s == split]
    return roots, demos, folds


def messages(ctx, name, saved, offset=0):
    roots, demos, folds = ctx
    task = name.split("-")[0]
    roster = sorted((s, k) for s, items in roots.items() for k in items)
    rng = random.Random(51917 + NAMES.index(name) + offset)
    corrections = []
    if name in folds:
        split = name.split("-")[1]
        tests = set(folds[name])
        train = [x for x in roster if x[0] == split and x not in tests]
        rng.shuffle(train)
        for s, k in train:
            root = roots[s][k]
            corrections.append(
                {
                    "units": segments(root),
                    "reading": label(root),
                    "draft": saved[s]["independent"][k],
                }
            )
        roster = sorted(tests)
    rng.shuffle(roster)
    examples = demos if task in ("analogy", "dialogue", "skeptic", "adjudicate") else []
    for i, (s, k) in enumerate(roster, 1):
        role_data = {}
        if task in {"revision", "adjudicate"}:
            role_data["independent"] = saved[s]["independent"][k]
        if task == "adjudicate":
            for other in ("analogy", "dialogue"):
                role_data[other] = saved[s][other][k]
        job = EnsembleRequest.model_validate(
            {
                "units": segments(roots[s][k]),
                "examples": examples,
                "corrections": corrections,
                "second_pass": True,
            }
        )
        yield f"{i:03d}", (s, k), _prompt(job, task, role_data)


def packet(ctx, name, saved, offset=0):
    index, common, prompts = {}, None, []
    bodies = []
    for ticket, address, prompt in messages(ctx, name, saved, offset):
        prefix, raw = prompt.rsplit("\n\n", 1)
        data = json.loads(raw)
        shared = {k: data.pop(k) for k in ("examples", "corrections") if k in data}
        core = (prefix, shared)
        if common is None:
            common = core
        require_same(core, common, "unexpected variation within batch")
        index[ticket] = address
        bodies.append(json.dumps([ticket, data], ensure_ascii=False))
        prompts.append(digest(prompt.encode()))
    prefix, shared = common
    files = {
        "instructions.txt": prefix + "\n",
        "shared.json": json.dumps(shared, ensure_ascii=False) + "\n",
        "tasks.jsonl": "\n".join(bodies) + "\n",
    }
    meta = {
        "tasks": len(index),
        "training": len(shared.get("corrections", shared.get("examples", []))),
        "prompt_sha256": digest(formatted(prompts).encode()),
        "batch_sha256": digest(formatted(files).encode()),
        "assignment_sha256": digest(formatted(index).encode()),
    }
    return index, files, meta


def prepare(ctx, folder, names, saved, offset=0):
    for name in names:
        target = folder / name
        target.mkdir(mode=0o700)
        index, files, meta = packet(ctx, name, saved, offset)
        for path, text in files.items():
            (target / path).write_text(text)
        write_json(folder / (name + "-key.json"), index)
        write_json(folder / (name + "-digest.json"), meta)
        print(name, meta["tasks"], meta["training"], meta["prompt_sha256"])


def read_batch(ctx, folder, name, saved, offset=0):
    index, files, meta = packet(ctx, name, saved, offset)
    target = folder / name
    for path, text in files.items():
        require_same((target / path).read_text(), text, "input changed")
    require_same(load(folder / (name + "-digest.json")), meta, "different input digest")
    require_same(
        formatted(load(folder / (name + "-key.json"))), formatted(index), "different key"
    )
    task = name.split("-")[0]
    out = (target / "out.txt").read_bytes()
    seen = set()
    for line in out.decode().splitlines():
        if not line.strip():
            continue
        ticket, *tokens = line.split()
        if ticket not in index or ticket in seen:
            raise ValueError(f"{name} unknown or duplicate ticket {ticket}")
        seen.add(ticket)
        s, k = index[ticket]
        graph = parse_relations(segments(ctx[0][s][k]), " ".join(tokens))
        if k in saved[s].setdefault(task, {}):
            raise ValueError("duplicate fold assignment")
        saved[s][task][k] = graph.code()
    if index.keys() != seen:
        raise ValueError(f"{name} missing tickets {sorted(index.keys() - seen)}")
    return {**meta, "raw_sha256": digest(out)}


def collect(ctx, folder, names, offset=0):
    saved = {"old": {}, "new": {}}
    manifests = {name: read_batch(ctx, folder, name, saved, offset) for name in names}
    return {"answers": saved, "batches": manifests}


def verify_prompts(ctx, archive):
    # Each prompt is reconstructed from the source and, where appropriate,
    # the topic-excluded examples. Responses have no case IDs at inference.
    saved = archive["answers"]
    library = {}
    require_same(set(archive["batches"]), set(NAMES), "different batch roster")
    for name in NAMES:
        _index, _files, meta = packet(ctx, name, saved)
        original = archive["batches"][name]
        require_same({k: original[k] for k in meta}, meta, "model prompts changed")
        task = name.split("-")[0]
        for _, address, prompt in messages(ctx, name, saved):
            s, k = address
            data = json.loads(prompt.rsplit("\n\n", 1)[1])
            item = library.setdefault(address, {"units": data["units"], "prompts": {}})
            if "examples" in data:
                item["examples"] = data["examples"]
            if "corrections" in data:
                item["corrections"] = data["corrections"]
            code = saved[s][task][k]
            require_same(
                parse_relations(data["units"], code).code(), code, "uncanonical answer"
            )
            item["prompts"][digest(prompt.encode())] = code
    if not all(len(row["prompts"]) == 7 for row in library.values()):
        raise ValueError("expected seven fresh prompts per argument")
    return library


def select(job, draft, skip):
    prompts = job["prompts"].copy()

    def playback(prompt):
        return prompts.pop(digest(prompt.encode()))

    request = {k: v for k, v in job.items() if k != "prompts"}
    run = extract_ensemble(
        {**request, "draft": draft, "second_pass": True, "skip_decided": skip}, playback
    )
    if run.pending or not run.selected or any(c.error for c in run.calls):
        raise ValueError("prompt mismatch or invalid reply in frozen batch")
    if not run.consensus or any(
        v and v.truncated for v in (run.consensus, run.second_consensus)
    ):
        raise ValueError("unexpected cutoff")
    return run


def deployment(split, roots, library, anchor):
    stage1, stage2 = {}, {}
    usage = Counter()
    for k in roots:
        supplied = anchor[k] if anchor else None
        job = library[split, k]
        full = select(job, supplied, False)
        short = select(job, supplied, True)
        stage1[k] = full.consensus.selected
        stage2[k] = full.selected
        require_same(short.consensus.selected, stage1[k], "different shortened first panel")
        require_same(short.selected, stage2[k], "different shortened second panel")
        usage["drafts"] += 1
        usage["generated_drafts"] += supplied is None
        usage["second_panels"] += full.second_consensus is not None
        usage["retained_by_guard"] += full.fallback
        usage["changed"] += full.readings["draft"] != full.selected
        usage["ordinary"] += len(full.calls)
        usage["shortened"] += len(short.calls)
        usage["ordinary_first"] += sum(
            c.task in {"draft", "analogy", "independent", "revision"} for c in full.calls
        )
        usage["shortened_first"] += sum(
            c.task in {"draft", "analogy", "independent", "revision"}
            and (c.task != "independent" or len(short.consensus.matches) == 3)
            for c in short.calls
        )
    return stage1, stage2, dict(usage)


def score_split(split, roots, library, fresh, previous):
    anchors = {"fresh": None}
    if split == "old":
        anchors["archived"] = load(BASE / "benchmarks/microtexts.held-out.json")
    selections = {}
    data = {}
    usage = {}
    comparisons = []
    for name, anchor in anchors.items():
        data[name] = anchor if anchor else fresh["draft"]
        first, second = name + "_stage1", name + "_stage2"
        selections[first], selections[second], usage[name] = deployment(
            split, roots, library, anchor
        )
        data.update(selections)
        comparisons.extend(((name, first), (name, second), (first, second)))
        earlier = "h" if anchor else "i"
        key = name + "_prior"
        data[key] = previous["selected"][earlier + "_stage2"]
        comparisons.append((key, second))
    if split == "old":
        comparisons.append(("archived", "fresh_stage2"))
    reports = {}
    scores = {}
    for name, batch in data.items():
        require_same(batch.keys(), roots.keys(), "incomplete prediction")
        run = reports[name] = measure(split, roots, batch)
        scores[name] = {
            **outcomes(run),
            "relations": graph_scores(roots, batch, data[name.split("_")[0]]),
            "decisive_correct": run.summary.decisive_recall.count,
            "passed": run.summary.probes.count,
        }
    groups = {key: g.get("topic_id") or key for key, g in roots.items()}
    differences = {
        a + "_to_" + b: contrast(reports[a], reports[b], groups) for a, b in comparisons
    }
    return {
        "arguments": len(roots),
        "topics_or_documents": len(set(groups.values())),
        "suite_revision": run.suite_revision,
        "decisive": run.summary.decisive_recall.total,
        "probes": run.summary.probes.total,
        "usage": usage,
        "readers": scores,
        "contrasts": differences,
        "selections": selections,
    }


def evaluate(ctx, archive):
    library = verify_prompts(ctx, archive)
    prior = load(HERE / "predictions.json")["relations"]
    report = {
        "plan": digest((HERE / "replication-plan.md").read_bytes()),
        "responses": digest(formatted(archive).encode()),
    }
    for split, roots in ctx[0].items():
        report[split] = score_split(
            split, roots, library, archive["answers"][split], prior[split]
        )
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--first", type=Path, required=True)
    p.add_argument("--second", type=Path, required=True)
    p.add_argument("--work", type=Path)
    p.add_argument("--archive", type=Path, help="use another sealed run with the json action")
    p.add_argument(
        "action",
        choices=["prepare", "later", "seal", "verify", "json"],
        default="verify",
        nargs="?",
    )
    args = p.parse_args()
    if args.archive and args.action != "json":
        p.error("--archive requires the json action")
    ctx = inputs(args.first, args.second)
    if args.action in ("prepare", "later", "seal") and args.work is None:
        p.error("supply --work for batch collection")
    if args.action == "prepare":
        prepare(ctx, args.work, DIRECT, {})
    elif args.action == "later":
        first = collect(ctx, args.work, DIRECT)
        write_json(args.work / "first.json", first)
        prepare(ctx, args.work, NAMES[len(DIRECT) :], first["answers"])
    elif args.action == "seal":
        require_same(
            collect(ctx, args.work, DIRECT), load(args.work / "first.json"), "drafts changed"
        )
        print(formatted(collect(ctx, args.work, NAMES)), end="")
    else:
        result = evaluate(ctx, load(args.archive or HERE / "replication-predictions.json"))
        if args.action == "json":
            print(formatted(result), end="")
        else:
            require_same(result, load(HERE / "replication-results.json"), "replication changed")
            print("Verified seven fresh readings on each of 208 arguments")


if __name__ == "__main__":
    main()
