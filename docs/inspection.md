# Inspect an argument

A recommendation can be quoted accurately and rely on a poor inference. A proof can be valid and rely on an unsupported premise. A conclusion can survive one objection and fall to two others together. HoldsUp reports these questions separately.

[Inputs and prompt](inputs.md) · [Source review](sources.md) · [Meaning and identity](meaning.md) · [Investigation](investigation.md) · [Reasoning rules](semantics.md)

## Start with the report

```sh
d=examples/sources
uv run --frozen holdsup inspect "$d/argument.json" --review "$d/review.json" --sources "$d/pack.json"
uv run --frozen holdsup schema inspect
uv run --frozen holdsup schema inspection
```

The first command reads a fictional case. The next two print the optional query schema and the result schema. Add `--json` to the inspection command to get the complete report with witnesses. The evidence file contains a reviewer's explanation of a paraphrase. That judgment takes effect for strict source checking only once explicitly bound.

```python
from pathlib import Path
from holdsup import Analyzer, Argument, Review, SourcePack, bind_review, bind_sources

folder = Path("examples/sources")
arg = Argument.from_json((folder / "argument.json").read_bytes())
review = Review.from_json((folder / "review.json").read_bytes())
pack = SourcePack.from_json((folder / "pack.json").read_bytes())
draft = Analyzer(arg, review, sources=pack).inspect()
assert draft.faithfulness.status == "checked"
assert draft.soundness.verdict == "supported"
assert draft.soundness.strict_verdict == "unsupported"
assert draft.soundness.unverified_findings == ["count"]

# These decisions are supplied by the fictional reviewer in this example.
bound = bind_review(arg, review, reviewed_on="2026-09-05")
receipts = bind_sources(arg, bound, pack).without_text()
engine = Analyzer(arg, bound, sources=receipts,
                  options={"strict": True, "require_bound": True})
result = engine.inspect()
assert result.soundness.verdict == "supported"
assert result.robustness.complete
assert [s.on for s in result.robustness.withdrawals.minimal] == [["full"], ["rule"]]
```

| Result | Interpretation |
| --- | --- |
| `faithfulness` | Counts of located passages, checked interpretations, reconstructions and unresolved text. Evidence-only documents do not determine fidelity to the article. A stale coverage inventory counts separately from an altered evidence link. |
| `soundness` | The active verdict, the verdict with every review requirement enforced, pending attacks, contested findings, assumptions and inference issues upstream of the thesis. The two verdicts use the same view, cutoff and evidence policy. |
| `robustness.completions` | Whether some, every or no admissible combination of the chosen grants accepts the thesis. These are logical possibilities. They have no implied probability. |
| `robustness.withdrawals` | Minimal jointly decisive losses when the thesis is currently accepted, otherwise null. The default search varies enabled bases and inferences, including evidence-backed ones. |
| `robustness.objections` | Vary the admission of unreviewed or open attacks while holding the review and its existing assumptions fixed. Each witness distinguishes an admitted objection from an active one. Reviewed rejections remain rejected. |
| `robustness.readings` | A comparison across the complete readings supplied in the query. Null means no alternatives were submitted. |
| `report` | The underlying graph result. Inspect `audit`, the step results, `next_questions` and warnings to understand each summary. |

