"""Compile once, then evaluate review decisions and counterfactuals without model calls."""

from __future__ import annotations

from collections import OrderedDict, defaultdict
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from .chains import check_chains
from .grounded import Label, compile_argument
from .inference import InferenceAudit, inspect_inference
from .logic import LogicResult, check_entailment
from .models import Argument, Evidence, Review
from .provenance import _digest
from .report import (
    ClaimResult,
    EvidenceStatus,
    Local,
    ObjectionResult,
    ObjectionStatus,
    Question,
    Report,
    Sensitivity,
    StepResult,
    StepStatus,
    Verdict,
)
from .reviewing import QueryContext, ReviewOptions, ReviewTrail, prepare
from .scenarios import ScenarioQuery, ScenarioResult, robust, withdrawals
from .schemes import questions_for
from .sources import SourcePack
from .symbolic import Budget, BudgetExceeded, Symbolic

if TYPE_CHECKING:
    from .inspection import Inspection, InspectionQuery

_MAX_EXPLANATIONS = 64
_WORK_LIMIT = 4_000_000  # bound repeated graph traversals in interactive use
_OBJECTION_STATUS: dict[Label, ObjectionStatus] = {
    "in": "active",
    "out": "inactive",
    "undecided": "undecided",
}


def _evidence_status(items: list[Evidence]) -> EvidenceStatus:
    stances = {item.stance for item in items}
    if "contradicts" in stances:
        return "conflicting" if "supports" in stances else "contradicted"
    if "supports" in stances:
        return "supported"
    return "insufficient" if items else "unverified"


def _ids(values: Iterable[str]) -> set[str]:
    if isinstance(values, (str, bytes)):
        raise ValueError("supply IDs as a collection, e.g. ['access']")
    result = set()
    for key in values:
        if not isinstance(key, str):
            raise ValueError("each ID must be a string")
        result.add(key)
    return result


