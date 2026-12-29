# Queries for a reviewed argument

[Quick start](../README.md) · [Extraction contract](inputs.md) · [Evaluation rules](semantics.md) · [Worked case](../examples/situational-awareness/README.md)

The default analysis needs a structured `Argument`. Every other input is optional. A proof, a review of a passage, and a forecast about the world answer different questions. Start with the narrowest query that answers yours.

## Trust a review

Use stable IDs to edit a graph. After checking the extraction and its review, issue a binding explicitly. Keep the old review file. Running `analyze`, `audit`, `validate` or any scenario search never writes or renews a binding.

```sh
uv run holdsup example > argument.json
uv run holdsup example review > review.json
uv run holdsup bind argument.json --review review.json --reviewed-on 2026-12-28 > checked.json
uv run holdsup audit argument.json --review checked.json --require-bound
uv run holdsup analyze argument.json --review checked.json
```

The Python equivalents are `bind_review(argument, review)` and `audit_review(argument, checked)`. The saved review retains the original decisions. A dependency map holds SHA-256 content revisions for the relevant claims, warrants, backing, translations, source snapshot, evidence links and review policy. Source passages are normalized only for whitespace. Review questions are editorial and do not affect the hash. A new source snapshot requires fresh review of the stated claims that depend on it. Store an external record or dataset revision in `snapshot` to distinguish updates behind the same URL. HoldsUp never follows the URL.

| Revision state | What happens |
| --- | --- |
| `unbound` | Legacy findings can still be evaluated. There is no historical receipt to compare. |
| `current` | The recorded dependencies match. This says nothing about the reviewer's accuracy. |
| `stale` | Changed, missing or added records are listed. Affected decisions are withheld and the graph is reevaluated with independent routes intact. |

`--require-bound` rejects either a stale or an unbound review. Without that flag, inspect `audit.revisions.stale` and `affected_claims` before drawing conclusions. Withholding a negative decision can also restore a positive route. After a real re-review use `bind_review(..., replace=True)` or `bind --replace`. Keep receipts under reviewer control. They detect changes and provide no identity authentication.

Use `Argument.from_extraction(..., source=...)` to verify quotations against text supplied independently. `check_grounding(argument)` reports character offsets, the actual span, attributed speaker and issues per claim. A prefix or suffix must be immediately adjacent to the selected quote. Ambiguous spans cannot be bound. Structured meanings can specify exact decimal values or an interval such as `{"lower":"2","upper":"3"}`. Unknown and inapplicable fields differ. List unresolved fields explicitly, for example `{"subject":"survey","unresolved":["population"]}`.

The English grounding checks look for conflicting measurements, narrowed ranges, changed dates, negation changes and some increases in scope or certainty. For instance, they distinguish “at least 2 GW” from “exactly 3 GW” when the source says “2–3 GW.” The `speaker` field records the proposed attribution and `source_speaker` records a speaker found in the passage or source metadata. Findings marked `conflict` withhold the claim. Findings marked `review` request inspection. These are heuristics. A source can accurately quote another speaker who is wrong. Use separate claims for the attribution and for what the speaker asserts.

## Link arithmetic across steps

The [power review](../examples/situational-awareness/power.review.json) uses `consumption` in the calculation and `cluster` in the comparison. Both names bind to the same claim and quantity. Here is the downstream binding.

```json
{
  "cluster": {
    "claim": "energy",
    "quantity": "annual_consumption",
    "unit": "TWh",
    "period": "365-day year",
    "scenario": "continuous_10gw"
  }
}
```

Place this object in `checks.compare_washington.bindings`. A quantity binding must use a numeric symbol in the formula for its claim. For a Boolean symbol, supply `claim`, `period` and `scenario` without a unit. The optional `atom` key defaults to the claim ID. The quantity key defaults to the claim ID. Reuse it only within the same measurement and interpretation. A local GWh reading could supply this `conversion` inside the binding to reach the TWh reference frame.

