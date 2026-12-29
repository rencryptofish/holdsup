"""Research-only topic splits for in-context calibration of archived drafts.

Only eligible training examples have a reference graph. A separate worker with a
fresh context sees a single folder. Do not prime it with answers from other folds.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

from blind import write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fidelity-next"))
from extended import subset
from fidelity_microtexts import corpus_paths, segments
from microtexts import reference
from transfer import corpus_slice

from holdsup import parse_relations


def group_folds(groups, n=4):
    """Balance text counts with a deterministic greedy assignment by topic."""
    if n < 2 or n > len(set(groups.values())):
        raise ValueError("expected at least one group per fold and two or more folds")
    buckets = defaultdict(list)
    for k, label in groups.items():
        buckets[label].append(k)
    rows = [[] for _ in range(n)]
    for _label, keys in sorted(buckets.items(), key=lambda pair: (-len(pair[1]), pair[0])):
        min(rows, key=len).extend(sorted(keys))
    return rows


def label(root):
    units = segments(root)
    t, moves = reference(root)
    raw = (
        t
        + " "
        + " ".join(
            "+".join(group) + relation + target for group, (relation, target) in moves.items()
        )
    )
    return parse_relations(units, raw).code()


def prompt_line(i, u, draft):
    return (
        f"{i:03d} | "
        + " ".join(f"[{j}] {v}" for j, v in sorted(u.items(), key=lambda row: int(row[0])))
        + "\n  Draft  "
        + draft
    )


def by_topic(first, second, split):
    if split == "old":
        graphs = {
            ("old", k): ET.parse(p).getroot()
            for k, p in corpus_paths(first, "held_out").items()
        }
        # The other 23 examples are teaching texts by one author.
        groups = {key: g.get("topic_id") or "teaching-set" for key, g in graphs.items()}
    elif split == "new":
        graphs = {("new", k): g for k, g in corpus_slice(second).items()}
        groups = {key: g.get("topic_id") for key, g in graphs.items()}
        groups.update(
            {("extra", k): g.get("topic_id") for k, g in subset(second, "multiple").items()}
        )
    else:
        raise ValueError("choose old or new")
    return graphs, groups


def batches(graphs, groups, sources, drafts, seed=1789):
    folds = group_folds(groups)
    sequence = random.Random(seed)
    for f, test in enumerate(folds):
        sequence.shuffle(test)
        test_topics = {groups[k] for k in test}
        train = sorted(k for k in graphs if groups[k] not in test_topics)
        if not set(test).isdisjoint(train) or any(s == "extra" for s, k in train):
            raise ValueError("invalid training roster")
        sequence.shuffle(train)

        def line(i, k):
            s, t = k
            return prompt_line(i, sources[s][t], drafts[s][t])

        mapping = {f"{i:03d}": k for i, k in enumerate(test, 1)}
        passages = "\n".join(line(i, k) for i, k in enumerate(test, 1)) + "\n"
        training = (
            "\n".join(
                line(i, k) + "\n  Expert " + label(graphs[k]) for i, k in enumerate(train, 1)
            )
            + "\n"
        )
        yield f, mapping, passages, training


def setup(w, split, seed=1789):
    graphs, groups = by_topic(w / "corpus", w / "second", split)
    sources = {
        s: json.loads((w / (s + ".json")).read_bytes()) for s in sorted({s for s, k in groups})
    }
    drafts = {s: json.loads((w / "a-sealed" / (s + ".json")).read_bytes()) for s in sources}
    for f, mapping, passages, training in batches(graphs, groups, sources, drafts, seed):
        name = f"cal-{split}-{f}"
        folder = w / name
        folder.mkdir(mode=0o700)
        write_json(w / (name + "-key.json"), mapping)
        write_json(
            folder / "sizes.json", {i: len(sources[s][k]) for i, (s, k) in mapping.items()}
        )
        (folder / "passages.txt").write_text(passages)
        (folder / "training.txt").write_text(training)
        print(name, training.count("  Expert "), len(mapping))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    for split in ("old", "new"):
        setup(args.work, split)
