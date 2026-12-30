"""Prepare the nine local essay forms, or import independent human responses."""

from __future__ import annotations

import argparse
import html
from pathlib import Path

from prepare import WORK, read, save

from holdsup import (
    ContrastBallot,
    ContrastPlan,
    contrast_form,
    dispute_packet,
    resolve_contrasts,
    validate_ballot,
)

ESSAYS = ("intro", "I", "II", "IIIa", "IIIb", "IIIc", "IIId", "IV", "V")


def load_votes(path):
    votes = {}
    for item in sorted(path.glob("*.json")):
        ballot = ContrastBallot.from_json(item.read_bytes())
        if ballot.kind != "human" or ballot.revision in votes:
            raise ValueError(f"{path} needs one human ballot per revision")
        votes[ballot.revision] = ballot
    return votes


def form(folder, key, packet):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (key + ".html")).write_text(contrast_form(packet) + "\n")
    return f'<li><a href="{key}.html">{"Introduction" if key == "intro" else html.escape(key)}</a> · {len(packet.questions)} questions</li>'


def index(folder, links, title):
    folder.mkdir(parents=True, exist_ok=True)
    content = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
body{{max-width:630px;margin:8vh auto;padding:0 22px;background:#fbfaf5;color:#172e2b;font:17px/1.55 system-ui}}
h1{{font:600 36px/1.12 Georgia,serif}}a{{color:#11584d;font-weight:bold}}
ul{{padding:0;list-style:none}}li{{padding:10px 0;border-top:1px solid #d7dbd4}}
</style>
<main><p>HoldsUp · Independent review</p>
<h1>{title}</h1>
<p>Read each passage on your own. For each question decide whether the author's reasoning still supports the conclusion under the listed conditions. Keep the same assigned reviewer ID for every form.</p>
<p>Download a separate JSON ballot for each essay before closing its tab. The forms run locally.</p>
<ul>{"".join(links)}</ul>
</main></html>
"""
    (folder / "index.html").write_text(content)


def run(work, locations):
    if len(locations) not in (0, 2, 3):
        raise ValueError("use no ballot folders, two independent folders, or two and a third")
    root = work / "essays"
    output = root / "human"
    readers = [load_votes(path) for path in locations]
    forms, disputes, results = [], [], {}
    names = [set() for _ in readers]
    for key in ESSAYS:
        raw = read(root / "private" / f"{key}.json")
        plan = ContrastPlan.model_validate(raw["plan"])
        packet = plan.packet
        if not readers:
            forms.append(form(output / "forms", key, packet))
            continue
        votes = []
        for i, mailbox in enumerate(readers[:2]):
            if packet.revision not in mailbox:
                raise ValueError(f"missing original ballot for {key}, reader {i + 1}")
            vote = validate_ballot(packet, mailbox.pop(packet.revision))
            if vote.answers.keys() != packet.questions.keys():
                raise ValueError(f"missing answers for {key}, reader {i + 1}")
            names[i].add(vote.reviewer)
            votes.append(vote)
        subset = dispute_packet(packet, votes)
        third = None
        if subset.questions and len(readers) == 2:
            disputes.append(form(output / "disputes", key, subset))
        if subset.questions and len(readers) == 3:
            if subset.revision not in readers[2]:
                raise ValueError(f"missing third ballot for {key}")
            third = validate_ballot(subset, readers[2].pop(subset.revision))
            if third.answers.keys() != subset.questions.keys():
                raise ValueError(f"missing answers for {key}, third reader")
            names[2].add(third.reviewer)
        decision = resolve_contrasts(raw["request"], plan, votes, adjudicator=third)
        results[key] = decision.model_dump()
    if any(readers):
        raise ValueError("one or more ballot folders contain unknown revisions")
    if any(len(users) > 1 for users in names):
        raise ValueError("use the same assigned reviewer ID across documents")
    if forms:
        index(output / "forms", forms, "Situational Awareness")
        print("Prepared", len(forms), "blind forms in", output / "forms")
    if results:
        if disputes:
            index(output / "disputes", disputes, "Questions for independent adjudication")
        save(
            output / "private" / ("final.json" if len(readers) == 3 else "initial.json"),
            results,
        )
        print("Reviewed", len(results), "essays. Dispute forms requested", len(disputes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="*", type=Path)
    parser.add_argument("--work", default=WORK, type=Path)
    options = parser.parse_args()
    run(options.work, options.folders)
