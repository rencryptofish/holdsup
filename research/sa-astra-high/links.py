"""Locate headings and notes in the pinned source, and inspect a claim locally."""

from __future__ import annotations

import argparse
from functools import lru_cache
from urllib.parse import quote

from archive import decode
from graphs import location
from sources import HERE, NAMES, PRIVATE, Article, read, source

from holdsup.models import Selector, locate


class Sections(Article):
    def __init__(self):
        super().__init__()
        self.fragment = None
        self.targets = []

    def finish(self):
        before = len(self.lines)
        super().finish()
        if len(self.lines) > before:
            self.targets.append(self.fragment)

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if not self.active or self.ignore:
            return
        info = dict(attrs)
        if tag in ("h1", "h2", "h3", "h4") or (
            tag == "li" and "footnote" in (info.get("class") or "").split()
        ):
            self.fragment = info.get("id") or self.fragment


@lru_cache
def targets(key):
    page = Sections()
    lines = page.parse((PRIVATE / "html" / f"{NAMES.index(key)}.html").read_text())
    result = {}
    index = 0
    for n, text in enumerate(source(key).text.splitlines(), 1):
        index = lines.index(text, index)
        result[n] = quote(page.targets[index]) if page.targets[index] else ""
        index += 1
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("page", choices=(*NAMES, "series"))
    cli.add_argument("id")
    cli.add_argument("--arm", default="A", choices=("A", "B", "C", "dependencies"))
    args = cli.parse_args()
    key = args.page
    name = args.arm
    if name == "dependencies" and key == "series":
        cli.error("The combined reading has arms A, B and C only.")
    doc = source(key).text
    entry = read(HERE / "readings" / f"{key}-{name}.json")
    stage = read(HERE / "results" / f"{key}.json")["readings"][name]["selected"]
    answer = entry["requests"]["D" if name == "dependencies" else stage]["answer"]
    g = answer.get("graph", answer)
    if args.id not in g["claims"]:
        cli.error(f"{key} reading {name} has no claim named {args.id}.")
    row = decode(g["claims"][args.id], doc)
    if row.get("quote"):
        selector = Selector.model_validate(row["selector"]) if row.get("selector") else None
        spans = locate(doc, row["quote"], selector)
        if not spans:
            cli.error("The source wording is missing from the snapshot.")
        if len(spans) > 1:
            print("Ambiguous quotation with", len(spans), "matches")
        for offset, _ in spans:
            page, ln = location(key, offset)
            anchor = targets(page)[ln]
            print(
                page,
                ln,
                read(HERE / "sources.json")[page]["url"] + ("#" + anchor if anchor else ""),
            )
        print(row["quote"])
    else:
        print("Reconstructed", row["proposition"])
    for sid, step in g["steps"].items():
        if step["conclusion"] == args.id:
            print("Via", sid, "+".join(step["premises"] + step.get("backing", [])))