class Analyzer:
    """Reusable for multiple scenarios over the same argument and review."""

    def __init__(
        self,
        argument: Argument | dict[str, Any],
        review: Review | dict[str, Any] | None = None,
        *,
        timeout_ms: int = 2000,
        options: ReviewOptions | dict[str, Any] | None = None,
        sources: SourcePack | dict[str, Any] | None = None,
        as_of: str | None = None,
        withdraw_families: Iterable[str] = (),
    ):
        if type(timeout_ms) is not int or not 1 <= timeout_ms <= 60000:
            raise ValueError("timeout_ms must be 1 to 60000")
        self._timeout_ms = timeout_ms
        self._original = Argument.model_validate(argument)
        self._submitted = Review.model_validate(review if review is not None else {})
        self._sources = SourcePack.model_validate(sources) if sources is not None else None
        settings = ReviewOptions.model_validate(options if options is not None else {})
        if as_of is not None:
            settings.as_of = as_of
        settings.withdraw_families.extend(sorted(_ids(withdraw_families)))
        prepared = prepare(
            self._original,
            self._submitted,
            ReviewOptions.model_validate(settings),
            self._sources,
        )
        self._arg = arg = prepared.argument
        self._review = rev = prepared.review
        self._audit = prepared.audit
        self._incoming: dict[str, list[str]] = defaultdict(list)
        self._challenges: dict[str, list[str]] = defaultdict(list)
        self._evidence: dict[str, list[Evidence]] = defaultdict(list)
        self._logic: dict[str, LogicResult] = {}
        self._inferences: dict[str, InferenceAudit] = {}
        self._local: dict[str, Local] = {}
        self._warnings: list[str] = []
        self._gates = {k: f"b:{k}" for k in arg.claims} | {k: f"s:{k}" for k in arg.steps}

        for item in rev.evidence:
            self._evidence[item.claim].append(item)
        self._facts = {k: _evidence_status(self._evidence[k]) for k in arg.claims}
        for cid, items in self._evidence.items():
            if len({e.lineage for e in items}) < len(items):
                self._warnings.append(f"{cid}: multiple findings share an underlying source.")
        for key, obj in arg.objections.items():
            self._challenges[obj.target].append(key)
        self._inactive = {k for k, d in self._audit.objections.items() if not d.enabled}
        for sid, step in arg.steps.items():
            self._incoming[step.conclusion].append(sid)
            if sid in rev.checks:
                try:
                    self._logic[sid] = check_entailment(rev.checks[sid], timeout_ms=timeout_ms)
                except ValueError as exc:
                    raise ValueError(f"formal check {sid}: {exc}") from exc
                self._warnings.extend(f"{sid}: {w}" for w in self._logic[sid].warnings)
            self._inferences[sid] = inspect_inference(
                arg, rev, self._audit, sid, self._logic.get(sid)
            )
            for issue in self._inferences[sid].issues:
                if issue.severity != "review":
                    self._warnings.append(f"{sid}: {issue.code}. {issue.question}")
            self._local[sid] = self._assess(sid)

        self._chains, routes = check_chains(
            arg,
            {
                s: spec.reviewed_background() if settings.enforces("domain") else spec
                for s, spec in rev.checks.items()
                if self._local[s] == "entailed"
            },
            direct=set(arg.claims),
            timeout_ms=timeout_ms,
        )
        for sid, chain in self._chains.items():
            if not chain.complete:
                self._warnings.append(
                    f"{sid}: incomplete formal path search. Unchecked routes are withheld."
                )
            if not chain.compatible:
                self._local[sid] = "rejected" if chain.complete else "open"
            for reason in dict.fromkeys(p.reason for p in chain.paths if p.reason):
                self._warnings.append(f"{sid}: {reason}")
        self._routes = routes
        self._graph = compile_argument(arg, routes, inactive_objections=self._inactive)
        invalid = {cid for cid, finding in self._audit.grounding.items() if finding.blocked}
        for cid in sorted(invalid):
            self._warnings.append(f"{cid}: grounding conflict. Review the extracted meaning.")
        audit_sources = self._audit.sources
        if audit_sources:
            self._warnings.extend(audit_sources.warnings)
            if settings.enforces("sources"):
                invalid.update(set(audit_sources.blocked_claims) & arg.claims.keys())
                for cid in sorted(invalid):
                    self._warnings.append(f"{cid}: withheld pending source verification.")

        # A negative evidence judgment withholds the whole claim. A failed step
        # only removes one way to reach a claim. Missing evidence has no veto.
        enabled = {k for k, v in self._facts.items() if v == "supported"}
        enabled.update(k for k, v in self._local.items() if v in {"approved", "entailed"})
        self._disabled = {v for k, v in self._gates.items() if k not in enabled}
        self._disabled.update(
            f"c:{k}" for k, v in self._facts.items() if v in {"contradicted", "conflicting"}
        )
        self._disabled.update(f"c:{k}" for k in invalid)
        self._eligible = {
            k
            for k, v in self._facts.items()
            if k != arg.thesis and k not in invalid and v in {"unverified", "insufficient"}
        }
        self._eligible.update(
            k
            for k, v in self._local.items()
            if v == "open"
            and arg.steps[k].force == "defeasible"
            and not self._inferences[k].withheld
        )
        for key in list(rev.assumptions):
            if key in invalid or (key in self._inferences and self._inferences[key].withheld):
                self._audit.excluded[f"grant:{key}"] = (
                    "withheld by the active review requirements"
                )
                rev.assumptions.remove(key)
                rev.grant_details.pop(key, None)
        self._validate_grants(set(rev.assumptions))
        self._relevant = self._ancestors()
        # Keep rejected and proposed attacks in the audit. Their unused proof
        # obligations must not make an otherwise independent query incomplete.
        structural = (
            self._ancestors(include_inactive=True) if self._inactive else self._relevant
        )
        detached = sorted(self._gates.keys() - structural)
        if detached:
            self._warnings.append(
                "These IDs have no path to the thesis through support or objections: "
                + ", ".join(detached)
                + ". Check whether a reasoning step is missing."
            )
        self._baseline = self._graph.grounded(self._disabled)
        self._incomplete = {k for k, v in self._logic.items() if v.status == "unknown"} | {
            k for k, v in self._chains.items() if not v.complete
        }
        self._incomplete.update(
            k
            for k, v in self._logic.items()
            if v.domain_audit and not v.domain_audit.complete and settings.enforces("domain")
        )
        self._fingerprint = _digest(
            [
                self._original,
                self._submitted,
                self._audit.options,
                sorted(self._disabled),
                routes,
                *([audit_sources.input_revision] if audit_sources else []),
            ]
        )
        self._cache: OrderedDict[frozenset[str], dict[str, Label]] = OrderedDict()
        self._cache_size = min(128, max(1, 100_000 // len(self._baseline)))

    def _context(self, relevant: set[str]) -> QueryContext:
        audit = self._audit
        return QueryContext(
            input_revision=self._fingerprint,
            options=audit.options,
            review_status=audit.revisions.status,
            stale=sorted(audit.revisions.stale),
            incomplete_checks=sorted(self._incomplete & relevant),
        )

    @property
    def audit(self) -> ReviewTrail:
        """Return a snapshot. Editing it cannot modify the compiled review."""
        return self._audit.model_copy(deep=True)

    def _labels(self, off: set[str]) -> dict[str, Label]:
        if off == self._disabled:
            return self._baseline
        key = frozenset(off)
        if key in self._cache:
            self._cache.move_to_end(key)
        else:
            self._cache[key] = self._graph.grounded(off)
            if len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
        return self._cache[key]

    def robust(
        self, query: ScenarioQuery | dict[str, Any] | None = None, **kwargs: Any
    ) -> ScenarioResult:
        """Analyze admissible completions and return replayable witnesses."""
        return robust(self, query, **kwargs)

    def withdrawals(self, **kwargs: Any) -> ScenarioResult:
        """Find combinations of live gates whose simultaneous removal loses acceptance."""
        return withdrawals(self, **kwargs)

    def inspect(self, query: InspectionQuery | dict[str, Any] | None = None) -> Inspection:
        """Report source fidelity, reviewed support and sensitivity separately."""
        from .inspection import inspect_argument

        return inspect_argument(self, query)

    def _assess(self, sid: str) -> Local:
        assessment = self._review.assessments.get(sid)
        inference = self._inferences[sid]
        if inference.rejected or (assessment and assessment.failed):
            return "rejected"
        if self._arg.steps[sid].force == "necessary":
            logic = self._logic.get(sid)
            if not logic or logic.status == "unknown":
                return "open"
            if logic.status != "entailed":
                return "rejected"
            return "open" if inference.withheld else "entailed"
        if inference.withheld:
            return "open"
        return "approved" if assessment and assessment.approved else "open"

    def _ancestors(
        self,
        target: str | None = None,
        *,
        include_inactive: bool = False,
        pending: bool = False,
    ) -> set[str]:
        """All upstream claims and steps, including potential defenses."""
        todo = [target or self._arg.thesis]
        seen: set[str] = set()
        while todo:
            key = todo.pop()
            if key in seen:
                continue
            seen.add(key)
            if key in self._arg.steps:
                todo.extend(self._arg.steps[key].inputs)
            else:
                todo.extend(self._incoming[key])
            for oid in self._challenges[key]:
                proposed = pending and self._audit.objections[oid].status in {
                    "open",
                    "unreviewed",
                }
                if oid in self._inactive and not (include_inactive or proposed):
                    continue
                obj = self._arg.objections[oid]
                todo.append(obj.by)
                via = obj.via
                if via:
                    todo.append(via)
        return seen

    def _validate_grants(self, keys: set[str]) -> None:
        for key in sorted(keys - self._eligible):
            if key not in self._gates:
                raise ValueError(f"unknown assumption {key!r}")
            if key == self._arg.thesis:
                raise ValueError("the thesis cannot be assumed")
            raise ValueError(
                f"cannot grant {key!r}: only unresolved claims and open defeasible steps are eligible"
            )

    def _active(self, key: str, labels: dict[str, Label]) -> list[str]:
        return [
            oid for oid in self._challenges[key] if self._objection_label(oid, labels) == "in"
        ]

    def _objection_label(self, oid: str, labels: dict[str, Label]) -> Label:
        if oid in self._inactive:
            return "out"
        objection = self._arg.objections[oid]
        return labels[f"o:{oid}" if objection.via else f"c:{objection.by}"]

    def _claim(
        self, cid: str, labels: dict[str, Label], baseline: dict[str, Label]
    ) -> ClaimResult:
        node = f"c:{cid}"
        state = labels[node]
        fact = self._facts[cid]
        active = self._active(cid, labels)
        incoming = self._incoming[cid]
        live = [sid for sid in incoming if labels[f"s:{sid}"] == "in"]
        status: Verdict
        if state == "in":
            status = "supported" if baseline[node] == "in" else "conditional"
        elif state == "undecided":
            status = "undecided"
        elif fact == "conflicting" or (fact == "contradicted" and live):
            status = "conflicting"
        elif fact == "contradicted":
            status = "contradicted"
        elif active:
            status = "defeated"
        else:
            status = "unsupported"
        return ClaimResult(
            **self._arg.claims[cid].model_dump(),
            label=state,
            status=status,
            evidence_status=fact,
            evidence=self._evidence[cid],
            direct_basis=(
                "none"
                if labels[f"b:{cid}"] != "in"
                else "evidence"
                if fact == "supported"
                else "assumption"
            ),
            incoming_steps=incoming,
            supporting_steps=live if state == "in" else [],
            active_objections=active,
        )

    def _step(
        self, sid: str, labels: dict[str, Label], grants: set[str], baseline: dict[str, Label]
    ) -> StepResult:
        step = self._arg.steps[sid]
        node = f"s:{sid}"
        state = labels[node]
        active = self._active(sid, labels)
        local: Local = "assumed" if sid in grants else self._local[sid]
        missing = [cid for cid in step.inputs if labels[f"c:{cid}"] != "in"]
        status: StepStatus
        if state == "in":
            status = "supported" if baseline[node] == "in" else "conditional"
        elif state == "undecided":
            status = "undecided"
        elif active:
            status = "defeated"
        elif local == "open" and not missing:
            status = "open"
        else:
            status = "blocked"
        return StepResult(
            **step.model_dump(),
            label=state,
            status=status,
            local=local,
            assessment=self._review.assessments.get(sid),
            translation=self._review.checks.get(sid),
            logic=self._logic.get(sid),
            inference=self._inferences[sid],
            chain=self._chains.get(sid),
            missing_inputs=missing,
            active_objections=active,
            questions=questions_for(step),
        )

    def _candidate_kind(self, key: str) -> str:
        if key in self._arg.steps:
            return "inference"
        return "intermediate" if self._incoming[key] else "premise"

    def _auto_candidates(
        self, labels: dict[str, Label], grants: set[str], relevant: set[str] | None = None
    ) -> set[str]:
        result = set()
        for key in (
            self._eligible & (relevant if relevant is not None else self._relevant)
        ) - grants:
            if key in self._arg.steps:
                result.add(key)
            elif labels[f"c:{key}"] != "in" and all(
                self._local[sid] == "rejected" for sid in self._incoming[key]
            ):
                # A leaf or a claim whose existing routes all failed local checks.
                # Independent evidence could still establish it.
                result.add(key)
        return result

    def _sensitivity(
        self, labels: dict[str, Label], off: set[str], candidates: list[str]
    ) -> Sensitivity:
        if self._incomplete & self._relevant:
            return Sensitivity(
                candidates=candidates,
                minimal_assumptions=None,
                pivotal_withdrawals=None,
                complete=False,
                skipped=[
                    "Sensitivity withheld because a relevant formal check was incomplete."
                ],
            )
        target = f"c:{self._arg.thesis}"
        already_in = labels[target] == "in"
        size = self._graph.size
        skipped: list[str] = []
        minimal: list[list[str]] = []
        timed_out = False
        if already_in:
            minimal = [[]]
        elif candidates:
            try:
                compiled = Symbolic(
                    self._graph,
                    target,
                    off,
                    {k: self._gates[k] for k in candidates},
                    [],
                    Budget(self._timeout_ms),
                )
                for keys in compiled.minimal():
                    if len(minimal) == _MAX_EXPLANATIONS:
                        skipped.append(
                            f"Only {_MAX_EXPLANATIONS} minimal grants shown. Use robust with a larger limit."
                        )
                        break
                    minimal.append(keys)
                minimal.sort(key=lambda group: (len(group), group))
            except BudgetExceeded:
                skipped.append("Minimal grant search incomplete within the solver budget.")
                timed_out = True

        # Withdrawing an undecided basis can break a cycle and reinstate an
        # argument. Include these gates as well as those currently accepted.
        live = sorted(k for k in self._relevant if labels[self._gates[k]] != "out")
        pivotal: dict[str, Label] | None = None
        if size * len(live) > _WORK_LIMIT:
            skipped.append("Single-input withdrawal search too large.")
        else:
            pivotal = {}
            for key in live:
                after = self._labels(off | {self._gates[key]})[target]
                if (after == "in") != already_in:
                    pivotal[key] = after
        return Sensitivity(
            candidates=candidates,
            minimal_assumptions=None if timed_out and not minimal else minimal,
            pivotal_withdrawals=pivotal,
            skipped=skipped,
        )

    def _questions(
        self,
        claims: dict[str, ClaimResult],
        steps: dict[str, StepResult],
        sensitivity: Sensitivity | None,
    ) -> list[Question]:
        priority = (
            []
            if not sensitivity
            else [key for group in sensitivity.minimal_assumptions or [] for key in group]
        )
        result = []
        for key in dict.fromkeys([*priority, *sorted(self._relevant)]):
            if key in steps:
                step = steps[key]
                if step.local in {"approved", "entailed"}:
                    continue
                prompt = step.questions[0]
            else:
                claim = claims[key]
                if claim.status == "supported" or (
                    key == self._arg.thesis and claim.incoming_steps
                ):
                    continue
                if (
                    claim.incoming_steps
                    and key not in priority
                    and claim.direct_basis == "none"
                ):
                    continue
                prompt = (
                    claim.question
                    or f"What evidence establishes this claim? {claim.proposition}"
                )
            result.append(Question(target=key, text=prompt))
        for sid in sorted(self._relevant & steps.keys()):
            for issue in steps[sid].inference.issues:
                result.append(Question(target=sid, text=issue.question))
        for oid, decision in sorted(self._audit.objections.items()):
            objection = self._arg.objections[oid]
            if objection.target in self._relevant and decision.status in {
                "unreviewed",
                "open",
                "unavailable",
            }:
                result.append(
                    Question(
                        target=oid,
                        text=f"Why does {objection.by} justify this {objection.kind} against {objection.target}?",
                    )
                )
        if self._audit.sources:
            for cid in sorted(self._relevant.intersection(self._audit.sources.blocked_claims)):
                result.append(
                    Question(
                        target=cid,
                        text="Where does the source support this reading in context?",
                    )
                )
        return result

    def evaluate(
        self,
        *,
        assume: Iterable[str] = (),
        withdraw: Iterable[str] = (),
        candidates: Iterable[str] | None = None,
        explore: bool = True,
    ) -> Report:
        """Add explicit scenario assumptions without changing the underlying review."""
        grants = set(self._review.assumptions) | _ids(assume)
        self._validate_grants(grants)
        withdrawn = _ids(withdraw)
        if not withdrawn <= self._gates.keys():
            raise ValueError(f"unknown withdrawal {sorted(withdrawn - self._gates.keys())}")
        removed = {self._gates[k] for k in withdrawn}
        off = (self._disabled - {self._gates[k] for k in grants}) | removed
        labels = self._labels(off)
        # Hold withdrawals fixed when asking what the assumptions changed.
        baseline = self._labels(self._disabled | removed) if grants else labels
        if candidates is not None and not explore:
            raise ValueError("candidates require exploration")
        sensitivity = None
        if explore:
            choices = (
                _ids(candidates)
                if candidates is not None
                else self._auto_candidates(labels, grants)
            )
            self._validate_grants(choices)
            sensitivity = self._sensitivity(labels, off, sorted(choices - grants - withdrawn))
            sensitivity.candidate_policy = "explicit" if candidates is not None else "automatic"
            sensitivity.candidate_kinds = {
                k: self._candidate_kind(k) for k in sensitivity.candidates
            }
            sensitivity.complete = not sensitivity.skipped
        claims = {key: self._claim(key, labels, baseline) for key in self._arg.claims}
        steps = {key: self._step(key, labels, grants, baseline) for key in self._arg.steps}
        objections = {
            key: ObjectionResult(
                **obj.model_dump(),
                status=_OBJECTION_STATUS[self._objection_label(key, labels)],
                decision=self._audit.objections[key],
            )
            for key, obj in self._arg.objections.items()
        }
        thesis = self._arg.thesis
        return Report(
            audit=self._audit,
            context=self._context(self._relevant),
            source=self._arg.source,
            thesis=thesis,
            verdict=claims[thesis].status,
            without_assumptions=baseline[f"c:{thesis}"],
            assumptions=sorted(grants),
            withdrawn=sorted(withdrawn),
            claims=claims,
            steps=steps,
            objections=objections,
            sensitivity=sensitivity,
            next_questions=self._questions(claims, steps, sensitivity),
            warnings=self._warnings,
        )


def analyze(
    argument: Argument | dict[str, Any],
    review: Review | dict[str, Any] | None = None,
    *,
    assume: Iterable[str] = (),
    withdraw: Iterable[str] = (),
    options: ReviewOptions | dict[str, Any] | None = None,
    sources: SourcePack | dict[str, Any] | None = None,
    as_of: str | None = None,
    withdraw_families: Iterable[str] = (),
    candidates: Iterable[str] | None = None,
    explore: bool = True,
    timeout_ms: int = 2000,
) -> Report:
    """Analyze a reconstruction, optionally using supplied evidence and formal checks."""
    return Analyzer(
        argument,
        review,
        timeout_ms=timeout_ms,
        options=options,
        sources=sources,
        as_of=as_of,
        withdraw_families=withdraw_families,
    ).evaluate(
        assume=assume,
        withdraw=withdraw,
        candidates=candidates,
        explore=explore,
    )
