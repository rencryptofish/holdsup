"""Local command line interface. All serialized input and output is UTF-8."""

import argparse
import json
import sys
from collections.abc import Sequence
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path
from typing import get_args

from pydantic import ValidationError

from . import _contrast_cli
from .analysis import Analyzer
from .comparison import ReadingQuery, Repair, Views, compare_readings, compare_views
from .consensus import RelationConsensus, RelationPanel, consensus_relations
from .contextual import suggest_contextual_literals
from .decisions import Decision, evaluate_decision
from .empirical import CausalCheck, InductiveCheck, check_causal, compare_rates
from .ensemble import EnsembleRequest, EnsembleResult, extract_ensemble
from .explanations import ExplanationQuery, ExplanationResult, compare_explanations
from .extraction import ExtractionQuery, ExtractionResult, grade_extractions
from .fidelity import (
    FidelityResult,
    FidelitySubmission,
    FidelitySuite,
    load_fidelity_suite,
    score_fidelity,
)
from .fidelity_audit import (
    Adjudications,
    FidelityAudit,
    FidelityBreakdown,
    audit_fidelity,
    fidelity_breakdown,
)
from .forecasts import ForecastRegistration, ForecastStudy, calibration_svg, score_forecasts
from .identity import IdentityQuery, IdentityResult, compare_identity
from .inspection import Inspection, InspectionQuery
from .literals import LiteralReport, suggest_literals
from .logic import LogicResult, check_entailment
from .models import Argument, FormalCheck, Model, Review
from .numeric import BoundQuery, PrecisionQuery, bounds, compare_precision
from .outline import Outline, extract_outline
from .passage_checks import CheckedInput, CheckedPassage, extract_with_checks
from .passage_patch import PassagePatch
from .passage_reader import PassageInput, PassageResult, PassageRevision, extract_passage
from .passage_review import PassagePanel, PassageReview, review_passages
from .passage_suggestions import PassageSuggestions, suggest_passage_edits
from .planning import Plan, PlanQuery, plan_checks
from .provenance import bind_review
from .reader import (
    DescriptiveReading,
    ExplicitReading,
    ReaderOptions,
    ReadingResponse,
    RelationEdit,
    RelationInput,
    RelationResult,
    StanceReading,
    extract_relations,
)
from .relations import RankedMoves, parse_relations
from .render import render_dot, render_inspection, render_text
from .report import Report
from .reviewing import Requirement, ReviewOptions
from .rule_roles import compare_rule_roles
from .scenarios import ScenarioQuery, ScenarioResult
from .selection import LinkAnswer, RelationReview
from .sentence_reader import SentencePlan, extract_sentences
from .sources import SourceAudit, SourcePack, audit_sources, bind_sources
from .uncertainty import ProbabilityQuery, ProbabilityResult, probability_bounds
from .wording import WordingQuestion, wording_questions