```json
{
  "unit": "TWh",
  "period": "365-day year",
  "scenario": "continuous_10gw",
  "factor": "0.001",
  "offset": "0",
  "reason": "One TWh contains 1,000 GWh."
}
```

The canonical value is `factor * local + offset`. This is an explicit modeling assumption. The solver cannot verify the physical interpretation of your conversion. It checks the agreement of scopes, structured numeric relations and the joint consistency of each route. It also tests whether the producer's translated conclusion implies the consumer's premise. Overlapping ranges alone are insufficient.

For a claim with an explicit numeric, interval or Boolean `meaning.value`, supply a binding in every formal step that uses it. For a numeric scalar, the default relation is equality. The checker also understands `at least`, `at most`, `less than`, `greater than` and the corresponding mathematical operators in ASCII. Use an interval for a range. An unrecognized numeric relation or mismatched binding blocks the route and leaves the local proof visible.

Suppose a meter establishes a range of 2–3 GW. A premise of at least 2 GW is safe. Exactly 3 GW needs a stronger derivation. A route that uses such a derivation lists the claim in `path.refinements`. If that derivation is withdrawn, a direct grant of the original range cannot replace it.

Inspect `steps[id].chain.paths` for the required upstream gates and exclusions. A formal-to-formal quantity handoff with missing or conflicting bindings cannot use that route. Independent direct evidence or another compatible inference can still establish the input. Purely local proofs are shown separately. If each intermediate has only one formal producer, a consistent full derivation can certify simpler alternatives that only drop formulas. The audit marks this with `covers_subsets`. Where alternatives require separate checks, the search inspects up to 256 candidate paths per formal step within its time budget. Untested paths are withheld. Incomplete checks appear in `context.incomplete_checks`.

## Compare evidence

Each finding can carry `id`, `family`, `collection_period`, `available_on`, `scope`, `evaluator`, `reviewed_on`, `snapshot`, `quote` and `note`. Its `stance` applies to the named claim. The family falls back to `origin` and then `source`. Give a finding an ID to challenge it.

```json
{
  "challenges": {
    "citation_review": {
      "finding": "attendance_record",
      "ruling": "upheld",
      "reason": "The quoted row counts loans instead of visits."
    }
  }
}
```

Only an upheld challenge removes a finding on challenge grounds. Open or dismissed challenges remain visible. A [source requirement](sources.md) can independently exclude a finding whose citation or stance is unverified. Use `via` on an objection when the relevance of the attack needs its own inference. Use `backing` for a disputed warrant that needs independent support.

A `ReviewOptions` file passed with `--options` controls the retrieval date, withdrawals, view and conflict policy. The default conservative policy gives negative evidence a veto. Under `source_priority`, larger ranks win and unranked families have rank zero. Ties across stances fall back to the conservative policy. Only decisive findings participate. Counts never determine priority.

```python
from holdsup import compare_policies

argument = {"thesis": "visits", "claims": {"visits": {"proposition": "Visits rose."}}}
review = {"evidence": [
    {"claim": "visits", "source": "Table", "family": "logs", "stance": "supports"},
    {"claim": "visits", "source": "Story", "family": "news", "stance": "contradicts"},
]}
reports = compare_policies(argument, review, {
    "base": {},
    "prefer_logs": {"mode": "source_priority", "priorities": {
        "logs": {"rank": 2, "reason": "The full table covers the stated period."}
    }},
})
assert reports["base"].verdict == "conflicting"
assert reports["prefer_logs"].verdict == "supported"
```

`audit.findings` keeps positive, negative and excluded observations. `audit.policy_decisions` explains the override. The review's `policy` names the standard under which its findings were made. Changing it invalidates bound records. Comparing evidence-selection policies as query options leaves that original standard intact.

