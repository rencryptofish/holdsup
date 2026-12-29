"""Audit the saved timeline sources offline, or refresh with --refresh.

The live pass checks four essays, one chart and six research pages in memory.
For the remaining two sites, supply permitted plain-text exports or retain
the original rendered-page receipts. No article text is saved in the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import runpy
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import urlopen

from holdsup.models import Selector
from holdsup.provenance import finding_ids
from holdsup.sources import SourceDocument, SourcePack, SourceRef, audit_sources, bind_sources

HERE = Path(__file__).resolve().parent
RECEIPT = HERE / "timeline.sources.json"
REPLAY = runpy.run_path(str(HERE / "replay.py"))
BASE = REPLAY["BASE"]
PAGE_IDS = {0: "introduction", 1: "agi", 2: "superintelligence", 8: "parting"}

# These are SHA-256 fingerprints of particular normalized paragraphs, selected
# against the cited pages. Store neither their wording nor whole article bodies.
# METR tasks and gap select the result headings in sections 3.A.1 and 3.B.2.
LINKS = {
    "compute_record": (
        "epoch",
        "8e47a32bc55bad0a6e642fedad95c513b3cd32cd205f5c7d57b2030abcb3567c",
    ),
    "efficiency_record": (
        "ho",
        "5089ceb8b304987f508e3c84c60eb1976e20dbb8768e25d623cd8a154e1294a2",
    ),
    "exam_record": (
        "gpt4",
        "20dcfcd77ded14636bfef3cc6d6a1cf611032920d8f5926ed3dd7c802328241e",
    ),
    "tool_record": (
        "react",
        "66424def9c269baed62b4ec010fd2c499e59eaf2c53eb7c80fe5c0089d9afa01",
    ),
    "tasks": (
        "metr_tasks",
        "fc42fe23d82776adf35e5284bd29b9f8f5d450ce1d1f645bd57c3b3edb287d48",
    ),
    "gap": (
        "metr_tasks",
        "c71633d7a1d62f80ae8e7e1854c211fad5de6a19905b04642adab8f5789b9e76",
    ),
    "pace": (
        "metr_pace",
        "0c8d1d1d26722fd2e1d99122823408e625c96cd31a1f95f05cc666ad1c30b7af",
    ),
    "supervised": (
        "anthropic",
        "6b4748493b82e9c0d312264c1bbe629a1b62e0d8b9f57a336b1d20d8bf556cb9",
    ),
    "oversight_gap": (
        "anthropic",
        "97694f452da93a478a306d759e486c654e017fe7e1c6a8665cc95f2cf545c53b",
    ),
    "experiments": (
        "openai",
        "3cb9ade43679ad9863deb3edbe061c8a5273e656075cd0fa204151c818dc7e57",
    ),
}
EXCERPTS = {"anthropic", "openai"}
CHART = (
    "https://situational-awareness.ai/wp-content/uploads/2024/06/overview_ooms_2023to2027.png"
)
IMAGE_HASH = "8214e1d74536ac0eba1aba5f1d117e04d350cbd50210fab166061437374f56f2"
TRANSCRIPTION = "2023-2027 (Projection) Compute 2-3 OOMs"


class Paragraphs(HTMLParser):
    """Plain text of the HTML body. Keep paragraph boundaries and drop scripts."""

    breaks = frozenset(
        {
            "article",
            "blockquote",
            "br",
            "div",
            "figcaption",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "li",
            "p",
            "tr",
        }
    )

    def __init__(self):
        super().__init__()
        self.active = False
        self.hidden = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.active = True
        if tag in {"script", "style", "noscript", "svg"}:
            self.hidden += 1
        if tag in self.breaks:
            self.parts.append("\n")
        if tag in {"th", "td"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag == "body":
            self.active = False
        if tag in {"script", "style", "noscript", "svg"}:
            self.hidden -= 1
        if tag in self.breaks:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.active and not self.hidden:
            self.parts.append(data.replace("\n", " "))

    def extract(self, html):
        self.feed(html)
        self.close()
        return "\n".join(
            " ".join(s.split()) for s in "".join(self.parts).splitlines() if s.strip()
        )


def span(text, claim):
    doc, digest = LINKS[claim]
    lines = text.splitlines()
    matches = []
    start = 0
    for row in lines:
        if hashlib.sha256(row.encode()).hexdigest() == digest:
            matches.append((start, start + len(row)))
        start += len(row) + 1
    if len(matches) != 1:
        raise ValueError(f"Recheck the exact paragraph(s) for {claim!r} on {doc!r}.")
    return matches[0]


def add_evidence(pack, review, exports):
    """Use two explicitly supplied rendered-page exports for sites denying script access."""
    for fid, item in zip(finding_ids(review), review.evidence, strict=True):
        if item.claim == "hardware_band":
            if item.source != CHART:
                raise ValueError("Recheck the projection chart URL.")
            with urlopen(CHART, timeout=25) as response:
                if hashlib.sha256(response.read()).hexdigest() != IMAGE_HASH:
                    raise ValueError(
                        "The chart image has changed. Reinspect the transcription."
                    )
            pack.documents["chart"] = SourceDocument(
                url=item.source,
                role="evidence",
                scope="excerpt",
                medium="transcription",
                snapshot=IMAGE_HASH,
                context=(
                    "AI model transcription by Codex from the chart title and left column. "
                    "Region x=130-905, y=130-860 pixels from top left in the 2540x1440 PNG. "
                    "The snapshot records the original image SHA-256. Review the image independently."
                ),
                text=TRANSCRIPTION,
            )
            pack.findings[fid] = SourceRef(document="chart", start=0, end=len(TRANSCRIPTION))
            continue
        if item.claim not in LINKS:
            continue
        doc = LINKS[item.claim][0]
        if doc in EXCERPTS and exports is None:
            continue
        if doc not in pack.documents:
            if doc in EXCERPTS:
                lines = [
                    " ".join(line.split()) for line in exports[doc].splitlines() if line.strip()
                ]
                rendered = "\n".join(lines)
                pieces = [
                    rendered[slice(*span(rendered, key))]
                    for key, (source, _) in LINKS.items()
                    if source == doc
                ]
                text = "\n\n".join(pieces)
            else:
                if not item.source.startswith(
                    ("https://epoch.ai/", "https://arxiv.org/", "https://metr.org/")
                ):
                    raise ValueError(f"Unexpected evidence URL {item.source!r}")
                with urlopen(item.source, timeout=25) as response:
                    text = Paragraphs().extract(response.read().decode("utf-8"))
            pack.documents[doc] = SourceDocument(
                url=item.source,
                role="evidence",
                text=text,
                scope="excerpt" if doc in EXCERPTS else "full",
            )
        start, end = span(pack.documents[doc].text, item.claim)
        pack.findings[fid] = SourceRef(document=doc, start=start, end=end)


def retain_exports(fresh, review):
    """Carry forward whole, unmodified excerpt receipts. The next audit verifies them."""
    previous = SourcePack.from_json(RECEIPT.read_bytes())
    for doc in sorted(EXCERPTS):
        fresh.documents[doc] = previous.documents[doc]
        fresh.binding.documents[doc] = previous.binding.documents[doc]
    for fid, item in zip(finding_ids(review), review.evidence, strict=True):
        if item.claim in LINKS and LINKS[item.claim][0] in EXCERPTS:
            fresh.findings[fid] = previous.findings[fid]
            key = f"findings:{fid}"
            fresh.binding.links[key] = previous.binding.links[key]
    print(
        "Retained the archived Anthropic and OpenAI excerpts. Use --exports to recheck them.",
        file=sys.stderr,
    )


def in_section(html, fragment, quote):
    """Check an exact named footnote or essay section, not just the page URL."""
    marker = f'id="{fragment}"'
    if html.count(marker) != 1:
        return False
    start = html.index(marker)
    tag = html[html.rfind("<", 0, start) : start]
    if tag.startswith("<li "):
        end = html.find("</li>", start)
    elif tag.startswith("<h3 "):
        boundary = re.search(r"<h[123]\b|</article>", html[start:])
        end = start + boundary.start() if boundary else -1
    else:
        return False
    return end > start and html.count(quote, start, end) == 1


def inspect_live(graph, review, extension, exports):
    manifest = REPLAY["read"](BASE / "sources.json")
    article_text = runpy.run_path(str(BASE / "run.py"))["ArticleText"]
    pages = manifest["pages"]
    anchors = dict(manifest["anchors"]["trajectory"])
    anchors.update(
        {
            key: pages.index(extension["source"])
            for key, claim in extension["claims"].items()
            if claim.get("quote")
        }
    )
    if set(anchors) != {k for k, c in graph.claims.items() if c.origin == "stated"}:
        raise ValueError("Check the timeline's stated claims against the page manifest.")
    if set(anchors.values()) != set(PAGE_IDS):
        raise ValueError("Recheck the four source URLs before refreshing.")

    pack = SourcePack()
    originals = {}
    for page, key in PAGE_IDS.items():
        url = pages[page]
        if not url.startswith("https://situational-awareness.ai/"):
            raise ValueError(f"Unexpected essay URL {url!r}")
        with urlopen(url, timeout=25) as response:
            originals[key] = response.read().decode("utf-8")
        pack.documents[key] = SourceDocument(
            url=url,
            speaker="Leopold Aschenbrenner",
            text=article_text().extract(originals[key]),
            role="both" if page in (1, 2) else "argument",
        )
    for key, page in anchors.items():
        # Essay II says "millions of copies" twice. The second occurrence names
        # the larger deployment used by the forecast's productive-fleet premise.
        selector = Selector(prefix="many ") if key == "fleet" else None
        pack.claims[key] = SourceRef(document=PAGE_IDS[page], selector=selector)

    located = audit_sources(graph, review, pack)
    for key, check in located.claims.items():
        if check.location != "unique":
            raise ValueError(f"Recheck the location of {key!r} in {check.document!r}.")
    for fid, item in zip(finding_ids(review), review.evidence, strict=True):
        base, _, fragment = item.source.partition("#")
        if not fragment or item.claim not in anchors or base != pages[anchors[item.claim]]:
            continue
        doc = PAGE_IDS[anchors[item.claim]]
        quote = graph.claims[item.claim].quote
        if not in_section(originals[doc], fragment, quote):
            raise ValueError(f"Recheck the cited section of {item.claim!r}.")
        anchor = located.claims[item.claim]
        pack.findings[fid] = SourceRef(document=doc, start=anchor.start, end=anchor.end)

    add_evidence(pack, review, exports)
    fresh = bind_sources(graph, review, pack).without_text()
    if exports is None:
        retain_exports(fresh, review)
    return fresh


def audit_timeline(*, refresh=False, exports=None):
    extension = REPLAY["read"](HERE / "extension.json")
    graph, review = REPLAY["checked_inputs"](extension)
    if refresh:
        pack = inspect_live(graph, review, extension, exports)
        raw = pack.model_dump_json(exclude_none=True, exclude_defaults=True) + "\n"
    else:
        raw = RECEIPT.read_text(encoding="utf-8")
    pack = SourcePack.from_json(raw)
    audit = audit_sources(graph, review, pack, as_of=REPLAY["CUTOFF"])
    if audit.status == "stale" or not all(
        link.location == "unique" and link.archived for link in audit.claims.values()
    ):
        raise ValueError("The timeline or its receipt changed. Review before refreshing.")
    for fid, item in zip(finding_ids(review), review.evidence, strict=True):
        check = audit.findings[fid]
        if not check.archived or check.location != "unique":
            raise ValueError(f"Missing evidence receipt for {item.claim}.")
        if item.claim == "hardware_band" and (
            check.medium != "transcription"
            or audit.documents["chart"].snapshot != IMAGE_HASH
            or check.quote_revision != hashlib.sha256(TRANSCRIPTION.encode()).hexdigest()
        ):
            raise ValueError("The chart or its transcription changed. Recheck both.")
        if item.claim in LINKS and check.quote_revision != LINKS[item.claim][1]:
            raise ValueError(f"Changed evidence passage for {item.claim}.")
    if refresh:
        RECEIPT.write_text(raw, encoding="utf-8")
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Recheck the public articles and replace the receipt.",
    )
    parser.add_argument(
        "--exports",
        metavar="FILE",
        help="With --refresh, read authorized rendered text as JSON with 'anthropic' and 'openai' string fields. Use '-' for stdin.",
    )
    args = parser.parse_args()
    if args.exports and not args.refresh:
        parser.error("--exports requires --refresh")
    exports = None
    if args.exports:
        exports = (
            json.load(sys.stdin)
            if args.exports == "-"
            else json.loads(Path(args.exports).read_text(encoding="utf-8"))
        )
    audit = audit_timeline(refresh=args.refresh, exports=exports)
    print(
        json.dumps(
            {
                "status": audit.status,
                "archived_documents": sorted(
                    k for k, v in audit.documents.items() if v.status == "archived"
                ),
                "claim_locations": Counter(c.location for c in audit.claims.values()),
                "claim_meaning": Counter(c.meaning for c in audit.claims.values()),
                "finding_locations": Counter(
                    c.medium if c.location == "unique" else c.location
                    for c in audit.findings.values()
                ),
                "finding_stance": Counter(c.stance_check for c in audit.findings.values()),
                "unresolved_passages": len(audit.coverage.unresolved),
                "coverage_complete": audit.coverage.complete,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