_SCHEMAS: dict[str, type[Model]] = {
    **_contrast_cli.SCHEMAS,
    "passage": PassageInput,
    "checked-input": CheckedInput,
    "checked-passage": CheckedPassage,
    "passage-panel": PassagePanel,
    "passage-review": PassageReview,
    "passage-result": PassageResult,
    "sentence-plan": SentencePlan,
    "outline": Outline,
    "literal-report": LiteralReport,
    "passage-suggestions": PassageSuggestions,
    "relation-panel": RelationPanel,
    "ensemble": EnsembleRequest,
    "ensemble-result": EnsembleResult,
    "relation-consensus": RelationConsensus,
    "passage-patch": PassagePatch,
    "passage-revision": PassageRevision,
    "adjudications": Adjudications,
    "wording-question": WordingQuestion,
    "fidelity-audit": FidelityAudit,
    "fidelity-breakdown": FidelityBreakdown,
    "explicit-reading": ExplicitReading,
    "descriptive-reading": DescriptiveReading,
    "stance-reading": StanceReading,
    "relations": RelationInput,
    "reader-options": ReaderOptions,
    "reading": ReadingResponse,
    "relation-edit": RelationEdit,
    "relations-result": RelationResult,
    "ranked-moves": RankedMoves,
    "relation-review": RelationReview,
    "link-answer": LinkAnswer,
    "fidelity": FidelitySuite,
    "fidelity-submission": FidelitySubmission,
    "fidelity-result": FidelityResult,
    "sources": SourcePack,
    "source-audit": SourceAudit,
    "identity": IdentityQuery,
    "identity-result": IdentityResult,
    "explanations": ExplanationQuery,
    "explanation-result": ExplanationResult,
    "inspect": InspectionQuery,
    "inspection": Inspection,
    "grade-result": ExtractionResult,
    "plan-result": Plan,
    "check-result": LogicResult,
    "registration": ForecastRegistration,
    "grade": ExtractionQuery,
    "argument": Argument,
    "review": Review,
    "report": Report,
    "options": ReviewOptions,
    "check": FormalCheck,
    "bounds": BoundQuery,
    "precision": PrecisionQuery,
    "robust": ScenarioQuery,
    "scenarios": ScenarioResult,
    "probability": ProbabilityQuery,
    "distribution": ProbabilityResult,
    "plan": PlanQuery,
    "decision": Decision,
    "forecasts": ForecastStudy,
    "causal": CausalCheck,
    "rates": InductiveCheck,
    "compare": ReadingQuery,
    "views": Views,
    "repair": Repair,
}
_STANDALONE = {
    "review-passages": "compare readings of a passage under common withdrawals",
    "identity": "check claim identity and contradictions across documents",
    "grade": "compare extractions against separate reference readings",
    "check": "test both sides of a formal claim",
    "bounds": "find constrained numerical extrema",
    "precision": "compare readings of a numeric input",
    "decision": "rank tests by expected value",
    "forecasts": "score dated forecasts against a baseline",
    "rates": "compare observed rates",
    "causal": "audit conditions for causal assessment",
    "compare": "compare independent readings",
}


def _example(part: str) -> bytes:
    path = "library.json" if part == "argument" else "library.review.json"
    return files("holdsup").joinpath("data", path).read_bytes()


