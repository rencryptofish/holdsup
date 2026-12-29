"""Focused passage reviews on archived readings and independently authored cases."""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path

from blind import digest, write_json
from literals_study import readings
from prose_study import fixtures
from reproduce import HERE, formatted, load, require_same, score_prose

from holdsup import Argument, FidelitySuite, extract_passage
from holdsup.contextual import suggest_contextual_literals

ROLES = ["M", "O", "A"]
HISTORY = ["history-" + r for r in ROLES]
DIRECT = ["fresh-D", "plain-D"]
LATER = ["fresh-" + r for r in ROLES]
ALL = [*HISTORY, *DIRECT, *LATER]


def studies():
    suites = fixtures()
    natural = FidelitySuite.from_json((HERE / "natural.json").read_bytes())
    suites["natural"] = natural, "held_out"
    return suites


def worked(suites):
    return [v.reference for v in suites["existing"][0].select("development").values()]


def roster(suites, batch):
    groups = ("existing", "authored" if batch == "history" else "natural")
    return {
        (group, key): source
        for group in groups
        for suite, split in [suites[group]]
        for key, source in suite.passages(split).items()
    }


def prior_drafts(suites):
    data = load(HERE / "predictions.json")["prose"]
    return {(g, k): data[g]["worked"]["responses"][k] for g, k in roster(suites, "history")}


def packet(suites, name, drafts=None):
    """Build the exact public prompts, showing their common part once per batch."""
    batch, role = name.split("-")
    examples = [] if batch == "plain" else worked(suites)
    cases = roster(suites, batch)
    keys = sorted(cases)
    random.Random(31691 + ALL.index(name)).shuffle(keys)
    prefix = suffix = None
    hashes = []
    items = []
    index = {}
    for address in keys:
        source = cases[address]
        if role == "D":
            result = extract_passage(source, examples=examples)
            prompt = result.pending["D"]
            start, body, end = prompt.rsplit("\n\n", 2)
        else:
            reply = drafts.get(address)
            result = extract_passage(source, reviews=[role], responses={"D": reply})
            if result.readings["D"] is None:
                continue
            prompt = result.pending[role]
            start, body = prompt.rsplit("\n\n", 1)
            end = ""
        if prefix is None:
            prefix, suffix = start, end
        require_same((prefix, suffix), (start, end), "common instructions changed")
        ticket = f"{len(index) + 1:03d}"
        index[ticket] = list(address)
        hashes.append(digest(prompt.encode()))
        items.append(json.dumps([ticket, json.loads(body)], ensure_ascii=False))
    files = {
        "instructions.txt": (prefix or "") + "\n",
        "tasks.jsonl": "\n".join(items) + "\n",
        "suffix.txt": (suffix or "") + "\n",
    }
    meta = {
        "prompt_sha256": digest(formatted(hashes).encode()),
        "files_sha256": digest(formatted(files).encode()),
        "index_sha256": digest(formatted(index).encode()),
        "tasks": len(index),
    }
    return index, files, meta


def prepare(suites, work, names, drafts):
    for name in names:
        index, files, _meta = packet(suites, name, drafts)
        folder = work / name
        folder.mkdir(mode=0o700)
        write_json(work / (name + "-key.json"), index)
        for path, body in files.items():
            (folder / path).write_text(body)
        print(name, len(index))


def collect(suites, work, names, drafts):
    batches = {}
    for name in names:
        index, files, meta = packet(suites, name, drafts)
        folder = work / name
        require_same(index, load(work / (name + "-key.json")), "ticket key changed")
        for path, body in files.items():
            require_same(body, (folder / path).read_text(), "prompt changed")
        # Preserve ID order across storage and subsequent draft prompts.
        responses = json.loads(formatted(load(folder / "out.json")))
        if responses.keys() - index.keys():
            raise ValueError("unknown ticket")
        batches[name] = {"meta": meta, "responses": responses}
    return batches


def unpack(suites, archive, name, drafts=None):
    index, _, meta = packet(suites, name, drafts)
    blob = archive[name]
    require_same(meta, blob["meta"], "role input changed")
    if blob["responses"].keys() - index.keys():
        raise ValueError("unexpected response")
    return {tuple(address): blob["responses"].get(ticket) for ticket, address in index.items()}


def as_submission(arg):
    if arg is None:
        return None
    return arg.model_dump(mode="json", exclude={"source"}, exclude_none=True)


def contextual(source, graph):
    if graph is None:
        return None
    initial = Argument.from_extraction(graph, source=source)
    revised = suggest_contextual_literals(initial).argument
    return as_submission(revised) if initial != revised else graph


