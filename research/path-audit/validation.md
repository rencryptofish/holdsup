# Can a reader infer the missing roles?

We checked this in three ways. The first asks readers about particular relationships. The second tests controlled changes to wording. The third returns to the original unsegmented passages and regenerates the complete graphs. All use the same v1 scoring policy, without adjudication waivers. Reader contexts were separated and prompts were masked, but the assistants have common ancestry.

## Blind local review

The [plan](panel-plan.md) and [questions](panel.txt) were fixed after inspecting the 24 and before collecting the panel’s answers. Three new contexts each received 69 questions with different ticket orders. The questions supplied the source and local statements. Readers saw neither the current role choices nor the intended labels, other answers or evidence scenarios. Each answer chose a role, flagged whether the text was ambiguous and supplied a verbatim cue. The replay checks every cue. There were 207 responses. The original reading supplies the locations to inspect, so this measures local decisions with a scaffold.

| Local decision on the new 24 | Questions | Original matches | Majority matches | All three agree | Majority calls ambiguous |
|---|---:|---:|---:|---:|---:|
| Rule as input or warrant | 13 | 0 | 10 | 10 | 5 |
| Objection requires a particular derivation | 10 | 0 | 8 | 9 | 5 |
| Scope of challenge to a basic claim | 22 | 13 | 5 | 22 | 5 |
| Implicit fact as premise or backing | 2 | 0 | 2 | 2 | 0 |

All three readers agreed on all 22 basic-claim challenges, including **17 unanimous disagreements with the reference**. The reference treats each as a challenge to direct evidence. Readers often saw the conflicting fact as a denial of the proposition itself. The majority marked five of these 22 questions ambiguous. Consensus can concentrate a shared interpretation.

The earlier 18 yielded 16 questions. The majority kept all three reference warrants, matched all 11 uniquely corresponding basic-claim challenges and missed the one required route. A twelfth basic-claim challenge had no unique reference partner. It remained in the scored replay. The other 30 yielded six basic-claim challenges, unanimously matched. Overall, all three readers agreed on 64 of 69 choices. At least two marked 20 questions ambiguous.

| Reading | New 24 fidelity | Pairs with exact paths / 163 | Verdict pairs / 163 | False accepts / 160 | Earlier 18 fidelity | Other 30 fidelity |
|---|---:|---:|---:|---:|---:|---:|
| Original | 29.96% | 52 | 148 | 14 | 57.80% | 63.33% |
| One | 58.04% | 107 | 161 | 2 | 55.16% | 63.33% |
| Two | 58.04% | 107 | 160 | 3 | 58.86% | 63.33% |
| Three | 65.18% | 119 | 162 | 1 | 58.86% | 63.33% |
| Majority | 56.85% | 105 | 160 | 3 | 58.86% | 63.33% |

The majority gained 48 full passes and lost four on the 24. Nine passages improved, 13 tied and two declined. On the earlier 18 the majority gained five passes and lost four, including one lost verdict pair. On the 30 the majority preserved every choice. The local majority scored below each individual on the 24. These results argue for checking the meaning of the proposed edits before relying on agreement. [Answers](panel-answers.json) and [all outcomes](results.json) are saved.

## Fresh controlled contrasts

Three new authors each wrote six matched pairs following a [fixed writing brief](contrasts/author.txt). Across 18 topics, one sentence changes in each pair. Six vary whether a local commitment is needed. Six vary whether a challenge needs a specific derivation. Six vary whether a challenge removes a direct basis or contradicts a claim that has an alternative proof. A further comparison deletes that proof from the last six pairs. The [reference constructor](contrasts.py) uses the assigned role and states each expected verdict before running either solver. These are deliberate positive controls with known intent. The distinction is often much clearer than in an ordinary article.

The [plan](contrasts/plan.md) compared the standard draft prompt with the same prompt replacing just the rule and objection instructions with [operational questions](contrasts/roles.txt). Both used the six bundled examples. Neither received a certainty review. Each batch used fresh, separate contexts and anonymous tickets. No reader saw both versions of a topic. Within each run, both arms received the same batches in the same order. All 288 graphs across the two arms, 48 passages and three runs were valid. The [manifest](contrasts/manifest.json), [responses](contrasts/responses.json) and [measurements](contrasts/results.json) allow exact replay.

The primary test is demanding. Every path in both versions of a pair has to match. It isolates the path check, irrespective of the separate meaning requirement.

| Family | Standard both paths | Revised both paths | Standard both fully correct | Revised both fully correct |
|---|---:|---:|---:|---:|
| Rule role | 3/18 | 18/18 | 2/18 | 15/18 |
| Objection route | 18/18 | 18/18 | 12/18 | 8/18 |
| Scope with independent evidence | 15/18 | 18/18 | 5/18 | 6/18 |
| **All main pairs** | **36/54** | **54/54** | **19/54** | **29/54** |
| Separate scope check without independent evidence | 6/18 | 18/18 | 2/18 | 6/18 |

The largest gain was on local commitments. The standard prompt already recovered the general warrant side on all 18 readings. It recovered the local-input side on only three. The revised prompt recovered both sides on every reading. Across the 18 main topics, nine improved on the strict paired path test when summed over runs, nine tied and none declined. Three repeats of a topic are **not independent observations**.

| Run | Both versions pass paths | Verdict agreement | Full fidelity | False accepts |
|---|---:|---:|---:|---:|
| 1 | 15 → 18 of 18 | 95.83% → 100% | 56.94% → 64.58% | 3 → 0 of 96 |
| 2 | 12 → 18 of 18 | 95.83% → 100% | 50.69% → 53.47% | 3 → 0 of 96 |
| 3 | 9 → 18 of 18 | 91.67% → 100% | 48.61% → 64.58% | 9 → 0 of 96 |
| Main result | 66.67% → 100% | 94.44% → 100% | 52.08% → 60.88% | 15 → 0 of 288 |

On the main 36 passages, the revised drafts matched the verdicts and exact paths on all 324 intervention pairs across the three repetitions. Only 183 passed all checks. The full score weights passages equally. The families have different numbers of probes. The remaining 141 checks are informative.

* **129 attribution differences.** The constructor records speakers only for dialogue. Some readers followed the instruction to record attributed speech by naming the source of a claim inside an article or essay. For example, a sentence at the gallery attributes an observation to the manager, and a draft records that speaker. Such differences can be defensible. All 129 arose outside dialogue. A reference needs to distinguish the speaker of a line from a source mentioned within that line.
* **12 unassessed paraphrases.** Four passages in one revised batch expressed the attacking proposition in different words from the quotation. All three probes on each were left unassessed. The objection-route family held at 18/18 exact path pairs but fell from 12/18 to 8/18 fully correct pairs.

The deletion comparison uses six-item batches and one probe per passage. The complete version uses 18-item batches and four probes for this family. Differences in observed recovery rates cannot isolate what the presence of a second source causes readers to do. A separate deterministic control flips just the attack scope in every reference graph. With a second source, only 24 of 48 verdict pairs still agree. Without it, all 12 verdict pairs agree and zero of 12 path pairs agree. This demonstrates the limit of the verdict signal with all other graph fields fixed.

The results test one prompt bundle in a constrained setting. They cannot separate its wording, length and interactions with the examples. They establish neither that these targeted cases represent ordinary journalism nor that every reference is the only reasonable interpretation.
