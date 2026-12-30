"""Find hypothetical changes that distinguish grounded readings of the same text."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any, Literal, Self

from pydantic import Field, TypeAdapter, model_validator

from ._contrast_search import ContrastStatus, PairSearch, Scope, SearchResult, SupportGroup
from ._counterfactual import Frame, observed, trace
from .analysis import Analyzer
from .models import Argument, ById, Id, Model
from .report import Verdict
from .symbolic import Budget, BudgetExceeded


def _author_only(graph: Argument) -> None:
    for group in (graph.claims, graph.steps, graph.objections):
        if any(item.layer != "author" for item in group.values()):
            raise ValueError("contrast readings must use only the author layer")


class ContrastInput(Model):
    """Readers share one source but need not share IDs or a complete claim inventory."""

    readings: ById[Argument] = Field(min_length=2, max_length=32)
    targets: ById[list[Id]] | None = Field(
        default=None,
        description="Reader to local target IDs. Compare their union wherever aligned.",
    )
    timeout_ms: int = Field(default=30000, ge=1, le=60000)
    max_cases: int = Field(default=512, ge=1, le=10000)
    both_directions: bool = Field(
        default=False,
        description="Also seek the smallest assignment favoring the other reader.",
    )

    @model_validator(mode="after")
    def check_input(self) -> Self:
        source = next(iter(self.readings.values())).source
        if source is None or any(g.source != source for g in self.readings.values()):
            raise ValueError("readings must share the same original source")
        for graph in self.readings.values():
            _author_only(graph)
        if self.targets is not None:
            if not self.targets:
                raise ValueError("supply at least one target or omit targets")
            for reader, ids in self.targets.items():
                if reader not in self.readings:
                    raise ValueError(f"unknown target reader {reader}")
                if not ids or len(set(ids)) != len(ids):
                    raise ValueError(f"provide distinct target IDs for {reader}")
                missing = set(ids) - self.readings[reader].claims.keys()
                if missing:
                    raise ValueError(f"unknown target claims for {reader}: {sorted(missing)}")
        return self


class AlignedClaim(Model):
    """One exact occurrence plus matching fields. IDs refer to the original readings."""

    start: int = Field(ge=0)
    end: int = Field(gt=0)
    ids: ById[Id] = Field(min_length=1)
    roots: list[Id] = Field(default_factory=list)
    derived: list[Id] = Field(default_factory=list)


class ContrastIssue(Model):
    reader: Id
    local_id: Id | None = None
    code: Literal[
        "ambiguous",
        "reconstructed",
        "duplicate",
        "blocked",
        "withheld_step",
        "unmatched",
        "metadata_mismatch",
        "no_inference",
        "unavailable_target",
    ]
    reason: str


class ContrastPair(Model):
    """Alignment diagnostics. Shared IDs are canonical, unaligned IDs are reader-local."""

    readers: list[Id] = Field(min_length=2, max_length=2)
    shared: list[Id]
    roots: list[Id]
    targets: list[Id]
    role_changes: list[Id]
    unaligned: ById[list[Id]]
    metadata_mismatches: ById[list[Id]]


class ContrastOutcome(Model):
    """Status and active local IDs in the target's explanation, including its defenses."""

    status: Verdict
    claims: list[Id]
    steps: list[Id]
    objections: list[Id]
    reasons: list[str]


class ContrastState(Model):
    """A shared set of granted starting claims, with one grounded result per reader."""

    grants: list[Id]
    outcomes: ById[ContrastOutcome]


class ContrastWitness(Model):
    """A single withdrawal, a distinguishing assignment, or a path-only contrast."""

    before: ContrastState | None = None
    after: ContrastState
    removed: Id | None = None


GroupKind = Literal[
    "incomplete",
    "unmatched_inputs",
    "same_immediate_groups",
    "same_inputs_different_groups_or_roles",
    "extra_inputs",
    "different_inputs",
]


class ContrastCase(Model):
    readers: list[Id] = Field(min_length=2, max_length=2)
    target: Id
    roots: list[Id]
    kind: GroupKind
    status: ContrastStatus
    witness: ContrastWitness | None = None
    reverse: ContrastWitness | None = None


class ContrastReport(Model):
    revision: str
    claims: ById[AlignedClaim]
    cases: list[ContrastCase]
    issues: list[ContrastIssue]
    pairs: list[ContrastPair]
    complete: bool
    partial: list[str]
    solver_checks: int


