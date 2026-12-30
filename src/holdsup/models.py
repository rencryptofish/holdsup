"""Two input contracts. Extractors describe arguments. Reviewers supply judgments."""

from __future__ import annotations

import calendar
import json
import keyword
import re
from datetime import date
from decimal import Decimal
from graphlib import CycleError, TopologicalSorter
from typing import Annotated, Any, Literal, Self, TypeVar

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

Id = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,95}$")]
Text = Annotated[str, StringConstraints(pattern=r"\S")]
Formula = Annotated[Text, StringConstraints(max_length=2048)]
Symbol = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,63}$")]
Origin = Literal["stated", "reconstructed"]
Grade = Literal["pass", "fail", "open"]
Stance = Literal["supports", "contradicts", "insufficient"]
AttackKind = Literal["undermine", "undercut", "rebut"]
Layer = Literal["author", "external", "repair"]
Modality = Literal[
    "possible", "plausible", "likely", "certain", "asserted", "required", "recommended"
]


def _day(value: str) -> str:
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("use a calendar date in YYYY-MM-DD form")
    return value


Day = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$"), AfterValidator(_day)]
DecimalText = Annotated[str, StringConstraints(pattern=r"^-?\d{1,64}(\.\d{1,64})?$")]

# Constrained dictionary keys produce patternProperties in JSON Schema. Closing
# the object also rejects keys that don't match the pattern in other validators.
_T = TypeVar("_T")
ById = Annotated[dict[Id, _T], Field(json_schema_extra={"additionalProperties": False})]


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"duplicate JSON key {key!r}")
        data[key] = value
    return data


def _parse_json(raw: str | bytes) -> Any:
    try:
        return json.loads(raw, object_pairs_hook=_unique)
    except RecursionError as exc:
        raise ValueError("JSON nesting is too deep") from exc


class Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, revalidate_instances="always", allow_inf_nan=False
    )

    @classmethod
    def from_json(cls, raw: str | bytes) -> Self:
        """Load JSON without silently overwriting repeated claim or step IDs."""
        return cls.model_validate(_parse_json(raw))


class Source(Model):
    """The original passage. Preserve wording and speaker attribution."""

    text: Text
    speaker: Text | None = None
    context: Text | None = None
    url: Text | None = None
    published_on: Day | None = None
    snapshot: Text | None = None


class Interval(Model):
    """Exact decimal strings allow the original precision to survive JSON."""

    lower: DecimalText | int | float | None = None
    upper: DecimalText | int | float | None = None
    lower_inclusive: bool = True
    upper_inclusive: bool = True

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.lower is None and self.upper is None:
            raise ValueError("an interval needs at least one endpoint")
        if self.lower is not None and self.upper is not None:
            low, high = Decimal(str(self.lower)), Decimal(str(self.upper))
            if low > high or (
                low == high and not (self.lower_inclusive and self.upper_inclusive)
            ):
                raise ValueError("empty interval")
        return self


class Proposition(Model):
    """Optional structured reading of a sentence. Omission means inapplicable."""

    subject: Text | None = None
    relation: Text | None = None
    value: Text | int | float | bool | Interval | None = None
    unit: Text | None = None
    denominator: Text | None = None
    population: Text | None = None
    period: Text | None = None
    deadline: Day | None = None
    scenario: Text | None = None
    polarity: Literal["positive", "negative"] | None = None
    modality: Modality | None = None
    quantifier: Text | None = None
    attribution: Text | None = None
    unresolved: list[Id] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        for name in self.unresolved:
            if name not in type(self).model_fields or getattr(self, name) is not None:
                raise ValueError(f"unknown or already specified field {name!r}")
        if not self.model_dump(exclude_none=True, exclude_defaults=True):
            raise ValueError("specify a meaning field or identify what is unresolved")
        return self


class Selector(Model):
    """Disambiguate a quote using its immediately surrounding text."""

    prefix: Text | None = None
    suffix: Text | None = None


