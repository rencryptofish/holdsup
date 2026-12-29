"""Presentation functions, independent of the solver and the command line."""

import json
import re
import textwrap

from .inspection import Inspection
from .report import Report


def _list(items: list[str]) -> str:
    return ", ".join(items) or "none"


def _safe_text(text: str) -> str:
    # Keep line breaks and tabs, escape terminal control characters in model output.
    return re.sub(
        r"[\x00-\x08\x0b-\x1f\x7f-\x9f]",
        lambda match: f"\\x{ord(match[0]):02x}",
        text,
    )


def _coverage_prompts(report: Report) -> list[str]:
    sources = report.audit.sources
    if not sources:
        return []
    prompts = []
    for segment in sources.coverage.unresolved[:3]:
        cue = ", ".join(segment.cues) or "unmapped passage"
        location = f"{segment.document}[{segment.start}:{segment.end}]"
        words = textwrap.shorten(segment.text, width=110) if segment.text else ""
        prompts.append(f"  Review {location} · {cue}  {words}".rstrip())
    return prompts


def render_inspection(result: Inspection) -> str:
    """Summarize three separate findings. The JSON form retains every witness."""
    faithful, sound, robust = result.faithfulness, result.soundness, result.robustness
    report = result.report
    lines = [
        report.claims[report.thesis].proposition,
        f"Review  {report.context.review_status} · {report.audit.options.view}",
        "",
        f"Faithfulness  {faithful.status}",
        f"  Stated claims  {len(faithful.located_claims)} uniquely located · {len(faithful.checked_claims)} interpretations checked",
        f"  Stated warrants checked  {len(faithful.checked_warrants)}",
        f"  Reconstructed claims  {len(faithful.reconstructed_claims)}",
        f"  Passages  {faithful.mapped_passages} mapped, {faithful.omitted_passages} deliberately omitted, {faithful.unresolved_passages} unresolved",
    ]
    if faithful.blocked_claims:
        lines.append(f"  Readings needing review  {_list(faithful.blocked_claims)}")
    if faithful.blocked_warrants:
        lines.append(f"  Warrants needing source review  {_list(faithful.blocked_warrants)}")
    if faithful.archived_documents:
        lines.append(f"  Archived receipts  {_list(faithful.archived_documents)}")
    if not faithful.coverage_complete:
        lines.append("  Full passage coverage has not been established.")
        lines.extend(_coverage_prompts(report))
    if faithful.stale_coverage:
        lines.append(f"  Stale passage inventories  {_list(faithful.stale_coverage)}")
    lines.extend(
        [
            "",
            f"Soundness under this review  {sound.verdict}",
            f"  Under all strict requirements  {sound.strict_verdict}",
            f"  Surviving steps  {_list(sound.supporting_steps)}",
            f"  Evidence locations  {len(sound.located_findings) - len(sound.transcribed_findings)} in text · {len(sound.transcribed_findings)} in transcriptions",
            f"  Evidence links  {len(sound.verified_findings)} checked · {len(sound.unverified_findings)} unresolved",
            f"  Pending objections  {_list(sound.unreviewed_objections)}",
        ]
    )
    if sound.assumed:
        lines.append(f"  Assumptions  {_list(sound.assumed)}")
    if sound.strict_withheld_grants:
        lines.append(
            f"  Strict review withholds these assumptions  {_list(sound.strict_withheld_grants)}"
        )
    if sound.strict_withheld_steps:
        lines.append(
            f"  Steps withheld under strict review  {_list(sorted(sound.strict_withheld_steps))}"
        )
    if sound.stale:
        lines.append(f"  Stale items  {_list(sound.stale)}")
    if sound.incomplete_checks:
        lines.append(f"  Incomplete checks  {_list(sound.incomplete_checks)}")
    for key, issues in sound.unresolved_inferences.items():
        lines.append(f"  {key}  {_list([item.replace('_', ' ') for item in issues])}")
    completions, attacks = robust.completions, robust.objections
    lines.extend(["", "Robustness"])
    if completions.candidates:
        lines.append(
            f"  Acceptance across {len(completions.candidates)} modeled switches  {completions.coverage}"
        )
    else:
        lines.append("  No additional assumptions were varied.")
    if completions.mandatory and (completions.mandatory.on or completions.mandatory.off):
        lines.append(f"  Required on  {_list(completions.mandatory.on)}")
        lines.append(f"  Required off  {_list(completions.mandatory.off)}")
    if completions.minimal and completions.minimal[0].on:
        lines.extend(
            f"  Minimal additional grants  {_list(row.on)}" for row in completions.minimal
        )
    if attacks.candidates:
        lines.append(f"  Acceptance across pending objection rulings  {attacks.coverage}")
        for label, witness in attacks.witnesses.items():
            lines.append(
                f"    {label}  Admit {_list(witness.admitted)} · withhold {_list(witness.withheld)}"
            )
    if robust.withdrawals:
        for group in robust.withdrawals.minimal or []:
            lines.append(f"  Minimal withdrawal  {_list(group.on)}")
    if robust.readings:
        lines.append(f"  Across readings  {robust.readings.stability.replace('_', ' ')}")
    else:
        lines.append("  No alternate reading supplied.")
    if not robust.complete:
        lines.append("  Some searches were incomplete. See the JSON result for limits.")
    lines.append("These results describe support under the supplied evidence and judgments.")
    return _safe_text("\n".join(lines))