def _digest(value: object) -> str:
    # Revisions preserve whitespace. In particular, changing source formatting
    # must invalidate offsets even if every quotation could be re-anchored.
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _keys(items: Iterable[str], field: str) -> list[str]:
    if isinstance(items, str | bytes):
        raise ValueError(f"supply {field} as a collection")
    values = list(items)
    if any(not isinstance(k, str) for k in values) or len(set(values)) != len(values):
        raise ValueError(f"supply distinct {field} IDs")
    return values


_Frame = tuple[Frame, dict[str, Verdict]]


@dataclass
class _Reading:
    engine: Analyzer
    names: dict[str, str] = field(default_factory=dict)
    local: dict[str, str] = field(default_factory=dict)
    steps: set[str] = field(default_factory=set)
    frames: OrderedDict[tuple[str, ...], _Frame] = field(default_factory=OrderedDict)

    def groups(self, target: str) -> dict[SupportGroup, list[str]]:
        result: dict[SupportGroup, list[str]] = defaultdict(list)
        for sid in self.engine._incoming[self.local[target]]:
            step = self.engine._arg.steps[sid]
            if all(k in self.names for k in step.inputs):
                key = (
                    tuple(sorted(self.names[k] for k in step.premises)),
                    tuple(sorted(self.names[k] for k in step.backing)),
                )
                result[key].append(sid)
        return result

    def scope(
        self,
        target: str,
        roots: list[str],
        groups: dict[SupportGroup, list[str]],
        shared: set[str],
    ) -> Scope:
        return Scope(
            self.engine,
            self.local[target],
            self.steps,
            {k: self.local[k] for k in roots},
            {
                group: sorted(ids)
                for group, ids in groups.items()
                if all(k in shared for side in group for k in side)
            },
        )

    def _evaluate(self, grants: tuple[str, ...]) -> _Frame:
        if grants not in self.frames:
            report = self.engine.evaluate(assume=self.steps.union(grants), explore=False)
            if len(self.frames) >= 16:
                self.frames.popitem(last=False)
            self.frames[grants] = (
                observed(report),
                {k: v.status for k, v in report.claims.items()},
            )
        self.frames.move_to_end(grants)
        return self.frames[grants]

    def replay(self, target: str, grants: list[str]) -> ContrastOutcome:
        frame, statuses = self._evaluate(tuple(self.local[k] for k in grants))
        local = self.local[target]
        # Re-root only the explanation. The original argument, gate policy and
        # grantability of the thesis remain unchanged.
        graph = self.engine._arg.model_copy(update={"thesis": local})
        view = trace(graph, frame, {k: k for k in frame.labels})
        visited = set(view.claims) | set(view.steps)
        return ContrastOutcome(
            status=statuses[local],
            claims=[k for k in view.claims if frame.labels[k] == "in"],
            steps=[k for k in view.steps if frame.labels[k] == "in"],
            objections=sorted(
                k
                for k, o in graph.objections.items()
                if o.target in visited and frame.labels[k] == "in"
            ),
            reasons=view.reasons,
        )


def _kind(
    a: _Reading,
    b: _Reading,
    target: str,
    shared: set[str],
    x: dict[SupportGroup, list[str]],
    y: dict[SupportGroup, list[str]],
) -> GroupKind:
    for row, groups in ((a, x), (b, y)):
        if sum(len(s) for s in groups.values()) != len(row.engine._incoming[row.local[target]]):
            return "incomplete"
    left, right = ({k for group in g for side in group for k in side} for g in (x, y))
    if not (left | right) <= shared:
        return "unmatched_inputs"
    if x.keys() == y.keys():
        return "same_immediate_groups"
    if left == right:
        return "same_inputs_different_groups_or_roles"
    if left < right or right < left:
        return "extra_inputs"
    return "different_inputs"


