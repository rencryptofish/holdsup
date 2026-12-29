"""Adjudicated extraction fixtures, separate from reasoning over verified claims."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from .analysis import Analyzer
from .grounding import Grounding, GroundingIssue, check_grounding, check_warrants
from .identity import MeaningComparison, compare_claims
from .models import Argument, ById, Claim, Day, Id, Model, Source, Step, Text
from .provenance import _digest

Genre = Literal["article", "essay", "debate"]
Split = Literal["development", "held_out"]


class Intervention(Model):
    """Two sets of directly granted claim IDs. All defeasible inferences are open for replay."""

    before: list[Id]
    after: list[Id]


class Passage(Model):
    source_id: Id
    topic: Id
    genre: Genre
    split: Split
    source: Source
    adjudication: Text
    readings: ById[Argument] = Field(min_length=1)
    interventions: list[Intervention] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid(self) -> Self:
        if not self.source.published_on:
            raise ValueError("preserve the passage date for a temporal split")
        for reading in self.readings.values():
            Argument.from_extraction(reading.model_dump(), source=self.source)
            if self.interventions and any(
                s.force == "necessary" for s in reading.steps.values()
            ):
                raise ValueError("structure probes use defeasible inferences only")
            for probe in self.interventions:
                if set([*probe.before, *probe.after]) - (
                    reading.claims.keys() - {reading.thesis}
                ):
                    raise ValueError("probe grants require non-thesis reference claims")
        return self


class ExtractionSet(Model):
    cases: ById[Passage] = Field(min_length=2)

    @model_validator(mode="after")
    def splits(self) -> Self:
        dev = [p for p in self.cases.values() if p.split == "development"]
        held = [p for p in self.cases.values() if p.split == "held_out"]
        if not dev or not held:
            raise ValueError("supply development and held-out cases")
        for attr in ("topic", "source_id"):
            if {getattr(p, attr) for p in dev} & {getattr(p, attr) for p in held}:
                raise ValueError(f"{attr} leakage between splits")
        if max(p.source.published_on or "" for p in dev) >= min(
            p.source.published_on or "" for p in held
        ):
            raise ValueError("held-out dates must follow development dates")
        return self


Target = Literal["claim", "warrant"]
Status = Literal["equivalent", "different", "unassessed"]
Category = Literal["structure", "meaning", "coverage", "downstream"]


class ExtractionDecision(Model):
    """Resolve an otherwise unassessed wording against one reference reading."""

    passage: Id
    reading: Id
    target: Target
    item: Id
    revision: Text
    equivalent: bool
    reviewer: Text
    reason: Text
    reviewed_on: Day | None = None


class ExtractionQuery(Model):
    dataset: ExtractionSet
    predictions: ById[Argument]
    split: Split = "held_out"
    decisions: list[ExtractionDecision] = Field(default_factory=list)


class ExtractionError(Model):
    kind: str
    item: str
    detail: str
    category: Category


class MeaningScore(Model):
    status: Status
    revision: str
    comparison: MeaningComparison
    decision: ExtractionDecision | None = None
    issues: list[GroundingIssue] = Field(default_factory=list)


class ReadingScore(Model):
    passage: str
    reading: str
    errors: list[ExtractionError]
    changed: list[dict[str, list[str]]]
    structure_exact: bool
    coverage_exact: bool
    meaning_status: Status
    claims: dict[str, MeaningScore]
    warrants: dict[str, MeaningScore]


class ExtractionResult(Model):
    split: Split
    exact: int
    structure_exact: int
    coverage_exact: int
    meaning_exact: int
    meaning_different: int
    meaning_unassessed: int
    total: int
    missing: list[str]
    error_counts: dict[str, int]
    closest: dict[str, ReadingScore]
    per_reading: dict[str, dict[str, ReadingScore]]


def _align(reference: dict[str, Grounding], actual: dict[str, Grounding]) -> dict[str, str]:
    """Prefer unique occurrences, then stable IDs. A quote may be repeated."""
    ref = {k: (g.start, g.end) for k, g in reference.items() if g.location == "unique"}
    seen = {k: (g.start, g.end) for k, g in actual.items() if g.location == "unique"}
    ref_counts, seen_counts = Counter(ref.values()), Counter(seen.values())
    by_span = {span: k for k, span in ref.items()}
    alignment = {
        k: by_span[span]
        for k, span in seen.items()
        if ref_counts[span] == seen_counts[span] == 1
    }
    used = set(alignment.values())
    for cid in actual:
        if cid not in alignment:
            alignment[cid] = cid if cid in reference and cid not in used else f"extra:{cid}"
    return alignment


def _structure(arg: Argument, keys: dict[str, str]) -> dict[str, str]:
    steps = {}
    for sid, step in arg.steps.items():
        premises = ",".join(sorted(keys[p] for p in step.premises))
        backing = ",".join(sorted(keys[p] for p in step.backing))
        scheme = step.scheme.upper().replace("-", "_").replace(" ", "_")
        steps[sid] = f"{premises}|{backing}->{keys[step.conclusion]}:{step.force}:{scheme}"
    return steps


def _match_reconstructions(
    reference: Argument, actual: Argument, mapping: dict[str, str]
) -> None:
    """Pair unquoted claims without making the model guess hidden reference IDs.

    A unique position only proposes a pair. The normal meaning comparison
    still has to establish equivalence or leave the question unassessed.
    """
    unmatched = {
        k
        for k, c in reference.claims.items()
        if c.origin == "reconstructed" and k not in mapping.values()
    }
    extras = {
        k
        for k, c in actual.claims.items()
        if c.origin == "reconstructed" and mapping[k].startswith("extra:")
    }
    if not unmatched or not extras:
        return

    def index(arg: Argument, keys: set[str]) -> dict[str, list[str]]:
        grouped: dict[str, list[str]] = {}
        for key in keys:
            normalized = " ".join(arg.claims[key].proposition.casefold().split())
            grouped.setdefault(normalized, []).append(key)
        return grouped

    wanted, seen = index(reference, unmatched), index(actual, extras)
    for text in wanted.keys() & seen.keys():
        if len(wanted[text]) == len(seen[text]) == 1:
            old, new = wanted[text][0], seen[text][0]
            mapping[new] = old
            unmatched.remove(old)
            extras.remove(new)
    if len(unmatched) == len(extras) == 1:
        mapping[extras.pop()] = unmatched.pop()


def _attacks(arg: Argument, keys: dict[str, str], steps: dict[str, str]) -> Counter[str]:
    attacks: Counter[str] = Counter()
    for obj in arg.objections.values():
        dest = steps[obj.target] if obj.kind == "undercut" else keys[obj.target]
        via = steps[obj.via] if obj.via else ""
        attacks[f"{keys[obj.by]}:{obj.kind}:{dest}:{via}"] += 1
    return attacks


def _align_steps(
    original: Argument, actual: Argument, ref: dict[str, str], seen: dict[str, str]
) -> dict[str, str]:
    """Compare warrants on the same inference even after step IDs change."""
    remaining = set(seen)
    pairs = {}
    for sid, shape in ref.items():
        candidates = [k for k in remaining if seen[k] == shape]
        if candidates:
            found = min(
                candidates,
                key=lambda k: (
                    original.steps[sid].warrant != actual.steps[k].warrant,
                    k != sid,
                    k,
                ),
            )
            pairs[sid] = found
            remaining.remove(found)
    for sid in ref:
        if sid not in pairs and sid in remaining:
            pairs[sid] = sid
    return pairs


def _changed(arg: Argument, ids: dict[str, str], test: Intervention) -> list[str]:
    # Structural probes must not accidentally measure a withheld claim after a
    # fidelity conflict. Retain the graph, including the force of each step.
    graph = Argument(
        thesis=arg.thesis,
        claims={k: Claim(proposition=k) for k in arg.claims},
        steps={
            k: Step(
                premises=s.premises, backing=s.backing, conclusion=s.conclusion, force=s.force
            )
            for k, s in arg.steps.items()
        },
        objections=arg.objections,
    )
    steps = [k for k, s in graph.steps.items() if s.force == "defeasible"]
    engine = Analyzer(graph, {"assumptions": steps})

    def accepted(grants: list[str]) -> set[str]:
        enabled = [k for k in graph.claims if ids[k] in grants and k in engine._eligible]
        report = engine.evaluate(assume=enabled, explore=False)
        return {ids[k] for k, c in report.claims.items() if c.label == "in"}

    before, after = accepted(test.before), accepted(test.after)
    inputs = set(test.before) ^ set(test.after)
    return sorted(
        [
            *(f"+{k}" for k in after - before - inputs),
            *(f"-{k}" for k in before - after - inputs),
        ]
    )


def _warrant(step: Step | None) -> Claim | None:
    if not step or step.warrant is None:
        return None
    return Claim(
        proposition=step.warrant,
        qualifier=step.qualifier,
        origin=step.warrant_origin,
        quote=step.warrant_quote,
        selector=step.warrant_selector,
    )


def _category(field: str) -> str:
    if field in {
        "quantifier",
        "period",
        "population",
        "denominator",
        "scenario",
        "deadline",
        "event_on",
    }:
        return "scope"
    return field


_Decisions = dict[tuple[str, str, Target, str], ExtractionDecision]


@dataclass(frozen=True)
class _ReadingMatch:
    """Candidate IDs in the reference vocabulary, including unmatched nodes."""

    score: ReadingScore
    claims: dict[str, str]
    steps: dict[str, str]


def _measure(
    name: str,
    label: str,
    original: Argument,
    actual: Argument,
    probes: list[Intervention],
    decisions: _Decisions,
) -> _ReadingMatch:
    ref_claims, seen_claims = check_grounding(original), check_grounding(actual)
    ref_warrants, seen_warrants = check_warrants(original), check_warrants(actual)
    mapping = _align(ref_claims, seen_claims)
    _match_reconstructions(original, actual, mapping)
    by_ref = {v: k for k, v in mapping.items()}
    errors: list[ExtractionError] = []
    claims: dict[str, MeaningScore] = {}
    warrants: dict[str, MeaningScore] = {}
    base = _digest([name, label, original, actual])

    def issue(kind: str, item: str, detail: str, category: Category = "structure") -> None:
        errors.append(ExtractionError(kind=kind, item=item, detail=detail, category=category))

    def assess(
        target: Target,
        item: str,
        gold: Claim | None,
        guess: Claim | None,
        ref: Grounding | None,
        observed: Grounding | None,
    ) -> MeaningScore:
        revision = _digest([base, target, item])
        judgment = decisions.pop((name, label, target, item), None)
        if judgment and judgment.revision != revision:
            raise ValueError(f"stale extraction decision for {name}/{label}/{target}/{item}")
        if gold is None or guess is None or ref is None or observed is None:
            if judgment:
                raise ValueError("an extraction decision requires both readings")
            detail = "One reading has no corresponding " + target + "."
            if target == "warrant":
                issue("warrant", item, detail, "meaning")
            issue("anchor", item, detail, "coverage")
            return MeaningScore(
                status="unassessed",
                revision=revision,
                comparison=MeaningComparison(
                    relation="unassessed", method="missing", reason=detail
                ),
            )
        same_span = (
            ref.location == observed.location != "ambiguous"
            and (ref.start, ref.end) == (observed.start, observed.end)
            and gold.origin == guess.origin
        )
        if not same_span:
            issue(
                "anchor",
                item,
                "Origin or quoted occurrence changed or is ambiguous.",
                "coverage",
            )
        speaker_changed = (
            gold.speaker != guess.speaker or ref.source_speaker != observed.source_speaker
        )
        if speaker_changed:
            issue("attribution", item, "Different or missing speaker.", "coverage")
        comparison = compare_claims(gold, guess, same_context=same_span)
        status: Status = "different"
        if comparison.relation == "unassessed":
            status = "unassessed"
        elif comparison.relation == "equivalent":
            status = "equivalent"
        changed = set(comparison.differences) - {"unresolved"}
        if changed and status != "equivalent":
            for field in sorted(changed):
                issue(_category(field), item, f"Different or missing {field}.", "meaning")
            status = "different"
        if observed.blocked or speaker_changed:
            status = "different"
        elif observed.location == "ambiguous" or ref.location == "ambiguous":
            status = "unassessed"
        for finding in observed.issues:
            if finding.severity == "conflict" and not any(
                e.kind == _category(finding.field) and e.item == item for e in errors
            ):
                issue(_category(finding.field), item, finding.reason, "meaning")
        if judgment:
            if status != "unassessed" or not same_span:
                raise ValueError(
                    "only unassessed wording at a matching anchor can be adjudicated"
                )
            status = "equivalent" if judgment.equivalent else "different"
        if status == "unassessed":
            issue("meaning_unassessed", item, comparison.reason, "meaning")
        elif status == "different" and (
            target == "warrant"
            or not any(e.category == "meaning" and e.item == item for e in errors)
        ):
            issue(
                "warrant" if target == "warrant" else "proposition",
                item,
                judgment.reason
                if judgment
                else ("The speaker changed." if speaker_changed else comparison.reason),
                "meaning",
            )
        return MeaningScore(
            status=status,
            revision=revision,
            comparison=comparison,
            decision=judgment,
            issues=observed.issues,
        )

    if mapping[actual.thesis] != original.thesis:
        issue("thesis", original.thesis, "The main claim changed.")
    for cid, gold in original.claims.items():
        found = by_ref.get(cid)
        if found is None:
            issue("missing_claim", cid, "Expected claim is absent.")
        claims[cid] = assess(
            "claim",
            cid,
            gold,
            actual.claims.get(found or ""),
            ref_claims[cid],
            seen_claims.get(found or ""),
        )
    for key, match in mapping.items():
        if match.startswith("extra:"):
            issue("extra_claim", key, "No corresponding reference claim.")
            claims[match] = assess(
                "claim", match, None, actual.claims[key], None, seen_claims[key]
            )

    reference_ids = {k: k for k in original.claims}
    expected_steps = _structure(original, reference_ids)
    actual_steps = _structure(actual, mapping)
    aligned = _align_steps(original, actual, expected_steps, actual_steps)
    # Undercuts of parallel inferences can differ only in their warrants.
    # Compare the matched inference IDs, including the optional via route.
    step_ids = {v: k for k, v in aligned.items() if expected_steps[k] == actual_steps[v]}
    objections = _attacks(original, reference_ids, {k: k for k in original.steps})
    attacks = _attacks(
        actual, mapping, {k: step_ids.get(k, f"extra:{k}") for k in actual.steps}
    )
    target, observed = Counter(expected_steps.values()), Counter(actual_steps.values())
    for item in sorted((target - observed).elements()):
        issue("grouping", item, "Missing or altered jointly required inputs.")
    for item in sorted((observed - target).elements()):
        issue("extra_step", item, "Unsupported inference or alternative grouping.")
    for item in sorted((objections - attacks).elements()):
        issue("missed_objection", item, "Missing or misdirected challenge.")
    for item in sorted((attacks - objections).elements()):
        issue("extra_objection", item, "Unexpected attack.")

    for sid, step in original.steps.items():
        other = aligned.get(sid, "")
        if sid in ref_warrants or other in seen_warrants:
            warrants[sid] = assess(
                "warrant",
                sid,
                _warrant(step),
                _warrant(actual.steps.get(other)),
                ref_warrants.get(sid),
                seen_warrants.get(other),
            )
    for sid in sorted(seen_warrants.keys() - set(aligned.values())):
        key = f"extra:{sid}"
        warrants[key] = assess(
            "warrant", key, None, _warrant(actual.steps[sid]), None, seen_warrants[sid]
        )

    results = []
    for i, probe in enumerate(probes):
        wanted = _changed(original, reference_ids, probe)
        seen = _changed(actual, mapping, probe)
        results.append({"reference": wanted, "observed": seen})
        if seen != wanted:
            issue(
                "downstream", str(i), "Different downstream acceptance changes.", "downstream"
            )
    statuses = {s.status for s in [*claims.values(), *warrants.values()]}
    score = ReadingScore(
        passage=name,
        reading=label,
        errors=errors,
        changed=results,
        structure_exact=not any(e.category in {"structure", "downstream"} for e in errors),
        coverage_exact=not any(e.category == "coverage" for e in errors),
        meaning_status="different"
        if "different" in statuses
        else ("unassessed" if "unassessed" in statuses else "equivalent"),
        claims=claims,
        warrants=warrants,
    )
    return _ReadingMatch(
        score, mapping, {k: step_ids.get(k, f"extra:{k}") for k in actual.steps}
    )


def grade_extractions(query: ExtractionQuery | dict[str, Any]) -> ExtractionResult:
    """Score each admissible reading separately. Never combine different readings."""
    spec = ExtractionQuery.model_validate(query)
    if unknown := spec.predictions.keys() - spec.dataset.cases.keys():
        raise ValueError(f"unknown passage IDs: {sorted(unknown)}")
    cases = {k: p for k, p in spec.dataset.cases.items() if p.split == spec.split}
    missing = sorted(cases.keys() - spec.predictions.keys())
    scores: dict[str, dict[str, ReadingScore]] = {}
    closest = {}
    counts: Counter[str] = Counter()
    decisions: _Decisions = {
        (d.passage, d.reading, d.target, d.item): d for d in spec.decisions
    }
    if len(decisions) != len(spec.decisions):
        raise ValueError("duplicate extraction decision")
    for name, passage in cases.items():
        if name not in spec.predictions:
            continue
        guess = Argument.from_extraction(
            spec.predictions[name].model_dump(), source=passage.source
        )
        scores[name] = {
            label: _measure(
                name,
                label,
                Argument.from_extraction(reading.model_dump(), source=passage.source),
                guess,
                passage.interventions,
                decisions,
            ).score
            for label, reading in passage.readings.items()
        }
        closest[name] = min(
            scores[name].values(), key=lambda row: (len(row.errors), row.reading)
        )
        counts.update(e.kind for e in closest[name].errors)
    if decisions:
        raise ValueError("extraction decisions must refer to evaluated items")
    return ExtractionResult(
        split=spec.split,
        total=len(cases),
        missing=missing,
        exact=sum(not r.errors for r in closest.values()),
        structure_exact=sum(r.structure_exact for r in closest.values()),
        coverage_exact=sum(r.coverage_exact for r in closest.values()),
        meaning_exact=sum(r.meaning_status == "equivalent" for r in closest.values()),
        meaning_different=sum(r.meaning_status == "different" for r in closest.values()),
        meaning_unassessed=sum(r.meaning_status == "unassessed" for r in closest.values()),
        error_counts=dict(counts),
        closest=closest,
        per_reading=scores,
    )
