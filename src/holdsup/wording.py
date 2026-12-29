"""Prepare independent wording comparisons without revealing intervention outcomes."""

from __future__ import annotations

from typing import Any

from .extraction import ExtractionDecision, Split, Target, _measure, _warrant
from .fidelity import FidelitySubmission, FidelitySuite, score_fidelity
from .models import Argument, Claim, Day, Id, Model, Source, Text
from .provenance import _digest


class WordingQuestion(Model):
    """An unresolved comparison eligible for the existing v1 review mechanism."""

    passage: Id
    reading: Id
    target: Target
    item: Id
    revision: Text
    source: Source
    left: Claim
    right: Claim

    def decision(
        self, *, equivalent: bool, reviewer: str, reviewed_on: Day, reason: str
    ) -> ExtractionDecision:
        """Bind a separate reviewer's explicit judgment to this exact comparison."""
        return ExtractionDecision(
            passage=self.passage,
            reading=self.reading,
            target=self.target,
            item=self.item,
            revision=self.revision,
            equivalent=equivalent,
            reviewer=reviewer,
            reviewed_on=reviewed_on,
            reason=reason,
        )


def wording_questions(
    suite: FidelitySuite,
    submission: FidelitySubmission | dict[str, Any],
    *,
    split: Split = "held_out",
) -> list[WordingQuestion]:
    """List reviewable pairs once, keeping scores and expected answers out of the packet.

    The order of the two claims is independent of which came from the extractor.
    Claims with incompatible anchors or known semantic differences, absent items
    and invalid submissions cannot be repaired with a wording judgment.
    """
    data = FidelitySubmission.model_validate(submission)
    if data.decisions:
        raise ValueError("predictions cannot include their own review decisions")
    if suite.scope != "passage":
        raise ValueError("wording review requires a passage suite")
    result = score_fidelity(suite, data, split=split)
    out = []
    for k, row in result.cases.items():
        if row.reading is None:
            continue
        # Only matched items go through the unassessed branch of the grader.
        # Missing items can carry the same status, but have no pair to compare.
        candidates = {e.item for e in row.reading.errors if e.kind == "meaning_unassessed"}
        candidates.difference_update(e.item for e in row.reading.errors if e.kind == "anchor")
        if not candidates:
            continue
        ref = suite.cases[k].reference
        assert ref.source is not None
        raw = data.predictions[k]
        graph = Argument.from_extraction(
            raw.model_dump() if isinstance(raw, Argument) else raw, source=ref.source
        )
        matched = _measure(k, "primary", ref, graph, [], {})
        claims = {v: key for key, v in matched.claims.items()}
        steps = {v: key for key, v in matched.steps.items()}
        for key in sorted(candidates):
            target: Target
            if key in ref.claims:
                target = "claim"
                record = row.reading.claims[key]
                pair = (ref.claims[key], graph.claims[claims[key]])
            elif key in ref.steps:
                target = "warrant"
                record = row.reading.warrants[key]
                # The grader falls back to a shared ID for an unmatched step.
                first = _warrant(ref.steps[key])
                second = _warrant(graph.steps.get(steps.get(key, key)))
                if first is None or second is None:
                    continue
                pair = (first, second)
            else:
                continue
            if record.status != "unassessed":
                continue
            left, right = sorted(pair, key=_digest)
            out.append(
                WordingQuestion(
                    passage=k,
                    reading=row.reading.reading,
                    target=target,
                    item=key,
                    revision=record.revision,
                    source=ref.source,
                    left=left,
                    right=right,
                )
            )
    return out
