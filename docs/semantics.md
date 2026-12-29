# How HoldsUp evaluates support

[Quick start](../README.md) · [Input guide and formal language](inputs.md)

The unit of evaluation is a **claim in a particular argument and review**. The same claim may have direct evidence, one or more independent arguments, and objections. A verdict describes whether those reasons survive under the selected assumptions.

## Reading a report

Start with `verdict` and `claims[thesis]`. Follow `supporting_steps` to see surviving reasons or `incoming_steps` to inspect every proposed route. Each step has a local check, its missing inputs and any active objections. An objection can itself depend on other steps. The report retains the source, active inputs and evidence audit. Inspect `audit.revisions.status`, `audit.excluded`, `context.incomplete_checks` and `sensitivity.complete` before using a verdict. Unbound legacy inputs cannot support a historical revision check.

Check `warnings` for claims and steps with no path to the thesis, copied evidence and translation problems. A list of verified claims never creates an inference between them.

| Claim verdict | Meaning |
| --- | --- |
| `supported` | Accepted now and in the baseline with all explicit assumptions removed. The available routes may differ. |
| `conditional` | Accepted now, but the baseline lacks support. |
| `unsupported` | No available basis establishes it. Its opposite can also be unsupported. |
| `defeated` | An active objection targets the claim or its direct basis and the claim is out. |
| `undecided` | Grounded evaluation cannot resolve a cycle or a dependency on one. |
| `contradicted` | Negative evidence with no positive evidence or surviving derivation. |
| `conflicting` | Both evidence directions are present, or negative evidence conflicts with an otherwise surviving inference. |

The lower-level `label` takes values `in`, `out` and `undecided`. The `without_assumptions` label removes both review assumptions and scenario assumptions while keeping explicit withdrawals fixed. For example, if a lost route is replaced only by granting a premise, the surviving support is conditional.

When a relevant solver check times out or the formal path search is incomplete, the report describes the routes established so far. The verdict is provisional. Sensitivity results are withheld and the scenario and probability queries return `unknown`. Checks on unrelated branches do not prevent a query about an independent target.

## Local decisions

