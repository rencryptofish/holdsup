# Which passages should a person read first?

**Three checked readings disagreed on 58 of the 168 passages.** Those 58 contained 756 of 1,068 failed interventions (70.8%) and 101 of 161 false acceptances. Reviewing about a third of the passages would have exposed most of the errors. It would still have left 312 missed interventions and 60 false acceptances outside review.

[Plan](plan.md) · [Every flag and outcome](results.json) · [Code](../triage.py) · [Source and trees](../report.html)

The [existing comparison API](../../../docs/reader.md#compare-complete-passage-readings) takes two or more graphs for the identical source. It reports a problem when claims, speakers, thesis or qualifications cannot be aligned. Given an alignment, it reports differences in the inference or objection links, even if the verdict is unchanged. Use the flag to request review. No reference graph, benchmark state or human judgment is needed to compute it.

```python
from holdsup import extract_with_checks, review_passages


def needs_review(text, reader):
    checks = [extract_with_checks(text, reader) for _ in range(3)]
    if any(not item.consistent for item in checks):
        return True
    panel = review_passages(
        {"readings": {f"draw{i}": item.argument for i, item in enumerate(checks)}}
    )
    return bool(panel.issues or panel.differences)
```

Use independent generations. Replaying the same response three times cannot reveal a disagreement. Each additional extraction can carry a cost. In the archived experiment, each reading came from a different isolated batch and the order varied.

| Comparison against a checked reading | Readings flagged | Full if flagged | Full if agreement | Failures flagged | False accepts flagged |
|---|---:|---:|---:|---:|---:|
| Next checked reading | 138 / 504 | 25.82% | 81.70% | 641 / 1,068 | 86 / 161 |
| Both other checked readings | 174 / 504 | 30.40% | 85.39% | 756 / 1,068 | 101 / 161 |
| Roles after certainty review | 364 / 504 | 59.90% | 83.30% | 914 / 1,068 | 133 / 161 |

For pairs we compared each of the three draws against the next in order, wrapping around. The triple flag is shared across all three readings of each passage. In 38 passages the triple flagged an alignment issue. In another 20, it flagged a link difference. The rates here are means over readings in each subset. The same passage can appear several times. The unchanged full score over all passages is **66.40%**. A filtered score cannot replace it.

## Shared errors

Three readings agreed and still failed every intervention on ten passages. Their [graph differences](../self-check/diagnosis.json) point to four local rules used as inference licenses (`a05`, `a06`, `a07`, `b11` in Target), four missing implicit claims (`a03`, `b02`, `e01`, `e03` in Earlier), an objection mismatch (`b03` in Earlier) and a different set of required premises (`t6_5` in First comparison). The [second-reader experiment](../routing/README.md) targets the first category.

On fresh explicit writing, the triple flagged eight passages containing 95 of 107 failures. On freely written prose, it flagged **all 21 passages**, giving no way to prioritize among them. On the target 24 it flagged just seven containing 95 of 248 misses. The mix of writing styles drives part of the overall separation. This is a retrospective analysis with the same model family, and it cannot measure whether a person would fix an error.

Run `uv run --frozen python research/next-reader/triage.py --check` from the repository root.
