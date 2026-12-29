"""Build and replay matched text pairs. All readings are blind to the other variant."""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path

from path_inputs import CHOICES, HERE, digest, dump, read

from holdsup import FidelitySuite, extract_passage, load_fidelity_suite, score_fidelity

FOLDER = HERE / "contrasts"
WRITERS = ("one", "two", "three")
SEEDS = (3211, 7541, 9137)
ARMS = ("stock", "roles")
KINDS = "RVL"
CONDITIONS = (*KINDS, "leaf")


def slots():
    for writer in WRITERS:
        for pair in read(FOLDER / (writer + ".json")):
            family = pair["kind"]
            change = set(CHOICES[family])
            shared = {"p", "q"} if family == "R" else {"p", "q", "t"}
            assert family in KINDS
            assert set(pair["sentences"]) == shared | change
            assert sorted(pair["order"]) == sorted(shared | {"change"})
            assert pair["genre"] in {"article", "essay", "debate"}
            if pair["genre"] == "debate":
                assert set(pair["speakers"]) == set(pair["order"])
                assert len(set(pair["speakers"].values())) == 2
            else:
                assert not pair["speakers"]
            assert len(set(pair["sentences"].values())) == len(pair["sentences"])
            yield pair


def reference(pair, choice, leaf):
    words = pair["sentences"]
    speakers = pair["speakers"]
    keys = [k for k in pair["order"] if not (k == "t" and leaf)]
    quotes = {k: words[choice if k == "change" else k] for k in keys}
    source = (
        "\n".join(speakers[k] + ": " + quotes[k] for k in keys)
        if speakers
        else " ".join(quotes.values())
    )
    claims = {
        k: {"proposition": q, "quote": q, "speaker": speakers.get(k)}
        for k, q in quotes.items()
        if (k != "change" or choice != "warrant")
    }
    main = {"premises": ["p"], "conclusion": "q"}
    steps = {"main": main}
    attacks = {}
    # Declare expected verdicts directly, before invoking either implementation.
    yes, no, block = "conditional", "unsupported", "defeated"

    def state(grants, expected, deny=()):
        return {"grants": grants, "expected": expected, "contradicts": list(deny)}

    def probe(before, after):
        return {"before": before, "after": after, "kind": after}

    if choice == "input":
        main["premises"].append("change")
        states = {
            "full": state(["change", "p"], yes),
            "no_fact": state(["change"], no),
            "no_rule": state(["p"], no),
        }
        probes = {"fact": probe("full", "no_fact"), "criterion": probe("full", "no_rule")}
    elif choice == "warrant":
        main.update(
            warrant=quotes["change"], warrant_origin="stated", warrant_quote=quotes["change"]
        )
        states = {
            "full": state(["p"], yes),
            "no_fact": state([], no),
            "deny_fact": state([], no, ["p"]),
        }
        probes = {"fact": probe("full", "no_fact"), "denial": probe("full", "deny_fact")}
    elif pair["kind"] == "V":
        steps["rival"] = {"premises": ["t"], "conclusion": "change"}
        attacks["challenge"] = {
            "by": "change",
            "target": "q",
            "kind": "rebut",
            "via": "rival" if choice == "gated" else None,
        }
        states = {
            "base": state(["p"], yes),
            "derived": state(["p", "t"], block),
            "direct": state(["p", "change"], block if choice == "open" else yes),
        }
        probes = {
            "objection": probe("base", "derived"),
            "substitute": probe("derived", "direct"),
            "withdraw": probe("direct", "base"),
        }
    else:
        attacks["challenge"] = {"by": "change", "target": "p", "kind": choice}
        states = {"base": state(["p"], yes), "opposed": state(["p", "change"], no)}
        probes = {"challenge": probe("base", "opposed")}
        if not leaf:
            steps["check"] = {"premises": ["t"], "conclusion": "p"}
            states.update(
                confirmed=state(["p", "t"], yes),
                both=state(["p", "t", "change"], yes if choice == "undermine" else no),
            )
            probes.update(
                confirm=probe("base", "confirmed"),
                rescue=probe("opposed", "both"),
                challenge_both=probe("confirmed", "both"),
            )
    ref = {
        "source": {"text": source},
        "thesis": "q",
        "claims": claims,
        "steps": steps,
        "objections": attacks,
    }
    return {
        "topic": pair["topic"],
        "genre": pair["genre"],
        "split": "held_out",
        "rationale": "Assigned writer role " + choice,
        "reference": ref,
        "states": states,
        "probes": probes,
    }


