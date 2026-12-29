# Planning an investigation

A check can matter even when answering it leaves the current verdict unchanged. A forecast might require **both** enough computing power and a credible way to turn that capacity into research progress. Verifying either one alone leaves the other question open. Losing either one could close every route.

Use `plan_checks` to compare answers on a graph. Use `compare_explanations` to test rival accounts against observations. Both reuse the analyzer's review, evidence cutoff, source policy and other settings. Neither estimates the probability of an answer.

## Which question could close a route?

The [expanded forecast](../research/sa-2026-12-28/README.md) has a reproducible, offline example. Run this from the repository root.

```sh
case_dir=research/sa-2026-12-28
work=$(mktemp -d)
uv run --frozen python "$case_dir/replay.py" --emit argument > "$work/argument.json"
uv run --frozen python "$case_dir/replay.py" --emit review > "$work/review.json"
uv run --frozen holdsup plan "$work/argument.json" \
  --review "$work/review.json" --as-of 2026-12-28 --require-bound \
  --timeout-ms 10000 > "$work/plan.json"
```

In the supplied reading none of 32 checks changes the initial `out` label by itself. Six checks come first because their answers matter to **both** sufficient conditions over the twelve unresolved switches.

| Question | Effect on the forecast under the supplied model |
| --- | --- |
| Can gains continue, productive copies be deployed, research be accelerated tenfold and gains generalize across fields? | Every supporting completion needs `sustain`, `deploy`, `compress` and `leap` on. |
| Does a data or sequential-work constraint bind? | Every supporting completion needs `data_wall` and `serial_limit` off. |
| Does benchmark performance transfer to expert judgment? | Withholding `transfer` closes the 2027 route. The later route still needs `start`, `expand`, `triple` and `finish`. The answer to `autonomy` can no longer affect acceptance. |

Here is how to inspect the saved inputs in Python. Set `work` to the directory containing the two JSON files above.

```python
from pathlib import Path
from holdsup import Analyzer, Argument, Review, plan_checks

def inspect_forecast(work: Path):
    engine = Analyzer(
        Argument.from_json((work / "argument.json").read_bytes()),
        Review.from_json((work / "review.json").read_bytes()),
        options={"require_bound": True},
        as_of="2026-12-28",
        timeout_ms=10000,
    )
    plan = plan_checks(engine)
    check = next(i for i in plan.checks if i.id == "transfer")
    branch = check.outcomes["unfavorable"]
    assert not check.changes_target and check.can_change_target
    assert branch.coverage == "some"
    assert branch.unnecessary == ["autonomy"]
    assert branch.witnesses["in"].replay(engine).claims["ready"].supporting_steps == ["finish"]

    both = plan_checks(
        engine,
        assume=[
            "sustain", "deploy", "compress", "leap", "transfer", "autonomy",
            "start", "expand", "triple", "finish",
        ],
        limit=128,
        timeout_ms=30000,
    )
    role = next(i for i in both.checks if i.id == "substitution")
    assert not role.changes_target and role.distinguishes_routes
    assert role.outcomes["unresolved"].support_trace["ready"] == ["ahead", "finish"]
    assert role.outcomes["unfavorable"].support_trace["ready"] == ["finish"]
    return plan, both
```

The higher limit in the second query lets the planner enumerate all 34 minimal withdrawal sets in this example. Fourteen remove a single input or inference and twenty remove a pair. The signed list has 53 sufficient conditions because some withdrawals can also disarm an objection. Check `both.complete` before interpreting either list as exhaustive.

When only `substitution` is withdrawn, the final step remains `leap`. The upstream change is visible in `changed_supports` and `support_trace`. The latter walks accepted claims and their live supporting steps and defenses. `direct_support` lists direct bases on that trace. A trace can use a granted premise. Read `branch.replay(engine)` to distinguish grants from evidence.

## Reading a plan

The default check for an unresolved claim or inference grants it for a favorable answer, withholds its direct basis or step for an unfavorable answer and leaves it open for an unresolved answer. A favorable answer to an **objection** may harm the thesis. For an already enabled gate the favorable answer leaves it in place. Withdrawing one basis leaves alternative inferences intact.

| Field | Question answered |
| --- | --- |
| `changes_target` | Do the three immediate labels differ with every other unresolved choice still off? Read each answer's `admissible` flag when there are constraints. |
| `can_change_target` | Can two answers yield different labels in admissible completions with the same other choices? `decision_witness` supplies a replayable pair when they can. |
| `required_answer` | Of the two conclusive answers, does only one still allow support while the other has admissible completions but rules support out? |
| `required_on`, `required_off` | Which switch settings hold in every supporting completion of the original query? `null` means no requirement set was established. An empty list means none of that sign are required. |
| `outcomes[answer].coverage` | Does the target hold in `every`, `some` or `no` admissible completions? `inconsistent` means none are admissible. `unknown` means the check did not finish. |
| `outcomes[answer].required` | After this answer, which remaining switch settings are now necessary for support? |
| `outcomes[answer].unnecessary` | Which remaining switches can no longer change acceptance? With linked choices and mixed outcomes this stays `null` because one answer may reveal another. |
| `review_questions` | Which source, objection, warrant or specialist judgments still deserve review? `withheld` marks issues that block use under the chosen settings. |

