"""Standalone offline human review of a public question packet."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Any

from .contrast_review import ContrastPacket


def contrast_form(packet: ContrastPacket | dict[str, Any]) -> str:
    """Embed only a validated, prediction-free packet as inert, HTML-safe JSON."""
    public = ContrastPacket.model_validate(packet)
    if not public.questions:
        raise ValueError("the review form needs at least one question")
    payload = json.dumps(public.model_dump(mode="json", exclude_none=True), ensure_ascii=True)
    payload = payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    template = files("holdsup").joinpath("data").joinpath("contrast_form.html")
    return template.read_text(encoding="utf-8").replace("%%HOLDSUP_PACKET%%", payload).rstrip()