class ContrastSession:
    """Compile once for repeated comparisons and replays of the same input."""

    @property
    def claims(self) -> dict[str, AlignedClaim]:
        return {k: v.model_copy(deep=True) for k, v in self._claims.items()}

    @property
    def readings(self) -> dict[str, Argument]:
        return {k: v.engine._original.model_copy(deep=True) for k, v in self._readers.items()}

    @property
    def revision(self) -> str:
        return self._revision

    def __init__(self, request: ContrastInput | dict[str, Any]):
        job = ContrastInput.model_validate(request)
        self._initialize(
            job.readings, job.targets, job.max_cases, job.timeout_ms, job.both_directions
        )

    @classmethod
    def single(cls, reader: str, argument: Argument | dict[str, Any]) -> Self:
        """Prepare one fresh candidate for grounded replay using the same canonical IDs."""
        reader = TypeAdapter(Id).validate_python(reader, strict=True)
        arg = Argument.model_validate(argument)
        _author_only(arg)
        if arg.source is None:
            raise ValueError("a fresh candidate needs the original source")
        session = cls.__new__(cls)
        session._initialize({reader: arg}, None, 1, 30000)
        return session

    def _initialize(
        self,
        readings: dict[str, Argument],
        targets: dict[str, list[str]] | None,
        max_cases: int,
        timeout_ms: int,
        both_directions: bool = False,
    ) -> None:
        source = next(iter(readings.values())).source
        if source is None:
            raise ValueError("supply the original source")
        self._source = _digest(source.model_dump(mode="json"))
        self._revision = _digest(
            [
                "contrast-v1",
                self._source,
                {k: g.model_dump(mode="json", exclude={"source"}) for k, g in readings.items()},
                {k: sorted(ids) for k, ids in targets.items()} if targets else None,
                max_cases,
                timeout_ms,
                # Omitted and false must retain prior comparison and ballot IDs.
                *(["both_directions"] if both_directions else []),
            ]
        )
        self._both_directions = both_directions
        self._timeout_ms = timeout_ms
        self._max_cases = max_cases
        self._issues: list[ContrastIssue] = []
        self._claims: dict[str, AlignedClaim] = {}
        self._readers: dict[str, _Reading] = {}
        for name, graph in sorted(readings.items()):
            row = _Reading(Analyzer(graph, timeout_ms=timeout_ms))
            self._readers[name] = row
            self._index(name, row)
        self._claims = dict(
            sorted(self._claims.items(), key=lambda x: (x[1].start, x[1].end, x[0]))
        )
        self._positions = {k: i for i, k in enumerate(self._claims)}
        self._diagnose()
        self._targets = targets

    def _index(self, name: str, row: _Reading) -> None:
        engine = row.engine
        graph = engine._arg
        findings = engine._audit.grounding
        occurrences = Counter(
            (v.start, v.end) for v in findings.values() if v.location == "unique"
        )
        row.steps = graph.steps.keys() & engine._eligible
        derived = {s.conclusion for s in engine._original.steps.values()}
        for sid in sorted(engine._original.steps.keys() - row.steps):
            self._issues.append(
                ContrastIssue(
                    reader=name,
                    local_id=sid,
                    code="withheld_step",
                    reason="This inference is not eligible for a hypothetical grant.",
                )
            )
        for cid, claim in engine._original.claims.items():
            f = findings.get(cid)
            if f is None or f.blocked:
                self._issues.append(
                    ContrastIssue(
                        reader=name,
                        local_id=cid,
                        code="blocked",
                        reason="Claim outside the active layer."
                        if f is None
                        else "Grounding conflict. The claim is withheld.",
                    )
                )
            if f is None:
                continue
            if f.location == "reconstructed":
                self._issues.append(
                    ContrastIssue(
                        reader=name,
                        local_id=cid,
                        code="reconstructed",
                        reason="An implied claim cannot be aligned by quotation.",
                    )
                )
                continue
            if f.location != "unique" or f.start is None or f.end is None:
                self._issues.append(
                    ContrastIssue(
                        reader=name,
                        local_id=cid,
                        code="ambiguous",
                        reason="Select a unique source occurrence for this claim.",
                    )
                )
                continue
            if occurrences[f.start, f.end] > 1:
                self._issues.append(
                    ContrastIssue(
                        reader=name,
                        local_id=cid,
                        code="duplicate",
                        reason="Multiple claims use this occurrence in one graph.",
                    )
                )
                continue
            fields = claim.model_dump(mode="json", exclude={"quote", "selector"})
            key = "c_" + _digest([self._source, f.start, f.end, fields])
            row.names[cid] = key
            row.local[key] = cid
            if key not in self._claims:
                self._claims[key] = AlignedClaim(start=f.start, end=f.end, ids={name: cid})
            item = self._claims[key]
            item.ids[name] = cid
            if not f.blocked:
                if engine._incoming[cid]:
                    item.derived.append(name)
                elif cid in engine._eligible and cid not in derived:
                    item.roots.append(name)

    def _diagnose(self) -> None:
        if len(self._readers) < 2:
            return
        occurrences = Counter((v.start, v.end) for v in self._claims.values())
        for claim in self._claims.values():
            if len(claim.ids) > 1:
                continue
            name, cid = next(iter(claim.ids.items()))
            if occurrences[claim.start, claim.end] > 1:
                self._issues.append(
                    ContrastIssue(
                        reader=name,
                        local_id=cid,
                        code="metadata_mismatch",
                        reason="A reader used the same occurrence with different claim fields.",
                    )
                )
            else:
                self._issues.append(
                    ContrastIssue(
                        reader=name,
                        local_id=cid,
                        code="unmatched",
                        reason="No other reading has a unique matching occurrence and claim.",
                    )
                )

    def replay(
        self,
        readers: Iterable[str],
        target: str,
        grants: Iterable[str],
    ) -> ContrastState:
        """Apply the same grounded inputs even if one graph does not rely on all of them."""
        names = sorted(_keys(readers, "reader"))
        if not names or not set(names) <= self._readers.keys():
            raise ValueError("choose one or more readers from this comparison")
        if target not in self._claims or not set(names) <= set(self._claims[target].derived):
            raise ValueError("target is not an aligned derived claim for these readers")
        keys = _keys(grants, "grant")
        for key in keys:
            if key not in self._claims or not set(names) <= set(self._claims[key].roots):
                raise ValueError(f"{key} is not an eligible shared starting claim")
        keys.sort(key=self._positions.__getitem__)
        return ContrastState(
            grants=keys,
            outcomes={k: self._readers[k].replay(target, keys) for k in names},
        )

    def compare(self) -> ContrastReport:
        return _compare(self)