def _read(path: str) -> bytes:
    return sys.stdin.buffer.read() if path == "-" else Path(path).read_bytes()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="holdsup", description="Check a structured argument.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('holdsup')}")
    commands = parser.add_subparsers(dest="command", required=True)
    _contrast_cli.register(commands)
    passage = commands.add_parser(
        "extract", help="request or review a whole-passage extraction"
    )
    passage.add_argument("input", help="passage request JSON path or - for stdin")
    passage.add_argument(
        "--target-first",
        action="store_true",
        help="in sentence mode, identify the immediate conclusion before choosing premises",
    )
    layout = passage.add_mutually_exclusive_group()
    layout.add_argument("--outline", action="store_true", help="use a compact sentence outline")
    layout.add_argument(
        "--roles",
        dest="strategy",
        action="store_const",
        const="roles",
        help="distinguish local conditions, rules and objection targets in whole passages",
    )
    layout.add_argument(
        "--dependencies",
        dest="strategy",
        action="store_const",
        const="dependencies",
        help="trace required inputs, objection targets and evidence in whole passages",
    )
    passage.add_argument(
        "--examples", action="store_true", help="add worked examples to the outline prompt"
    )
    layout.add_argument(
        "--sentences", action="store_true", help="use a single plan anchored to whole sentences"
    )
    passage.add_argument(
        "--argument", metavar="ARM", help="emit one completed arm or combine edits such as M+O"
    )
    checked = commands.add_parser(
        "check-passage", help="test a reading against its own hypothetical evidence cases"
    )
    checked.add_argument("input", help="checked passage request JSON path or - for stdin")
    checked.add_argument(
        "--argument", action="store_true", help="emit just the graph if its own tests pass"
    )
    suggestions = commands.add_parser(
        "suggest-passage", help="propose source-anchored speaker and certainty edits"
    )
    suggestions.add_argument("input", help="argument JSON path or - for stdin")
    suggestions.add_argument(
        "--include-rules",
        action="store_true",
        help="also propose treating stated local policies as required claims",
    )
    literal = commands.add_parser(
        "literals",
        help="suggest explicit calendar, quantity and modality fields with source cues",
    )
    literal.add_argument("input", help="argument JSON path or - for stdin")
    literal.add_argument(
        "--contextual",
        action="store_true",
        help="include relative periods and tentative events",
    )
    literal.add_argument("--argument", action="store_true", help="emit just the annotated copy")
    audit = commands.add_parser(
        "fidelity-audit", help="audit whole-passage coverage and false support"
    )
    audit.add_argument("submission", help="predictions without reviewer decisions")
    audit.add_argument("--suite", help="custom suite JSON")
    audit.add_argument("--split", choices=["development", "held_out"], default="held_out")
    review_mode = audit.add_mutually_exclusive_group()
    review_mode.add_argument("--adjudications", help="separate dated reviewer decisions")
    review_mode.add_argument(
        "--wording", action="store_true", help="export unresolved wording pairs for comparison"
    )
    relations = commands.add_parser(
        "relations", help="request or review numbered argument links"
    )
    relations.add_argument("input", help="relation input JSON path or - for stdin")
    relations.add_argument(
        "--argument", metavar="ARM", help="emit a completed arm as an Argument"
    )
    ensemble = commands.add_parser(
        "ensemble", help="request independent readings and check a draft"
    )
    ensemble.add_argument("input", help="ensemble request JSON path or - for stdin")
    ensemble.add_argument(
        "--argument", action="store_true", help="emit just the selected Argument"
    )
    consensus = commands.add_parser("consensus", help="combine readings of numbered units")
    consensus.add_argument("input", help="relation panel JSON path or - for stdin")
    consensus.add_argument("--argument", action="store_true", help="emit the selected Argument")
    schema = commands.add_parser("schema", help="print a JSON Schema")
    schema.add_argument("part", choices=sorted(_SCHEMAS), default="argument", nargs="?")
    example = commands.add_parser("example", help="print a built-in library input")
    example.add_argument("part", choices=["argument", "review"], default="argument", nargs="?")
    fidelity = commands.add_parser("fidelity", help="benchmark paired changes to arguments")
    action = fidelity.add_mutually_exclusive_group()
    action.add_argument("submission", nargs="?", help="predictions JSON or - for stdin")
    action.add_argument(
        "--baseline",
        choices=["reference", "unchanged"],
        help="run a control instead of a submission (default reference)",
    )
    action.add_argument("--export", action="store_true", help="print only the source passages")
    fidelity.add_argument("--suite", help="custom suite JSON (default bundled cases)")
    fidelity.add_argument("--split", choices=["development", "held_out"], default="held_out")
    level = fidelity.add_mutually_exclusive_group()
    level.add_argument("--json", action="store_true", help="print the summary as JSON")
    level.add_argument("--details", action="store_true", help="print every explanation as JSON")
    level.add_argument(
        "--breakdown", action="store_true", help="group each test by its first failure or pass"
    )
    level.add_argument(
        "--explain",
        metavar="CASE/PROBE",
        help="show one change, both verdicts and path differences",
    )
    for name, help_text in _STANDALONE.items():
        cmd = commands.add_parser(name, help=help_text)
        cmd.add_argument("input", help="query JSON path or - for stdin")
        if name in {"check", "bounds", "precision", "compare"}:
            cmd.add_argument("--timeout-ms", type=int, default=2000)
        if name == "review-passages":
            cmd.add_argument(
                "--rule-roles",
                action="store_true",
                help="compare quoted rule roles between the first reading and each alternative",
            )
        if name == "forecasts":
            cmd.add_argument(
                "--registration", help="independently saved baseline and event design"
            )
            cmd.add_argument(
                "--svg", action="store_true", help="emit a calibration diagram instead of JSON"
            )
    graph_commands = {
        "inspect": "assess faithfulness, support and robustness independently",
        "sources": "audit citation spans, evidence stances and passage coverage",
        "bind-sources": "record source checks and reviewer attestations",
        "explanations": "compare competing explanations against shared observations",
        "analyze": "analyze an argument",
        "validate": "validate structure and encodings",
        "demo": "analyze the library example",
        "bind": "save explicit review dependencies to stdout",
        "audit": "inspect evidence, grounding and stale decisions",
        "robust": "test admissible completions and signed conditions",
        "withdrawals": "find jointly decisive withdrawals",
        "views": "separate author, external and repaired cases",
        "probability": "bound acceptance across a population of reviews",
        "plan": "compare structural impacts of possible checks",
    }
    for name, help_text in graph_commands.items():
        cmd = commands.add_parser(name, help=help_text)
        if name != "demo":
            cmd.add_argument("argument", help="argument JSON path or - for stdin")
            cmd.add_argument("--source", help="original UTF-8 passage path or - for stdin")
            cmd.add_argument(
                "--review", required=name == "bind", help="review JSON path or - for stdin"
            )
        if name != "bind":
            cmd.add_argument("--sources", help="source pack JSON path or - for stdin")
        if name == "sources":
            cmd.add_argument("--as-of", help="source availability cutoff YYYY-MM-DD")
            continue
        if name in {"bind", "bind-sources"}:
            if name == "bind":
                cmd.add_argument("--reviewed-on")
            else:
                cmd.add_argument(
                    "--without-text",
                    action="store_true",
                    help="keep receipts and references without pack document text",
                )
            cmd.add_argument(
                "--replace",
                action="store_true",
                help="replace a binding after explicit re-review",
            )
            continue
        cmd.add_argument(
            "--timeout-ms", type=int, default=2000, help="Z3 budget per formal check (1..60000)"
        )
        cmd.add_argument("--options", help="review options JSON, including evidence policy")
        cmd.add_argument("--as-of", help="evidence cutoff YYYY-MM-DD")
        if name != "views":
            cmd.add_argument("--view", choices=["as_argued", "with_external", "with_repair"])
        cmd.add_argument("--withdraw-family", action="append", default=[], metavar="FAMILY")
        cmd.add_argument("--withdraw-finding", action="append", default=[], metavar="ID")
        cmd.add_argument("--require-bound", action="store_true")
        cmd.add_argument(
            "--strict", action="store_true", help="enforce all source and reasoning checks"
        )
        cmd.add_argument(
            "--require",
            action="append",
            choices=get_args(Requirement),
            help="enforce a selected check (repeatable)",
        )
        if name in {"robust", "probability", "plan", "explanations", "inspect"}:
            cmd.add_argument(
                "--query",
                required=name in {"probability", "explanations"},
                help=f"JSON input matching holdsup schema {name}",
            )
        if name == "inspect":
            cmd.add_argument(
                "--json", action="store_true", help="emit the full typed inspection"
            )
        if name in {"robust", "withdrawals", "views"}:
            cmd.add_argument("--target")
        if name == "views":
            cmd.add_argument("--repair", help="a separately reviewed replacement JSON")
        if name in {"robust", "withdrawals"}:
            cmd.add_argument("--limit", type=int)
            cmd.add_argument("--candidate", action="append", metavar="ID")
            cmd.add_argument("--decision-only", action="store_true")
        if name in {"analyze", "demo", "robust", "withdrawals"}:
            cmd.add_argument("--assume", action="append", default=[], metavar="ID")
        if name in {"analyze", "demo", "robust"}:
            cmd.add_argument("--withdraw", action="append", default=[], metavar="ID")
        if name in {"analyze", "demo"}:
            search = cmd.add_mutually_exclusive_group()
            search.add_argument("--candidate", action="append", metavar="ID")
            search.add_argument(
                "--no-explore", action="store_true", help="skip sensitivity analysis"
            )
            output = cmd.add_mutually_exclusive_group()
            output.add_argument("--format", choices=["text", "json", "dot"], default="text")
            output.add_argument("--json", action="store_const", const="json", dest="format")
    return parser


