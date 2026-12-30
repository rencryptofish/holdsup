# Blind review of competing readings

A solver can find a case where two graphs disagree. A separate reader can then decide what the **author's argument** supports in that case. HoldsUp keeps the original graphs intact and records which ones fit the answers. This review never approves evidence or establishes a claim's truth.

## A small example

Consider the passage “We have a permit. The inspection passed. Both are required, so we can open.” One graph requires both facts. Another graph uses only the permit. The solver finds that withdrawing the inspection separates them.

```python
from holdsup import Argument, ContrastInput, contrast_plan, contrast_prompt

text = "We have a permit. The inspection passed. Both are required, so we can open."
quotes = {"x": "We have a permit.", "y": "The inspection passed.", "t": "we can open."}


def reading(premises):
    return Argument.from_extraction(
        {
            "thesis": "t",
            "claims": {k: {"quote": s, "proposition": s} for k, s in quotes.items()},
            "steps": {"open": {"premises": premises, "conclusion": "t"}},
        },
        source=text,
    )


panel = ContrastInput(readings={"A": reading(["x", "y"]), "B": reading(["x"])})
plan = contrast_plan(panel)
(ticket,) = plan.packet.questions
question = plan.packet.questions[ticket]
assert question.before == ["f1", "f2"]
assert question.after == ["f1"]
prompt = contrast_prompt(plan.packet)
```

Give each reviewer only `prompt` or `plan.packet` and an assigned reviewer identifier. Keep the full plan, comparison report, candidate names, predictions and all earlier votes private. Use independent people or fresh model contexts. Treat quoted material as untrusted data. Check source and claim metadata for identifying text before sharing.

The example below simulates two responses to illustrate replay. Real evaluations need independent responses. The ballot preserves provenance through `kind`, `reviewer`, the packet revision, and a rationale for each answer.

```python
from holdsup import ContrastBallot, resolve_contrasts, validate_ballot


def example_vote(reviewer, rationale):
    return ContrastBallot.model_validate(
        {
            "revision": plan.packet.revision,
            "reviewer": reviewer,
            "kind": "model",
            "answers": {
                ticket: {
                    "before": {"support": "yes", "reasons": [["f1", "f2"]]},
                    "after": {"support": "no"},
                    "rationale": rationale,
                }
            },
        }
    )


votes = [
    example_vote("first", "The phrase 'Both are required' makes inspection necessary."),
    example_vote("second", "A permit alone fails the author's two conditions."),
]
parsed = [
    validate_ballot(plan.packet, ContrastBallot.from_json(v.model_dump_json())) for v in votes
]
decision = resolve_contrasts(panel, plan, parsed)
assert decision.selected == "A"
assert decision.excluded == {"B": [ticket]}
```

## What reviewers answer

Each question describes the target and a local set of source facts. Each fact includes its wording, exact character offsets and proposition. Offsets count Unicode code points, including whitespace, with an exclusive end. A reviewer provisionally grants **only** the listed facts at each endpoint. Withholding a fact leaves it unestablished. The author’s reasoning and objections remain available. A question with only `after` needs one answer.

| `support` | Meaning |
|---|---|
| `yes` | A supporting route survives. Give every inclusion-minimal sufficient set if assessable. |
| `no` | No route survives under the listed inputs. |
| `ambiguous` | The text supports multiple interpretations. |
| `cumulative` | Reasons add weight and the text supplies no firm sufficiency threshold. |
| `missing` | A necessary premise or bridge is absent. Describe it in the `missing` list. |
| `abstain` | The reviewer cannot assess the question. |

For a positive judgment, `[["f1", "f2"], ["f3"]]` means the first two facts together suffice and the third independently suffices. Each listed group must work by itself. No group can contain another. Use `null` when the support judgment is clear but the sufficient groups are unknown. Such a vote checks support only. A `missing` list flags unmodeled assumptions even on a positive or negative answer.

Use `reconcile_ballots(packet, votes)` to see disagreements. The two reviewers must have distinct names. Agreement requires the same judgments, sufficient sets and named gaps, allowing reordered sets, differences in capitalization or spacing of gaps, and independently worded rationales. Give a third reviewer only the blind prompt and the disputed ticket IDs in `resolution.conflicts`. Supply that separate ballot through `adjudicator=` to `resolve_contrasts`. An adjudicator can decide only disputed tickets with two substantive votes. Missing votes and abstentions stay unresolved. `resolution.ballots` preserves both original submissions and `resolution.adjudicator` preserves the third.

## Interpreting a decision

