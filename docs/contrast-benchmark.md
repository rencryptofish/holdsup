# Measuring the reasoning behind a verdict

Ask how the author's argument changes when a starting fact is withdrawn. Score both situations together. A graph can give the right verdict twice while omitting an alternative reason, merging two separate routes, or bypassing an intermediate claim.

The [example study](../benchmarks/contrast/study.json) contains two original toy passages and scripted ballots. **All supplied labels are synthetic. No human reviewed these examples.** The files illustrate the procedure and are public, so they cannot measure generalization.

## Try a shortcut

Run from the repository root.

```sh
uv run --frozen holdsup contrast-freeze benchmarks/contrast/study.json > /tmp/contrast-suite.json
uv run --frozen holdsup contrast-score --suite /tmp/contrast-suite.json --export
uv run --frozen holdsup contrast-score benchmarks/contrast/submission.json --suite /tmp/contrast-suite.json
uv run --frozen holdsup contrast-score benchmarks/contrast/shortcut.json --suite /tmp/contrast-suite.json
```

| Scripted submission | Paired verdicts | Paired minimal reasons | Full route checks | Mean passage score |
| --- | ---: | ---: | ---: | ---: |
| [Reference example](../benchmarks/contrast/submission.json) | 5/5 | 5/5 | 3/3 | 100% |
| [Shortcut](../benchmarks/contrast/shortcut.json) | 5/5 | 5/5 | 1/3 | 66.67% |

The gallery can reopen with a working lift and either open gate. In the passage, a gate establishes **courtyard access**, which in turn helps justify reopening. The shortcut links each gate directly to reopening with the lift. It reproduces the minimal starting facts and skips the link through courtyard access. The optional graph reference catches that omission on two questions. The market passage has two accepted interpretations and no graph reference. Its score measures support and sufficient starting facts.

## Prepare a blind review

1. Assign each passage to `development` or `held_out` before choosing questions. Give every passage a stable article identifier and include the author identifier when available. Keep material from one article, source URL or named author in one split. The freeze rejects repeated normalized passage text and cross-split reuse of those identifiers. Check aliases, syndication, overlapping excerpts and near duplicates manually.
2. Use separate discovery readings to generate candidate interventions. Keep the plan and its predictions private. Include independently written questions and controls on cases where the discovery readings agree. These reveal common omissions that disagreement alone cannot expose. Record sampling rules, excluded items, reviewer instructions and the source of each question in the study provenance or an accompanying private log.
3. Bind exact source quotes, character offsets with exclusive ends, and claim fields using `make_packet`. Each paired question has a target, a dictionary of starting facts, and two different lists of granted fact IDs. An endpoint may be empty. A missing `before` is a single situation and cannot enter the paired score. Use every named fact at least once. A repeated pair is invalid even if reversed or renamed.
4. Send **only the blind packet and instructions** to two independent reviewers. Withhold candidate graphs, question types, votes, references and expected outcomes. For a scored extraction, give the extractor **only the source passages** via `--export` or `benchmark.passages(split)`. Keep frozen cases, scores and per-question diagnostics away from the held-out extractor.

This example shows how to mix three question sources. For a new study, prepare the independent packet before inspecting discovery predictions. An agreement control must have complete matching judgments and minimal groups under every graph in the discovery panel. The helper reassigns fact names and orders the combined questions by content. Its second return value stays with the curator.

```python
from pathlib import Path
from holdsup import ContrastInput, ContrastPacket, contrast_prompt
from holdsup.contrast_benchmark import prepare_contrast_packet


def read_packet(name):
    return ContrastPacket.from_json(Path(name).read_bytes())


packet, private_kinds = prepare_contrast_packet(
    solver=read_packet("paired-solver.json"),
    independent=read_packet("independent.json"),
    audit=read_packet("audit.json"),
    panel=ContrastInput.from_json(Path("discovery-panel.json").read_bytes()),
)
Path("blind-review.txt").write_text(contrast_prompt(packet))
```

Each input packet is optional. Supply a panel when including an audit. Use `holdsup contrast PANEL --packet` to obtain solver questions and select paired questions with `make_packet(source, questions)` before mixing. Retain the original panel and question selection log. The frozen file records the curator's `solver`, `independent` and `audit` classifications. It cannot independently establish their provenance.

## Record the judgments

At each endpoint, provisionally grant just the listed facts. A withheld fact may still follow from a different reason. Interpret the author's stated inference rules and objections. Do not judge the real-world truth of the conclusion.

For a supported endpoint, list **all inclusion-minimal sufficient sets** of the granted facts. Each group works independently and all its members are needed together. For example, `[["f1", "f3"], ["f2", "f3"]]` means either of the first two facts together with the third. If `f1` disappears and support survives, the second endpoint still needs the group `[["f2", "f3"]]`. An accepted verdict alone cannot earn a point.

