"""Offline diagnostic of the frozen wording proposals on both blind validation arms."""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from holdsup import Argument, extract_passage, score_fidelity
from holdsup.literals import _MODAL

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "transfer-diagnosis" / "wording")]
from reader_study import answers, graph_runs, read  # noqa: E402
from wording_replay import proposals, summarize, verified  # noqa: E402


def controls():
    """Illustrative lexical errors, excluded from every validation count."""
    for quote, who, proposal in [
        ("The clerk reports for duty at nine.", "clerk", "named"),
        ("I suspect the newly appointed treasurer.", None, "conjecture"),
    ]:
        graph = Argument.from_extraction(
            {
                "thesis": "c",
                "claims": {"c": {"quote": quote, "proposition": quote, "speaker": who}},
                "steps": {},
            },
            source={"text": quote},
        )
        assert proposals(graph)[proposal] != graph


def audit(arm, details):
    root = ROOT / "validation" / arm
    archive = verified(root)["validation"]
    drafts, reviews = (answers(root, stage) for stage in ("D", "M"))
    invalid, misses, false = Counter(), Counter(), Counter()
    rows, edits = defaultdict(list), defaultdict(Counter)
    for group, suite, n, readings, counts in graph_runs(root):
        run = archive["runs"][n - 1]
        assert counts == run["reviews"]
        for key, source in suite.passages().items():
            idx = n, (group, key)
            responses = {"D": drafts[idx], "M": reviews[idx]}
            result = extract_passage(source, reviews=["M"], responses=responses)
            if result.calls[-1].error:
                assert readings["D"][key] == readings["M"][key]
                for cid, edit in reviews[idx]["modalities"].items():
                    claim = readings["D"][key].claims[cid]
                    invalid[
                        key,
                        cid,
                        edit["cue"],
                        tuple(_MODAL.findall(claim.quote)),
                        result.calls[-1].error,
                    ] += 1

        original = readings["M"]
        variants = {k: proposals(g) for k, g in original.items()}
        graphs = dict(readings)
        for name in next(iter(variants.values())):
            if name != "as_read":
                graphs[name] = {k: opts[name] for k, opts in variants.items()}

        reports = {}
        for name, values in graphs.items():
            before = "D" if name in ("D", "M") else "M"
            if name not in ("D", "M") and values == original:
                score = reports["M"]
            else:
                score = score_fidelity(suite, {"predictions": values})
            reports[name] = score
            base = reports[before]
            assert score.protocol == "counterfactual_fidelity_v1"
            assert score.suite_revision == archive["suite_revision"]
            if name in ("D", "M"):
                assert score.prediction_revision == run[name + "_revision"]

            # Also checks metadata-only diffs, solver traces, status, verdicts and paths.
            stats = summarize(base, score, readings[before], values)
            rows[name].append(stats)
            for k, case in score.cases.items():
                ref = suite.cases[k].reference
                for cid, claim in values[k].claims.items():
                    old = readings[before][k].claims[cid]
                    if old == claim:
                        continue
                    exact = [c for c in ref.claims.values() if c.quote == claim.quote]
                    assert len(exact) == 1
                    moved = old.speaker != claim.speaker
                    label = old.speaker if moved else claim.meaning.modality
                    anchor = (
                        "nonlocal" if moved and label.lower() not in claim.quote.lower() else ""
                    )
                    agreement = (exact[0].speaker, exact[0].meaning) == (
                        claim.speaker,
                        claim.meaning,
                    )
                    edits[name][k, cid, label, anchor, agreement] += 1
                for p, trial in case.trials.items():
                    prev = base.cases[k].trials[p]
                    assert trial.false_supports == prev.false_supports
                    if name == "M":
                        false[k] += trial.false_supports
                        if trial.verdicts and trial.paths and not trial.meaning:
                            misses[k, tuple(trial.meaning_issues)] += 1
    assert sum(invalid.values()) == archive["reviews"]["invalid_review"]
    assert sum(false.values()) == archive["aggregate"]["M"]["false_accepts"]
    print(arm, "rejected M", dict(invalid))
    if details:
        print("M meaning-only misses", dict(misses))
        print("False accepts by passage (unchanged)", dict(+false))

    table = []
    for name, records in rows.items():
        assert len(records) == 3
        total = Counter()
        deltas = Counter()
        for r in records:
            total.update({k: v for k, v in r.items() if k not in ("changed", "full")})
            deltas.update(r["changed"])
        full = mean(r["full"] for r in records)
        count = sum(edits[name].values())
        assert count == total["degree_edits"] + total["speaker_edits"]
        assert all(edit[-1] for edit in edits[name]), "edited metadata disagrees with reference"
        assert total["meaning_lost"] == 0
        table.append(
            f"| {arm} | {name} | {count} | {total['passed']} | {full:.2%} | "
            f"{total['gained']} / {total['lost']} |"
        )
        if details and count:
            print(name, "gains by passage and run", [r["changed"] for r in records])
            print("pooled gains", dict(deltas))
            print(
                "passage, claim, speaker or degree, anchor warning, agrees", dict(edits[name])
            )
    return table


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true", help="verify the published table")
    cli.add_argument("--details", action="store_true", help="print item diagnostics")
    args = cli.parse_args()
    controls()
    candidate = read(ROOT / "final-selection.json")["profile"]
    lines = [row for arm in ("roles", candidate) for row in audit(arm, args.details)]
    table = "\n".join(lines)
    print(table)
    if args.check and table not in (HERE / "README.md").read_text():
        raise SystemExit("Published table differs from replay")