Use `Analyzer(argument, review, as_of="2024-06-30")` to remove future statements, steps, challenges, checks, evidence, and recorded grants before eligibility is computed. The cutoff is inclusive and applies to known availability and review dates, including a dated binding. `event_on` dates the event itself. Record provisional review choices with individual dates or layer tags in `grant_details`, keyed by entries in `assumptions`. For older evidence, `date` can be a year, month or day. Partial dates use the last day of that period. Undated records are listed and included by default. Set `undated="exclude"` for a strict cutoff.

`withdraw_families=["metr_2026"]` removes all findings in the family plus items declaring that family in `depends_on`. `withdraw_findings` removes selected links. A surviving undated claim can still be granted. Date the underlying claim or step itself to exclude a later probe from a historical reconstruction.

## Compare readings

- `compare_views(argument, review)` returns `as_argued` (author layer), `with_external` (adds external records) and `with_repair` (also adds repairs). Author-layer findings can review premises in the author's reasoning. Mark independent support or later routes `external`. Mark an added repair `repair`. The default for legacy inputs is `author`.
- For a replacement, supply a `Repair` with a separate `argument`, `review`, `description` and `scope_cost`. Results list exact edits. The original target ID stays stable even if the replacement narrows the sentence. The power example uses this to check the corrected Oregon value. The caller supplies the cost in scope.
- `compare_readings(readings, target="...")` or `holdsup compare readings.json` evaluates each complete reading independently. Read `stability` and `target_meaning` before attributing a flip to changed reasoning. `smallest_flips` compares supplied pairs with equivalent targets and completed checks, preferring unchanged reviews and source revisions and then fewer edits. Changing a review alone can flip acceptance. Arrays count as one field. The comparison never invents hybrids or weights a reading by sampling frequency. `unchanged_proofs` flags translations that stayed the same while a related claim changed. Test stronger alternatives by changing one field, such as a deadline, speaker, population or modality, in a separate reading.

## Ask what survives

```python
from pathlib import Path
from holdsup import Analyzer, Argument, Review

base = Path("examples/situational-awareness")
argument = Argument.from_json((base / "trajectory.json").read_bytes())
review = Review.from_json((base / "trajectory.review.json").read_bytes())
engine = Analyzer(argument, review)
result = engine.robust(target="agi_2027")
assert result.complete and result.coverage == "some"
assert result.conditions[0].off == ["data_wall"]
example = result.minimum_cost.replay(engine)
assert example.claims["agi_2027"].label == "in"
```

`robust` answers a decision question before enumerating explanations. Supply `explain=False` or `--decision-only` for just coverage and examples. Use `goal` to ask about `in`, `out`, `undecided` or `not_in`. The last combines out and undecided.

| Output | Interpretation |
| --- | --- |
| `coverage` | The goal holds in `every`, `some` or `no` allowed completions. `inconsistent` means there is no allowed completion. `unknown` means the decision was unfinished. |
| `minimal` | Inclusion-minimal sets of edits achieving the goal with other switches off. |
| `mandatory` | Switch values shared by every allowed winner, including those already imposed by the clauses. They need not suffice together. |
| `conditions` | Minimal partial assignments guaranteeing the goal with all other allowed switches free. An off-switch withholds a grant. It does not establish the proposition's negation. |
| `minimum_cost` | Lowest total cost from the all-off setting to an allowed assignment satisfying the goal. |
| `closest_pair` | Two allowed scenarios with opposite goal outcomes, minimizing the cost of the switches that differ. |
| `complete` and `partial` | Whether all requested results were obtained. A coverage decision can be exact while explanation lists are incomplete. |

Use `assume` and `withdraw` for fixed edits. A withdrawal removes a direct basis or step. Use `candidates` for possible grants and `withdraw_candidates` for possible removals. Default candidates are unresolved leaves, unresolved claims left without a viable local route, and open defeasible steps. Explicit grants of intermediate claims bypass upstream inferences. The report distinguishes direct grants from inferences. Costs are positive integers with default 1. A shared ID is charged once.

