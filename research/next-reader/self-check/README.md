# How far can a reader get by testing its own interpretation?

**A checked reading scored 86.66% on 42 fresh, explicit passages.** The previous roles reader with certainty review scored 56.84% on the same texts. All 126 checked graphs predicted every one of their 809 invented verdicts on the first submission. They still missed 107 of the 789 external tests. A reader can overlook an objection, test only cases where the omission is harmless and be internally consistent.

[Experiment plan](plan.md) · [Prospective results](prospective/results.json) · [Diagnostics plan](diagnostics.md) · [All five collections](all.json) · [Interactive comparison](../report.html)

## What the reader saw

We sent the source text and [instructions](../../../src/holdsup/data/checked.txt) to isolated GPT-6.3 Astra readers at medium effort. Each supplied a short interpretation, a graph and hypothetical grants with predicted outcomes. There were no demonstrations, answer keys, external evidence states or certainty reviews in this arm. Readers could use local code for mechanical checks. The [package](../../../docs/reader.md#check-the-graph-against-the-readers-own-examples) ran the solver against those grants and the proposed steps. It allows one correction upon failure. Each grant expires with its test.

The comparison used three predetermined shuffles in six contexts of 21 passages for each draft method. Roles used six worked examples and another six contexts for certainty review. The authors of the [fresh passages](../prospective/plan.md) wrote down their intended structures themselves. The design and [method fingerprints](../frozen/README.md) preceded extraction. The experiments use Codex agents and do not measure hosted request latency, token usage or price.

| On the new 42 | Roles after review | With speaker edits on a copy | Checked |
|---|---:|---:|---:|
| Full fidelity | 56.84% | 65.36% | 86.66% |
| Exact paths | 84.32% | 84.32% | 93.69% |
| Correct verdicts | 96.73% | 96.73% | 98.45% |
| Full passes | 450 / 789 | 518 / 789 | 682 / 789 |
| Passes where acceptance changes | 276 / 489 | 320 / 489 | 425 / 489 |
| Negative endpoints falsely accepted | 16 / 645 | 16 / 645 | 5 / 645 |

Across the three orders, checked fidelity was 85.03%, 89.12% and 85.83%. Against roles, 24 passages improved, 15 tied and three regressed (`p3_5`, `p3_7`, `p6_4`). The 95% paired intervals in points were +17.80 to +41.76 for full fidelity, +3.29 to +16.25 for paths and −0.57 to +4.23 for verdicts. These intervals resample 42 passages, with all three orders kept together. The [comparison with the test request removed](../ablation/README.md) helps separate the effects of the changed instructions and the tests.

## Where consistency fell short

Across the [known 42](known/results.json), [first comparison](transfer/results.json), [mixed passages](validation/results.json) and new 42, **all 504 drafts passed all 3,164 self-tests**. No correction was requested, so the experiment provides no estimate of repair quality. Only the final 42 were fresh for this study. The [archive through the combined pilot](all.json) includes 2,520 draft tasks and 1,638 certainty reviews in 198 batches across reader variants. That count excludes the previous GPT-6.3 baseline, passage writers and independent interpreters. The [later control](../routing/README.md) adds 126 drafts and 126 certainty reviews in twelve batches.

On the mixed collection, the same checked reader scored 77.25% on the 21 written alongside a graph and 6.61% on the 21 written before a separate annotation. On those 21 freely written passages, 28 of 228 tests involving a reconstructed claim recovered both exact paths. None passed all meaning requirements. The other 171 tests, involving only stated claims, yielded 24 full passes. See the [counts and passage IDs](diagnosis.json) and [independent annotation comparison](../replication/README.md). A structural label in the diagnosis describes the whole graph. A difference can be outside the particular path tested.

## Replay and inspect

```sh
d=research/next-reader
out=$(mktemp -d)
for group in prospective validation known transfer
do
  uv run --frozen python "$d/checked_study.py" check "$group" --export "$out"
done
uv run --frozen python "$d/checked_failures.py" --check
uv run --frozen python "$d/rollup.py" --check
uv run --frozen holdsup fidelity "$out/validation-1-checked.json" --suite "$d/validation.json" --breakdown
uv run --frozen holdsup fidelity-audit "$out/validation-1-checked.json" --suite "$d/validation.json" --wording
```

Each directory contains the exact generation settings, replies indexed by batch and ticket, correction records, and scores with per-passage revisions and check logs. The replay rebuilds tickets from the saved shuffles, hashes the inputs, checks all replies, and scores them with frozen v1. The installed wheel can replay individual requests without the research archive.