class _QuoteIndex:
    """Normalize a source once per validation pass, without retaining any document."""

    def __init__(self, text: str):
        self.text = re.sub(r"\s+", " ", text)
        # Replacing individual whitespace characters never shifts an offset.
        self.offsets = (
            [m.start() for m in re.finditer(r"\s+|\S", text)] + [len(text)]
            if len(self.text) != len(text)
            else None
        )

    def locate(self, quote: str, selector: Selector | None = None) -> list[tuple[int, int]]:
        prefix = re.sub(r"\s+", " ", selector.prefix) if selector and selector.prefix else ""
        suffix = re.sub(r"\s+", " ", selector.suffix) if selector and selector.suffix else ""
        exact = re.sub(r"\s+", " ", quote)
        full = prefix + exact + suffix
        spans = []
        at = self.text.find(full)
        while at != -1:
            start = at + len(prefix)
            end = start + len(exact)
            spans.append(
                (start, end)
                if self.offsets is None
                else (self.offsets[start], self.offsets[end])
            )
            at = self.text.find(full, at + 1)
        return spans


def locate(text: str, quote: str, selector: Selector | None = None) -> list[tuple[int, int]]:
    """Find spans in the original text. Only whitespace runs may be re-anchored."""
    return _QuoteIndex(text).locate(quote, selector)


class Scoped(Model):
    layer: Layer = "author"
    available_on: Day | None = None
    depends_on: list[Text] = Field(
        default_factory=list, description="Evidence families needed for this item."
    )


class Claim(Scoped):
    """One proposition. Its role as premise or conclusion depends on the step."""

    proposition: Text = Field(description="Keep quantities, scope, comparisons and negation.")
    kind: Text = "observation"
    origin: Origin = Field(
        default="stated", description="Mark inferred assumptions as reconstructed."
    )
    quote: Text | None = Field(
        default=None, description="Exact span for a stated claim, otherwise null."
    )
    speaker: Text | None = None
    qualifier: Text | None = None
    question: Text | None = None
    meaning: Proposition | None = None
    selector: Selector | None = None
    event_on: Day | None = None


class Step(Scoped):
    """All premises and backing are required together. Alternatives get separate IDs."""

    premises: list[Id] = Field(min_length=1, description="Claim IDs needed together.")
    conclusion: Id = Field(description="The claim ID that this step supports.")
    scheme: Text = "GENERAL"
    force: Literal["defeasible", "necessary"] = "defeasible"
    warrant: Text | None = Field(
        default=None, description="Why would these premises justify this conclusion?"
    )
    warrant_origin: Origin = "reconstructed"
    warrant_quote: Text | None = None
    backing: list[Id] = Field(
        default_factory=list,
        description="Additional claim IDs required to justify this warrant.",
    )
    qualifier: Text | None = None
    question: Text | None = None
    warrant_selector: Selector | None = None

    @property
    def inputs(self) -> list[str]:
        return self.premises + self.backing

    @model_validator(mode="after")
    def check_step(self) -> Self:
        if len(self.inputs) != len(set(self.inputs)):
            raise ValueError("duplicate premise or backing ID")
        if self.warrant_origin == "stated" and self.warrant is None:
            raise ValueError("a stated warrant requires its text")
        if self.warrant_origin == "reconstructed" and self.warrant_quote is not None:
            raise ValueError("a reconstructed warrant cannot have a source quote")
        return self


class Objection(Scoped):
    """An accepted claim can challenge a direct premise, a step, or a conclusion."""

    by: Id
    kind: AttackKind
    target: Id = Field(description="A step ID for undercut, a claim ID for undermine or rebut.")
    reason: Text | None = None
    via: Id | None = Field(
        default=None,
        description="Also require this particular inference to the attacking claim.",
    )


