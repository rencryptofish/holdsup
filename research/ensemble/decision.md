# Decision before the reserved evaluation

These choices follow an adaptive search on the 94 original and 114 transfer texts. They were recorded before scoring the 23 reserved texts or starting the final replication. They may overfit the public benchmarks. Keep the v1 scorer, all cases, and the graph validator unchanged. Never choose a prediction using the evaluator.

## Selected procedure

Use the existing archived first draft H when measuring the effect of updating that draft, and the fresh first draft I for the parallel comparison. Use I where there is no H. For every document, do the following.

1. Obtain a fresh reading B guided by 18 separate examples. Separately make a plain reading A, then ask a reviewer X to revise A after seeing paired drafts and expert examples drawn only from other topic groups. Use four topic folds. Keep the original teaching texts together for this step. Never train on a reserved text. Use A only as an input to X.
2. Combine **draft, B, X** in that priority order, with one vote each and the exact whole-move objective in [the first plan](protocol.md). Reject a changed thesis. Also retain the draft if more than 25 percent of the counterfactual endpoints would newly accept it. Build the withdrawal panel from the draft, cap it at 96 pairs with seed 1789. This check has no reference information.
3. If the selected reading equals the draft, ask a dialogue reader C and a reader D focused on objections. Separately let a reviewer R compare the distinct A, B and C readings without vote counts or voter names. R sees one draft when all agree. R may propose a new graph. Combine **draft, D, R**, applying the same vote, tie and withdrawal rules, once. Otherwise keep step 2's result. Do not iterate.
4. Preserve the simpler first stage separately as a cost control. Count all actual experimental readings. A deployment can skip unused readings. Preserve a valid draft if a required later call fails.

The selected procedure optimizes the original benchmark. The extra review is explicitly optional. The first-stage alternative and multiple alternate reviewers were tested on the public data. Its results on the 114-text collection do not establish improvement over a fresh draft. Do not select a new policy based on the reserved results.

## Reporting

For the 23 reserved texts report the new procedure versus A, the initial B/C/A ensemble and I, as well as step 2. Use the supplied aligned segments. No human performance or raw-text extraction claim follows from this slice. For both public collections also report the same selection rule beginning with an additional independent draft after this decision. This replication tests sensitivity to the starting point, reuses the other readings, and contains no new subjects.

Use paired macro fidelity in points with 10,000 whole-topic resamples and seed 1789. Report exact graphs, decisive recall, false support and failures. The historical baseline uses 40 groups, including 23 untitled texts as individual groups. Also check sensitivity to treating the teaching set as a single group. Interpret all intervals descriptively, especially after multiple trials, shared training data and adaptive selection. The primary research target is better reconstruction on the original 94 arguments with fewer false acceptances, not a claim of general improvement.