def _independent(args: argparse.Namespace) -> str:
    if args.input == "-" and getattr(args, "registration", None) == "-":
        raise ValueError("only one input can use stdin")
    raw = _read(args.input)
    result: Model
    if args.command == "check":
        result = check_entailment(FormalCheck.from_json(raw), timeout_ms=args.timeout_ms)
    elif args.command == "bounds":
        b = BoundQuery.from_json(raw)
        result = bounds(
            b.check,
            b.expression,
            given=b.given,
            require_conclusion=b.require_conclusion,
            timeout_ms=args.timeout_ms,
        )
    elif args.command == "precision":
        p = PrecisionQuery.from_json(raw)
        result = compare_precision(p.check, p.premise, p.readings, timeout_ms=args.timeout_ms)
    elif args.command == "rates":
        result = compare_rates(InductiveCheck.from_json(raw))
    elif args.command == "grade":
        result = grade_extractions(ExtractionQuery.from_json(raw))
    elif args.command == "review-passages":
        panel = PassagePanel.from_json(raw)
        if args.rule_roles:
            first, *alternatives = panel.readings
            return json.dumps(
                [
                    {"warrant_reading": a, "premise_reading": b, **match.model_dump()}
                    for other in alternatives
                    for a, b in ((first, other), (other, first))
                    for match in compare_rule_roles(panel.readings[a], panel.readings[b])
                ],
                indent=2,
                ensure_ascii=False,
            )
        result = review_passages(panel)
    elif args.command == "identity":
        result = compare_identity(IdentityQuery.from_json(raw))
    elif args.command == "causal":
        result = check_causal(CausalCheck.from_json(raw))
    elif args.command == "decision":
        result = evaluate_decision(Decision.from_json(raw))
    elif args.command == "forecasts":
        reference = (
            ForecastRegistration.from_json(_read(args.registration))
            if args.registration
            else None
        )
        forecast = score_forecasts(ForecastStudy.from_json(raw), registration=reference)
        if args.svg:
            return calibration_svg(forecast)
        result = forecast
    else:
        comparison = ReadingQuery.from_json(raw)
        result = compare_readings(
            dict(comparison.readings),
            target=comparison.target,
            options=comparison.options,
            timeout_ms=args.timeout_ms,
        )
    return result.model_dump_json(indent=2)