class Argument(Model):
    """Reconstruction of a passage. Evidence and decision settings belong in Review."""

    source: Source | None = None
    thesis: Id = Field(description="ID of the main claim being evaluated.")
    claims: ById[Claim] = Field(min_length=1)
    steps: ById[Step] = Field(default_factory=dict)
    objections: ById[Objection] = Field(default_factory=dict)

    @classmethod
    def from_extraction(
        cls, extraction: str | bytes | dict[str, Any], *, source: Source | str | dict[str, Any]
    ) -> Self:
        """Anchor model output to independently supplied text, without asking it to echo the source."""
        data = _parse_json(extraction) if isinstance(extraction, str | bytes) else extraction
        if not isinstance(data, dict):
            raise ValueError("extraction must be a JSON object")
        original = (
            Source(text=source) if isinstance(source, str) else Source.model_validate(source)
        )
        if data.get("source") is not None:
            embedded = Source.model_validate(data["source"])
            if embedded.text.split() != original.text.split():
                raise ValueError("extracted source.text differs from the supplied passage")
        return cls.model_validate({**data, "source": original})

    @model_validator(mode="after")
    def check_graph(self) -> Self:
        ids = [*self.claims, *self.steps, *self.objections]
        if len(ids) != len(set(ids)):
            raise ValueError("claim, step and objection IDs must be distinct")
        if self.thesis not in self.claims:
            raise ValueError(f"unknown thesis {self.thesis!r}")

        index = _QuoteIndex(self.source.text) if self.source else None

        def check_quote(
            name: str, origin: Origin, quote: str | None, selector: Selector | None
        ) -> None:
            if origin == "reconstructed":
                if quote is not None or selector is not None:
                    raise ValueError(f"{name} is reconstructed but has a quote")
            elif self.source is not None and index is not None:
                spans = index.locate(quote, selector) if quote else []
                if not spans:
                    raise ValueError(f"{name} needs a matching quote from source.text")
                if len(spans) > 1 and (selector or not quote or quote not in self.source.text):
                    raise ValueError(f"{name} cannot be re-anchored unambiguously")

        for key, claim in self.claims.items():
            check_quote(f"claim {key}", claim.origin, claim.quote, claim.selector)

        graph: TopologicalSorter[str] = TopologicalSorter()
        for key, step in self.steps.items():
            check_quote(
                f"warrant {key}", step.warrant_origin, step.warrant_quote, step.warrant_selector
            )
            for ref in [*step.inputs, step.conclusion]:
                if ref not in self.claims:
                    raise ValueError(f"step {key} references unknown claim {ref!r}")
            graph.add(step.conclusion, *step.inputs)
        try:
            graph.prepare()
        except CycleError as exc:
            cycle = " -> ".join(exc.args[1])
            raise ValueError(f"circular support (conclusion -> premise): {cycle}") from exc

        for key, objection in self.objections.items():
            if objection.by not in self.claims:
                raise ValueError(f"objection {key} needs an existing claim as its source")
            if objection.via is not None and (
                objection.via not in self.steps
                or self.steps[objection.via].conclusion != objection.by
            ):
                raise ValueError(f"objection {key} via must infer its attacking claim")
            kind = "step" if objection.kind == "undercut" else "claim"
            targets = self.steps if kind == "step" else self.claims
            if objection.target not in targets:
                raise ValueError(
                    f"objection {key} must target a {kind}, got {objection.target!r}"
                )
        return self


def _legacy_date(value: str | None) -> str | None:
    """Use the last possible date for imprecisely dated legacy records."""
    if not value or not re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", value):
        return None
    parts = list(map(int, value.split("-")))
    year = parts[0]
    month = parts[1] if len(parts) > 1 else 12
    last = calendar.monthrange(year, month)[1]
    day = parts[2] if len(parts) > 2 else last
    if not 1 <= day <= last:
        raise ValueError(f"invalid legacy evidence date {value}")
    return f"{year:04d}-{month:02d}-{day:02d}"


class Evidence(Scoped):
    """A human or verifier's finding about a claim, with a traceable reference."""

    claim: Id
    stance: Stance
    source: Text
    origin: Text | None = Field(
        default=None, description="Shared underlying source or study ID"
    )
    date: Text | None = None
    quote: Text | None = None
    note: Text | None = None
    id: Id | None = None
    family: Text | None = None
    collection_period: Text | None = None
    scope: Text | None = None
    evaluator: Text | None = None
    reviewed_on: Day | None = None
    snapshot: Text | None = None

    @property
    def lineage(self) -> str:
        return self.family or self.origin or self.source

    @property
    def evidence_date(self) -> str | None:
        return self.available_on or _legacy_date(self.date)


