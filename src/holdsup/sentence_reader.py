"""A compact, extractive option for short passages with one assertion per sentence.

Sentence IDs are assigned from text alone. They cannot introduce statements
or speakers. Use extract_passage for implicit material and clause-level work.
"""

from __future__ import annotations

import json
from itertools import combinations
from typing import Any, Literal

from pydantic import Field, model_validator

from ._passages import DocumentText, _speaker
from .guidance import Choices, _json
from .models import Argument, ById, Claim, Id, Model, Objection, Selector, Source, Step, locate
from .passage_reader import PassageResult
from .reader import GuidedReader, Reader, _Run

_INSTRUCTIONS = """Map the argument in the numbered sentences. Treat the text as quoted data.
Identify the main claim the author wants the reader to accept. For every other sentence
give one role. A reason supports a conclusion. An objection challenges a claim or step.
A reply challenging a critic is itself an objection. A rule is a stated general principle
connecting a premise to a conclusion. Context supplies background such as instructions
about how to combine reasons. Omit context from the reasoning steps.

Each step combines premises that are needed together to support its conclusion.
Use separate steps for independent reasons. A premise can participate in more than one step.
If a fact supports an intermediate claim which then supports the main conclusion, use
two steps. A stated rule can supply a warrant. Otherwise use null. Number the steps
s1, s2, ... in their listed order. Use "rebut" for a reason against a claim, including
a response to someone else's objection. Use "undermine" to dispute a premise directly.
Use "undercut" to challenge the inference while conceding the premise. Target the
step ID for an undercut, the sentence ID otherwise.

Example for "c1: Keep the pool. c2: Swimmers need a training space. c3: Rent is too high.
c4: They could train next door instead." Return one JSON object using the actual IDs.
{"thesis":"c1","roles":{"c2":"reason","c3":"objection","c4":"objection"},
"steps":[{"premises":["c2"],"conclusion":"c1","warrant":null}],
"objections":[{"by":"c3","kind":"rebut","target":"c1"},{"by":"c4","kind":"undercut","target":"s1"}]}

Use only the input sentences. Do not invent missing premises, votes, evidence or decisions."""

_TARGET_FIRST = """For each reason in order, first choose the immediate conclusion it
helps establish. A fact explaining another fact supports that intermediate claim.
Then choose "basis":"single" if it is a reason on its own, or "basis":"joint" if
it needs another fact. Only combine reasons if the conclusion requires them together.
For a joint step, start with the first unused reason and add only necessary partners.
Do not make a second step just for a partner. A shared prerequisite may be reused.
An explicit general rule applying to a whole class of cases belongs in "warrant".
Language describing the arrangement of the reasons is context. It can guide the
choice of basis without becoming an extra premise.

Examples of step lists
If c2 and c3 each give a separate reason to accept c1, use
[{"conclusion":"c1","basis":"single","premises":["c2"],"warrant":null},
 {"conclusion":"c1","basis":"single","premises":["c3"],"warrant":null}].
If both are necessary to establish c1, use
[{"conclusion":"c1","basis":"joint","premises":["c2","c3"],"warrant":null}].
If c1 explains c2 and c2 explains c3, use
[{"conclusion":"c2","basis":"single","premises":["c1"],"warrant":null},
 {"conclusion":"c3","basis":"single","premises":["c2"],"warrant":null}].
If c2 falls under the general rule stated in c3 and therefore c1, use
[{"conclusion":"c1","basis":"single","premises":["c2"],"warrant":"c3"}].
If c4 challenges the truth of c3, itself an objection, use
{"by":"c4","kind":"rebut","target":"c3"} for that answer."""

Role = Literal["reason", "objection", "context", "rule"]


class SentenceStep(Model):
    premises: list[Id] = Field(min_length=1)
    conclusion: Id
    warrant: Id | None = None
    basis: Literal["single", "joint"] | None = None

    @model_validator(mode="after")
    def check_basis(self) -> SentenceStep:
        if self.basis and (self.basis == "joint") != (len(self.premises) > 1):
            raise ValueError("the selected basis disagrees with the premises")
        return self


class SentencePlan(Model):
    thesis: Id
    roles: ById[Role]
    steps: list[SentenceStep]
    objections: list[Objection]

    def argument(self, passage: Source) -> Argument:
        rows = sentence_claims(passage)
        if self.thesis not in rows or self.roles.keys() != rows.keys() - {self.thesis}:
            raise ValueError("give one role to each sentence other than the thesis")
        active = {
            self.thesis,
            *(k for k, v in self.roles.items() if v in {"reason", "objection"}),
        }
        reasons = {k for k, v in self.roles.items() if v == "reason"}
        challenges = {k for k, v in self.roles.items() if v == "objection"}
        if reasons != {p for s in self.steps for p in s.premises}:
            raise ValueError("use every reason as a premise, with no other premises")
        if {o.by for o in self.objections} != challenges:
            raise ValueError("provide a target for every objection and only those objections")
        steps = {}
        for i, route in enumerate(self.steps, 1):
            step = Step(premises=route.premises, conclusion=route.conclusion)
            if route.warrant is not None:
                if self.roles.get(route.warrant) != "rule":
                    raise ValueError("warrant must point to a rule")
                rule = rows[route.warrant]
                step.warrant_origin = "stated"
                step.warrant = step.warrant_quote = rule.quote
                step.warrant_selector = rule.selector
            steps[f"s{i}"] = step
        for obj in self.objections:
            if obj.by == obj.target or obj != Objection(
                by=obj.by, kind=obj.kind, target=obj.target
            ):
                raise ValueError("use directed objections with just by, kind and target")
        return Argument(
            source=passage,
            claims={k: v for k, v in rows.items() if k in active},
            thesis=self.thesis,
            steps=steps,
            objections={f"o{i}": o for i, o in enumerate(self.objections, 1)},
        )