def compare_passages(request: ContrastInput | dict[str, Any]) -> ContrastReport:
    """Search the shared eligible starting inputs of every aligned pair of readers."""
    return ContrastSession(request).compare()


def replay_contrast(
    request: ContrastInput | dict[str, Any],
    readers: Iterable[str],
    target: str,
    grants: Iterable[str],
) -> ContrastState:
    """Re-evaluate a canonical hypothesis against one or more complete readings."""
    return ContrastSession(request).replay(readers, target, grants)


def _pair(
    session: ContrastSession, left: str, right: str, wanted: set[str] | None
) -> ContrastPair:
    rows = session._readers
    claims = session._claims
    names = [left, right]
    common = rows[left].local.keys() & rows[right].local.keys()
    shared = sorted(common, key=session._positions.__getitem__)
    unaligned: dict[str, list[str]] = {}
    mismatches: dict[str, list[str]] = {}
    for reader, other in ((left, right), (right, left)):
        row = rows[reader]
        unaligned[reader] = sorted(
            row.engine._original.claims.keys() - {row.local[k] for k in shared}
        )
        occurrences = {(claims[k].start, claims[k].end) for k in rows[other].local}
        mismatches[reader] = sorted(
            row.local[key]
            for key in row.local.keys() - common
            if (claims[key].start, claims[key].end) in occurrences
        )
    return ContrastPair(
        readers=names,
        shared=shared,
        roots=[k for k in shared if set(names) <= set(claims[k].roots)],
        targets=[
            k
            for k in shared
            if (wanted is None or k in wanted) and set(names) <= set(claims[k].derived)
        ],
        role_changes=[
            k for k in shared if (left in claims[k].derived) != (right in claims[k].derived)
        ],
        unaligned=unaligned,
        metadata_mismatches=mismatches,
    )


def _witness(
    session: ContrastSession,
    pair: ContrastPair,
    target: str,
    result: SearchResult,
    scopes: list[Scope],
) -> ContrastWitness | None:
    """Never publish a solver assignment without replay on the grounded evaluator."""
    if result.grants is None:
        return None
    readers = pair.readers
    before = None
    grants = result.grants
    if result.removed is not None:
        before = session.replay(readers, target, grants)
        if result.removed not in grants or not all(
            v.status in {"supported", "conditional"} for v in before.outcomes.values()
        ):
            raise RuntimeError("the grounded readings disagree with the joint-support witness")
        grants = [k for k in grants if k != result.removed]
    after = session.replay(readers, target, grants)
    on = sum(v.status in {"supported", "conditional"} for v in after.outcomes.values())
    if result.status == "no_acceptance_difference":
        a, b = (
            scope.active_groups(after.outcomes[name].steps)
            for name, scope in zip(readers, scopes, strict=True)
        )
        if on != 2 or a == b:
            raise RuntimeError("grounded replay did not find the proposed active support group")
    elif on != 1:
        raise RuntimeError("grounded replay did not distinguish the readings")
    return ContrastWitness(before=before, removed=result.removed, after=after)