def _explain_trial(suite: FidelitySuite, result: FidelityResult, selector: str) -> str:
    key, _, name = selector.partition("/")
    if key not in result.cases or name not in result.cases[key].trials:
        raise ValueError(f"unknown intervention {selector!r} in {result.split}")
    case = suite.cases[key]
    scored = result.cases[key]
    trial = scored.trials[name]
    lines = [
        f"{selector} · {result.run} · {'pass' if trial.passed else 'fail'}",
        case.reference.claims[case.reference.thesis].proposition,
        case.rationale,
    ]
    if scored.error:
        lines.append(scored.error)
    for cid in trial.changed_inputs:
        lines.append(f"  {cid}  {case.reference.claims[cid].proposition}")
    for label, actual, predicted in (
        ("Before", trial.before, trial.before),
        ("After", trial.after, trial.observed_after),
    ):
        state = case.states[actual]
        wanted = scored.expected[actual]
        got = scored.observed.get(predicted)
        lines.append(f"{label}  {actual}")
        lines.append(f"  Granted  {', '.join(state.grants) or 'none'}")
        if state.contradicts:
            lines.append(f"  Contradicted  {', '.join(state.contradicts)}")
        lines.append(
            f"  Expected {wanted.verdict} · observed {got.verdict if got else 'unassessed'}"
        )
        lines.append("  Expected reasoning")
        for reason in wanted.reasons:
            if " -> " in reason or reason.endswith((" out", " undecided")):
                lines.append(f"    {reason}")
        if got:
            for heading, delta in (
                ("Missing", set(wanted.reasons) - set(got.reasons)),
                ("Unexpected", set(got.reasons) - set(wanted.reasons)),
            ):
                if delta:
                    lines.append(f"  {heading}")
                    lines.extend(f"    {reason}" for reason in sorted(delta))
    if trial.meaning_issues:
        lines.append(f"Meaning issues  {', '.join(trial.meaning_issues)}")
    return "\n".join(lines)