Each robustness test varies a different set of choices. An objection can matter only after other assumptions are granted. For a joint test of grants, withdrawals and constraints use [scenario queries](queries.md#ask-what-survives). `complete` covers only the enumerated searches. It says nothing about omitted arguments or interpretations. Check it before treating lists as exhaustive. The default result limit is 32 per section. Change `limit` and `timeout_ms` in the query to extend the searches. The analyzer's timeout still governs proof construction.

## Select what must be checked

Ordinary evaluation preserves the earlier handling of missing reviews. It reports missing judgments as issues or questions. Supplied adverse judgments and high-confidence grounding conflicts still affect the verdict. A stricter policy may either increase or decrease support, since unreviewed objections as well as unverified reasons can lose their force.

| Option | Effect |
| --- | --- |
| `--require sources` | Withhold unverified stated claims, stated warrants and individual evidence links. An unchecked negative link cannot veto a valid positive link. Unresolved text remains visible in coverage. It does not invalidate every independent route. |
| `--require objections` | Withhold direct attacks lacking approval of relevance and target. A `via` attack needs the specified inference as well as its conclusion. |
| `--require warrants` | Withhold steps with implicit defeasible warrants, recognized conditions without named grounds, explicitly unresolved meaning fields or unexplained changes in scope. |
| `--require domain` | Withhold proofs that need unjustified or empirical background, an unfinished dependency check, or an unreviewed input that repeats the conclusion. Only reviewed definitions and invariants pass through formal handoffs. |
| `--require causal` | Require an explicit specialist review on steps identified as causal. A missing check stays visible. |
| `--strict` | Enforce all five requirements together. |
| `--require-bound` | Independently require a current review receipt. This does not attest to the underlying sources. |

Repeat `--require` to combine requirements. The Python equivalents are `options={"require": ["domain", "objections"]}` and `options={"strict": True}`. A strict withholding cannot be bypassed by granting the same step. A permissible hypothetical grant supplies only conditional support. An unavailable stored grant appears under `audit.excluded`. A fresh binding rejects impossible grants.

`bind_review` records dependencies between claims, translations, assessments, objection judgments, challenges, causal results and their named findings. Editing, retargeting or removing a bound challenge quarantines the findings it concerned until re-review. An explicit receipt date cannot precede a recorded decision or the known availability of its evidence. Source receipts and review receipts have different dependencies. Recheck affected rows before using `replace=True` on either one. Neither receipt authenticates its author.

## Review an objection

An accepted observation such as “the lobby was repainted” gives no reason by itself to dismiss demand for Sunday service. Its relevance to the attendance inference must be argued. For a direct objection named `exception`, the reviewer could supply this entry in `Review`.

```json
{
  "objection_reviews": {
    "exception": {
      "relevance": "fail",
      "targeting": "pass",
      "reason": "The paint record gives no reason to treat the crowd as atypical.",
      "evaluator": "Fictional reviewer",
      "reviewed_on": "2026-09-05"
    }
  }
}
```

Both grades must pass for approval. Any failure rejects the edge. An explicitly open ruling remains inactive. In ordinary mode a direct attack with no ruling is marked `unreviewed` and can be active. An extractor's `reason` is never a reviewer judgment. If an attack rests on a separate inference, set `via` to a step concluding the attacking claim. An approved ruling does not remove that requirement.

The report gives an objection two separate fields. `decision.status` records admissibility. `status` reports whether the attack is active, inactive or undecided under the current evidence and grants. Removing an objection can reinstate its target. Cycles of admitted challenges can remain undecided. The [audit replay](../research/audit_02.py) includes direct, rejected and inference-backed challenges.

## Find assumptions inside a proof

Run `uv run --frozen python examples/survey.py`. All five variants use the same statements and evidence.

| Added condition | Local check | Strict result |
| --- | --- | --- |
| None | 60% of respondents and 50% of residents is possible | Unsupported |
| Equal rates hidden in the domain | Entailed under that assumption | Unsupported |
| Equal rates as a granted premise | Entailed | Conditional |
| The survey overstates support by at most ten points | A tie remains possible | Unsupported |
| The survey overstates support by less than ten points | Entailed | Conditional |

```python
from holdsup import check_entailment

proof = check_entailment({
    "symbols": {"r": "real", "t": "real"},
    "premises": {"sample": "r == 60"},
    "domain": ["t >= 0", "t <= 100", "r == t", "t == r"],
    "conclusion": "t > 50",
})
assert proof.status == "entailed"
assert proof.domain_audit.status == "conditional"
assert proof.domain_audit.withdrawals[0].indices == [2, 3]
assert proof.domain_audit.withdrawals[0].counterexample["r"] == "60"
```

The named proof core is relative to the domain. For an entailed or domain-only proof with background formulas, the checker first retains only reviewed definitions and invariants and tries to falsify the conclusion with the named premises held true. It then finds maximal subsets of the original domain compatible with a false conclusion. Their complements give inclusion-minimal sets of formulas whose joint removal admits a counterexample. Duplicate encodings can require several removals together. Each set has its own concrete witness and zero-based indices. The search shares the proof budget and lists at most 64 sets. Inspect `complete` and `reason` before relying on an absence of results.

A classification in `FormalCheck.domain_reviews` refers to an exact formula. Use a mathematical justification for `definition` or `invariant`. The checker trusts that classification and cannot establish that a definition is appropriate for the application. `empirical` leaves the assumption subject to challenge. Promote a necessary empirical bridge to a separate claim and include it in both the step inputs and the translation's premises.

```json
{
  "domain_reviews": [
    {
      "formula": "t <= 100",
      "kind": "invariant",
      "reason": "t is the percentage of a nonempty fixed population with a binary response.",
      "evaluator": "Fictional reviewer",
      "reviewed_on": "2026-09-05"
    }
  ]
}
```

For a population change, explain the change in the step assessment's `scope_reviews`. The [survey example](../examples/survey.py) uses `{"field": "population", "basis": ["gap"], "reason": "The extra premise links the rates."}`. Every basis must be an existing premise or backing input. Scope comparisons use supplied populations, denominators, units, periods, scenarios, quantifiers, modalities, attribution and deadlines. An omitted field means inapplicable. Put unresolved fields in `meaning.unresolved`.

If the warrant says “renew the pilot provided that visitors return,” make returning visitors a separate premise and name it in the assessment with `"warrant_basis": ["returning"]`. The checker recognizes cues including “provided that,” “only if,” “unless” and “subject to.” It displays the conditions alongside the step's `backing` and any additional inputs named by the reviewer. These inputs must participate in the inference. A reviewer still needs to check that the named grounds actually establish each condition.

## Link causal evidence

Use `Review.causal_checks` keyed by inference ID. Its `result` accepts the serialized output of `check_causal`. A recorded result is a review input. It does not re-run an external statistical model.

```python
from holdsup import CausalReview, check_causal

checked = check_causal({
    "treatment": "program",
    "outcome": "attendance",
    "temporal_order": "reversed",
})
entry = CausalReview(
    result=checked,
    reason="The proposed cause occurred in May, after attendance rose in April.",
    evaluator="Fictional reviewer",
    reviewed_on="2026-09-05",
)
assert entry.result.status == "temporal_conflict"
review_fields = {"causal_checks": {"cause": entry.model_dump(exclude_none=True)}}
```

A temporal conflict or an opposing result rejects that inference even if the ordinary assessment passes. An unresolved attached check withholds approval. A reviewed `supports` decision needs a nonzero estimate consistent with `expected` (increase, decrease or either). An explicit `override` preserves the original result, the reviewer's reason, date and a warning. It cannot approve a failed ordinary assessment. A supported or overridden check still needs the graph's other inputs.

Use `findings` to name supporting evidence IDs. A withdrawn, successfully challenged, excluded or stale dependency disables the check. Record the investigation no earlier than those findings. Missing checks are flagged for the causal schemes `CAUSE_TO_EFFECT`, `CORRELATION_TO_CAUSE`, `CAUSAL` and `CAUSATION`, or conclusion kinds `causal` and `causation`.

Mark causal moves during extraction. Even when the scheme is left unspecified, the checker recognizes “caused,” “causes,” “resulted in,” “led directly to” and “was due to” in the conclusion. It skips this wording check for identified attributions and reported speech. [The optional model example](../examples/causal.py) illustrates the assumptions needed for an estimate.

## Compare readings

Pass `{"readings": {"alternative": {"description": "...", "argument": {...}, "review": {...}}}}` as the optional inspection query, using a real graph and review in place of the placeholders. Each reading can have its own `sources`. The primary reading is included automatically. For the standalone `compare` command, supply at least two readings and a shared target ID.

`stability` describes acceptance across supplied readings of the same target. A changed target, unresolved speaker, or uncertain equivalence is reported separately. `smallest_flips` compares only equivalent targets with completed checks. A review-only change can qualify. Read `differences` for all pairs, including changes in source revision, target meaning and local proofs. To review arbitrary claim pairs from different articles, use [identity comparisons](meaning.md). To test rival accounts of the same observations, use [competing explanations](investigation.md).