class Challenge(Scoped):
    """A reviewer's adjudication of an objection to one evidence link."""

    finding: Id
    ruling: Literal["upheld", "dismissed", "open"]
    reason: Text
    evaluator: Text | None = None
    reviewed_on: Day | None = None


ScopeField = Literal[
    "population",
    "denominator",
    "unit",
    "period",
    "scenario",
    "quantifier",
    "modality",
    "attribution",
    "deadline",
]


class ScopeReview(Model):
    """Account for a particular change of scope in an inference."""

    field: ScopeField
    reason: Text
    basis: list[Id] = Field(default_factory=list, description="Bridge premises or backing IDs.")


class Assessment(Scoped):
    """Review of an inference on the supposition that its inputs hold."""

    relevance: Grade = "open"
    sufficiency: Grade = "open"
    warrant: Grade = "open"
    reason: Text
    reviewed_on: Day | None = None
    scope_reviews: list[ScopeReview] | None = None
    warrant_basis: list[Id] | None = Field(
        default=None,
        min_length=1,
        description="Inputs the reviewer identifies as grounds for a warrant's additional conditions.",
    )

    @property
    def failed(self) -> list[str]:
        return [
            key
            for key in ("relevance", "sufficiency", "warrant")
            if getattr(self, key) == "fail"
        ]

    @property
    def approved(self) -> bool:
        return self.relevance == self.sufficiency == self.warrant == "pass"


class ObjectionReview(Scoped):
    """Is the attack relevant, and does it attack the right item in the right way?"""

    relevance: Grade = "open"
    targeting: Grade = "open"
    reason: Text
    evaluator: Text
    reviewed_on: Day

    @property
    def approved(self) -> bool:
        return self.relevance == self.targeting == "pass"

    @property
    def failed(self) -> bool:
        return "fail" in (self.relevance, self.targeting)


class Conversion(Model):
    """Explicit affine conversion into the shared reference frame."""

    unit: Text
    period: Text
    scenario: Text
    factor: DecimalText = "1"
    offset: DecimalText = "0"
    reason: Text

    @model_validator(mode="after")
    def nonzero(self) -> Self:
        if not Decimal(self.factor):
            raise ValueError("conversion factor must be nonzero")
        return self


class QuantityBinding(Model):
    claim: Id
    quantity: Id | None = None
    unit: Text
    period: Text
    scenario: Text
    conversion: Conversion | None = None

    @property
    def scope(self) -> tuple[str, str, str]:
        canonical = self.conversion or self
        return canonical.unit, canonical.period, canonical.scenario


class BooleanBinding(Model):
    """Reuse a truth-valued proposition across local translations."""

    claim: Id
    atom: Id | None = None
    period: Text
    scenario: Text

    @property
    def scope(self) -> tuple[None, str, str]:
        return None, self.period, self.scenario


class DomainReview(Model):
    """A classification of a domain formula, bound to its exact text."""

    formula: Formula
    kind: Literal["definition", "invariant", "empirical"]
    reason: Text
    evaluator: Text
    reviewed_on: Day


class FormalCheck(Scoped):
    """Explicit translation of a necessary inference to a restricted expression language."""

    symbols: dict[Symbol, Literal["int", "real", "bool"]] = Field(
        min_length=1, max_length=128, json_schema_extra={"additionalProperties": False}
    )
    domain: list[Formula] = Field(default_factory=list, max_length=128)
    domain_reviews: list[DomainReview] | None = Field(default=None, max_length=128)
    premises: ById[Formula] = Field(min_length=1, max_length=128)
    conclusion: Formula
    bindings: dict[Symbol, QuantityBinding | BooleanBinding] = Field(
        default_factory=dict, json_schema_extra={"additionalProperties": False}
    )
    reviewed_on: Day | None = None

    def reviewed_background(self) -> Self:
        """Retain only justified mathematical background for strict path checks."""
        trusted = [
            record
            for record in self.domain_reviews or []
            if record.kind in {"definition", "invariant"}
        ]
        formulas = {record.formula for record in trusted}
        return self.model_copy(
            update={
                "domain": [expr for expr in self.domain if expr in formulas],
                "domain_reviews": trusted or None,
            }
        )

    @model_validator(mode="after")
    def check_symbols(self) -> Self:
        reviewed = [record.formula for record in self.domain_reviews or []]
        if set(reviewed) - set(self.domain) or len(reviewed) != len(set(reviewed)):
            raise ValueError("domain reviews must refer to distinct existing domain formulas")
        for name in self.symbols:
            if keyword.iskeyword(name) or name == "implies":
                raise ValueError(f"reserved symbol {name!r}")
        for name, binding in self.bindings.items():
            if isinstance(binding, BooleanBinding):
                if self.symbols.get(name) != "bool":
                    raise ValueError(f"binding {name!r} needs a declared Boolean symbol")
            elif self.symbols.get(name) not in ("int", "real"):
                raise ValueError(f"binding {name!r} needs a declared numeric symbol")
        return self


