# What did the request for tests add?

The large gain against roles came from a different reading workflow. To isolate one change, we removed only the request for evidence tests from the [checked prompt](../../../src/holdsup/data/checked.txt), retaining the interpretation and graph. The shorter task used new isolated GPT-6.3 Astra contexts, the same three orders and the same text. Both columns use first submissions. No correction was necessary. All answers were valid.

[Plan](plan.md) · [Explicit results](prospective/results.json) · [Mixed results](validation/results.json) · [See the readings](../report.html)

| Collection | Metric | Without tests | With tests | Change in points | Paired 95% interval |
|---|---|---:|---:|---:|---:|
| Explicit 42 | Full | 79.72% | 86.66% | +6.93 | −1.32 to +15.67 |
| Explicit 42 | Exact paths | 83.69% | 93.69% | +10.00 | +3.23 to +17.61 |
| Explicit 42 | Verdicts | 95.45% | 98.45% | +3.00 | +0.26 to +6.22 |
| Mixed 42 | Full | 41.94% | 41.93% | −0.01 | −7.02 to +7.03 |
| Mixed 42 | Exact paths | 44.80% | 47.47% | +2.67 | −4.65 to +10.13 |
| Mixed 42 | Verdicts | 68.99% | 74.33% | +5.34 | +1.10 to +9.72 |

**The strongest signal is better path recovery on explicit prose.** For full fidelity on those 42, nine passages improved, 31 tied and two regressed. False acceptances fell from 26 to 5 among 645 negative endpoints. Full passes on decisive trials rose from 375 to 425 of 489. Serialized responses grew from 158,018 to 209,609 characters.

On the mixed set, six passages improved, 28 tied and eight regressed. False acceptances fell from 72 to 70 of 555 and decisive passes rose from 170 to 172 of 459. Answer length grew from 170,179 to 214,429 characters. On the separately interpreted half, full fidelity fell from 14.10% to 6.61%, even though verdict agreement rose from 50.30% to 57.60%. On the jointly written half, full fidelity rose from 69.79% to 77.25%.

Changes use unrounded scores. Intervals resample passages, keeping the three orders together. This retrospective test uses the same model family as the authors. It gives limited evidence that writing tests helps beyond the other prompt changes. It gives no evidence that the optional repair caused the gain.

```sh
d=research/next-reader
uv run --frozen python "$d/ablate.py" check prospective
uv run --frozen python "$d/ablate.py" check validation
```
