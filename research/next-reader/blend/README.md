# A combined prompt failed the second check

We added [specific examples](extra.txt) about withdrawable rules, omitted conditions and challenges to the checked reader. The [plan](plan.md) fixed a stopping rule for this retrospective pilot. It required at least a 15-point gain in full fidelity over roles on the target 24, no full loss on the earlier 18 and a path gain on both.

| Set | Roles full | Pilot full | Roles paths | Pilot paths | Pilot verdicts | Pilot false accepts |
|---|---:|---:|---:|---:|---:|---:|
| Target 24 | 48.91% | 73.97% | 58.40% | 79.46% | 100.00% | 0 / 480 |
| Earlier 18 | 56.04% | 49.85% | 56.04% | 57.44% | 80.73% | 32 / 267 |

The 126 first submissions were internally consistent. The pilot recovered 227 of 318 decisive trials on the 24 and 112 of 219 on the earlier 18. A 6.19-point full loss on the earlier set stopped the experiment. This prompt was excluded from the package. The [saved readings](known/drafts.json) and [complete results](known/results.json) are available in the archive. Select Combined pilot on either collection in the [explorer](../report.html).

Run `uv run --frozen python research/next-reader/blend_study.py check known` to verify both comparisons.