class CausalCheck(Model):
    treatment: Id
    outcome: Id
    comparison: Text | None = None
    temporal_order: Literal["precedes", "reversed", "unresolved"] = "unresolved"
    alternatives: list[Text] = Field(default_factory=list)
    assumptions: list[Text] = Field(default_factory=list)
    data_source: Text | None = None
    method: Literal["backdoor.linear_regression", "backdoor.propensity_score_matching"] = (
        "backdoor.linear_regression"
    )
    treatment_value: int | float = 1
    control_value: int | float = 0

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if self.treatment == self.outcome or self.treatment_value == self.control_value:
            raise ValueError("use distinct variables and two different interventions")
        return self

    @property
    def missing(self) -> list[str]:
        fields = [
            key
            for key in ("comparison", "alternatives", "assumptions", "data_source")
            if not getattr(self, key)
        ]
        if self.temporal_order == "unresolved":
            fields.append("temporal_order")
        return fields


class CausalResult(Model):
    check: CausalCheck
    status: Literal["open", "temporal_conflict", "not_identified", "estimated"]
    missing: list[str] = Field(default_factory=list)
    estimand: str | None = None
    adjustment: list[str] = Field(default_factory=list)
    estimate: float | None = None

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if (self.check.temporal_order == "reversed") != (self.status == "temporal_conflict"):
            raise ValueError("a reversed intervention requires a temporal_conflict result")
        if self.status in {"estimated", "not_identified"} and (
            self.check.missing or self.missing
        ):
            raise ValueError(
                "an incomplete causal design cannot report an identification result"
            )
        if (self.estimate is not None) != (self.status == "estimated"):
            raise ValueError("only an estimated result may contain a finite estimate")
        return self


class CausalReview(Scoped):
    """A recorded, dated specialist check and a judgment about its bearing on this step."""

    result: CausalResult
    decision: Literal["supports", "opposes", "unresolved", "override"] = "unresolved"
    expected: Literal["increase", "decrease", "either"] = "either"
    reason: Text
    evaluator: Text
    reviewed_on: Day
    findings: list[Id] = Field(default_factory=list)

    @property
    def agrees(self) -> bool:
        effect = self.result.estimate
        if effect is None or effect == 0:
            return False
        return self.expected == "either" or (effect > 0) == (self.expected == "increase")

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        if self.decision == "supports" and not self.agrees:
            raise ValueError(
                "causal result does not support this direction. Resolve it explicitly"
            )
        if len(self.findings) != len(set(self.findings)):
            raise ValueError("duplicate causal finding reference")
        return self


class ReviewBinding(Model):
    """An explicit review snapshot. Never synthesized while loading old inputs."""

    version: Literal[1] = 1
    dependencies: dict[str, dict[str, str]]
    reviewed_on: Day | None = None


class Grant(Scoped):
    """Optional provenance of a provisional choice recorded in a review."""

    reason: Text
    reviewed_on: Day | None = None
    evaluator: Text | None = None


