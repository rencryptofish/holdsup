"""Machine-readable results. Status describes support in this graph, never truth."""

from typing import Literal

from pydantic import Field

from .chains import ChainResult
from .grounded import Label
from .inference import InferenceAudit
from .logic import LogicResult
from .models import Assessment, Claim, Evidence, FormalCheck, Model, Objection, Source, Step
from .reviewing import ObjectionDecision, QueryContext, ReviewTrail

Verdict = Literal[
    "supported",
    "conditional",
    "unsupported",
    "defeated",
    "undecided",
    "conflicting",
    "contradicted",
]
EvidenceStatus = Literal[
    "supported", "contradicted", "conflicting", "insufficient", "unverified"
]
Local = Literal["approved", "entailed", "assumed", "rejected", "open"]
StepStatus = Literal["supported", "conditional", "blocked", "defeated", "undecided", "open"]
ObjectionStatus = Literal["active", "inactive", "undecided"]


class ClaimResult(Claim):
    status: Verdict
    label: Label
    evidence_status: EvidenceStatus
    evidence: list[Evidence]
    direct_basis: Literal["evidence", "assumption", "none"]
    incoming_steps: list[str]
    supporting_steps: list[str]
    active_objections: list[str]


class StepResult(Step):
    status: StepStatus
    label: Label
    local: Local
    assessment: Assessment | None
    translation: FormalCheck | None
    logic: LogicResult | None
    inference: InferenceAudit
    chain: ChainResult | None = None
    missing_inputs: list[str]
    active_objections: list[str]
    questions: list[str]


class ObjectionResult(Objection):
    status: ObjectionStatus
    decision: ObjectionDecision


class Sensitivity(Model):
    candidates: list[str]
    candidate_policy: Literal["automatic", "explicit"] = "automatic"
    candidate_kinds: dict[str, str] = Field(default_factory=dict)
    complete: bool = True
    minimal_assumptions: list[list[str]] | None
    pivotal_withdrawals: dict[str, Label] | None
    skipped: list[str]


class Question(Model):
    target: str
    text: str


class Report(Model):
    audit: ReviewTrail
    context: QueryContext
    source: Source | None
    thesis: str
    verdict: Verdict
    without_assumptions: Label
    assumptions: list[str]
    withdrawn: list[str] = Field(default_factory=list)
    claims: dict[str, ClaimResult]
    steps: dict[str, StepResult]
    objections: dict[str, ObjectionResult]
    sensitivity: Sensitivity | None
    next_questions: list[Question]
    warnings: list[str]
