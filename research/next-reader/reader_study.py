"""Blind passage packets and offline v1 replay for the dependency reader studies."""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

from holdsup import (
    FidelitySubmission,
    FidelitySuite,
    extract_passage,
    load_fidelity_suite,
    score_fidelity,
)

BASE = Path(__file__).resolve().parent
AUDIT = BASE.parent / "path-audit"
sys.path.insert(0, str(AUDIT))

from contrasts import fingerprint  # noqa: E402
from path_inputs import digest, dump, read  # noqa: E402
from raw_scores import combine, paired, summarize  # noqa: E402
from raw_study import SEEDS, collections  # noqa: E402
from role_prompt import role_prompt  # noqa: E402

PROTOCOL = read(AUDIT / "gpt-6.3" / "settings.json")
DEMO = [row.reference for row in load_fidelity_suite().select("development").values()]


def pools(key):
    if key == "known":
        return collections()
    return {key: FidelitySuite.from_json((BASE / (key + ".json")).read_bytes())}


def settings(key, profile):
    return {
        k: PROTOCOL[k]
        for k in ("model_override", "reasoning_effort", "fork_turns", "runner", "batch_message")
    } | {"collection": key, "profile": profile, "seeds": list(SEEDS), "examples": len(DEMO)}


def draft_prompt(text, profile):
    if profile == "roles":
        return role_prompt(text)
    prompt = extract_passage(text, examples=DEMO).pending["D"]
    if profile == "stock":
        return prompt
    head = (BASE / "prompts" / f"{profile}.txt").read_text().strip()
    return head + prompt[prompt.index("\n\nStudy how these separate worked examples") :]


def packets(suites, profile, stage, drafts=None):
    """Use exactly the archived group shuffles. M sees one draft, never two."""
    prompts = {
        (group, k): draft_prompt(source, profile) if stage == "D" else source
        for group, suite in suites.items()
        for k, source in suite.passages().items()
    }
    for n, seed in enumerate(SEEDS, 1):
        rng = random.Random(seed + (10007 if stage == "M" else 0))
        parts = [[], []]
        for group in suites:
            keys = sorted(k for k in prompts if k[0] == group)
            rng.shuffle(keys)
            for i, key in enumerate(keys):
                parts[i % 2].append(key)
        for part, keys in enumerate(parts):
            rng.shuffle(keys)
            rows = []
            ids = {}
            instructions = suffix = ""
            for key in keys:
                if stage == "D":
                    intro, payload, suffix = prompts[key].rsplit("\n\n", 2)
                else:
                    raw = drafts[n, key]
                    if raw is None:
                        continue
                    r = extract_passage(prompts[key], reviews=["M"], responses={"D": raw})
                    if not r.readings["D"]:
                        continue
                    intro, payload = r.pending["M"].rsplit("\n\n", 1)
                if instructions and intro != instructions:
                    raise ValueError("mixed instructions")
                instructions = intro
                ticket = f"{len(ids) + 1:02d}"
                ids[ticket] = key
                rows.append(json.dumps([ticket, json.loads(payload)], ensure_ascii=False))
            yield (
                n,
                part,
                ids,
                {
                    "instructions.txt": instructions + "\n",
                    "passages.jsonl": "\n".join(rows) + "\n",
                    "suffix.txt": suffix + "\n",
                },
            )


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate key in a submitted packet")
    return dict(pairs)


def answers(archive, stage, folder=None, *, prepare=False):
    conf = read(archive / "settings.json")
    key, profile = conf["collection"], conf["profile"]
    if conf != settings(key, profile):
        raise ValueError("protocol drift")
    suites = pools(key)
    drafts = None if stage == "D" else answers(archive, "D")
    path = archive / ("drafts.json" if stage == "D" else "reviews.json")
    saved = {} if folder else read(path)
    received = {}
    names = set()
    for i, (n, part, ids, files) in enumerate(packets(suites, profile, stage, drafts), 1):
        name = f"{stage}{n}{part}"
        names.add(name)
        if folder:
            packet = folder / str(i)
            if prepare:
                packet.mkdir(mode=0o700, parents=True)
                for k, v in files.items():
                    (packet / k).write_text(v)
                print(i, len(ids))
                continue
            if any((packet / k).read_text() != v for k, v in files.items()):
                raise ValueError(f"changed inputs in {packet}")
            submitted = json.loads(
                (packet / "answers.json").read_bytes(), object_pairs_hook=unique
            )
            saved[name] = {"hashes": fingerprint(ids, files), "outputs": submitted}
        record = saved[name]
        if record["hashes"] != fingerprint(ids, files) or record["outputs"].keys() - ids.keys():
            raise ValueError(f"packet mismatch in {name}")
        for tick, case in ids.items():
            received[n, case] = record["outputs"].get(tick)
    if not prepare and names != saved.keys():
        raise ValueError("unmatched packets")
    if folder and not prepare:
        with path.open("x") as stream:
            stream.write(dump(saved))
    return received