def project(suites, archive, batch):
    drafts = prior_drafts(suites) if batch == "history" else unpack(suites, archive, "fresh-D")
    replies = {r: unpack(suites, archive, batch + "-" + r, drafts) for r in ROLES}
    plain = unpack(suites, archive, "plain-D") if batch == "fresh" else None
    columns, failures = {}, {}
    combos = ["MO", "MOA"]
    for address, source in roster(suites, batch).items():
        group, k = address
        errors = failures.setdefault(group, Counter())
        row = {}
        if plain is not None:
            direct = extract_passage(source, responses={"D": plain[address]})
            row["plain"] = as_submission(direct.readings["D"])
            errors["plain"] += row["plain"] is None
            row["plain_contextual"] = contextual(source, row["plain"])
        response = {"D": drafts[address]}
        response.update({role: r[address] for role, r in replies.items() if address in r})
        reading = extract_passage(source, reviews=ROLES, responses=response)
        if reading.pending:
            raise ValueError("unexpected pending answer")
        draft = reading.readings["D"]
        for role, arg in reading.readings.items():
            row[role] = as_submission(arg)
            errors[role] += sum(c.task == role and c.error is not None for c in reading.calls)
        row["contextual"] = contextual(source, row["D"])
        for roles in combos:
            if draft is None:
                row[roles] = None
                continue
            try:
                row[roles] = as_submission(reading.combine(*roles))
                errors[roles] += 0
            except ValueError:
                row[roles] = row["D"]
                errors[roles] += 1
        out = columns.setdefault(group, {})
        for role, graph in row.items():
            out.setdefault(role, {"predictions": {}})["predictions"][k] = graph
    return columns, failures


def contextual_controls(suites):
    results = {}
    for group in ("existing", "authored"):
        suite, split = suites[group]
        sources = suite.passages(split)
        data = {}
        pairs = []
        for name, column in readings(suites, group):
            data[name] = {"predictions": column}
            key = name + "_contextual"
            data[key] = {
                "predictions": {k: contextual(sources[k], raw) for k, raw in column.items()}
            }
            pairs.append((name, key))
        result = score_prose(suite, split, data, pairs)
        earlier = load(HERE / "literals-results.json")[group]["readers"]
        for left, right in pairs:
            row = result["readers"][left]
            require_same(row, earlier[left], "old literal control drifted")
            for field in ("false_acceptances", "answered_negatives", "verdict_agreement"):
                require_same(row[field], result["readers"][right][field], "changed a verdict")
        results[group] = result
    return results


def evaluate(suites, archive):
    from holdsup import contextual as rules
    from holdsup import passage_patch

    require_same(set(archive), set(ALL), "incomplete batch roster")
    out = {
        "plan": digest((HERE / "patch-plan.md").read_bytes()),
        "natural": digest((HERE / "natural.json").read_bytes()),
        "responses": digest(formatted(archive).encode()),
        "rules": digest(Path(rules.__file__).read_bytes()),
        "patch": digest(Path(passage_patch.__file__).read_bytes()),
    }
    for batch in ("history", "fresh"):
        columns, failures = project(suites, archive, batch)
        out[batch] = {}
        for group, data in columns.items():
            suite, split = suites[group]
            contrasts = [("D", r) for r in [*ROLES, "MO", "MOA", "contextual"]]
            if batch == "fresh":
                contrasts.extend(
                    [("plain", "D"), ("plain", "M"), ("plain", "plain_contextual")]
                )
            result = score_prose(suite, split, data, contrasts)
            if batch == "history":
                prior = load(HERE / "results.json")[group]["readers"]["worked"]
                require_same(result["readers"]["D"], prior, "six-example control changed")
            for field in ("false_acceptances", "answered_negatives", "verdict_agreement"):
                for key in ("M", "contextual"):
                    require_same(
                        result["readers"][key][field],
                        result["readers"]["D"][field],
                        "literal edit changed a verdict",
                    )
            base = data["D"]["predictions"]
            result["changes"] = {
                r: sum(c["predictions"][k] != v for k, v in base.items())
                for r, c in data.items()
            }
            result["errors"] = dict(failures[group])
            out[batch][group] = result
    out["earlier_contextual"] = contextual_controls(suites)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "action",
        choices=["prepare", "later", "seal", "verify", "json", "export"],
        nargs="?",
        default="verify",
    )
    p.add_argument("--work", type=Path)
    p.add_argument("--archive", type=Path)
    p.add_argument("--batch", choices=["history", "fresh"], default="history")
    p.add_argument("--group", choices=["existing", "authored", "natural"], default="existing")
    p.add_argument("--arm", default="M")
    args = p.parse_args()
    suites = studies()
    if args.archive and args.action not in ("json", "export"):
        p.error("choose json or export for a custom archive")
    if args.action in ("prepare", "later", "seal") and args.work is None:
        p.error("supply --work for these batches")
    if args.action == "prepare":
        prepare(suites, args.work, HISTORY, prior_drafts(suites))
        prepare(suites, args.work, DIRECT, None)
        return
    if args.action in ("later", "seal"):
        first = collect(suites, args.work, DIRECT, None)
        drafts = unpack(suites, first, "fresh-D")
        if args.action == "later":
            write_json(args.work / "first.json", first)
            prepare(suites, args.work, LATER, drafts)
        else:
            require_same(first, load(args.work / "first.json"), "direct answers changed")
            old = collect(suites, args.work, HISTORY, prior_drafts(suites))
            rest = collect(suites, args.work, LATER, drafts)
            print(formatted({**old, **first, **rest}), end="")
        return
    archive = load(args.archive or HERE / "patch-predictions.json")
    if args.action == "export":
        columns, _ = project(suites, archive, args.batch)
        if args.arm not in columns.get(args.group, {}):
            p.error("unknown arm or unavailable combination")
        print(formatted(columns[args.group][args.arm]), end="")
        return
    result = evaluate(suites, archive)
    if args.action == "json":
        print(formatted(result), end="")
    else:
        require_same(result, load(HERE / "patch-results.json"), "raw passage study changed")
        print("Verified focus reviews, literal comparisons and new prose cases")


if __name__ == "__main__":
    main()