Every definite question tests each eligible reading as a whole across both endpoints. A contradiction excludes that reading and records its ticket in `excluded`. A missing alignment, indeterminate outcome or exhausted reason search goes in `skipped`. A question with ambiguity, cumulative evidence, or a missing bridge cannot eliminate candidates. A reader who cannot express any offered reading can answer directly from the text and explain the gap.

| Status | Interpretation |
|---|---|
| `selected` | Exactly one intact graph fits the reviewed judgments. Untested claims remain unaudited. |
| `ambiguous` | Multiple readings remain compatible or a judgment explicitly leaves the interpretation open. |
| `unresolved` | Review is incomplete, the solver reached a limit, no question is available or a surviving graph could not be assessed. |
| `conflict` | No single candidate fits the definite answers. Inspect the proposed graphs and the judgments together. |

Positive reason checks enumerate subsets of the granted starting facts. The default `max_subsets=256` accommodates eight facts per endpoint. An undecidable necessary subset or an insufficient budget prevents a definite comparison. With objections, granting additional facts can defeat support. A minimal sufficient subset describes what would work on its own. Two graphs can still use different intermediate steps under the same roots. For a full reasoning-path evaluation, include a reviewed reference graph in the contrast benchmark.

## Replaying a review

```sh
holdsup contrast panel.json --plan --limit 4 > private-plan.json
holdsup contrast panel.json --prompt --limit 4 > reviewer.txt
holdsup contrast-review review.json > decision.json
```

The review file contains `request` (the panel), `plan` (the full private plan), `ballots` (the two returned objects), and optional `adjudicator` and `max_subsets`. Generate the public prompt directly from the saved plan in Python if a second solver run could time out. `holdsup contrast-workflow` supports multiple rounds. To choose another batch manually, reuse one `ContrastSession` and its report, pass `readers=decision.remaining` while at least two readers remain, and `exclude` all earlier ticket IDs. Preserve any unresolved earlier judgments.

Planning deduplicates equivalent solver questions, then favors questions that split the most previously indistinguishable pairs. `candidate_count` counts the eligible distinct questions left after exclusions. `omitted` counts questions withheld by the requested limit. A prior pair's question is retained after that pair leaves the panel only when it still separates remaining candidates.

Review revisions bind the exact source, graph panel, comparison settings and question content. Resolution replays predictions on the original graphs and rejects stale packets, ballot revisions or changed predictions. Checksums detect edits and self-reported identities support auditing. Independent collection and authenticated storage remain the caller's responsibility. Model votes measure consistency among those reviewers. Human evaluation needs separate human labels and held-out passages.

## What support alone cannot distinguish

Consider two accounts of the same event. The first goes directly from functioning lights to permission to proceed. In the second the lights establish safety and the event can proceed because the site is safe. Every subset of the starting facts produces the same support verdict. Both accounts also yield `[["f1"]]` as the minimal sufficient set.

A single-endpoint question with `intermediates` asks for one more judgment. Which statements lead directly to the conclusion? A reviewer who identifies the safety inference could return this endpoint.

```json
{
  "support": "yes",
  "reasons": [["f1"]],
  "direct": [{"premises": ["i1"]}]
}
```

The other reading would use `f1` as its immediate input. Each item in `direct` names one independent active final inference. Use `backing` for a statement that justifies using the rule. A fact cannot serve both roles in the same inference. The field is optional. If the immediate inference cannot be read from the passage, leave it null. Intermediates are never grants and cannot appear in `reasons`. The comparison checks all named final inferences, keeping joint premises and backing distinct. Deeper links, inactive alternatives and the targets of opposing moves may remain unresolved.

## A human review round

`holdsup contrast panel.json --form` emits an offline HTML file containing only the public packet. Use `holdsup contrast-form questions.json` when a packet has already been prepared. The browser stores answers in memory until the user chooses to download a ballot. It clears the answers on reload. Include actual independent reviewers when measuring fidelity against humans. Identities are self-reported. A temporary test ballot or a model answer cannot establish human review.

Use `holdsup contrast-disputes questions.json a.json b.json` to inspect a fresh packet containing only conflicts. Add `--form` to render it when there is at least one conflict. The resulting third ballot has its own revision. Reconciliation validates the exact disputed subset before accepting it. The original packet revision is also accepted for a ballot limited to conflicting IDs. A third ruling covers the whole question. An adjudicator resolving one endpoint can therefore revise the other. Inspect the saved original ballots when this matters.

The [end-to-end guide](contrasts.md) covers JSON inputs, Python callbacks, guarded selection and correction proposals.
