"""Safety and reproducibility of standalone, prediction-free reviewer files."""

import json
import re
from pathlib import Path

import pytest

from holdsup import (
    ContrastPacket,
    contrast_form,
    contrast_plan,
    extract_contrasts,
    make_packet,
)

EXAMPLE = Path(__file__).parents[1] / "examples" / "contrasts"


def test_untrusted_passage_can_never_close_the_json_script():
    source = "🌙\n</ScRiPt><script>alert(1)</script>&\u2028 \u2029%%HOLDSUP_PACKET%%"
    claim = {"quote": source, "proposition": source, "start": 0, "end": len(source)}
    packet = make_packet(
        {"text": source},
        {"__proto__": {"target": claim, "facts": {}, "after": [], "intermediates": {}}},
    )
    html = contrast_form(packet)
    assert source not in html and "<script>alert(1)" not in html
    assert html.lower().count("</script>") == 2
    assert "default-src 'none'" in html
    assert not any(x in html for x in ("innerHTML", "localStorage", "fetch(", "XMLHttpRequest"))
    raw = re.search(r'<script type="application/json" id="packet">(.*)</script>', html)
    assert raw and ContrastPacket.from_json(raw[1]) == packet
    assert "intermediates" in raw[1]


def test_example_reproduces_from_public_packet_only():
    job = json.loads((EXAMPLE / "extraction.json").read_text())
    plan = contrast_plan(extract_contrasts(job).panel())
    expected = contrast_form(plan.packet)
    assert expected + "\n" == (EXAMPLE / "review.html").read_text()
    assert plan.revision not in expected and plan.comparison_revision not in expected
    with pytest.raises(ValueError):
        contrast_form(plan.model_dump())
    with pytest.raises(ValueError, match="at least one question"):
        contrast_form(make_packet(plan.packet.source, {}))