def render_text(report: Report) -> str:
    thesis = report.claims[report.thesis]
    lines = [
        f"{report.verdict.upper()}  {thesis.proposition}",
        f"Surviving steps  {_list(thesis.supporting_steps)}",
    ]
    trail = report.audit
    if report.context.incomplete_checks:
        lines.append(
            "Provisional result. Incomplete formal checks  "
            + _list(report.context.incomplete_checks)
        )
    lines.append(
        f"Review  {trail.revisions.status} · {trail.options.view} · {trail.options.policy.mode}"
    )
    if trail.revisions.status == "unbound":
        lines.append("This review has no saved revisions. Earlier edits cannot be detected.")
    if trail.options.strict:
        lines.append("Strict source and inference review is enabled.")
    elif trail.options.require:
        lines.append(f"Required checks  {_list(list(trail.options.require))}")
    if trail.sources:
        lines.append(
            f"Sources  {trail.sources.status} · {len(trail.sources.coverage.unresolved)} unresolved passages "
            f"· {len(trail.sources.blocked_findings)} unverified evidence links"
        )
        lines.extend(_coverage_prompts(report))
    for record, changes in trail.revisions.stale.items():
        lines.append(f"  Stale  {record}  changed {_list(changes)}")
    if trail.options.as_of:
        lines.append(f"Evidence cutoff  {trail.options.as_of}")
        if trail.undated:
            lines.append(f"  Undated inputs ({trail.options.undated})  {_list(trail.undated)}")
    for name, why in trail.excluded.items():
        if name not in trail.revisions.stale:
            lines.append(f"  Excluded  {name}  {why}")
    for cid, explanation in trail.policy_decisions.items():
        lines.append(f"  Evidence policy for {cid}  {explanation}")
    if report.withdrawn:
        lines.append(f"Withdrawn  {_list(report.withdrawn)}")
    if thesis.label == "in" and thesis.direct_basis == "evidence":
        lines.append(
            "Direct evidence also supports the thesis."
            if thesis.supporting_steps
            else "Direct evidence supports the thesis."
        )
    if report.assumptions:
        lines.append(f"Assumed  {_list(report.assumptions)}")
        lines.append(f"Thesis without assumptions  {report.without_assumptions}")
    if report.verdict == "unsupported":
        lines.append(
            "No reason currently establishes this conclusion. Its opposite remains open."
        )

    if report.sensitivity:
        impact = report.sensitivity
        lines.extend(["", "What would change the outcome?"])
        lines.append(f"  Candidates ({impact.candidate_policy})  {_list(impact.candidates)}")
        for key, kind in impact.candidate_kinds.items():
            if kind == "intermediate":
                lines.append(f"  Granting {key} supplies the intermediate claim directly.")
        if impact.minimal_assumptions == [[]]:
            lines.append("  No additional assumptions needed.")
        elif impact.minimal_assumptions == [] and not impact.candidates:
            lines.append("  No additional assumptions were available to test.")
        elif impact.minimal_assumptions == []:
            lines.append("  No combination of the candidate assumptions suffices.")
        elif impact.minimal_assumptions:
            lines.append("  Minimal additional assumptions, each line an alternative")
            for group in impact.minimal_assumptions:
                lines.append("    " + " + ".join(group))
        if impact.pivotal_withdrawals:
            for key, label in impact.pivotal_withdrawals.items():
                lines.append(f"  Withdrawing {key} alone changes the thesis label to {label}.")
        elif impact.pivotal_withdrawals == {}:
            lines.append("  No single withdrawal changes whether the thesis is accepted.")
        lines.extend(f"  {skip}" for skip in impact.skipped)

    if report.next_questions:
        lines.extend(["", "Questions to check"])
        for q in report.next_questions:
            lines.append(f"  {q.target}  {q.text}")

    lines.extend(["", "Claims"])
    for key, claim in report.claims.items():
        attribution = f"{claim.speaker} — " if claim.speaker else ""
        origin = ", reconstructed" if claim.origin == "reconstructed" else ""
        lines.append(f"  {key} [{claim.status}{origin}]  {attribution}{claim.proposition}")
        for issue in trail.grounding[key].issues:
            lines.append(f"    Grounding {issue.severity}  {issue.reason}")
        if claim.evidence:
            for item in claim.evidence:
                lines.append(f"    {item.stance}  {item.source}")
        if claim.direct_basis == "assumption":
            lines.append("    Assumed directly")
        if claim.supporting_steps:
            lines.append(f"    Supported via {_list(claim.supporting_steps)}")
        if claim.active_objections:
            lines.append(f"    Challenged by {_list(claim.active_objections)}")

    if report.steps:
        lines.extend(["", "Inferences"])
    for key, step in report.steps.items():
        path = " + ".join(step.premises) + " -> " + step.conclusion
        lines.append(f"  {key} [{step.status}]  {path}")
        lines.append(f"    {step.scheme} / {step.force} / {step.local}")
        if step.backing:
            lines.append(f"    Required backing  {_list(step.backing)}")
        if step.warrant:
            lines.append(f"    Warrant ({step.warrant_origin})  {step.warrant}")
        if step.inference.warrant_conditions:
            lines.append(f"    Warrant conditions  {_list(step.inference.warrant_conditions)}")
            lines.append(f"    Named grounds  {_list(step.inference.warrant_basis)}")
        if step.inference.causal_status != "not_applicable":
            lines.append(f"    Causal review  {step.inference.causal_status}")
            causal = step.inference.causal
            if causal:
                lines.append(
                    f"    {causal.result.status}  {causal.evaluator} on {causal.reviewed_on}  {causal.reason}"
                )
        for scope in step.inference.scope:
            reason = scope.review.reason if scope.review else "unreviewed"
            lines.append(f"    {scope.field}  {scope.before} -> {scope.after}  {reason}")
        if step.assessment:
            lines.append(f"    Review  {step.assessment.reason}")
            if step.assessment.failed:
                lines.append(f"    Failed  {_list(step.assessment.failed)}")
        if step.logic:
            lines.append(
                f"    {step.logic.status} / {step.logic.feasibility}  {step.logic.reason}"
            )
            if step.logic.domain_only:
                lines.append("    The domain settles this without the premises.")
            if step.logic.witness:
                values = [f"{k}={v}" for k, v in step.logic.witness.items()]
                lines.append(f"    With the conclusion  {_list(values)}")
            if step.logic.counterexample:
                assignments = [f"{k}={v}" for k, v in step.logic.counterexample.items()]
                lines.append(f"    Possible values  {_list(assignments)}")
            if step.logic.core:
                lines.append(f"    Solver core  {_list(step.logic.core)}")
            domain = step.logic.domain_audit
            if domain:
                lines.append(f"    Background assumptions  {domain.status}")
                for withdrawal in domain.withdrawals:
                    values = [f"{k}={v}" for k, v in withdrawal.counterexample.items()]
                    lines.append(
                        f"    Removing {_list(withdrawal.formulas)} allows {_list(values)}"
                    )
        elif step.force == "necessary":
            lines.append("    Missing formal translation")
        if step.missing_inputs:
            lines.append(f"    Missing inputs  {_list(step.missing_inputs)}")
        if step.active_objections:
            lines.append(f"    Challenged by {_list(step.active_objections)}")

    if report.objections:
        lines.extend(["", "Objections"])
    for key, obj in report.objections.items():
        lines.append(f"  {key} [{obj.status}]  {obj.by} -> {obj.target} ({obj.kind})")
        lines.append(f"    {obj.decision.status}  {obj.decision.reason}")
        if obj.reason:
            lines.append(f"    {obj.reason}")
        if obj.via:
            lines.append(f"    Requires inference  {obj.via}")

    if report.warnings:
        lines.extend(["", "Notes", *(f"  {w}" for w in report.warnings)])
    return _safe_text("\n".join(lines))


