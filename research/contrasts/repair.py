"""Check guarded essay edits with one unseen, determinate question per panel."""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter
from pathlib import Path

from prepare import HERE, WORK, read, save

from holdsup import ContrastRevisionInput, reconcile_ballots, revise_contrasts
from holdsup.contrast_review import _unsupported_judgment


def request(folder, key, votes, *, all_labels):
    prior = read(folder / "private" / f"{key}.json")
    vote = votes[key]
    assert vote["plan"] == prior["plan"]["revision"]
    labels = reconcile_ballots(
        prior["plan"]["packet"], vote["ballots"], adjudicator=vote.get("adjudicator")
    )
    eligible = sorted(k for k, v in labels.answers.items() if not _unsupported_judgment(v))
    questions = prior["plan"]["packet"]["questions"]

    def target(key):
        claim = questions[key]["target"]
        return claim["start"], claim["end"]

    distinct = [k for k in eligible if all(target(k) != target(x) for x in eligible if k != x)]
    if not all_labels and len(eligible) > 1 and not distinct:
        raise ValueError(f"{key} has no control with a separate target")
    return ContrastRevisionInput.model_validate(
        {
            "review": {
                "request": prior["request"],
                "plan": prior["plan"],
                "ballots": vote["ballots"],
                "adjudicator": vote.get("adjudicator"),
            },
            "holdout": distinct[-1:] if not all_labels and len(eligible) > 1 else [],
        }
    )


def brief(result):
    data = {
        "base": result.base,
        "status": result.status,
        "revision": result.revision,
        "editor_prompt": result.calls[0].prompt_sha256 if result.calls else None,
        "visible": result.feedback,
        "controls": result.holdout,
        "before": result.before,
        "after": result.after,
    }
    if result.patch:
        patch = result.patch.model_dump(exclude_defaults=True)
        # Preserve graph-only edits and a digest of the rationale, never article quotes.
        patch["rationale"] = "sha256-" + hashlib.sha256(patch["rationale"].encode()).hexdigest()
        data["patch"] = patch
    return data


def run(work, mode, all_labels):
    parts = "fit" if all_labels else "control"
    root = work / "essays"
    folder = root / parts
    folder.mkdir(parents=True, exist_ok=True)
    votes = read(HERE / "essays.ballots.json")
    archive = read(HERE / f"essays.{parts}.json") if mode == "replay" else None
    rows = {}
    for key, info in read(HERE / "essays.review.json")["rows"].items():
        if info["status"] != "conflict":
            continue
        job = request(root, key, votes, all_labels=all_labels)
        output = folder / f"{key}.json"
        if mode == "freeze" and output.exists():
            job.responses["revise"] = output.read_text()
        if archive and "patch" in archive[key]:
            patch = archive[key]["patch"].copy()
            patch["rationale"] = "Rationale withheld."
            job.responses["revise"] = patch
        result = revise_contrasts(job)
        if result.status == "pending" and mode == "prepare":
            (folder / (key + ".txt")).write_text(result.pending["revise"])
        elif result.status in ("pending", "invalid"):
            raise ValueError((key, result.status, [c.error for c in result.calls]))
        if result.candidate is not None:
            save(folder / f"{key}.candidate.json", result.candidate.model_dump())
        row = brief(result)
        if archive and "patch" in row:
            row["patch"]["rationale"] = archive[key]["patch"]["rationale"]
        rows[key] = row
        print(
            key,
            result.status,
            result.base,
            dict(Counter(result.before.values())),
            dict(Counter(result.after.values())),
            flush=True,
        )
    if mode != "prepare":
        if archive and archive != rows:
            raise ValueError("edited graph or control results changed")
        save(folder / "results.json", rows)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("mode", choices=["prepare", "freeze", "replay"])
    args.add_argument("--all-labels", action="store_true")
    args.add_argument("--work", type=Path, default=WORK)
    opts = args.parse_args()
    run(opts.work, opts.mode, opts.all_labels)