def _reverse(
    session: ContrastSession,
    pair: ContrastPair,
    target: str,
    search: PairSearch,
    primary: ContrastWitness,
) -> ContrastWitness | None:
    # Use grounded polarity from the actual after state, including any attacks.
    left, right = pair.readers
    accepted = {"supported", "conditional"}
    left_in = primary.after.outcomes[left].status in accepted
    grants = search.reverse(left_accepted=left_in)
    if grants is None:
        return None
    after = session.replay(pair.readers, target, grants)
    accepting = [name for name in pair.readers if after.outcomes[name].status in accepted]
    if accepting != [right if left_in else left]:
        raise RuntimeError("grounded replay did not reverse the distinguishing assignment")
    return ContrastWitness(after=after)


def _case(
    session: ContrastSession, pair: ContrastPair, target: str, budget: Budget
) -> tuple[ContrastCase, bool]:
    a, b = (session._readers[name] for name in pair.readers)
    shared = set(pair.shared)
    relevant = {
        row.names[cid]
        for row in (a, b)
        for cid in row.engine._ancestors(row.local[target])
        if cid in row.names
    }
    roots = [k for k in pair.roots if k in relevant]
    x, y = a.groups(target), b.groups(target)
    scopes = [
        a.scope(target, roots, x, shared),
        b.scope(target, roots, y, shared),
    ]
    reverse = None
    reverse_incomplete = False
    try:
        budget.remaining()
        search = PairSearch(scopes[0], scopes[1], budget)
        result = search.primary()
        witness = _witness(session, pair, target, result, scopes)
        budget.remaining()
    except BudgetExceeded:
        result = SearchResult("incomplete")
        witness = None
    else:
        if session._both_directions and witness and result.status != "no_acceptance_difference":
            try:
                reverse = _reverse(session, pair, target, search, witness)
                budget.remaining()
            except BudgetExceeded:
                # The verified primary remains usable, but an absent reverse
                # witness in this partial report cannot rule out that direction.
                reverse = None
                reverse_incomplete = True
    case = ContrastCase(
        readers=pair.readers,
        target=target,
        roots=roots,
        kind=_kind(a, b, target, shared, x, y),
        status=result.status,
        witness=witness,
        reverse=reverse,
    )
    return case, reverse_incomplete


def _comparison_scope(
    session: ContrastSession,
) -> tuple[list[ContrastPair], list[ContrastIssue], list[str]]:
    """Reconstruct the requested coverage without trusting a saved solver report."""
    if len(session._readers) < 2:
        raise ValueError("comparison needs at least two readers")
    partial: list[str] = []
    issues = list(session._issues)
    wanted = None
    if session._targets is not None:
        wanted = set()
        for reader, ids in sorted(session._targets.items()):
            row = session._readers[reader]
            for local in sorted(ids):
                key = row.names.get(local)
                claim = session._claims.get(key) if key is not None else None
                if key and claim and reader in claim.derived and len(claim.derived) > 1:
                    wanted.add(key)
                    continue
                no_step = claim is not None and not row.engine._incoming[local]
                issues.append(
                    ContrastIssue(
                        reader=reader,
                        local_id=local,
                        code="no_inference" if no_step else "unavailable_target",
                        reason="This claim has no incoming inference."
                        if no_step
                        else "There are fewer than two aligned, eligible derivations for this target.",
                    )
                )
                partial.append(f"Cannot compare requested target {reader}/{local}.")
    pairs = [_pair(session, a, b, wanted) for a, b in combinations(session._readers, 2)]
    if not any(pair.targets for pair in pairs):
        partial.append("There are no aligned derived targets to compare.")
    return pairs, sorted(issues, key=lambda x: (x.reader, x.local_id or "", x.code)), partial


def _compare(session: ContrastSession) -> ContrastReport:
    pairs, issues, partial = _comparison_scope(session)
    cases: list[ContrastCase] = []
    budget = Budget(session._timeout_ms)
    for pair in pairs:
        for target in pair.targets:
            if len(cases) >= session._max_cases:
                partial.append(f"Reached the limit of {session._max_cases} comparisons.")
                break
            case, reverse_incomplete = _case(session, pair, target, budget)
            cases.append(case)
            if reverse_incomplete:
                partial.append(
                    f"Reverse search incomplete for {pair.readers} on {target}. "
                    "Time budget exceeded or solver returned unknown."
                )
                break
            if case.status == "incomplete":
                partial.append(
                    "Comparison exceeded its time budget or the solver returned unknown."
                )
                break
        else:
            continue
        break
    return ContrastReport(
        revision=session.revision,
        claims=session._claims,
        cases=cases,
        issues=issues,
        pairs=pairs,
        complete=not partial,
        partial=partial,
        solver_checks=budget.checks,
    )