A `clauses` list is conjunctive. Each clause requires at least one listed `on` switch to be active or one `off` switch to be inactive. For example `{"on":["sustain"],"off":["transfer"]}` requires sustain whenever transfer is granted. In contrast a returned `Condition` requires **all** of its signed literals. At least one admissible completion must satisfy it. Counterexample-guided enumeration can find overlapping guarantees. Worst-case output is exponential. Default `limit` is 32 per list and the default query budget is 2 seconds.

`engine.withdrawals(target="engagement")` on the institutions graph searches all enabled relevant gates for minimal joint losses. A two-route claim can survive every single withdrawal. `Scenario.replay(engine)` checks the input revision and recomputes the label with the grounded solver. Use the same input and options. The query result records the target, fixed choices, candidate policy, costs, constraints, scope, solver calls, elapsed time and completeness.

## Choose a question

Run these self-contained examples from the repository root. For each command, `holdsup schema NAME` prints its input contract. Each command accepts one `-` path for standard input.

```sh
case_dir=examples/situational-awareness
uv run holdsup bounds examples/queries/bounds.json
uv run holdsup plan "$case_dir/trajectory.json" --review "$case_dir/trajectory.review.json" \
  --query examples/queries/serial.json
uv run holdsup probability "$case_dir/trajectory.json" --review "$case_dir/trajectory.review.json" \
  --query examples/queries/population.json
uv run holdsup forecasts examples/queries/forecasts.json --registration examples/queries/registration.json
uv run holdsup forecasts examples/queries/forecasts.json --svg > calibration.svg
uv run holdsup decision examples/queries/decision.json
```

### Deduction and precision

`check_entailment(check)` keeps the historical `status` field and adds `feasibility`. The premises must first be consistent. `witness` satisfies the conclusion. `counterexample` satisfies its negation. The status `counterexample` includes both `possible_either_way` and `ruled_out`. A central estimate cannot be deduced from feasibility alone.

`bounds(check, expression, given=[...], require_conclusion=True)` restricts the search to the side where the conclusion holds. By default it searches the premises and domain only. Endpoints are exact strings. A strict or infinite endpoint has `attained=False` and no witness. `compare_precision(check, premise, readings)` replaces one premise with each supplied formula. A change between feasible and impossible outcomes is visible in `sensitive`. Specify the threshold explicitly. There is no default numerical tolerance for “about”.

### Induction and causation

`compare_rates` takes a named outcome, period and two groups with event counts, observation counts, definitions and evidence families. It returns each rate, the difference, the ratio if defined and any shared or repeated origins. This is descriptive. It supplies neither a sampling error model nor evidence of causation.

`check_causal` audits temporal order, alternatives, intervention contrast, data source and identifying assumptions. The CLI can report missing inputs. Estimation is available only in Python with a caller-supplied model. The optional [DoWhy example](../examples/causal.py) uses a known synthetic effect and verifies that hiding the common cause blocks estimation by the selected method.

```sh
uv run --isolated --python 3.12 --with dowhy==0.14 python examples/causal.py
```

