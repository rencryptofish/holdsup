"""Blind transport and deterministic replay for the local role-edit follow-up."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

from prepare import HERE, ROOT, WORK, corpus_paths, proposals, read, save, segments

from holdsup import edit_roles
from holdsup.models import _parse_json

sys.path.insert(0, str(ROOT / "research/fidelity-next"))
from transfer import corpus_slice


def datasets(work):
    old = {
        k: ElementTree.parse(p).getroot()
        for k, p in corpus_paths(work / "arg-microtexts", "held_out").items()
    }
    second = corpus_slice(work / "arg-microtexts-part2")
    readings = read(ROOT / "research/ensemble/predictions.json")["relations"]
    first = proposals()["ensemble"]
    assert first == readings["old"]["selected"]["h_stage2"]
    return {"old": (old, first), "second": (second, readings["new"]["selected"]["i_stage2"])}


def load(providers):
    result = {}
    for group, (src, models) in providers.items():
        assert src.keys() == models.keys()
        for k, root in src.items():
            # The role prompts use only source segments and the prior draft.
            result[group + "-" + k] = {"units": segments(root), "draft": models[k]}
    return result


def assign(folder, requests, role):
    cases = []
    for key, v in sorted(requests.items()):
        run = edit_roles(v)
        if role in run.pending:
            cases.append((key, run.pending[role]))
    random.Random({"propose": 1789, "first": 1790, "second": 1791}[role]).shuffle(cases)
    path = folder / role
    path.mkdir(parents=True, exist_ok=True)
    manifest = {}
    size = 36
    for start in range(0, len(cases), size):
        block = cases[start : start + size]
        idx = start // size + 1
        instructions = block[0][1].rsplit("\n\n", 1)[0]
        batch = {}
        for i, (key, prompt) in enumerate(block, 1):
            common, data = prompt.rsplit("\n\n", 1)
            assert common == instructions
            tag = f"t{i:02}"
            batch[tag] = json.loads(data)
            manifest.setdefault(str(idx), {})[tag] = {
                "key": key,
                "sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            }
        text = (
            instructions
            + "\n\nBatch transport: return a JSON object keyed by the task IDs below. Each value is a full answer object for just that task. Read each passage independently.\n"
        )
        (path / f"{idx}.txt").write_text(
            text
            + "\n".join(
                tag + " " + json.dumps(data, ensure_ascii=False) for tag, data in batch.items()
            )
            + "\n"
        )
    save(path / "manifest.json", manifest)
    print(role, len(cases), len(manifest), flush=True)


def check_batch(path, number):
    names = read(path / "manifest.json")[str(number)]
    rows = _parse_json((path / f"{number}.json").read_bytes())
    if not isinstance(rows, dict) or rows.keys() != names.keys():
        raise ValueError("all and only assigned IDs are required")
    for tag, row in rows.items():
        if (
            not isinstance(row, dict)
            or set(row) != {"cue", "moves"}
            or not isinstance(row["moves"], list)
            or not isinstance(row["cue"], str)
        ):
            raise ValueError(f"{tag} needs a moves list and a cue")
    return {
        names[tag]["key"]: {"prompt_sha256": names[tag]["sha256"], "response": ans}
        for tag, ans in rows.items()
    }


def load_answers(folder, items, role):
    path = folder / role
    for idx in read(path / "manifest.json"):
        answers = check_batch(path, idx)
        for key, reply in answers.items():
            req = items[key]
            assert role not in req.setdefault("responses", {})
            req["responses"][role] = reply


def pack(items):
    # Cues are compactly encoded by unit and offsets when they quote the source.
    out = {}
    for key, item in items.items():
        replies = {}
        for task, row in item["responses"].items():
            ans = row["response"]
            cue = ans["cue"]
            if cue != "implicit":
                loc = next(
                    (
                        [k, p, p + len(cue)]
                        for k, s in item["units"].items()
                        if (p := s.find(cue)) >= 0
                    ),
                    None,
                )
                if loc is None:
                    # An invalid, source-unmatched response must still fail replay.
                    loc = "unmatched-" + hashlib.sha256(cue.encode()).hexdigest()
                cue = loc
            replies[task] = {
                "prompt_sha256": row["prompt_sha256"],
                "moves": ans["moves"],
                "cue": cue,
            }
        out[key] = replies
    return out


def restore(items, replies):
    assert items.keys() == replies.keys()
    for key, tasks in replies.items():
        item = items[key]
        item["responses"] = {}
        for role, data in tasks.items():
            cue = data["cue"]
            if isinstance(cue, list):
                unit, a, b = cue
                cue = item["units"][unit][a:b]
            item["responses"][role] = {
                "prompt_sha256": data["prompt_sha256"],
                "response": {"moves": data["moves"], "cue": cue},
            }


def predictions(items):
    summary = {}
    for key, job in items.items():
        result = edit_roles(job)
        if result.pending:
            raise ValueError(f"missing answers for {key}")
        if any(c.error and "different prompt" in c.error for c in result.calls):
            raise ValueError(f"changed prompts for {key}")
        summary[key] = {
            "status": result.status,
            "calls": len(result.calls),
            "focus": result.focus,
            "proposed": result.proposed,
            "selected": result.selected,
        }
    return summary


def evaluate_results(data, results, work):
    from contrast_scores import _summary
    from transfer import run

    from benchmarks.fidelity_microtexts import evaluate

    output = {}
    for label, (roots, original) in data.items():
        rows = {k: results[f"{label}-{k}"] for k in original}
        models = {
            "baseline": original,
            "critic": {k: rows[k]["proposed"] or v for k, v in original.items()},
            "confirmed": {k: r["selected"] for k, r in rows.items()},
        }
        if label == "old":
            both = read(work / "both" / "review.json")["rows"]
            archive = proposals()
            models["combined"] = {
                k: r["selected"] if r["status"] == "revised" else archive[both[k]["choice"]][k]
                for k, r in rows.items()
            }
        runs = {
            k: evaluate(roots, v, "held_out") if label == "old" else run(roots, v)
            for k, v in models.items()
        }
        assert len({r.suite_revision for r in runs.values()}) == 1
        output[label] = {
            "suite_revision": runs["baseline"].suite_revision,
            "calls": sum(r["calls"] for r in rows.values()),
            "statuses": dict(Counter(r["status"] for r in rows.values())),
            "summary": {
                k: _summary(run, roots, models[k], runs["baseline"], original)
                for k, run in runs.items()
            },
            "passes": {
                k: {name: r.cases[k].passed.count for name, r in runs.items()} for k in roots
            },
        }
        print(label, {k: v.summary.score for k, v in runs.items()}, flush=True)
    save(work / "roles" / "scores.json", output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["propose", "check", "confirm", "freeze", "replay", "score"]
    )
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--role", choices=["propose", "first", "second"])
    parser.add_argument("--batch", type=int)
    args = parser.parse_args()
    folder = args.work / "roles"
    if args.action == "check":
        print("Batch responses", len(check_batch(folder / args.role, args.batch)))
        return
    data = datasets(args.work)
    if args.action == "score":
        evaluate_results(data, read(folder / "predictions.json"), args.work)
        return
    items = load(data)
    if args.action == "propose":
        assign(folder, items, "propose")
        return
    if args.action == "replay":
        restore(items, read(HERE / "roles.answers.json"))
    else:
        load_answers(folder, items, "propose")
        if args.action == "confirm":
            for role in ("first", "second"):
                assign(folder, items, role)
            return
        for role in ("first", "second"):
            load_answers(folder, items, role)
        frozen = pack(items)
        save(folder / "answers.json", frozen)
        fresh = load(data)
        restore(fresh, frozen)
        assert predictions(items) == predictions(fresh)
    answers = predictions(items)
    save(folder / "predictions.json", answers)
    print(Counter(v["status"] for v in answers.values()))


if __name__ == "__main__":
    main()