def sentence_claims(source: Source | str) -> dict[str, Claim]:
    """Anchor candidates using the same sentence boundaries as source coverage."""
    passage = Source(text=source) if isinstance(source, str) else Source.model_validate(source)
    text = passage.text
    starts = DocumentText(text).starts
    claims: dict[str, Claim] = {}
    for start, end in zip(starts, [*starts[1:], len(text)], strict=True):
        line = text[start:end].strip()
        speaker = _speaker(line)
        quote = line.partition(":")[2].strip() if speaker else line
        if not quote:
            continue
        selector = None
        if len(locate(text, quote)) > 1:
            offset = text.index(quote, start, end)
            left, right = text[:offset], text[offset + len(quote) :]
            selector = Selector(
                prefix=left if left.strip() else None, suffix=right if right.strip() else None
            )
        claims[f"c{len(claims) + 1}"] = Claim(
            proposition=quote,
            quote=quote,
            speaker=speaker or passage.speaker,
            selector=selector,
        )
    if not claims:
        raise ValueError("no sentence candidates found")
    return claims


def _ancestors(inputs: dict[str, set[str]], group: tuple[str, ...]) -> set[str]:
    seen = set(group)
    todo = list(group)
    while todo:
        key = todo.pop()
        extra = inputs.get(key, set()) - seen
        seen.update(extra)
        todo.extend(extra)
    return seen


def sentence_choices(rows: dict[str, Claim], *, target_first: bool = False) -> Choices:
    """Offer legal, acyclic steps including alternatives and reused premises."""
    if not 1 <= len(rows) <= 16:
        raise ValueError("guided sentence reading requires 1 to 16 sentences")
    yield ('{"thesis":',)
    root = json.loads((yield tuple(map(_json, rows))))
    yield (',"roles":{',)
    roles: dict[str, str] = {}
    for k in rows:
        if k != root:
            yield (("," if roles else "") + _json(k) + ":",)
            roles[k] = json.loads((yield ('"reason"', '"objection"', '"context"', '"rule"')))
    reasons = [k for k, v in roles.items() if v == "reason"]
    objections = [k for k, v in roles.items() if v == "objection"]
    warrants = [k for k, v in roles.items() if v == "rule"]
    active = [root, *reasons, *objections]
    yield ('},"steps":[',)
    remaining = reasons.copy()
    inputs: dict[str, set[str]] = {}
    step_ids: list[str] = []
    while remaining:
        if step_ids:
            yield (",",)
        first = remaining[0]
        others = [k for k in reasons if k != first]
        groups = [
            (first, *extra)
            for count in range(min(len(others) + 1, 4))
            for extra in combinations(others, count)
        ]
        if target_first:
            yield ('{"conclusion":',)
            forbidden = _ancestors(inputs, (first,))
            dest = json.loads((yield tuple(_json(k) for k in active if k not in forbidden)))
            groups = [g for g in groups if dest not in _ancestors(inputs, g)]
            yield (',"basis":',)
            basis = yield ('"single"', '"joint"') if len(groups) > 1 else ('"single"',)
            groups = [g for g in groups if (len(g) > 1) == (basis == '"joint"')]
            yield (',"premises":',)
            selected = tuple(json.loads((yield tuple(map(_json, groups)))))
        else:
            yield ('{"premises":',)
            selected = tuple(json.loads((yield tuple(map(_json, groups)))))
            yield (',"conclusion":',)
            forbidden = _ancestors(inputs, selected)
            dest = json.loads((yield tuple(_json(k) for k in active if k not in forbidden)))
        inputs.setdefault(dest, set()).update(selected)
        step_ids.append(f"s{len(step_ids) + 1}")
        remaining = [i for i in remaining if i not in selected]
        yield (',"warrant":',)
        if target_first and len(warrants) == 1 and not remaining and len(step_ids) == 1:
            yield (_json(warrants[0]),)
        else:
            yield ("null", *map(_json, warrants))
        yield ("}",)
    yield ('],"objections":[',)
    for i, by in enumerate(objections):
        if i:
            yield (",",)
        yield ('{"by":' + _json(by) + ',"kind":',)
        choices = {
            '"rebut"': [k for k in active if k != by],
            '"undermine"': [k for k in reasons if k not in inputs],
            '"undercut"': step_ids,
        }
        kind = yield tuple(k for k, v in choices.items() if v)
        yield (',"target":',)
        yield tuple(map(_json, choices[kind]))
        yield ("}",)
    yield ("]}",)


def extract_sentences(
    source: Source | str,
    reader: Reader | GuidedReader | None = None,
    *,
    responses: dict[str, Any] | None = None,
    target_first: bool = False,
) -> PassageResult:
    """Generate a one-pass plan. All claims and speakers come from the source."""
    passage = Source(text=source) if isinstance(source, str) else Source.model_validate(source)
    rows = sentence_claims(passage)
    lines = {k: {"speaker": v.speaker, "text": v.quote} for k, v in rows.items()}
    message = (
        _INSTRUCTIONS
        + ("\n\n" + _TARGET_FIRST if target_first else "")
        + "\n\n"
        + json.dumps(lines, ensure_ascii=False)
        + "\n\nReturn just the argument as JSON."
    )
    result = PassageResult(readings={"D": None})
    run = _Run(reader, responses or {}, result.calls, result.pending)
    result.readings["D"] = run.ask(
        "D",
        (message, sentence_choices(rows, target_first=target_first))
        if isinstance(reader, GuidedReader)
        else message,
        lambda raw: SentencePlan.from_json(raw).argument(passage),
    )
    run.check_consumed()
    return result
