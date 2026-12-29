# When two readers disagree about a rule

**The second reading helped on the target 24 but hurt on the last 42.** Across all 168 passages the matching rule recovered 85 net full passes and reduced false acceptances from 161 to 133. It lost 12 net correct verdict pairs. This retrospective comparison supports showing the disagreement to a reviewer. The package leaves both graphs intact.

[Experiment plan](plan.md) · [Fingerprints](inputs.sha256) · [Selection log and paired intervals](results.json) · [Complete dependency control](grounded/results.json) · [Compare the trees](../report.html)

## A pair of examples

* **A pottery classification depends on a local practice.** In Target `a05`, a maker counted a pot as a trial if both the glaze recipe and the kiln shelf were recoverable. If you withdraw that filing practice, knowing the recipe and shelf is insufficient on the author's reading. In all three checked graphs the step stayed available even when the practice disappeared. The other reader made that sentence a required premise. Switching recovered all 21 full passes.
* **A stamp is a fallible clue.** In `p2_5`, the writer once inferred the maker of a bowl from ownership of a stamp. Another line explains that the potters shared tools. The author used the first statement as the reasoning rule that the sharing observation challenges. The dependencies reader turned the rule into a separately required fact in two runs. Switching hurt fidelity.

In the [offline explorer](../report.html) select **Matching rule** to inspect the result. The passage note identifies the selected graph for each run. The [CLI example](../../../examples/rule-roles.json) shows the same distinction for a club's voting policy.

## Fixed procedure

Start with the checked reading. If it has a quoted warrant, request a second extraction with dependencies and certainty review. Look for the quoted sentence as an extra required premise of the same immediate conclusion, keeping the other stated inputs identical. The [matcher](../rule_match.py) uses unambiguous text locations and excludes reconstructed inputs, paraphrases and steps with backing. A match chooses the whole secondary graph in this experiment. A missing or ambiguous match keeps the original. Neither reader saw reference graphs or benchmark interventions. The alternative graph does not inherit the first reader's self-tests.

The procedure would have requested a second reading on 98 of 504 occasions across 35 passages, and selected it 37 times across 15 passages. These are counts of graphs. Each second reading has a separate certainty review. For measurement, all alternatives were generated, even on the 406 occasions when the procedure would skip them.

| Fixed procedure on 168 passages | Full | Exact paths | Correct verdicts | False accepts out of 2,502 | Decisive passes out of 1,956 |
|---|---:|---:|---:|---:|---:|
| Roles with certainty review | 53.02% | 67.57% | 85.36% | 171 | 990 |
| Dependencies with certainty review | 63.38% | 68.65% | 85.50% | 135 | 1,209 |
| Checked | 66.40% | 71.31% | 89.43% | 161 | 1,276 |
| Matching rule with dependencies | 68.75% | 73.26% | 88.81% | 133 | 1,326 |
| Any quoted warrant, use dependencies | 68.98% | 74.09% | 88.63% | 129 | 1,326 |
| Matching rule with roles | 68.23% | 73.30% | 89.47% | 141 | 1,308 |

For the planned match against checked, full fidelity rose by 2.35 points with a paired 95% passage interval of −0.40 to +5.30. Exact paths rose by 1.96 points (−1.22 to +5.13), and verdicts fell by 0.62 (−2.65 to +1.09). The change is concentrated in a few passages. All three intervals include zero. The broader switch had the best observed full score but also lost on more passages. Its full gain was 2.58 points with an interval of −0.81 to +6.10.

| Collection | Checked full | Matching rule full | Improved / tied / lost | False accepts before → after |
|---|---:|---:|---:|---:|
| Target 24 | 49.70% | 70.34% | 7 / 17 / 0 | 33 → 3 |
| Earlier 18 | 51.64% | 51.64% | 0 / 18 / 0 | 42 → 42 |
| First 42 | 86.48% | 84.89% | 1 / 39 / 2 | 11 → 9 |
| Mixed 42 | 41.93% | 43.52% | 2 / 40 / 0 | 70 → 67 |
| Latest 42 | 86.66% | 84.28% | 0 / 40 / 2 | 5 → 12 |

The four full-score losses were `t1_5`, `t2_1`, `p2_5` and `p6_3`. Across every set except the target, switching lost 19 net full passes. That dependence on the development collection is why the rule remains a diagnostic.

## What changed after the earlier studies?

The [three-way agreement analysis](../triage/README.md) revealed shared errors. We then tested this procedure on all five previously inspected sets. For a fair comparison we added the missing dependencies control for the latest 42, with the same three orders and independent reviewer. The late control adds 126 drafts and 126 reviews across 12 contexts to the [earlier count](../self-check/all.json). All 126 drafts were valid. Certainty review edited 42, kept 81 and failed on three, retaining those drafts. This extra arm scored 74.28% full, 79.04% paths and 92.26% on verdicts. It does not change the earlier experiments.

Each passage has equal weight over three runs. Paired intervals resample passages. The [study](../route_rules.py) chooses whole graphs so it can use the corresponding per-passage v1 trial counts exactly. The [independent check](verify.py) compares the package matcher with the frozen method on 1,008 pairs and directly scores the resulting selections.

```sh
d=research/next-reader
uv run --frozen python "$d/reader_study.py" check "$d/routing/grounded"
uv run --frozen python "$d/route_rules.py" --check
uv run --frozen python "$d/routing/verify.py"
uv run --frozen holdsup review-passages examples/rule-roles.json --rule-roles
```
