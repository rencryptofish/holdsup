"""Ask for a passage reading and hypothetical evidence tests of its consistency."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Any, Literal, Self

from pydantic import Field, ValidationError, model_validator

from .analysis import Analyzer
from .models import Argument, Id, Model, Source, Text, _parse_json
from .passage_reader import _read
from .reader import Reader, ReaderCall, _Run
from .report import Verdict


class ReadingTest(Model):
    """Hypothetical, temporary inputs. They never enter an actual review."""

    grants: list[Id]
    expected: Literal["conditional", "unsupported", "defeated", "undecided"]


class _TestPlan(Model):
    interpretation: Text
    tests: list[ReadingTest] = Field(min_length=1, max_length=7)


class CheckedReading(Model):
    argument: Argument
    interpretation: Text | None = None
    tests: list[ReadingTest] = Field(default_factory=list)
    observed: list[Verdict | None] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)


class CheckedInput(Model):
    source: Source
    responses: dict[Literal["D", "R"], Any] = Field(default_factory=dict)


class CheckedPassage(Model):
    """A consistent result can still misread the passage."""

    readings: dict[Literal["D", "R"], CheckedReading] = Field(default_factory=dict)
    selected: Literal["D", "R"] | None = None
    calls: list[ReaderCall] = Field(default_factory=list)
    pending: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_saved_readings(self) -> Self:
        if self.selected is not None and self.selected not in self.readings:
            raise ValueError("selected reading is absent")
        for reading in self.readings.values():
            if reading.issues:
                continue  # Preserve incomplete attempts and their error messages.
            if not reading.interpretation or not reading.tests:
                raise ValueError("a successful reading requires an interpretation and tests")
            plan = _TestPlan(interpretation=reading.interpretation, tests=reading.tests)
            replay = _run_tests(reading.argument, plan)
            if replay.issues or replay.observed != reading.observed:
                raise ValueError("saved tests disagree with the graph")
        return self

    @property
    def argument(self) -> Argument | None:
        reading = self.readings.get(self.selected) if self.selected else None
        return reading.argument if reading else None

    @property
    def consistent(self) -> bool:
        reading = self.readings.get(self.selected) if self.selected else None
        return bool(
            reading
            and reading.interpretation
            and reading.tests
            and not reading.issues
            and reading.observed == [test.expected for test in reading.tests]
        )


def _evaluate(passage: Source, answer: str) -> CheckedReading:
    raw = _parse_json(answer)
    if (
        not isinstance(raw, dict)
        or "graph" not in raw
        or raw.keys() - {"interpretation", "graph", "tests"}
    ):
        raise ValueError("expected an object containing only interpretation, graph and tests")
    graph = _read(passage, json.dumps(raw.pop("graph"), ensure_ascii=False))
    try:
        plan = _TestPlan.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors(include_input=False, include_url=False)[0]
        return CheckedReading(
            argument=graph, issues=[f"Invalid test plan at {first['loc']}. {first['msg']}"]
        )
    return _run_tests(graph, plan)


def _run_tests(graph: Argument, plan: _TestPlan) -> CheckedReading:
    result = CheckedReading(
        argument=graph, interpretation=plan.interpretation, tests=plan.tests
    )
    seen: set[frozenset[str]] = set()
    engine = Analyzer(graph)
    for n, test in enumerate(plan.tests, 1):
        offered = frozenset(test.grants)
        actual: Verdict | None = None
        if len(offered) != len(test.grants):
            result.issues.append(f"Test {n} grants a claim more than once")
        elif not offered <= graph.claims.keys() - {graph.thesis}:
            result.issues.append(f"Test {n} must only grant non-thesis claim IDs")
        elif offered in seen:
            result.issues.append(f"Test {n} repeats an earlier situation")
        else:
            seen.add(offered)
            try:
                actual = engine.evaluate(
                    assume=offered | graph.steps.keys(), explore=False
                ).verdict
            except ValueError as exc:
                result.issues.append(f"Test {n} could not run. {exc}")
            if actual is not None and actual != test.expected:
                result.issues.append(
                    f"Test {n} expected {test.expected} but the graph gives {actual}"
                )
        result.observed.append(actual)
    # A lone statement or an unsupported thesis need not admit a positive case.
    if len(graph.claims) > 1 and len(seen) < 2:
        result.issues.append("Include at least two distinct evidence situations")
    if not result.issues and graph.steps:
        if all(verdict == "conditional" for verdict in result.observed):
            result.issues.append("Include a situation where the thesis lacks support")
        elif "conditional" not in result.observed:
            # Only ask for a positive example if we can construct one. Some
            # graphs have no viable route to the thesis, even under grants.
            for step in graph.steps.values():
                if step.conclusion != graph.thesis:
                    continue
                try:
                    probe = engine.evaluate(
                        assume=set(step.inputs) | graph.steps.keys(), explore=False
                    )
                except ValueError:
                    continue
                if probe.verdict == "conditional":
                    result.issues.append("Include a situation where the thesis is accepted")
                    break
    return result


def extract_with_checks(
    source: Source | str,
    reader: Reader | None = None,
    *,
    responses: dict[str, Any] | None = None,
) -> CheckedPassage:
    """Test the reader's graph against its own predictions, with at most one repair.

    The result keeps both attempts. A usable draft survives a failed correction.
    No external evidence or benchmark states are used. Check `consistent` and read
    the original passage before using the selected argument.
    """
    passage = Source(text=source) if isinstance(source, str) else Source.model_validate(source)
    result = CheckedPassage()
    run = _Run(reader, responses or {}, result.calls, result.pending)
    instructions = (
        files("holdsup").joinpath("data", "checked.txt").read_text(encoding="utf-8").strip()
    )
    payload: dict[str, Any] = {"source": passage.model_dump(exclude_none=True)}

    def ask(key: Literal["D", "R"], directive: str) -> None:
        prompt = (
            instructions + "\n\n" + json.dumps(payload, ensure_ascii=False) + "\n\n" + directive
        )
        answer = run.ask(key, prompt, lambda raw: _evaluate(passage, raw))
        if answer is not None:
            result.readings[key] = answer
            if result.selected is None or not answer.issues:
                result.selected = key

    ask("D", "Return only the JSON object for this passage.")
    if not result.consistent and result.calls and result.calls[0].completion is not None:
        draft = result.calls[0]
        payload.update(
            draft=result.calls[0].completion.text,
            issues=result.readings["D"].issues if "D" in result.readings else [draft.error],
        )
        ask(
            "R",
            "Correct the reported problems in the reading or tests. Preserve the source's intended argument. Return the complete JSON object.",
        )
    run.check_consumed()
    return result
