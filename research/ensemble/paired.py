"""Prepare, freeze or replay two independently corrected readings per text."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from blind import digest, write_json
from paired_search import anchors, earlier_readings
from replication import FOLDS, collect, inputs, messages, packet, prepare
from reproduce import (
    HERE,
    contrast,
    formatted,
    graph_scores,
    load,
    measure,
    outcomes,
    require_same,
    segments,
)

from holdsup import consensus_relations, extract_ensemble

BATCHES = {"third": (100, ["draft", "independent"]), "fourth": (200, ["independent"])}


def gather(ctx, work, action):
    archive = {}
    for batch, (offset, direct) in BATCHES.items():
        folder = work / batch
        if action == "prepare":
            folder.mkdir(mode=0o700)
            prepare(ctx, folder, direct, {}, offset)
            continue
        first = collect(ctx, folder, ["independent"], offset)
        if action == "later":
            write_json(folder / "first.json", first)
            prepare(ctx, folder, FOLDS, first["answers"], offset)
        elif action == "seal":
            require_same(first, load(folder / "first.json"), "independent replies changed")
            archive[batch] = collect(ctx, folder, [*direct, *FOLDS], offset)
    return archive


def verify_prompts(ctx, archive):
    """Rebuild every prompt, saving its hash under its role, not just by text.

    Two fresh independent readers receive identical instructions and units. They
    must have separate entries even when they produce the same string.
    """
    jobs = {}
    require_same(archive.keys(), BATCHES.keys(), "wrong paired batches")
    for batch, (offset, direct) in BATCHES.items():
        suffix = "" if batch == "third" else "_2"
        saved = archive[batch]["answers"]
        records = archive[batch]["batches"]
        require_same(set(records), {*direct, *FOLDS}, "unexpected paired roster")
        for name in [*direct, *FOLDS]:
            _, _, meta = packet(ctx, name, saved, offset)
            require_same({k: records[name][k] for k in meta}, meta, "paired prompt changed")
            task = name.split("-")[0]
            corrections = None
            for _, address, prompt in messages(ctx, name, saved, offset):
                data = json.loads(prompt.rsplit("\n\n", 1)[1])
                job = jobs.setdefault(address, {"units": data["units"], "hashes": {}})
                if "corrections" in data:
                    key = "alternate_corrections" if suffix else "corrections"
                    # packet() verified a common example list for the entire batch.
                    if corrections is None:
                        corrections = data["corrections"]
                    job[key] = corrections
                job["hashes"][task + suffix] = digest(prompt.encode())
    if not all(len(job["hashes"]) == 5 for job in jobs.values()):
        raise ValueError("incomplete prompts")
    return jobs


def answers_for(archive, split, key):
    return {
        role + ("" if batch == "third" else "_2"): column[key]
        for batch in BATCHES
        for role, column in archive[batch]["answers"][split].items()
    }


def play(job, draft, answers, skip):
    # Follow the live callable path so skipped replies never reach the API.
    # Check the role as well as the hash. The two independent calls deliberately
    # have the same text and must consume distinct responses.
    request = {k: v for k, v in job.items() if k != "hashes"}
    roles = ["independent", "revision", "independent_2", "revision_2"]
    if draft is None:
        roles.insert(0, "draft")
    asked = []

    def playback(prompt):
        role = roles[len(asked)]
        if "hashes" in job:
            require_same(digest(prompt.encode()), job["hashes"][role], "wrong prompt")
        asked.append(role)
        return answers[role]

    result = extract_ensemble(
        {**request, "strategy": "paired", "draft": draft, "skip_decided": skip}, playback
    )
    require_same([call.task for call in result.calls], asked, "wrong role order")
    if not result.selected or not result.consensus or result.consensus.truncated:
        raise ValueError("invalid paired response or insufficient budget")
    for call in result.calls:
        require_same(call.reading, answers[call.task], "failed or uncanonical answer")
        if "hashes" in job:
            require_same(call.prompt_sha256, job["hashes"][call.task], "different role prompt")
    return result


def deployment(split, starts, jobs, archive):
    usage = Counter()
    selected = {}
    for k, start in starts.items():
        answers = answers_for(archive, split, k)
        job = jobs[split, k]
        full = play(job, start, answers, False)
        short = play(job, start, answers, True)
        require_same(short.selected, full.selected, "paired shortcut changed graph")
        expected = consensus_relations(
            job["units"],
            [full.readings["draft"], answers["revision"], answers["revision_2"]],
            max_new_acceptance=0.25,
        )
        require_same(full.consensus, expected, "public API used a different policy")
        selected[k] = full.selected
        usage["generated_drafts"] += start is None
        usage["ordinary"] += len(full.calls)
        usage["shortened"] += len(short.calls)
        usage["agreements"] += bool(short.skipped)
        usage["retained_by_guard"] += full.fallback
        usage["changed"] += full.selected != full.readings["draft"]
    return selected, dict(usage)


def evaluate_split(split, roots, archive, jobs):
    previous, checksum = earlier_readings(split)
    sources = {k: segments(root) for k, root in roots.items()}
    require_same(digest(formatted(sources).encode()), checksum, "wrong export")
    first = archive["third"]["answers"][split]
    second = archive["fourth"]["answers"][split]
    data = {
        "M": first["draft"],
        "A3": first["independent"],
        "A4": second["independent"],
        "X3": first["revision"],
        "X4": second["revision"],
        "X1": previous["x"],
        "X2": previous["X"],
    }
    prior = anchors(split)
    data.update({a: previous[a] for a in prior})
    selections = {}
    usage = {}
    comparisons = [("A3", "X3"), ("A4", "X4")]
    # Generate every selection before opening the reference scorer. Other
    # examples are inputs to the role prompts, never arguments to the voter.
    for name in "M" + prior:
        starts = dict.fromkeys(roots) if name == "M" else data[name]
        key = name + "_paired"
        selections[key], usage[key] = deployment(split, starts, jobs, archive)
        comparisons.append((name, key))
        if name != "M":
            earlier = name + "_search"
            selections[earlier] = {
                k: consensus_relations(
                    units,
                    [data[name][k], data["X1"][k], data["X2"][k]],
                    max_new_acceptance=0.25,
                ).selected
                for k, units in sources.items()
            }
            comparisons.append((name, earlier))
    comparisons.extend([("X3", "M_paired"), ("X4", "M_paired")])
    data.update(selections)
    groups = {k: g.get("topic_id") or k for k, g in roots.items()}
    reports, rows = {}, {}
    for name, batch in data.items():
        require_same(batch.keys(), roots.keys(), "incomplete column")
        result = reports[name] = measure(split, roots, batch)
        base = name.split("_")[0] if "_" in name else {"X3": "A3", "X4": "A4"}.get(name, "M")
        rows[name] = {
            **outcomes(result),
            "relations": graph_scores(roots, batch, data[base]),
            "decisive_correct": result.summary.decisive_recall.count,
            "passed": result.summary.probes.count,
        }
    diffs = {f"{a}_to_{b}": contrast(reports[a], reports[b], groups) for a, b in comparisons}
    return {
        "arguments": len(roots),
        "topics_or_documents": len(set(groups.values())),
        "probes": result.summary.probes.total,
        "decisive": result.summary.decisive_recall.total,
        "suite_revision": result.suite_revision,
        "readers": rows,
        "contrasts": diffs,
        "selections": selections,
        "usage": usage,
    }


def evaluate(ctx, archive):
    jobs = verify_prompts(ctx, archive)
    report = {
        "plan": digest((HERE / "paired-plan.md").read_bytes()),
        "responses": digest(formatted(archive).encode()),
        "search": digest((HERE / "paired-search.json").read_bytes()),
    }
    for split, roots in ctx[0].items():
        report[split] = evaluate_split(split, roots, archive, jobs)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=Path, required=True)
    parser.add_argument("--second", type=Path, required=True)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--archive", type=Path, help="another sealed run for the json action")
    parser.add_argument(
        "action",
        choices=["prepare", "later", "seal", "json", "verify"],
        default="verify",
        nargs="?",
    )
    args = parser.parse_args()
    if args.archive and args.action != "json":
        parser.error("--archive requires the json action")
    ctx = inputs(args.first, args.second)
    if args.action in ("prepare", "later", "seal"):
        if args.work is None:
            parser.error("supply --work to collect batches")
        sealed = gather(ctx, args.work, args.action)
        if args.action == "seal":
            print(formatted(sealed), end="")
        return
    result = evaluate(ctx, load(args.archive or HERE / "paired-predictions.json"))
    if args.action == "json":
        print(formatted(result), end="")
    else:
        require_same(result, load(HERE / "paired-results.json"), "paired results changed")
        print("Verified two fresh revisions and a new starting draft on all 208 arguments")


if __name__ == "__main__":
    main()
