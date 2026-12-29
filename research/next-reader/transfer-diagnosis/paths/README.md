# Where the transfer paths went

The 42 texts give 702 paired probes over three readings. The older `roles` got 576 exact paths and `focused` got 494. They missed 96 together. Of the **112 paths lost** by `focused`, 46 involved other steps, 27 only the kind of a claim attack, 22 a sampling objection redirected to invented backing, 12 the reasons supporting an attacker and 5 other attack differences. The 30 paths gained offset part of this loss. These counts classify whole readings by structural differences. They do not assign a unique cause to every failed probe.

**The main objection discrepancy is scope.** Over three runs the references have 21 undermines, all recovered. Of 57 predicted undermines, 31 instead contradict a claim labeled `rebut` and five target invented backing. In 18 readings the kind alone cost 52 path pairs with all verdicts correct. Only 27 of those pairs were correct under `roles`. Some differences reflect author convention. The earlier café ballot (`natural/a09`) and the new rugby poll (`t4_1`) both answer a selection objection by disputing who was sampled. One author uses undermine and the other rebut. The trace explicitly contains that label even when the target has no other proof. By contrast, an unreliable timestamp in `t1_3` spoils the photograph while the seating records can still establish the fact.

**Additional gates changed decisions.** Five first-run readings inserted representativeness as a prerequisite and aimed a sampling objection at it. Even a successful answer could leave a missing prerequisite. That cost 27 paths and 21 verdicts. Two readings of `t2_6` split a usable phone and the harm of broadcasting into separate reasons for silence. The author's test grants the harm alone and still permits broadcasting. That split cost 12 paths and eight verdicts. One `t3_7` reading also required the gift to argue for its diversion, costing four paths. Neither reader nor any transfer reference used `via`. Removing it from earlier readings loses 12 paths on the 18.

## Offline v1 replay

Each cell gives passage-weighted exact paths / full fidelity in percent over all three runs. Changes apply to copies of `focused` graphs. They are retrospective tests, with no new prompt runs.

| Reading or edit | Earlier 24 | Earlier 18 | Transfer 42 |
|---|---:|---:|---:|
| roles | 58.40 / 48.91 | 56.04 / 56.04 | 82.06 / 67.09 |
| focused | 83.86 / 79.93 | 77.02 / 59.65 | 70.21 / 66.24 |
| sample | 83.86 / 79.93 | 77.02 / 59.65 | 74.18 / 70.21 |
| derived | 83.86 / 79.93 | 77.95 / 60.57 | 72.91 / 68.94 |
| sample + derived | 83.86 / 79.93 | 77.95 / 60.57 | 76.88 / 72.91 |
| sample + narrow | 81.28 / 77.35 | 79.06 / 61.68 | 79.79 / 75.82 |

`sample` replaces an answered challenge to single-use reconstructed representative backing with an undercut of the projection and removes the extra gate. `derived` treats a reply undermining a rebuttal of a derived claim as a rebuttal. Together they recover 45 paths and 45 full pairs on transfer with zero losses, raise verdict agreement from 85.87% to 88.97% and keep 17/555 false accepts. The broader `narrow` variant also reclassifies replies to undercuts, losing 13 earlier paths. Changing every undermine to rebut loses 65 fresh paths while gaining 52.

**Suggested prompt edit** — “Ask what survives independent proof. If a reply denies an alleged exception itself, rebut it. If it discredits one source, undermine that source's claim. When a selection dispute and its answer concern extrapolation, undercut the projection without turning the same worry into a second required fact. Check whether each ground alone would justify an opposing proposal.”

Run `uv run --frozen python research/next-reader/transfer-diagnosis/paths/replay.py --check` from the repository root. [The replay](replay.py) verifies both readers against [diagnostics](../../diagnostics.json). [Results](results.json) include the individual mismatches, transitions, negative controls and all trials aggregated by collection.