Use `no` when support fails, `ambiguous` for competing readings, `cumulative` when no threshold is specified, `missing` for omitted premises and `abstain` when unable to assess an item. Describe missing assumptions in `missing`. A positive answer with `reasons: null` records unknown reasons. Preserve uncertainty where the passage leaves it open.

Each ballot carries the packet revision, reviewer identifier, reviewer kind, and one answer with a rationale per question. The [study file](../benchmarks/contrast/study.json) shows the complete shape. Use `kind="human"` only for actual human review. Any model ballot requires `synthetic=true`. Reviewer identity and independence are self-reported.

Resolve disagreement with a third, distinct reviewer who answers only disputed questions. An abstention, omitted vote or outstanding disagreement blocks freezing. Obtain a replacement independent review or revise the packet and collect fresh ballots. Do not let the adjudicator substitute for a second independent judgment.

## Freeze and score

Construct a `ContrastStudy` with name, provenance, synthetic flag and cases. Each case contains its split, article, optional author, packet, private kinds, two ballots and optional adjudicator. Run `freeze_contrast_benchmark(study)` or `contrast-freeze`. The revision covers the source, labels, reviewer records, scoring budget, reference graphs and split. A revision detects edits. It cannot prove the history of a file, so record it before collecting predictions.

- **One interpretation.** The reconciled answers form the key. An optional `reference` argument enables the existing [v1 fidelity checks](fidelity.md) at the question's target, including intermediate claims, warrants, defeated routes and objections. It must reproduce the graded judgments and exact reason sets. Reference graphs follow the v1 defeasible-step policy.
- **Multiple interpretations.** Record two or more named `alternatives`. Each includes a reviewer, rationale, complete passage answers and optionally a reference argument. Only explicitly ambiguous or cumulative endpoints can vary. Every option must grade the same questions and either all or none must supply reference graphs. Score the submission against each whole reading. Use the reading with the most fully passed pairs, breaking ties by name. All diagnostics use that same selection.
- **Uncertain labels.** A pair with unresolved semantic ambiguity, missing assumptions or unknown positive reasons stays visible but ungraded unless the reviewed interpretations resolve it. Every passage must retain a scorable pair. Conflicting labels for the same situation, impossible minimal groups and inconsistent references prevent freezing.

Submit `predictions` keyed by passage ID, with one argument per passage. Optionally pin `benchmark_revision`, declare whole-passage `abstentions`, and report `uncertain` as a mapping from passage IDs to lists of local claim IDs. Unknown passage IDs are rejected. Omitted, invalid and abstained passages stay in the denominator. An absent or mismatched target or starting fact leaves that pair unanswered. The graph must derive the target and expose every named starting fact as an eligible root. No intervention directly grants the target.

`score_contrast_benchmark(benchmark, submission, split="held_out")` and `contrast-score` return per-pair diagnostics and a summary. All rates are fractions. A rate with zero opportunities is null.

| Summary field | Interpretation |
| --- | --- |
| `score`, `verdict_score` | Mean of passage-level fractions, with equal weight per passage. Full credit requires both verdicts, both complete sets of minimal grounds and any required v1 route checks. |
| `probes`, `verdicts`, `grounds`, `routes` | Pooled counts of passed pairs, matching verdicts, matching verdicts with grounds, and v1 checks where a reference graph exists. |
| `by_kind` | Full paired success separately on solver questions, independent questions and agreement controls. |
| `coverage`, `label_coverage` | Complete predictions among graded pairs, and graded pairs among all reviewed questions. |
| `false_support` | Observed positive judgments among graded, observed endpoints labeled negative. Read alongside coverage. |
| `agreement` | Agreement of the two initial ballots before adjudication, including judgments about reasons. |
| `ambiguity_precision`, `ambiguity_recall` | Flags on distinct tested targets versus reviewed ambiguity or cumulative evidence before selecting alternatives. Repeating a target adds no extra weight. |

The default search budget is 256 subsets per endpoint, enough for eight facts. Increase `max_subsets` before freezing for larger positive endpoints, up to 65,536. Incomplete searches receive no grounds credit. The minimal sets describe which withdrawals preserve support. They cannot identify every internal link. Where links matter, add a graph reference or targeted intermediate questions. This protocol is versioned separately from the original fidelity benchmark.

## Relation to the human form

Render a mixed packet with `holdsup contrast-form questions.json`. To isolate the third review, prepare a [dispute packet](contrast-review.md#a-human-review-round). Keep both original ballots. The benchmark only grades paired interventions. The solver can also ask single-endpoint and direct-inference questions for choosing a reading. Those are diagnostic and cannot be submitted as paired labels. A graded source occurrence cannot be both a target requiring derivation and a granted starting fact in another graded question.

The offline [review procedure](contrasts.md) keeps model and person provenance distinct. An ordinal comparison or a successful graph correction against an exposed answer provides no substitute for the independent judgments needed when freezing this suite.