The adapter checks the treatment and outcome against the identified estimand before invoking backdoor regression or matching. `not_identified` is limited to this route. Other identification strategies may exist. The supplied graph, measurement design and identifying assumptions remain subject to review. The [DoWhy workflow](https://www.pywhy.org/dowhy/main/getting_started/index.html) also describes refutation tests that can be run separately.

### Review uncertainty

`probability_bounds(engine, query)` requires a named population of reviews, an explicit list of candidates and at least one constraint. It creates one nonnegative mass per allowed scenario, sums them to one and optimizes total mass where the target is accepted. A marginal can be an exact value like `"4/5"` or an interval like `{"lower":"0.7","upper":"0.9"}`. Quoted decimals and fractions preserve precision. The same syntax works for a joint or conditional constraint.

```json
{
  "population": "Hypothetical reviewers using the same evaluation",
  "target": "agi_2027",
  "candidates": ["sustain", "transfer", "autonomy"],
  "marginals": {"sustain": "4/5", "transfer": "4/5", "autonomy": "4/5"},
  "constraints": {
    "paired": {
      "event": {"on": ["autonomy"]},
      "given": {"on": ["transfer"]},
      "minimum_given": "1/2",
      "probability": "9/10",
      "rationale": "Illustrative shared evaluation assumption."
    }
  }
}
```

An unconditional joint event lists both switches in `event.on`. A conditional event requires a positive lower bound on the conditioning mass. An inconsistent specification returns conflicting constraint names. Endpoint distributions contain grounded scenarios and exact masses. `distinguishing_measurements` lists marginals and pairs that differ between those two distributions. Measuring them can exclude a displayed witness, although other distributions may attain the same bound.

`independent=True` asks for the product model in addition to the bounds. It requires point marginals on every switch. Incompatible products are reported separately. Counts of assignments have no default probability interpretation. The default ceiling is 1,024 allowed scenarios and the default budget is ten seconds. A world limit or timeout prevents a complete estimate. The result describes support in the named review population. It says nothing by itself about how likely AGI is, or whether the reading is faithful.

### Resolved forecasts

`score_forecasts` takes a `ForecastStudy` with a registration date and baseline rule, a held-out start date and a scoring cutoff. Each forecast needs an observable event, deadline, observation protocol, resolution source, evidence cutoff, issue date, event probability and baseline probability. The qualitative modality remains separate. Pass an archived `ForecastRegistration` as `registration=` or `--registration` to compare event definitions, baseline probabilities, enrolled IDs, split, training date and bin count with a separate record. An omitted or redefined held-out event fails the check. The result reports `matched` when a separate registration agrees and `declared` when only dates in the study were supplied. The caller is responsible for keeping a contemporaneous record. The software cannot authenticate its date.

Earlier, future and unresolved predictions are listed as exclusions. The baseline and model use the same scored events. Brier loss is the mean squared difference between the predicted probability and the binary outcome. Positive `brier_improvement` means lower loss than the baseline. Calibration bins compare mean predictions with observed frequencies and include counts. No scores are produced without a resolved held-out event. The [fixture](../examples/queries/forecasts.json) is synthetic. Eight scored events demonstrate the calculation and are far too few for empirical calibration claims.

### Decisive checks

`plan_checks(engine)` reports shared inputs, active objections, acceptance scenarios and joint withdrawals. For a specific check, supply its question, kind, feasibility, cost and the `assume` or `withdraw` edits for favorable, unfavorable and unresolved answers. “Favorable” supports the proposition being tested, including an objection. Withdrawing a suspected obstacle need not prove the favored conclusion. In the [serial-work example](../examples/queries/serial.json), more than ten percent sequential work blocks the fixed-work compression model. The other two responses leave the independently granted compression premise where it was.

The queue first accounts for feasibility, budget, and whether both answers are admissible. It then favors immediate changes, conditions shared by every supporting completion, and other checks that can eliminate or distinguish routes. Costs, affected items and IDs break ties. Unknown feasibility stays visible. See [investigation and competing explanations](investigation.md) for branch witnesses, questions a reviewer must resolve, and the forecast example. This ordering uses no probability estimates.

`evaluate_decision` needs explicit goals, affected parties, a utility unit, state probabilities, feasible actions and payoffs. Each test specifies its cost and response probabilities conditional on each state. Include an inconclusive result where appropriate. For every response, HoldsUp computes the posterior, selects the highest expected utility action and averages over response probabilities. Subtracting the current best utility and test cost gives `net_value`. The output preserves ties, zero-probability responses, infeasible tests and the binary-state thresholds where the preferred action changes. Tests are evaluated one at a time.

The [synthetic library choice](../examples/queries/decision.json) favors retaining hours above a one-fifth probability of need. Its survey has a net value of three quarters of a fictional utility point. An uninformative test loses its cost. These inputs are illustrative value judgments, independent of the library argument's support label.

