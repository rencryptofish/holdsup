"""Fetch and pin the series' article prose locally. Leave article text outside git."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import ClassVar
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PRIVATE = REPO / ".holdsup-runs" / "sa-astra-high"
PAGES = json.loads((REPO / "examples/situational-awareness/sources.json").read_bytes())["pages"]
NAMES = ("intro", "I", "II", "IIIa", "IIIb", "IIIc", "IIId", "IV", "V")


def digest(data: str | bytes):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def read(path):
    return json.loads(path.read_bytes())


class Article(HTMLParser):
    """Keep prose, headings, HTML lists and tables, captions and textual footnotes."""

    blocks: ClassVar[set[str]] = {
        "article",
        "p",
        "br",
        "hr",
        "h1",
        "h2",
        "h3",
        "h4",
        "li",
        "figcaption",
        "tr",
        "blockquote",
        "cite",
        "div",
        "ul",
        "ol",
        "pre",
        "section",
    }
    void: ClassVar[set[str]] = {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }

    def __init__(self):
        super().__init__()
        self.active = False
        self.ignore = []
        self.lines = []
        self.tmp = []
        self.notes = 0
        self.images = 0

    def finish(self):
        line = " ".join("".join(self.tmp).split())
        if line:
            self.lines.append(line)
        self.tmp.clear()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "article":
            self.active = True
        if not self.active:
            return
        if (
            self.ignore
            or tag in ("nav", "script", "style", "svg", "noscript", "footer")
            or (
                attrs.get("id") == "ez-toc-container"
                or attrs.get("rel") == "footnote"
                or "footnote-return" in (attrs.get("class") or "").split()
            )
        ):
            if tag not in self.void:
                self.ignore.append(tag)
            return
        if tag in self.blocks:
            self.finish()
        if tag in ("td", "th"):
            self.tmp.append(" ")
        if tag == "img":
            self.images += 1
        if tag == "li" and "footnote" in (attrs.get("class") or "").split():
            self.notes += 1

    def handle_endtag(self, tag):
        if not self.active:
            return
        if self.ignore:
            if self.ignore[-1] == tag:
                self.ignore.pop()
            return
        if tag in self.blocks:
            self.finish()
        if tag == "article":
            self.active = False

    def handle_data(self, data):
        if self.active and not self.ignore:
            self.tmp.append(data)

    def parse(self, html):
        self.feed(html)
        self.close()
        if self.active or self.ignore or not self.lines:
            raise ValueError("Malformed or missing article")
        return self.lines


def collect():
    data = {}
    for idx, (k, url) in enumerate(zip(NAMES, PAGES, strict=True)):
        if not url.startswith("https://situational-awareness.ai/"):
            raise ValueError(url)
        path = PRIVATE / "html" / f"{idx}.html"
        if not path.exists():
            with urlopen(url, timeout=30) as response:
                html = response.read()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(html)
        html = path.read_text(encoding="utf8")
        parser = Article()
        lines = parser.parse(html)
        if idx == 0:
            # Linked chapter blurbs repeat material and would give this reader
            # a different task from reading the introduction as written.
            lines = lines[: lines.index("Table of Contents")]
        lines = [
            line
            for j, line in enumerate(lines)
            if not re.match(r"^(?:Next|Previous) (?:post|essay) in (?:the )?series", line, re.I)
            and not (
                j
                and re.match(
                    r"^(?:Next|Previous) (?:post|essay) in (?:the )?series", lines[j - 1], re.I
                )
            )
        ]
        text = "\n".join(lines)
        assert len(text) > 500
        data[k] = {
            "url": url,
            "title": lines[0],
            "words": len(text.split()),
            "lines": len(lines),
            "footnotes": parser.notes,
            "sha256": digest(text),
        }
        folder = PRIVATE / "text"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / (k + ".txt")).write_text(text, encoding="utf8")
    return data


def source(k):
    from holdsup import Source

    if k == "series":
        return Source(text="\n\n".join(source(name).text for name in NAMES), url=PAGES[0])
    item = read(HERE / "sources.json")[k]
    text = (PRIVATE / "text" / (k + ".txt")).read_text(encoding="utf8")
    if digest(text) != item["sha256"]:
        raise ValueError(f"Source changed for {k}")
    return Source(text=text, url=item["url"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--pin", action="store_true")
    data = collect()
    path = HERE / "sources.json"
    if cli.parse_args().pin:
        if path.exists():
            raise SystemExit("Already pinned")
        save(path, data)
    elif read(path) != data:
        raise SystemExit("Article text changed. Use the original snapshot to replay.")
    print(sum(v["words"] for v in data.values()), "words")
    for k, v in data.items():
        print(k, v["words"], v["lines"], v["footnotes"], v["title"])
