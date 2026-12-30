"""Round-trip the original JSON responses with verbatim source spans stored as offsets."""

from __future__ import annotations

import json

from packets import ask, folder, load
from sources import HERE, digest, read, save, source

from holdsup.models import locate


def encode(value, text, field=None):
    if isinstance(value, dict):
        if "$span" in value:
            raise ValueError("Reserved source locator")
        return {k: encode(v, text, k) for k, v in value.items()}
    if isinstance(value, list):
        return [encode(item, text) for item in value]
    if isinstance(value, str) and field in (
        "quote",
        "warrant_quote",
        "prefix",
        "suffix",
        "cue",
        "proposition",
        "warrant",
    ):
        start = text.find(value)
        if start != -1:
            return {"$span": [start, start + len(value)]}
        if field in ("quote", "warrant_quote", "prefix", "suffix"):
            matches = locate(text, value)
            if matches:
                a, b = matches[0]
                if " ".join(text[a:b].split()) == value:
                    return {"$span": [a, b], "spaces": True}
            raise ValueError(f"Review unmatched {field} before exporting")
    return value


def decode(value, text):
    if isinstance(value, dict):
        if "$span" in value:
            start, end = value["$span"]
            if not 0 <= start < end <= len(text):
                raise ValueError("Span outside snapshot")
            excerpt = text[start:end]
            return " ".join(excerpt.split()) if value.get("spaces") else excerpt
        return {k: decode(v, text) for k, v in value.items()}
    if isinstance(value, list):
        return [decode(item, text) for item in value]
    return value


def canonical(value):
    # This is the serialization used by holdsup.reader._Run for object responses.
    return json.dumps(value, ensure_ascii=False)


def responses(key, arm, *, capture):
    article = source(key).text
    path = HERE / "readings" / f"{key}-{arm}.json"
    if capture:
        raw = load(key, arm)
        stored = {"source_sha256": digest(article), "requests": {}}
        for task, reply in raw.items():
            prompt = (folder(key, arm, task) / "prompt.txt").read_text()
            saved = encode(reply, article)
            if canonical(decode(saved, article)) != canonical(reply):
                raise ValueError("Changed response")
            stored["requests"][task] = {
                "prompt_sha256": digest(prompt),
                "answer_sha256": digest(canonical(reply)),
                "answer": saved,
            }
    else:
        stored = read(path)
    if stored["source_sha256"] != digest(article):
        raise ValueError("Changed text")
    requests = stored["requests"]
    answers = {task: decode(row["answer"], article) for task, row in requests.items()}
    result = ask(key, arm, answers)
    if result.pending:
        raise ValueError(f"Pending {key} {arm} {list(result.pending)}")
    if [c.task for c in result.calls] != list(requests):
        raise ValueError("Call order changed")
    for call in result.calls:
        row = requests[call.task]
        if row["prompt_sha256"] != call.prompt_sha256:
            raise ValueError(f"Request changed for {key} {arm} {call.task}")
        if call.completion is None or row["answer_sha256"] != digest(call.completion.text):
            raise ValueError("Response changed")
    if capture:
        if path.exists() and read(path) != stored:
            raise ValueError(f"Refusing to replace {path.name}")
        save(path, stored)
    return result
