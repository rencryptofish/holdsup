"""Offline CLI adapters for hypothesis extraction, review and path evaluation."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable

from .contrast import ContrastInput, ContrastReport, compare_passages
from .contrast_benchmark import (
    ContrastBenchmark,
    ContrastPrediction,
    ContrastScore,
    ContrastStudy,
    ContrastSubmission,
    freeze_contrast_benchmark,
    predict_contrasts,
    score_contrast_benchmark,
)
from .contrast_edit import RoleEdit, RoleEditInput, RoleEditResult, edit_roles
from .contrast_form import contrast_form
from .contrast_guard import PathGuardInput, PathGuardResult, guard_paths
from .contrast_queue import ContrastQueue, ContrastQueueInput, queue_contrasts
from .contrast_reader import (
    ClaimInventory,
    ContrastExtraction,
    ContrastExtractionInput,
    ReadingProposal,
    extract_contrasts,
)
from .contrast_review import (
    ContrastBallot,
    ContrastDecision,
    ContrastPacket,
    ContrastPlan,
    ContrastReviewInput,
    contrast_plan,
    contrast_prompt,
    dispute_packet,
    resolve_contrasts,
)
from .contrast_revision import (
    ContrastPatch,
    ContrastRevision,
    ContrastRevisionInput,
    revise_contrasts,
)
from .contrast_workflow import ContrastWorkflow, ContrastWorkflowInput, review_contrasts
from .models import Argument, Model

SCHEMAS: dict[str, type[Model]] = {
    "path-guard": PathGuardInput,
    "path-guard-result": PathGuardResult,
    "contrast-patch": ContrastPatch,
    "contrast-revision": ContrastRevision,
    "contrast-revision-input": ContrastRevisionInput,
    "role-edit": RoleEdit,
    "role-edit-input": RoleEditInput,
    "role-edit-result": RoleEditResult,
    "claim-inventory": ClaimInventory,
    "reading-proposal": ReadingProposal,
    "contrast-extraction-input": ContrastExtractionInput,
    "contrast-extraction": ContrastExtraction,
    "contrast": ContrastInput,
    "contrast-report": ContrastReport,
    "contrast-plan": ContrastPlan,
    "contrast-queue-input": ContrastQueueInput,
    "contrast-queue": ContrastQueue,
    "contrast-packet": ContrastPacket,
    "contrast-ballot": ContrastBallot,
    "contrast-review": ContrastReviewInput,
    "contrast-decision": ContrastDecision,
    "contrast-workflow": ContrastWorkflowInput,
    "contrast-workflow-result": ContrastWorkflow,
    "contrast-study": ContrastStudy,
    "contrast-benchmark": ContrastBenchmark,
    "contrast-submission": ContrastSubmission,
    "contrast-prediction": ContrastPrediction,
    "contrast-score": ContrastScore,
}


def register(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    def command(name: str, description: str) -> argparse.ArgumentParser:
        parser = commands.add_parser(name, help=description, description=description)
        parser.set_defaults(contrast_command=True)
        parser.add_argument("input", help="input JSON path or - for stdin")
        return parser

    command("guard-paths", "test a reviewed path change against its baseline")
    revise = command(
        "contrast-revise", "request or replay a correction against reviewed questions"
    )
    revise.add_argument("--prompts", action="store_true", help="only the pending editor prompt")
    edit = command("edit-roles", "check a local correction to a numbered reading")
    edited = edit.add_mutually_exclusive_group()
    edited.add_argument(
        "--panel", action="store_true", help="only the two distinct graph readings"
    )
    edited.add_argument(
        "--argument", action="store_true", help="only the selected or fallback graph"
    )
    edited.add_argument("--prompts", action="store_true", help="only the pending prompts")
    read = command("extract-contrasts", "extract competing graphs over shared source claims")
    mode = read.add_mutually_exclusive_group()
    mode.add_argument("--panel", action="store_true", help="emit only a complete graph panel")
    mode.add_argument("--prompts", action="store_true", help="only the pending reader prompts")
    compare = command("contrast", "find premise changes that distinguish graph readings")
    view = compare.add_mutually_exclusive_group()
    view.add_argument("--plan", action="store_true", help="private questions and predictions")
    view.add_argument("--packet", action="store_true", help="source and blind questions only")
    view.add_argument(
        "--form", action="store_true", help="standalone HTML for a human reviewer"
    )
    view.add_argument(
        "--prompt", action="store_true", help="blind reviewer instructions and packet"
    )
    compare.add_argument("--limit", type=int, help="maximum planned questions")
    command(
        "contrast-form", "turn an existing blind packet into a standalone human review form"
    )
    dispute = command(
        "contrast-disputes", "prepare only the disputed questions for a third reader"
    )
    dispute.add_argument("first", help="first ballot JSON path")
    dispute.add_argument("second", help="second ballot JSON path")
    format_group = dispute.add_mutually_exclusive_group()
    format_group.add_argument("--form", action="store_true", help="standalone HTML review form")
    format_group.add_argument("--prompt", action="store_true", help="blind reviewer prompt")
    command("contrast-review", "resolve a private plan against separate reviewer ballots")
    command("contrast-queue", "prioritize private plans for review and audit a sample")
    adaptive = command("contrast-workflow", "request or replay adaptive rounds of blind review")
    output = adaptive.add_mutually_exclusive_group()
    output.add_argument(
        "--prompts", action="store_true", help="only the pending reviewer prompts"
    )
    output.add_argument(
        "--argument", action="store_true", help="only a uniquely selected reading"
    )
    predict = command("contrast-predict", "replay an argument against a blind packet")
    predict.add_argument("--packet", required=True, help="blind packet JSON path")
    command("contrast-freeze", "validate and freeze a reviewed contrast study")
    score = commands.add_parser("contrast-score", help="score a submission on a frozen study")
    score.set_defaults(contrast_command=True)
    score.add_argument("submission", nargs="?", help="submission JSON path or - for stdin")
    score.add_argument("--suite", required=True, help="frozen contrast benchmark JSON path")
    score.add_argument("--split", choices=["development", "held_out"], default="held_out")
    score.add_argument(
        "--export", action="store_true", help="emit passage IDs and sources only"
    )


def execute(args: argparse.Namespace, read: Callable[[str], bytes]) -> str:
    result: Model
    if args.command == "contrast-score":
        if args.export == (args.submission is not None):
            raise ValueError("supply a submission or --export")
        if args.submission == args.suite == "-":
            raise ValueError("only one input can use stdin")
        suite = ContrastBenchmark.from_json(read(args.suite))
        if args.export:
            passages = {
                k: v.model_dump(exclude_none=True)
                for k, v in suite.passages(args.split).items()
            }
            return json.dumps(passages, indent=2, ensure_ascii=False)
        submission = ContrastSubmission.from_json(read(args.submission))
        result = score_contrast_benchmark(suite, submission, split=args.split)
    elif args.command == "guard-paths":
        result = guard_paths(PathGuardInput.from_json(read(args.input)))
    elif args.command == "contrast-revise":
        revision = revise_contrasts(ContrastRevisionInput.from_json(read(args.input)))
        if args.prompts:
            return json.dumps(revision.pending, indent=2, ensure_ascii=False)
        result = revision
    elif args.command == "edit-roles":
        edit = edit_roles(RoleEditInput.from_json(read(args.input)))
        if args.prompts:
            return json.dumps(edit.pending, indent=2, ensure_ascii=False)
        result = edit.panel() if args.panel else edit.argument() if args.argument else edit
    elif args.command == "extract-contrasts":
        extraction = extract_contrasts(ContrastExtractionInput.from_json(read(args.input)))
        if args.prompts:
            return json.dumps(extraction.pending, indent=2, ensure_ascii=False)
        result = extraction.panel() if args.panel else extraction
    elif args.command == "contrast":
        panel = ContrastInput.from_json(read(args.input))
        if args.plan or args.packet or args.prompt or args.form:
            plan = contrast_plan(panel, limit=args.limit)
            if args.form:
                return contrast_form(plan.packet)
            if args.prompt:
                return contrast_prompt(plan.packet)
            result = plan.packet if args.packet else plan
        elif args.limit is not None:
            raise ValueError("--limit requires --plan, --packet, --prompt or --form")
        else:
            result = compare_passages(panel)
    elif args.command == "contrast-form":
        return contrast_form(ContrastPacket.from_json(read(args.input)))
    elif args.command == "contrast-queue":
        result = queue_contrasts(ContrastQueueInput.from_json(read(args.input)))
    elif args.command == "contrast-disputes":
        if (args.input, args.first, args.second).count("-") > 1:
            raise ValueError("only one input can use stdin")
        public = dispute_packet(
            ContrastPacket.from_json(read(args.input)),
            [ContrastBallot.from_json(read(path)) for path in (args.first, args.second)],
        )
        if args.form:
            return contrast_form(public)
        if args.prompt:
            return contrast_prompt(public)
        result = public
    elif args.command == "contrast-review":
        review = ContrastReviewInput.from_json(read(args.input))
        result = resolve_contrasts(
            review.request,
            review.plan,
            review.ballots,
            adjudicator=review.adjudicator,
            max_subsets=review.max_subsets,
        )
    elif args.command == "contrast-workflow":
        workflow = ContrastWorkflowInput.from_json(read(args.input))
        run = review_contrasts(workflow)
        if args.prompts:
            return json.dumps(run.pending, indent=2, ensure_ascii=False)
        result = run.argument(workflow.panel) if args.argument else run
    elif args.command == "contrast-predict":
        if args.input == args.packet == "-":
            raise ValueError("only one input can use stdin")
        result = predict_contrasts(
            ContrastPacket.from_json(read(args.packet)), Argument.from_json(read(args.input))
        )
    elif args.command == "contrast-freeze":
        result = freeze_contrast_benchmark(ContrastStudy.from_json(read(args.input)))
    else:
        raise ValueError("unknown contrast command")
    return result.model_dump_json(indent=2)