def _fidelity(args: argparse.Namespace) -> str:
    if args.suite == args.submission == "-":
        raise ValueError("only one input can use stdin")
    suite = FidelitySuite.from_json(_read(args.suite)) if args.suite else load_fidelity_suite()
    if args.export:
        passages = {
            k: v.model_dump(exclude_none=True) for k, v in suite.passages(args.split).items()
        }
        return json.dumps(passages, indent=2, ensure_ascii=False)
    if args.submission is None:
        result = score_fidelity(suite, split=args.split, baseline=args.baseline or "reference")
    else:
        submission = FidelitySubmission.from_json(_read(args.submission))
        result = score_fidelity(suite, submission, split=args.split)
    if args.details:
        return result.model_dump_json(indent=2)
    if args.breakdown:
        return fidelity_breakdown(result).model_dump_json(indent=2)
    if args.explain:
        return _explain_trial(suite, result, args.explain)
    if args.json:
        return result.model_dump_json(indent=2, exclude={"cases"})
    stats = result.summary
    lines = [
        f"{result.suite} · {result.split} · {result.run} · {result.scope}",
        f"Counterfactual fidelity  {stats.score:.2%} across {stats.arguments} arguments",
        f"Verdict agreement alone  {stats.verdict_score:.2%} with the same weighting",
    ]
    if result.run != "submission":
        lines.append(
            "Control run using the supplied references. Extractor accuracy is unmeasured."
        )
    for title, rate in [
        ("Interventions passed", stats.probes),
        ("Both verdicts correct", stats.verdicts),
        ("Both paths correct", stats.paths),
        ("Meaning preserved", stats.source_fidelity),
        ("Unit identity preserved", stats.unit_identity),
        ("Decisive interventions recovered", stats.decisive_recall),
        ("False support on negative endpoints", stats.false_support),
        ("Unassessed interventions", stats.unassessed),
    ]:
        if rate is None:
            continue
        value = f"{rate.rate:.2%}" if rate.rate is not None else "n/a"
        lines.append(f"  {title}  {rate.count}/{rate.total} · {value}")
    lines.append(f"  Correct verdicts with incorrect paths  {stats.correct_verdict_wrong_path}")
    for name, case in result.cases.items():
        if case.status != "scored":
            lines.append(f"  {name}  {case.status} {case.error or ''}".rstrip())
        elif case.passed.count < case.passed.total:
            failed = ", ".join(k for k, v in case.trials.items() if not v.passed)
            lines.append(f"  {name}  missed {failed}")
    return "\n".join(lines)


