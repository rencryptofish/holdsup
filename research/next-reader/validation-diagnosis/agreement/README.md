# Do three readings converge?

On the 21 separately interpreted passages, **none of the 126 readings matched the full reference structure**. Support steps alone matched in 4/63 roles and 1/63 grounded readings. Even choosing the best complete reading per passage with hindsight raises v1 full fidelity only from 10.73% to 16.10% for roles and from 5.03% to 11.90% for grounded. Across both arms, 16/21 passages never passed a single probe.

Each passage supplies three unordered pairs per arm. The middle three columns partition passages by the number of distinct graphs. The last column counts unanimous graphs matching the reference. The final two sets of rows split validation.

| Set | Reader | Equal pairs | One graph | Two | Three | Unanimous matches |
|---|---|---:|---:|---:|---:|---:|
| Natural | roles | 42/72 | 10 | 12 | 2 | 6/10 |
| Natural | grounded | 57/72 | 17 | 6 | 1 | 9/17 |
| Existing | roles | 45/54 | 14 | 3 | 1 | 8/14 |
| Existing | grounded | 34/54 | 9 | 7 | 2 | 8/9 |
| Transfer | roles | 105/126 | 32 | 9 | 1 | 14/32 |
| Transfer | grounded | 111/126 | 35 | 6 | 1 | 16/35 |
| Validation | roles | 59/126 | 15 | 14 | 13 | 6/15 |
| Validation | grounded | 67/126 | 18 | 13 | 11 | 4/18 |
| Separate | roles | 12/63 | 1 | 9 | 11 | 0/1 |
| Separate | grounded | 23/63 | 5 | 8 | 8 | 0/5 |
| Joint | roles | 47/63 | 14 | 5 | 2 | 6/14 |
| Joint | grounded | 44/63 | 13 | 5 | 3 | 4/13 |

## What the zeros hide

- In `v1_5`, all six readings give direct reasons for the workbench advice. The reference uses three implicit intermediate claims. Every reading scores 0/7. All unanimous separate passages score zero in their respective arms.
- In `v1_6`, `v2_7` and `v3_6`, six different structures yield six zeros per passage. Among three-way splits, 10/11 roles and 7/8 grounded passages never pass a probe.
- In `v3_3`, each arm's two agreeing readings score 0/6 and its dissenting reading scores 6/6. Keeping passages with a majority and averaging just the agreeing readings retains 10/21 roles and 13/21 grounded passages. Those readings score zero on 7/10 and 11/13 retained passages, respectively.

## Replay

From the repository root run `.venv/bin/python -B research/next-reader/validation-diagnosis/agreement/agreement.py --check`. Omit the flag to regenerate [summary counts](results.json) and [passage records](passages.jsonl). Arrays list roles 1–3 then grounded 1–3. Zero in a graph or support array denotes the reference. Other labels identify equal structures within that passage and layer. Bit strings follow the listed probe order.

The script replays the archived reviewed graphs and checks prediction revisions, probe counts, paths and full scores against the frozen comparison. It aligns quoted claims by unique source spans, tries every renaming of implicit claims and names steps by their conclusion, premises, backing, force and scheme. Whole graphs also include the thesis, claim inventory and objections with targets and via steps. This ignores meaning, including implicit wording. Agreement with the reference reproduces v1’s structure flag on all 756 readings. Full fidelity uses unchanged v1 probes, so a structural difference outside a tested path can coexist with a pass.

These are repeated outputs of one model. The two halves vary in topics and writers as well as annotation method. Agreement alone cannot adjudicate the text.