**Evidence.** A `supports` finding enables the direct basis for its claim. An `insufficient` finding has no effect on other findings. A `contradicts` finding withholds the whole claim, including other derivations. This conservative conflict policy never chooses between sources by vote. Findings for one claim sharing a `family`, legacy `origin` or fallback source produce a warning. A challenge against one `finding` can remove that link alone. [Source priorities](queries.md#compare-evidence) can select a different outcome. The audit preserves both positions.

**Defeasible steps.** A reviewer must pass relevance, sufficiency and warrant for approval. Any failure rejects the step. Missing or unresolved grades leave it open. Review the inference assuming its inputs are true. The graph separately checks whether those inputs are available.

**Necessary steps.** A step needs an explicit translation and an `entailed` result. An explicit failed grade can still reject the step. Passing grades cannot replace a missing proof. A missing check or `unknown` result leaves the step open. A rejected step removes one route to the conclusion. It supplies no evidence against the conclusion itself.

| Logic result | Test |
| --- | --- |
| `inconsistent` | The domain and premises cannot be true together. |
| `counterexample` | The solver found values satisfying the domain and premises with a false conclusion. |
| `vacuous` | The domain alone implies the conclusion. Check for a hidden assumption or tautology. |
| `entailed` | The premises are consistent, no counterexample exists and the domain alone is insufficient. |
| `unknown` | The solver did not establish a result within its budget. |

The separate `feasibility` value reports `required`, `possible_either_way`, `ruled_out`, `inconsistent` or `unknown`. The checker asks about consistency and then both signs of the conclusion. `witness` satisfies the conclusion and `counterexample` falsifies it. Both may exist. `domain_only` flags a domain that settles either side by itself. A domain-only proof cannot approve a step.

`core` names a subset of premises sufficient for a proof or inconsistency together with the domain. It need not be the smallest or only such subset. All declared inputs are still required by the argument. For integer variables, witness values are integers. For real variables, exact rational values are strings such as `"1/3"`. Different Z3 versions can return different valid witnesses or cores.

An entailed check warns when a premise repeats the conclusion's parsed formula or the proof omits a declared input. A restatement is logically valid but provides no independent explanation. These warnings invite a review of the encoding and leave the proof status unchanged. The structural comparison cannot recognize every equivalent paraphrase.

## Combining reasons and objections

Each step needs **all** its inputs, including any backing. A claim needs **at least one** direct basis or incoming step. There are three objection targets.

| Kind | Target | What can still survive |
| --- | --- | --- |
| `undermine` | A claim's direct basis, including a provisional grant | Independent derivations of that claim |
| `undercut` | One step | Other steps to the same conclusion and the original premises |
| `rebut` | A claim across all routes | Other claims and the steps considered on their own |

Enabled edges represent effective challenges once their source claim is accepted. When `via` is specified, that inference must also be accepted. An objection from an undecided claim can leave its target undecided. Rebuttals are directed. Represent mutual exclusion using both directions if that is what the debate warrants. No preference ordering, numerical weighting or automatic inference of contrary propositions is applied.

[Strict review](inspection.md) can withhold sources, warrants, assumptions and attacks before compiling the graph. An explicit failed objection judgment removes the edge even under ordinary review. An admitted objection still needs its grounds. A supplied contradictory causal result can reject a step even when its ordinary grades all pass. A formal proof and a step's eligibility remain separate, so an entailed translation can have an open local assessment. The same compiled gates are used for evaluation, scenario search, probability queries and investigation planning.

### Grounded solver

`Framework(arguments, defeats).grounded()` accepts pairs in `(attacker, target)` order. An argument enters when all attackers are out. It goes out when any attacker enters. Start with unattacked nodes and explicitly disabled nodes. A queue propagates these decisions until nothing else can be decided. Remaining nodes stay undecided. A disabled node behaves as if it had an extra unattacked opponent.

```python
from holdsup import Framework

graph = Framework(
    ["reason", "objection", "reply"], [("objection", "reason"), ("reply", "objection")]
)
assert graph.grounded()["reason"] == "in"
assert graph.grounded(disabled=["reply"])["reason"] == "out"
```

The [compiler](../src/holdsup/grounded.py) translates the structured input into an attack graph. A node with incoming attackers computes a three-valued NOR. With one attacker it computes negation. These are the equations for a claim `c` and step `s`, with enabled gates determined by the local checks.

```text
basis(c)   = enabled(c) AND NOT any accepted underminer of c
missing(c) = NOT (basis(c) OR any accepted step concluding c)
claim(c)   = NOT (missing(c) OR any accepted rebutter of c)
negated(c) = NOT claim(c)
step(s)    = enabled(s) AND NOT (any negated input of s OR any accepted undercutter of s)
```

Contradictory evidence and high-confidence extraction conflicts additionally force the claim node out. A formal chain can require a compatible combination of upstream gates. The equations use the grounded treatment of unknowns throughout. For example, one accepted alternative can suffice even while another route is undecided. An unresolved rebutter can still block acceptance.

The base compiler allocates four nodes per claim and one per step. Explicitly contested challenges and conditional arithmetic paths can add auxiliary gates. Each grounded pass takes **O(V + E)** time and space in that graph. It shares intermediate claims across all uses. Ordinary support and objection graphs need no enumeration of proof paths. Joint numerical checks separately inspect a bounded number of compatible derivations. Validation, formal checks, report construction and optional scenario searches are separate work.

This is a specific evaluation policy built on [grounded semantics](https://www.cambridge.org/core/journals/knowledge-engineering-review/article/abs/an-introduction-to-argumentation-semantics/B168A719570B2DBB29CAB4EF1451CD0F). It borrows the distinction between premises, inferences and attacks from structured argumentation. It implements a smaller rule set than full ASPIC+. The [differential tests](../tests/test_grounded.py) use PyArg as an independent reference.

## What could change the outcome?

`assume` grants a claim's direct basis or an open defeasible step. A grant leaves missing inputs and objections intact. It cannot grant the thesis, override a negative finding or a failed review, or bypass a necessary check. In particular, granting an intermediate claim supplies an independent premise. The earlier failed step remains failed.

- `minimal_assumptions` lists the discovered inclusion-minimal sets of **additional** grants that would put the thesis in, restricted to the named candidates. One set may contain more items than another if neither contains the other. `[[]]` means the current scenario already succeeds. `[]` with complete search means no tested combination works. `null` indicates a skipped search.
- Default candidates include open defeasible steps and unresolved leaf claims relevant to the thesis, including potential defenses. A claim whose incoming steps all failed their local checks can also be tested independently. Supply `candidates=...` or repeat `--candidate ID` to target a different set.
- `pivotal_withdrawals` reports the new thesis label for each single withdrawal that changes whether the thesis is accepted. Withdrawing a claim removes its direct basis only. A still-valid independent route can preserve it. Withdrawing an objection's basis can restore acceptance.
- The symbolic search slices the graph at the target, folds fixed gates and computes acceptance and defeat expressions. Within each strongly connected component, start disabled gates out and other gates undecided. Use simultaneous rounds of the grounded update, at most the component size. This preserves undecided attack cycles.
- To find an inclusion-minimal explanation, ask for a winning assignment and look for any strictly smaller winning subset with the other switches off. When none exists, block that set and all supersets. Extra assumptions can activate objections. The solver makes no monotonicity assumption.
- The default report returns up to 64 additional grant sets within the solver budget. Single withdrawals retain a separate limit of 4 million estimated graph visits. `skipped` and `complete` expose any omissions. Use `explore=False` or `--no-explore` to disable both. For decision-only queries, signed guarantees, witnesses and weighted edits see [robust support](queries.md#ask-what-survives).

`next_questions` leads with the items in the smallest successful alternatives and then lists other relevant unresolved checks. It is a review queue. Neither a question nor the convenience of a short alternative measures probability, cost or real-world importance.
