# When should a reading be inspected?

The checked reader passes every internal test in the archive, so these tests alone do not distinguish easy passages from difficult ones. Look for a practical review signal using the existing public `review_passages` API. This is a retrospective diagnostic. All five collections have already been inspected. Do not request new model answers or change the fixed v1 benchmarks.

1. Pair each checked graph with the next checked graph of the same passage, cycling through the three predetermined orders. Flag the first for inspection if the comparison reports an issue with claims, thesis or alignment, or a difference in links. Compare against always flagging, represented by the overall unfiltered score and miss count. Record coverage, full fidelity, paths, verdicts and false accepts in the flagged and agreeing subsets. Capture of failed tests is the fraction of all pooled failures flagged. Never exclude a passage from the main score.
2. As secondary checks, compare all three checked readings and compare each checked reading with roles after review for that order. Preserve the checked reading as the object scored in all cases. Do not change the selected reading using agreement or inspect the reference in the flagging rule.
3. Report group counts and split the mixed set by authoring method. Reuse the exact stored per-run diagnostics only after marking all disagreements. All three runs of each passage are correlated. No cutoff tuning, reweighting, threshold search or claim of independent validation. Classify a reader as agreeing only when both issues and differences are empty.

This test asks whether repeated extraction helps decide where to spend review effort. It cannot measure the quality of any eventual human correction.
