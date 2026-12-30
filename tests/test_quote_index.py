"""Preserve the previous character-offset contract when reusing a source index."""

import re

from hypothesis import given
from hypothesis import strategies as st

from holdsup.models import Selector, _QuoteIndex, locate


def _direct(text, quote, selector):
    def normalize(value):
        return re.sub(r"\s+", " ", value or "")

    left, right = normalize(selector.prefix), normalize(selector.suffix)
    exact = normalize(quote)
    full = left + exact + right
    haystack = normalize(text)
    positions = [m.start() for m in re.finditer(r"\s+|\S", text)] + [len(text)]
    spans = []
    at = haystack.find(full)
    while at != -1:
        start = at + len(left)
        spans.append((positions[start], positions[start + len(exact)]))
        at = haystack.find(full, at + 1)
    return spans


_chars = st.text(alphabet="AB 📚\t\n\r\u2028\u00a0", max_size=16)


@given(_chars, _chars, _chars)
def test_whitespace_and_overlapping_matches(left, fragment, right):
    text = left + fragment + right + fragment
    selector = Selector(
        prefix=left if left.strip() else None, suffix=right if right.strip() else None
    )
    index = _QuoteIndex(text)
    for quote in (fragment, left, right, "B", " "):
        assert index.locate(quote, selector) == _direct(text, quote, selector)
        assert locate(text, quote) == _direct(text, quote, Selector())


def test_shared_index_keeps_overlapping_spans_and_unicode_offsets():
    index = _QuoteIndex("📚\n\tAAAA")
    assert index.locate("AA") == [(3, 5), (4, 6), (5, 7)]
    assert index.locate("AA", Selector(prefix="📚 ")) == [(3, 5)]
    assert index.locate("📚 ") == [(0, 3)]
