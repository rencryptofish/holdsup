"""Optional process-local cache for exact repeated quote lookups in long sources."""

from __future__ import annotations

import sys
from contextlib import ExitStack, contextmanager
from functools import lru_cache
from unittest.mock import patch

from holdsup import models


@contextmanager
def memoize_locations():
    original = models.locate

    @lru_cache(maxsize=4000)
    def lookup(text, quote, prefix, suffix):
        selector = models.Selector(prefix=prefix, suffix=suffix) if prefix or suffix else None
        return tuple(original(text, quote, selector))

    def locate(text, quote, selector=None):
        return list(
            lookup(
                text,
                quote,
                selector.prefix if selector else None,
                selector.suffix if selector else None,
            )
        )

    with ExitStack() as stack:
        for name, module in list(sys.modules.items()):
            if name.startswith("holdsup.") and getattr(module, "locate", None) is original:
                stack.enter_context(patch.object(module, "locate", locate))
        try:
            yield
        finally:
            lookup.cache_clear()