def _run(args: argparse.Namespace) -> str:
    if getattr(args, "contrast_command", False):
        return _contrast_cli.execute(args, _read)
    if args.command == "schema":
        return json.dumps(_SCHEMAS[args.part].model_json_schema(), indent=2, ensure_ascii=False)
    if args.command == "example":
        return _example(args.part).decode("utf-8").rstrip()
    if args.command == "fidelity":
        return _fidelity(args)
    if args.command == "fidelity-audit":
        if [args.submission, args.suite, args.adjudications].count("-") > 1:
            raise ValueError("only one input can use stdin")
        suite = (
            FidelitySuite.from_json(_read(args.suite)) if args.suite else load_fidelity_suite()
        )
        submission = FidelitySubmission.from_json(_read(args.submission))
        if args.wording:
            questions = wording_questions(suite, submission, split=args.split)
            return json.dumps(
                [q.model_dump(exclude_none=True) for q in questions],
                indent=2,
                ensure_ascii=False,
            )
        reviews = (
            Adjudications.from_json(_read(args.adjudications))
            if args.adjudications
            else Adjudications()
        )
        return audit_fidelity(
            suite,
            submission,
            split=args.split,
            decisions=reviews.decisions,
            assessments=reviews.assessments,
        ).model_dump_json(indent=2)
    if args.command == "check-passage":
        checked_input = CheckedInput.from_json(_read(args.input))
        checked = extract_with_checks(
            checked_input.source, responses={k: v for k, v in checked_input.responses.items()}
        )
        if args.argument:
            if not checked.consistent or checked.argument is None:
                raise ValueError("no consistent graph available. Inspect the full result")
            return checked.argument.model_dump_json(indent=2, exclude_none=True)
        return checked.model_dump_json(indent=2, exclude_none=True)
    if args.command == "suggest-passage":
        suggestion = suggest_passage_edits(
            Argument.from_json(_read(args.input)), include_rules=args.include_rules
        )
        return suggestion.model_dump_json(indent=2, exclude_none=True)
    if args.command == "literals":
        annotate = suggest_contextual_literals if args.contextual else suggest_literals
        annotated = annotate(Argument.from_json(_read(args.input)))
        value = annotated.argument if args.argument else annotated
        return value.model_dump_json(indent=2, exclude_none=True)
    if args.command == "extract":
        passage = PassageInput.from_json(_read(args.input))
        if passage.strategy != "standard" and (args.sentences or args.outline):
            raise ValueError(f"the {passage.strategy} strategy requires whole-passage mode")
        if passage.examples and (args.sentences or args.outline):
            raise ValueError("worked graphs require whole-passage mode")
        if args.examples and not args.outline:
            raise ValueError("--examples requires --outline")
        if args.outline:
            if args.target_first:
                raise ValueError("--target-first requires --sentences")
            if passage.reviews:
                raise ValueError("outline mode returns just the direct reading")
            extractions = extract_outline(
                passage.source, responses=passage.responses, examples=args.examples
            )
        elif args.sentences:
            if "reviews" in passage.model_fields_set and passage.reviews:
                raise ValueError("sentence mode returns just the direct reading")
            extractions = extract_sentences(
                passage.source, responses=passage.responses, target_first=args.target_first
            )
        else:
            if args.target_first:
                raise ValueError("--target-first requires --sentences")
            extractions = extract_passage(
                passage.source,
                strategy=args.strategy or passage.strategy,
                reviews=passage.reviews,
                examples=(
                    None
                    if args.strategy
                    and "examples" not in passage.model_fields_set
                    and passage.strategy == "standard"
                    else passage.examples
                ),
                responses=passage.responses,
            )
        if args.argument:
            graph = (
                extractions.combine(*args.argument.split("+"))
                if "+" in args.argument
                else extractions.readings.get(args.argument)
            )
            if graph is None:
                raise ValueError("no completed reading for this arm")
            return graph.model_dump_json(indent=2, exclude_none=True)
        return extractions.model_dump_json(indent=2, exclude_none=True)
    if args.command == "ensemble":
        request = EnsembleRequest.from_json(_read(args.input))
        ensemble = extract_ensemble(request)
        if args.argument:
            if not ensemble.selected:
                raise ValueError("no completed ensemble reading")
            return (
                parse_relations(request.units, ensemble.selected)
                .argument(request.units)
                .model_dump_json(indent=2, exclude_none=True)
            )
        # AcceptanceCheck.rate is required and null if no comparison was made.
        return ensemble.model_dump_json(indent=2)
    if args.command == "consensus":
        panel = RelationPanel.from_json(_read(args.input))
        combined = consensus_relations(
            panel.units,
            panel.readings,
            weights=panel.weights,
            node_budget=panel.node_budget,
            max_new_acceptance=panel.max_new_acceptance,
            max_pairs=panel.max_pairs,
            seed=panel.seed,
        )
        if args.argument:
            return (
                parse_relations(panel.units, combined.selected)
                .argument(panel.units)
                .model_dump_json(indent=2, exclude_none=True)
            )
        return combined.model_dump_json(indent=2)
    if args.command == "relations":
        job = RelationInput.from_json(_read(args.input))
        run = extract_relations(job.units, options=job.options, responses=job.responses)
        if args.argument:
            reading = run.readings.get(args.argument)
            if not reading:
                raise ValueError("no completed reading for this arm")
            return (
                parse_relations(job.units, reading)
                .argument(job.units)
                .model_dump_json(indent=2, exclude_none=True)
            )
        return run.model_dump_json(indent=2)
    if args.command in _STANDALONE:
        return _independent(args)
    inputs = ("argument", "source", "sources", "review", "options", "query", "repair")
    if sum(getattr(args, k, None) == "-" for k in inputs) > 1:
        raise ValueError("only one input can use stdin")
    if args.command == "demo":
        argument = Argument.from_json(_example("argument"))
        review = Review.from_json(_example("review"))
    else:
        raw = _read(args.argument)
        argument = (
            Argument.from_extraction(raw, source=_read(args.source).decode("utf-8"))
            if args.source
            else Argument.from_json(raw)
        )
        review = Review.from_json(_read(args.review)) if args.review else Review()
    if args.command == "bind":
        return bind_review(
            argument, review, reviewed_on=args.reviewed_on, replace=args.replace
        ).model_dump_json(indent=2, exclude_none=True)
    sources = SourcePack.from_json(_read(args.sources)) if args.sources else None
    if args.command == "bind-sources":
        bound = bind_sources(argument, review, sources, replace=args.replace)
        if args.without_text:
            bound = bound.without_text()
        return bound.model_dump_json(indent=2, exclude_none=True)
    if args.command == "sources":
        return audit_sources(argument, review, sources, as_of=args.as_of).model_dump_json(
            indent=2
        )
    options = ReviewOptions.from_json(_read(args.options)) if args.options else ReviewOptions()
    if args.as_of is not None:
        options.as_of = args.as_of
    if getattr(args, "view", None):
        options.view = args.view
    options.require_bound |= args.require_bound
    if args.strict:
        options.strict = True
    if args.require:
        options.require = list(dict.fromkeys([*(options.require or []), *args.require]))
    options.withdraw_families.extend(args.withdraw_family)
    options.withdraw_findings.extend(args.withdraw_finding)
    if args.command == "views":
        repair = Repair.from_json(_read(args.repair)) if args.repair else None
        return compare_views(
            argument,
            review,
            repair=repair,
            target=args.target,
            options=options,
            sources=sources,
            timeout_ms=args.timeout_ms,
        ).model_dump_json(indent=2)
    engine = Analyzer(
        argument, review, options=options, sources=sources, timeout_ms=args.timeout_ms
    )
    if args.command == "inspect":
        inspection = engine.inspect(
            InspectionQuery.from_json(_read(args.query)) if args.query else None
        )
        return (
            inspection.model_dump_json(indent=2) if args.json else render_inspection(inspection)
        )
    if args.command == "explanations":
        return compare_explanations(
            engine, ExplanationQuery.from_json(_read(args.query))
        ).model_dump_json(indent=2)
    if args.command == "validate":
        return f"Valid input with {len(argument.claims)} claims and {len(argument.steps)} steps. Review {engine.audit.revisions.status}."
    if args.command == "audit":
        return engine.audit.model_dump_json(indent=2)
    if args.command == "plan":
        return plan_checks(
            engine, PlanQuery.from_json(_read(args.query)) if args.query else None
        ).model_dump_json(indent=2)
    if args.command == "probability":
        return probability_bounds(
            engine, ProbabilityQuery.from_json(_read(args.query))
        ).model_dump_json(indent=2)
    if args.command == "withdrawals":
        return engine.withdrawals(
            target=args.target,
            assume=args.assume,
            candidates=args.candidate,
            limit=args.limit if args.limit is not None else 32,
            explain=not args.decision_only,
        ).model_dump_json(indent=2)
    if args.command == "robust":
        q = ScenarioQuery.from_json(_read(args.query)) if args.query else ScenarioQuery()
        if args.target is not None:
            q.target = args.target
        if args.candidate is not None:
            q.candidates = args.candidate
        if args.limit is not None:
            q.limit = args.limit
        q.assume.extend(args.assume)
        q.withdraw.extend(args.withdraw)
        if args.decision_only:
            q.explain = False
        return engine.robust(q).model_dump_json(indent=2)
    report = engine.evaluate(
        assume=args.assume,
        withdraw=args.withdraw,
        candidates=args.candidate,
        explore=not args.no_explore,
    )
    if args.format == "json":
        return report.model_dump_json(indent=2)
    if args.format == "dot":
        return render_dot(report)
    return render_text(report)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        output = _run(args)
    except ValidationError as exc:
        for error in exc.errors(include_url=False, include_input=False):
            field = ".".join(map(str, error["loc"])) or "input"
            print(f"holdsup: {field}: {error['msg']}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"holdsup: {exc}", file=sys.stderr)
        return 2
    try:
        sys.stdout.buffer.write((output + "\n").encode("utf-8"))
        sys.stdout.buffer.flush()
    except BrokenPipeError:
        return 0
    return 0