def render_dot(report: Report) -> str:
    """Graphviz source with separate vertices for inference applications."""

    def quote(value: str) -> str:
        return json.dumps(value, ensure_ascii=False)

    lines = [
        "digraph argument {",
        "  rankdir=LR;",
        f'  label="Review {report.context.review_status}";',
    ]
    for key, claim in report.claims.items():
        label = f"{key} [{claim.status}]\n" + textwrap.fill(claim.proposition, 40)
        pen = 3 if key == report.thesis else 1
        lines.append(f"  {quote(key)} [shape=box, penwidth={pen}, label={quote(label)}];")
    for key, step in report.steps.items():
        label = f"{key} [{step.status}]\n{step.scheme}"
        lines.append(f"  {quote(key)} [shape=ellipse, label={quote(label)}];")
        for cid in step.inputs:
            style = ' [style=dotted, label="backing"]' if cid in step.backing else ""
            lines.append(f"  {quote(cid)} -> {quote(key)}{style};")
        style = "solid" if step.label == "in" else "dashed"
        lines.append(f"  {quote(key)} -> {quote(step.conclusion)} [style={style}];")
    for key, obj in report.objections.items():
        label = f"{key} {obj.kind} ({obj.status}) · {obj.decision.status}"
        style = "solid" if obj.status == "active" else "dashed"
        lines.append(
            f"  {quote(obj.by)} -> {quote(obj.target)} "
            f"[color=firebrick, arrowhead=tee, style={style}, label={quote(label)}];"
        )
    return "\n".join([*lines, "}"])