def make_suite():
    pairs = list(slots())
    assert len({p["topic"] for p in pairs}) == len(pairs) == 18
    assert Counter((p["kind"], p["genre"]) for p in pairs) == Counter(
        {(k, g): 2 for k in KINDS for g in ("article", "essay", "debate")}
    )
    cases = {}
    for idx, pair in enumerate(pairs, 1):
        kind = pair["kind"]
        for side in CHOICES[kind]:
            cases[f"{kind}{idx:02d}_{side}"] = reference(pair, side, False)
            if kind == "L":
                cases[f"D{idx:02d}_{side}"] = reference(pair, side, True)
    suite = FidelitySuite.model_validate(
        {
            "name": "path_contrasts",
            "provenance": "Three new assistant authors and pre-specified roles. Synthetic contrasts, no human adjudication.",
            "cases": cases,
        }
    )
    assert score_fidelity(suite, baseline="reference").summary.score == 1
    return suite


def jobs(suite):
    texts = suite.passages("held_out")
    demos = [c.reference for c in load_fidelity_suite().select("development").values()]
    stock = extract_passage("Sample.", examples=demos).pending["D"].rsplit("\n\n", 2)[0]
    low = stock.index("Give an explicit rule")
    high = stock.index("Never invent claims", low)
    new = stock[:low] + (FOLDER / "roles.txt").read_text() + stock[high:]
    for run, seed in enumerate(SEEDS, 1):
        rng = random.Random(seed)
        groups = {k: [] for k in ("a", "b", "c", "d")}
        for family in "RVLD":
            topics = sorted({k.split("_")[0] for k in texts if k.startswith(family)})
            rng.shuffle(topics)
            assert len(topics) == 6
            for idx, prefix in enumerate(topics):
                for half, key in enumerate("cd" if family == "D" else "ab"):
                    choice = CHOICES["L" if family == "D" else family][(idx + half) % 2]
                    groups[key].append(prefix + "_" + choice)
        assert sorted(k for keys in groups.values() for k in keys) == sorted(texts)
        for part, keys in groups.items():
            rng.shuffle(keys)
            assert len(keys) == len({suite.cases[k].topic for k in keys})
            ids = {f"{i:02d}": k for i, k in enumerate(keys, 1)}
            tasks = []
            for ticket, k in ids.items():
                intro, body, end = (
                    extract_passage(texts[k], examples=demos).pending["D"].rsplit("\n\n", 2)
                )
                assert intro == stock
                tasks.append(json.dumps([ticket, json.loads(body)], ensure_ascii=False))
            for arm, prefix in zip(ARMS, (stock, new), strict=True):
                files = {
                    "instructions.txt": prefix + "\n",
                    "passages.jsonl": "\n".join(tasks) + "\n",
                    "suffix.txt": end + "\n",
                }
                yield f"{run}{part}{arm}", ids, files


def fingerprint(ids, files):
    return {"questions": digest(dump(files).encode()), "key": digest(dump(ids).encode())}


def prepare(folder):
    for name in WRITERS:
        answers = read(folder / "authors" / name / "pairs.json")
        with (FOLDER / (name + ".json")).open("x") as dst:
            dst.write(dump(answers))
    suite = make_suite()
    manifest = {}
    for name, ids, files in jobs(suite):
        root = folder / "packets" / name
        root.mkdir(mode=0o700, parents=True)
        for file, body in files.items():
            (root / file).write_text(body)
        manifest[name] = fingerprint(ids, files)
    manifest["suite_revision"] = score_fidelity(suite, baseline="reference").suite_revision
    with (FOLDER / "manifest.json").open("x") as dst:
        dst.write(dump(manifest))


def collect(folder):
    manifest = read(FOLDER / "manifest.json")
    suite = make_suite()
    archive = {}
    for name, ids, files in jobs(suite):
        root = folder / "packets" / name
        if manifest[name] != fingerprint(ids, files) or any(
            (root / k).read_text() != body for k, body in files.items()
        ):
            raise ValueError(f"Changed ticket for {name}")
        rows = read(root / "answers.json")
        if rows.keys() - ids.keys():
            raise ValueError(f"Unexpected ticket for {name}")
        archive[name] = rows
    with (FOLDER / "responses.json").open("x") as dst:
        dst.write(dump(archive))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "collect"))
    parser.add_argument("workspace", type=Path)
    cmd = parser.parse_args()
    (prepare if cmd.command == "prepare" else collect)(cmd.workspace)