The `possibilities.conditions` list describes sufficient sets of positive and negative choices. Each answer's `routes` evaluates those original conditions. A condition **survives** if the remaining requirements still suffice, is **lost** if it no longer permits any supporting completion and is **weakened** if it permits both success and failure. Conditions can overlap. An overlapping second route can keep some assignments viable after the first inference disappears. Inspect `coverage` and `witnesses` for the full answer, including new possibilities opened by edits to previously fixed inputs.

The planner fixes the original candidate list across answers. `baseline_admissible` checks whether all original unresolved choices can remain off. Use `candidates`, `assume`, `withdraw` and `clauses` as in [scenario queries](queries.md). If a clause links two choices, one may be required even though changing just that choice would violate the clause. An inadmissible answer never counts as a demonstrated failure.

### Costs, judgments and limits

Pass a JSON query with `--query` or use keyword arguments. A custom `checks` mapping replaces the automatic list. The [serial work example](../examples/queries/serial.json) supplies a question and edits for each answer. Grants must pass the analyzer's ordinary eligibility checks. A blocked source or withheld inference needs a revised review before it can become available.

- `costs` assigns positive integer costs to switches or check IDs. Switches without a supplied cost default to one for scenario totals. For a custom check, `check.cost` can specify a separate nonnegative price, including a fraction such as `"3/2"`.
- `feasible` maps check IDs to booleans. `budget` is a per-check spending limit in the same units as the check costs. Unpriced checks retain `within_budget=null`. Costs and feasibility affect ordering only.
- Infeasible checks, over-budget checks and checks with a prohibited conclusive answer move down the queue. Among the rest, immediate changes come first, then checks of mandatory switches, answers that can rule out support, changes to live routes and other possible label changes. Known lower prices break ties before the count of affected items.
- `timeout_ms` bounds solver work across the plan. `limit` caps each scenario enumeration, including joint withdrawals when the baseline is accepted. Check `complete`, `partial`, `solver_checks` and `elapsed_ms`. A truncated list of cuts can coexist with exact answer coverage. Null outputs after a timeout leave the question open.

## Which observations separate competing explanations?

The [fictional library case](../examples/investigation/argument.json) asks why a library was full on Sunday. Recurring demand and a one-off festival both predict a full reading room and an outside queue. Those findings come from one log. The reports disagree about festival passes. A count on two ordinary Sundays could separate the two accounts.

```sh
case_dir=examples/investigation
uv run --frozen holdsup explanations "$case_dir/argument.json" \
  --review "$case_dir/review.json" --query "$case_dir/explanations.json"
uv run --frozen python "$case_dir/compare.py"
```

The [query](../examples/investigation/explanations.json) declares at least two alternatives, each with a description, an optional graph claim and a map from observation IDs to `present` or `absent`. Each predicted observation must be an available graph claim. Keep hypothesis IDs separate from the observations used to test them. An omitted prediction allows either result.

| Hypothetical review | Observation on the two ordinary Sundays | Compatible predictions |
| --- | --- | --- |
| Initial | Missing | Festival and recurring demand |
| Both days full | Present | Recurring demand |
| Seats available on at least one day | Absent | Festival |

Only a live, directly supported observation or an explicit unconflicted contradiction settles a prediction. Assumptions, derived consequences of the hypotheses, withdrawn support, conflicts and missing evidence all stay open. The outcome `absent` needs a reviewed adverse finding. A graph label of `out` alone is insufficient.

`fits` separates matches, mismatches, conflicts, unresolved observations and omissions. Each pair of explanations lists shared and opposing predictions and observations favoring each side. `shared_families` exposes common evidence sources. After feasibility and the spending limit, tests are ordered by how many still-compatible pairs make opposing predictions, then by cost. The test's `purpose` distinguishes new measurements from reconciling conflicts or verifying an independent basis. `if_present` and `if_absent` show the remaining alternatives if only that observation were settled. `if_unresolved` retains the current alternatives. The [Python example](../examples/investigation/compare.py) instead reruns complete reviews independently through `compare_explanation_readings` and flags changed observations, compatibility and claim definitions. A saved result supports `result.replay(engine)` with the original inputs.

`single_compatible` means only one submitted prediction table survived. The alternatives may coexist, additional explanations may be missing and a declared prediction may itself be mistaken. Check `fits[name].graph_status` separately for support for a hypothesis in the graph. Causal identification still needs an appropriate comparison and explicit assumptions.
