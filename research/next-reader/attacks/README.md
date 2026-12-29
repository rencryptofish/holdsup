# Objections to testimony and competing accounts

These are retrospective graph proposals on archived readings. The proposal code receives only a draft. No benchmark, scoring, solver, reader default or stored prediction was changed. The [results](results.json) report every policy, including unsuccessful ones. All test texts had already been examined.

## Reproduce

Run from the repository root with the original [source archives](../../path-audit/README.md) present.

```sh
uv run --frozen python research/next-reader/attacks/replay.py
```

The script rebuilds the certainty-reviewed graphs for the matched prose experiments, verifies their submission revisions, loads the separate 30 development graphs and the 48 controlled contrast drafts, then scores the unmodified and proposed graphs with v1. It rewrites only this folder's results file. No model calls. For a programmatic check, import `propose` from [scopes.py](scopes.py) and call `propose(graph, frozenset({"testimony","dispute","source","measurement"}))`. The return is a graph and an explicit list of changes. The corresponding policy name in the report is `contested`. Omit `measurement` for the more conservative `accounts` policy.

## Results

Full fidelity and exact paths are passage-weighted, averaged over three repetitions except for the single earlier development reading. Counts pool interventions. The 48 contrasts include the 12 versions with an alternative proof removed.

| Draft set | Full fidelity before → contested | Exact paths before → contested | Full wins / losses | Path wins / losses |
|---|---:|---:|---:|---:|
| GPT-6.3 revised, 24 | 48.91% → 61.28% | 58.40% → 76.46% | 61 / 0 | 89 / 0 |
| GPT-6.3 revised, 18 | 56.04% → 59.22% | 56.04% → 59.22% | 12 / 0 | 12 / 0 |
| Earlier revised, 24 | 48.51% → 57.51% | 63.36% → 76.85% | 44 / 0 | 66 / 0 |
| Earlier revised, 18 | 56.22% → 59.39% | 58.07% → 61.24% | 12 / 0 | 12 / 0 |
| Other 30 | 63.33% → 63.33% | 90.00% → 90.00% | 0 / 0 | 0 / 0 |
| Controlled 48 | 56.77% → 56.77% | 100.00% → 100.00% | 0 / 0 | 0 / 0 |

The main improvement concerns **what the objection targets**. A speaker's count, a recollection or a documentary account can be challenged as evidence even if the challenge gives a conflicting value. Keep the alternative possibility of a direct denial, particularly when the assertion has independent support. Where the sole ground is a document and an attacker calls that same document a forgery, question the source claim before considering an attack on the inference. In a chain of competing accounts, examine whether the attacking report itself is challenged. The first two rules alone, `target_only`, recovered 53 full and 65 path pairs on the GPT-6.3 target set. Adding the competing-account suggestion raised those figures to 61 and 89. The 24 verdicts remained at 94.64%.

**The measurement option requires caution.** One footbridge argument repeated three times accounts for every gain on the earlier 18. Its objector relies on a single measurement and a reply attacks the measurement procedure. Adding a route requirement recovered three verdict pairs. A contested measurement does not by itself prove that independent confirmation would be inadmissible. Ask what happens with the same result established independently, and keep this edit reviewable. The `accounts` policy leaves the earlier 18 unchanged.

**Avoid blanket edits.** Changing every rebuttal against a basic claim to an attack on direct evidence lost 15 full pairs on the earlier 18, nine on the other 30 and eight on the controlled set. Even an evidence noun can be incidental. The early `scope` variant lost six paths on controlled contrasts. The guarded variant requires a reporting predicate or account language and avoids treating one occurrence of “report” as both noun and verb. The controlled set informed these refinements and offers a regression check only. The archived 24 and 18 use opposing annotation conventions for every direct challenge to a basic claim. Treat all these gains as exploratory and validate against independently authored passages before promotion.