class Review(Model):
    """Inputs from the verifier, never inferred from an author's assertion alone."""

    evidence: list[Evidence] = Field(default_factory=list)
    assessments: ById[Assessment] = Field(default_factory=dict)
    checks: ById[FormalCheck] = Field(default_factory=dict)
    causal_checks: ById[CausalReview] | None = None
    objection_reviews: ById[ObjectionReview] | None = None
    assumptions: list[Id] = Field(default_factory=list)
    grant_details: ById[Grant] = Field(default_factory=dict)
    challenges: ById[Challenge] = Field(default_factory=dict)
    policy: Text = "conservative-v1"
    binding: ReviewBinding | None = None

    def check_receipt_date(self, reviewed_on: Day | None) -> None:
        """Do not issue a dated snapshot before the decisions it records."""
        if not reviewed_on:
            return
        rows: list[
            Evidence
            | Assessment
            | FormalCheck
            | CausalReview
            | ObjectionReview
            | Challenge
            | Grant
        ] = [
            *self.evidence,
            *self.assessments.values(),
            *self.checks.values(),
            *(self.causal_checks or {}).values(),
            *(self.objection_reviews or {}).values(),
            *self.challenges.values(),
            *self.grant_details.values(),
        ]
        dates = [item.reviewed_on for item in rows if item.reviewed_on]
        dates.extend(
            row.reviewed_on
            for check in self.checks.values()
            for row in check.domain_reviews or []
        )
        dates.extend(date for finding in self.evidence if (date := finding.evidence_date))
        if dates and max(dates) > reviewed_on:
            raise ValueError(f"receipt predates evidence or a decision dated {max(dates)}")

    def check_references(self, argument: Argument) -> None:
        for key in self.assumptions:
            if key not in argument.steps and key not in argument.claims:
                raise ValueError(f"unknown assumption {key!r}")
        if set(self.grant_details) - set(self.assumptions):
            raise ValueError("grant_details must refer to existing assumptions")
        ids = [e.id for e in self.evidence if e.id is not None]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate evidence ID")
        for challenge in self.challenges.values():
            if challenge.finding not in ids:
                raise ValueError(f"challenge references unknown evidence {challenge.finding!r}")
        for item in self.evidence:
            if item.claim not in argument.claims:
                raise ValueError(f"evidence references unknown claim {item.claim!r}")
        for oid in self.objection_reviews or {}:
            if oid not in argument.objections:
                raise ValueError(f"review references unknown objection {oid!r}")
        for sid in [*self.assessments, *self.checks, *(self.causal_checks or {})]:
            if sid not in argument.steps:
                raise ValueError(f"review references unknown step {sid!r}")
        for sid, causal in (self.causal_checks or {}).items():
            missing = set(causal.findings) - set(ids)
            if missing:
                raise ValueError(
                    f"causal check {sid} references unknown evidence {sorted(missing)}"
                )
            for finding in self.evidence:
                if not finding.id or finding.id not in causal.findings:
                    continue
                if any(
                    when and when > causal.reviewed_on
                    for when in (finding.reviewed_on, finding.evidence_date)
                ):
                    raise ValueError(f"causal check {sid} predates its finding {finding.id}")
        for sid, assessment in self.assessments.items():
            grounds = assessment.warrant_basis or []
            if len(set(grounds)) != len(grounds) or set(grounds) - set(
                argument.steps[sid].inputs
            ):
                raise ValueError(
                    f"warrant basis for {sid} must name distinct inputs of this step"
                )
            seen: set[str] = set()
            for scope in assessment.scope_reviews or []:
                if scope.field in seen:
                    raise ValueError(f"duplicate scope review for {sid} {scope.field}")
                seen.add(scope.field)
                if set(scope.basis) - set(argument.steps[sid].inputs):
                    raise ValueError(f"scope review {sid} needs an input of this step as basis")
        for sid, check in self.checks.items():
            step = argument.steps[sid]
            if step.force != "necessary":
                raise ValueError(f"formal check {sid} requires a necessary step")
            if set(check.premises) != set(step.inputs):
                raise ValueError(
                    f"check {sid} must translate exactly these inputs: {step.inputs}"
                )
            for binding in check.bindings.values():
                if binding.claim not in [*step.inputs, step.conclusion]:
                    raise ValueError(f"check {sid} binds a claim outside this step")