def graph_runs(archive):
    conf = read(archive / "settings.json")
    suites = pools(conf["collection"])
    drafts = answers(archive, "D")
    reviews = answers(archive, "M")
    for group, suite in suites.items():
        for n in range(1, len(SEEDS) + 1):
            counts = Counter()
            readings = {"D": {}, "M": {}}
            for key, text in suite.passages().items():
                address = n, (group, key)
                initial = drafts[address]
                review = reviews.get(address)
                draft = final = None
                if initial is None:
                    counts["missing_draft"] += 1
                else:
                    response = {"D": initial}
                    if review is not None:
                        response["M"] = review
                    run = extract_passage(text, reviews=["M"], responses=response)
                    draft = run.readings["D"]
                    final = run.readings["M"] or draft
                    if draft is None:
                        counts["invalid_draft"] += 1
                    elif review is None:
                        counts["missing_review"] += 1
                    elif run.calls[-1].error:
                        counts["invalid_review"] += 1
                    else:
                        counts["edited" if draft != final else "unchanged"] += 1
                readings["D"][key] = draft
                readings["M"][key] = final
            yield group, suite, n, readings, dict(counts)


def score(archive, export=None):
    result = {
        "checksums": {
            name: digest((archive / name).read_bytes())
            for name in ("drafts.json", "reviews.json", "settings.json")
        }
    }
    for group, suite, n, readings, counts in graph_runs(archive):
        outcome = {"reviews": counts}
        for stage, graphs in readings.items():
            submitted = FidelitySubmission(predictions=graphs)
            report = score_fidelity(suite, submitted)
            if export is not None:
                with (export / f"{group}-{n}-{stage}.json").open("x") as f:
                    f.write(submitted.model_dump_json(exclude_none=True))
            outcome[stage] = summarize(report)
            outcome[stage + "_revision"] = report.prediction_revision
            if stage == "M":
                outcome["passages"] = {
                    k: {
                        "passed": c.passed.count,
                        "total": c.passed.total,
                        "paths": sum(t.paths for t in c.trials.values()),
                        "verdicts": sum(t.verdicts for t in c.trials.values()),
                        "meaning": sum(t.meaning for t in c.trials.values()),
                    }
                    for k, c in report.cases.items()
                }
        result.setdefault(group, {"suite_revision": report.suite_revision, "runs": []})[
            "runs"
        ].append(outcome)
    for group, row in result.items():
        if group == "checksums":
            continue
        row["aggregate"] = {
            stage: combine([run[stage] for run in row["runs"]]) for stage in ("D", "M")
        }
        row["reviews"] = sum((Counter(run["reviews"]) for run in row["runs"]), Counter())
    return result


def comparison(first, second, group, metric="passed"):
    pairs = []
    for x, y in zip(first[group]["runs"], second[group]["runs"], strict=True):
        a, b = x["passages"], y["passages"]
        if a.keys() != b.keys() or any(a[k]["total"] != b[k]["total"] for k in a):
            raise ValueError("different case lists")
        pairs.append(
            {
                "stock": {k: v[metric] for k, v in a.items()},
                "roles": {k: v[metric] for k, v in b.items()},
                "count": {k: v["total"] for k, v in a.items()},
            }
        )
    return paired(pairs, sorted(pairs[0]["count"]))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("prepare", "seal", "score", "check"))
    cli.add_argument("archive", type=Path)
    cli.add_argument("stage", nargs="?", choices=("D", "M"))
    cli.add_argument("folder", nargs="?", type=Path)
    cli.add_argument("--collection", default="known")
    cli.add_argument("--profile")
    cli.add_argument("--export", type=Path)
    args = cli.parse_args()
    if args.command in ("prepare", "seal"):
        if not args.stage or not args.folder:
            cli.error("stage and folder required")
        if args.profile:
            args.archive.mkdir(exist_ok=True, parents=True)
            with (args.archive / "settings.json").open("x") as stream:
                stream.write(dump(settings(args.collection, args.profile)))
        answers(args.archive, args.stage, args.folder, prepare=args.command == "prepare")
        return
    if args.export:
        args.export.mkdir(exist_ok=True, parents=True)
    data = score(args.archive, args.export)
    path = args.archive / "results.json"
    if args.command == "check":
        if read(path) != data:
            raise SystemExit(f"Replay differs from {path}")
        print(f"Verified {path}")
    else:
        path.write_text(dump(data))
    for name, row in data.items():
        if name == "checksums":
            continue
        s = row["aggregate"]["M"]
        print(
            name,
            row["reviews"],
            f"verdicts {s['macro_verdict']:.2%} paths {s['macro_path']:.2%} full {s['macro']:.2%} FP {s['false_accepts']}/{s['negatives']} decisive {s['decisive_correct']}/{s['decisive']}",
        )
        print("full by run", [f"{r['M']['macro']:.2%}" for r in row["runs"]])


if __name__ == "__main__":
    main()
