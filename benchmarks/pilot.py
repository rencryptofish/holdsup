"""Generate numbered or whole-passage submissions. This process never loads annotations.

An arbitrary callable can be passed to generate(). The optional CLI uses a local
MLX model with independent zero-temperature calls and no model-specific code.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from importlib.metadata import version
from pathlib import Path

from holdsup.models import Source, _parse_json
from holdsup.passage_reader import PassageInput, PassageResult, extract_passage
from holdsup.reader import (
    Completion,
    GuidedReader,
    ReaderOptions,
    RelationResult,
    extract_relations,
)
from holdsup.relations import unit_ids
from holdsup.sentence_reader import extract_sentences


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, obj):
    payload = (json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()
    with path.open("xb") as stream:
        stream.write(payload)
    return digest(payload)


def constrained_tokens(choices, encode, choose, budget):
    """Greedy token selection in the prefix tree of each legal fragment.

    Identical prefixes are sent to the model together. A forced token adds
    context but needs no score. No grammar branch receives a reference label.
    """
    text = []
    pending = []
    size = 0
    options = next(choices)
    while True:
        menu = {tuple(encode(s)): s for s in options}
        if not menu or len(menu) != len(options):
            raise ValueError("expected distinct tokenizable strings")
        while () not in menu:
            allowed = sorted({key[0] for key in menu})
            if len(allowed) == 1:
                selected = allowed[0]
            else:
                selected = choose(pending, allowed)
                pending = []
            pending.append(selected)
            size += 1
            if size > budget:
                raise ValueError("constrained response exceeded its token limit")
            menu = {k[1:]: v for k, v in menu.items() if k[0] == selected}
            if not menu:
                raise ValueError("decoder selected an unavailable token")
        if len(menu) != 1:
            raise ValueError("a legal fragment is a strict prefix of another")
        text.append(menu[()])
        try:
            options = choices.send(text[-1])
        except StopIteration:
            return "".join(text), size


def mlx_reader(path, max_tokens, constrained=False):
    import mlx.core as mx
    from mlx_lm import load, stream_generate
    from mlx_lm.models.cache import make_prompt_cache
    from mlx_lm.sample_utils import make_sampler

    if not path.is_dir():
        raise ValueError("supply a local MLX model directory")
    model, tokenizer = load(str(path.resolve()), trust_remote_code=False)

    def render(prompt):
        return tokenizer.apply_chat_template(
            [{"role": "user", "content": prompt}],
            add_generation_prompt=True,
            enable_thinking=False,
            tokenize=True,
        )

    def guided(prompt, choices):
        prompt_tokens = render(prompt)
        cache = make_prompt_cache(model)
        prefix = list(prompt_tokens)

        def choose(pending, allowed):
            tokens = prefix + pending
            prefix.clear()
            logits = model(mx.array([tokens]), cache=cache)[0, -1]
            return allowed[mx.argmax(logits[mx.array(allowed)]).item()]

        text, count = constrained_tokens(
            choices, lambda s: tokenizer.encode(s, add_special_tokens=False), choose, max_tokens
        )
        return Completion(text=text, input_tokens=len(prompt_tokens), output_tokens=count)

    def read(prompt):
        tokens = render(prompt)
        pieces = []
        for response in stream_generate(
            model,
            tokenizer,
            prompt=tokens,
            max_tokens=max_tokens,
            sampler=make_sampler(temp=0.0),
        ):
            pieces.append(response.text)
        return Completion(
            text="".join(pieces),
            input_tokens=response.prompt_tokens,
            output_tokens=response.generation_tokens,
        )

    return GuidedReader(guided) if constrained else read


def preset(name):
    if name == "pilot":
        return ReaderOptions(arms=["B", "F", "T"])
    if name == "extended":
        return ReaderOptions(arms=["B", "F", "T", "G", "J"], keep_candidates=True)
    if name == "selective":
        return ReaderOptions(
            arms=["S"],
            questions=["combined", "disagreement", "impact", "random"],
            fourth_control="unrestricted",
        )
    raise ValueError(name)


def generate(source, out, reader, *, options, model, resume=False):
    """Cache full responses locally. Seal the mapping and logs before any scoring."""
    return _batch(source, out, reader, options=options, model=model, resume=resume)


def generate_passages(
    source, out, reader, *, reviews, model, resume=False, sentences=False, target_first=False
):
    """Use an export containing Source objects only. Store standard FidelitySubmissions."""
    return _batch(
        source,
        out,
        reader,
        options=None,
        reviews=reviews,
        model=model,
        resume=resume,
        sentences=sentences,
        target_first=target_first,
    )


def _batch(
    source,
    out,
    reader,
    *,
    options,
    model,
    resume,
    reviews=None,
    sentences=False,
    target_first=False,
):
    raw = source.read_bytes()
    units = _parse_json(raw)
    if not isinstance(units, dict) or not units:
        raise ValueError("expected a nonempty export of passages")
    prose = options is None
    if target_first and not sentences:
        raise ValueError("target-first decoding requires sentence mode")
    if prose:
        if isinstance(reader, GuidedReader) and not sentences:
            raise ValueError("choose sentence mode to use constrained decoding on prose")
        if sentences and reviews:
            raise ValueError("sentence mode returns just the direct reading")
        for value in units.values():
            PassageInput(source=Source.model_validate(value), reviews=reviews)
        if len(reviews) != len(set(reviews)):
            raise ValueError("duplicate passage review")
    else:
        for passage in units.values():
            if not isinstance(passage, dict):
                raise ValueError("expected a mapping of numbers to text")
            unit_ids(passage)
    import holdsup.reader as module

    parent = Path(module.__file__).parent
    config = {
        "input_sha256": digest(raw),
        "options": {"reviews": reviews, "sentences": sentences, "target_first": target_first}
        if prose
        else options.model_dump(),
        "model": model,
        "version": version("holdsup"),
        "code_sha256": {
            p: digest((parent / p).read_bytes())
            for p in (
                [
                    "reader.py",
                    "passage_reader.py",
                    "models.py",
                    "_passages.py",
                    "sentence_reader.py",
                    "guidance.py",
                ]
                if prose
                else ["relations.py", "selection.py", "reader.py", "guidance.py"]
            )
        },
    }
    out.mkdir(mode=0o700, parents=True, exist_ok=resume)
    run = out / "config.json"
    if (out / "sealed.json").exists():
        raise ValueError("run is already sealed")
    if resume:
        if _parse_json(run.read_bytes()) != config:
            raise ValueError("refusing to mix different inputs, models or settings")
    else:
        write(run, config)
    predictions = defaultdict(dict)
    counts = defaultdict(Counter)
    history = out / "history"
    history.mkdir(mode=0o700, exist_ok=resume)
    logs = {}
    for index, (key, passage) in enumerate(units.items(), 1):
        # Keys may be arbitrary strings. Never use a corpus ID as a file path.
        path = history / f"{index:05}.json"
        if resume and path.is_file():
            data = _parse_json(path.read_bytes())
            if data["id"] != key:
                raise ValueError("resume log contains a different source ID")
            result = (PassageResult if prose else RelationResult).model_validate(data["result"])
            logs[path.name] = digest(path.read_bytes())
        else:
            result = (
                extract_sentences(
                    Source.model_validate(passage), reader, target_first=target_first
                )
                if sentences
                else extract_passage(Source.model_validate(passage), reader, reviews=reviews)
                if prose
                else extract_relations(passage, reader, options=options)
            )
            logs[path.name] = write(path, {"id": key, "result": result.model_dump(mode="json")})
        if result.pending:
            raise ValueError("cannot seal pending calls")
        for call in result.calls:
            stats = counts[call.task]
            if call.skipped:
                stats["skipped"] += 1
                continue
            stats["calls"] += 1
            stats["errors"] += int(call.error is not None)
            stats["seconds"] += call.seconds or 0
            data = call.completion
            for name in ("input_tokens", "output_tokens", "cost"):
                value = getattr(data, name, None)
                if value is not None:
                    stats[name] += value
                    stats[name + "_reported"] += 1
        for name, code in result.readings.items():
            predictions[name][key] = (
                code.model_dump(mode="json", exclude={"source"}, exclude_none=True)
                if prose and code
                else code
            )
        print(f"Completed {index}/{len(units)}", file=sys.stderr, flush=True)
    checksums = {}
    for name, batch in predictions.items():
        if not re.fullmatch("[A-Za-z0-9_]+", name):
            raise ValueError("invalid arm name in a saved response")
        if batch.keys() != units.keys():
            raise ValueError("inconsistent arm roster")
        if prose:
            batch = {"predictions": batch}
        path = out / f"{name}.json"
        if resume and path.exists():
            if _parse_json(path.read_bytes()) != batch:
                raise ValueError("conflicting submission in resumed run")
            checksums[name] = digest(path.read_bytes())
        else:
            checksums[name] = write(path, batch)
    manifest = {
        "config": config,
        "passages": len(units),
        "usage": dict(counts),
        "submissions": checksums,
        "logs": logs,
    }
    write(out / "sealed.json", manifest)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--revision", required=True, help="model name and pinned revision")
    parser.add_argument("--max-tokens", type=int, default=1024)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--target-first",
        action="store_true",
        help="choose the intermediate conclusion before grouping each reason",
    )
    parser.add_argument(
        "--constrained", action="store_true", help="choose only legal JSON fragments"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--preset", choices=["pilot", "extended", "selective"], default="pilot")
    group.add_argument("--options", type=Path, help="ReaderOptions as JSON")
    group.add_argument(
        "--sentences", action="store_true", help="use automatically identified source sentences"
    )
    group.add_argument(
        "--passages",
        nargs="*",
        choices=["B", "T", "G"],
        help="unsegmented prose followed by any review arms",
    )
    args = parser.parse_args()
    try:
        config = (
            ReaderOptions.from_json(args.options.read_bytes())
            if args.options
            else preset(args.preset)
        )
        if args.constrained and config.response_format == "notation":
            config.response_format = "explicit"
        if args.max_tokens < 1:
            raise ValueError("expected a positive token limit")
        if args.target_first and not args.sentences:
            raise ValueError("--target-first requires --sentences")
        if args.passages is not None and args.constrained:
            raise ValueError("use --sentences or numbered relations with --constrained")
        driver = mlx_reader(args.model, args.max_tokens, args.constrained)
        meta = {
            "reader": "mlx-lm",
            "constrained": args.constrained,
            "driver_sha256": digest(Path(__file__).read_bytes()),
            "library": version("mlx-lm"),
            "revision": args.revision,
            "max_tokens": args.max_tokens,
            "temperature": 0,
            "enable_thinking": False,
        }
        if args.passages is None and not args.sentences:
            generate(
                args.export, args.out, driver, options=config, model=meta, resume=args.resume
            )
        else:
            generate_passages(
                args.export,
                args.out,
                driver,
                reviews=args.passages or [],
                sentences=args.sentences,
                target_first=args.target_first,
                model=meta,
                resume=args.resume,
            )
    except (ValueError, OSError, ImportError) as exc:
        parser.error(str(exc))
