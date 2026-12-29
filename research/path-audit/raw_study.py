"""Freeze and replay stock vs operational role instructions on 42 known raw texts."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from contrasts import ARMS, FOLDER, fingerprint
from path_inputs import ARCHIVE, HERE, dump, read

from holdsup import FidelitySuite, extract_passage, load_fidelity_suite

DEST = HERE / "replay"
SEEDS = (16591, 33145, 8629)


def collections():
    return {
        "natural": FidelitySuite.from_json((ARCHIVE / "natural.json").read_bytes()),
        "existing": load_fidelity_suite(),
    }


def tasks(suites, stage, drafts=None):
    examples = [c.reference for c in suites["existing"].select("development").values()]
    texts = {
        (g, k): v for g, suite in suites.items() for k, v in suite.passages("held_out").items()
    }
    source_prompts = {}
    if stage == "D":
        source_prompts = {
            k: extract_passage(text, examples=examples).pending["D"]
            for k, text in texts.items()
        }
    for n, seed in enumerate(SEEDS, 1):
        rng = random.Random(seed + (10007 if stage == "M" else 0))
        parts = [[], []]
        for group in suites:
            keys = sorted(k for k in texts if k[0] == group)
            rng.shuffle(keys)
            for i, k in enumerate(keys):
                parts[i % 2].append(k)
        for part, keys in enumerate(parts):
            rng.shuffle(keys)
            for arm in ARMS:
                intro = None
                ids = {}
                rows = []
                for key in keys:
                    if stage == "D":
                        start, body, end = source_prompts[key].rsplit("\n\n", 2)
                        if arm == "roles":
                            low = start.index("Give an explicit rule")
                            high = start.index("Never invent claims", low)
                            start = (
                                start[:low] + (FOLDER / "roles.txt").read_text() + start[high:]
                            )
                    else:
                        raw = drafts[n, arm, key]
                        if raw is None:
                            continue
                        res = extract_passage(texts[key], reviews=["M"], responses={"D": raw})
                        if res.readings["D"] is None:
                            continue
                        start, body = res.pending["M"].rsplit("\n\n", 1)
                        end = ""
                    assert intro in (None, start)
                    intro = start
                    ticket = f"{len(ids) + 1:02d}"
                    ids[ticket] = key
                    rows.append(json.dumps([ticket, json.loads(body)], ensure_ascii=False))
                files = {
                    "instructions.txt": (intro or "") + "\n",
                    "passages.jsonl": "\n".join(rows) + "\n",
                    "suffix.txt": end + "\n",
                }
                yield (stage + str(n) + str(part) + arm, n, arm, ids, files)


def unpack(suites, stage, data, drafts=None):
    values = {}
    for name, n, arm, ids, files in tasks(suites, stage, drafts):
        record = data[name]
        assert record["hashes"] == fingerprint(ids, files)
        assert not record["outputs"].keys() - ids.keys()
        for ticket, key in ids.items():
            assert (n, arm, key) not in values
            values[n, arm, key] = record["outputs"].get(ticket)
    return values


def exchange(stage, folder, collect, *, archive=DEST):
    suites = collections()
    drafts = unpack(suites, "D", read(archive / "drafts.json")) if stage == "M" else None
    bank = {}
    for idx, (name, _, _, ids, files) in enumerate(
        tasks(suites, stage, drafts), (201 if stage == "D" else 401)
    ):
        root = folder / str(idx)
        if collect:
            assert all((root / key).read_text() == val for key, val in files.items())
            replies = read(root / "answers.json")
            assert not replies.keys() - ids.keys()
            bank[name] = {"hashes": fingerprint(ids, files), "outputs": replies}
        else:
            root.mkdir(mode=0o700)
            for key, val in files.items():
                (root / key).write_text(val)
            print(idx, len(ids))
    if collect:
        path = archive / ("drafts.json" if stage == "D" else "reviews.json")
        with path.open("x") as target:
            target.write(dump(bank))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "collect"))
    parser.add_argument("stage", choices=("D", "M"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--archive", type=Path, default=DEST)
    cmd = parser.parse_args()
    exchange(cmd.stage, cmd.directory, cmd.command == "collect", archive=cmd.archive)
