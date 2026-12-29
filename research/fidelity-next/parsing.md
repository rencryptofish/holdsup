# Recover the target of each reason or objection

**Ask what each statement responds to and how it responds.** A writer can defend the thesis by challenging an objection. Treating that defense as direct support invents a route to the thesis.

In this synthetic [evaluator](../../src/holdsup/_counterfactual.py) check, grant units 3 and 4, then withdraw 4. The second reading still accepts the thesis when only the defense remains.

| Reading | Grant 3 and 4 | Grant only 3 |
| --- | --- | --- |
| `1 2!1 3~2 4>1` — 3 challenges the force of 2’s objection | Conditional | Unsupported |
| `1 2!1 3>1 4>1` — 3 also directly supports 1 | Conditional | Conditional |

## What the development readings miss

The [archived comparison](../../benchmarks/README.md#comparison-with-published-annotations) got 17 of 18 theses and nine entire graphs right. To isolate attachment, take those 17 thesis matches. For both [development readings](../../benchmarks/microtexts.predictions.json) and the pinned expert graphs, expand each [move signature](../../benchmarks/microtexts.py) into one record per source unit. Compare records with the same source ID.

| Required agreement, cumulative | Matching sources out of 66 | Documents with every source correct out of 17 |
| --- | ---: | ---: |
| Support vs attack | 58 | 11 |
| Distinguish rebuttal from undercut | 56 | 11 |
| Also match the target IDs | 53 | 9 |
| Also match all co-premises | 49 | 9 |

Seven of eight polarity errors read an attack as support. Of 17 incorrect assignments, 12 differ in target IDs, ten in source grouping and five in both. A group error can affect several records. These are descriptive counts conditional on the right thesis. Score every document in the experiments.

The [corpus scheme](https://peldszus.github.io/files/eca2015-preprint.pdf#page=6) permits linked attacks and supports. The adapter folds examples into support (`>`). A rebuttal (`!`) challenges a proposition. An undercut (`~`) challenges a move, possibly another attack. Its target IDs are the entire source group of that move. In the example, `3!2` would dispute the truth of 2.

## Three experiments

Use [numbered English segments](../../benchmarks/fidelity_microtexts.py) from `--split development --export`. Hide document IDs. Run a fresh single-pass extraction with the above conventions because the archived readings cannot isolate prompt effects. Start each review from the same first pass and fix its proposed thesis. Include a generic second reading as a cost-matched control.

### 1. Compare targets and types together

Hold premise groups fixed. In one batched review, show the whole text and ask for each group which proposition it supports, which proposition it disputes, or which inference it challenges even if the premise is true. Include remote targets, moves from either side, and the original choice. Ask for a short textual cue or an explicit indication that the relation is implicit. Review current supports too. Compare with the same questions restricted to the original target ID. Require higher macro fidelity and exact attack F1 than the restricted arm. Count correct supports broken by edits.

[Abkenar et al. (2025), Table 2](https://aclanthology.org/2025.swisstext-1.2.pdf#page=5) found that full context changed Microtexts Part 1 relation micro-F1 from .491 to .651 for Mistral and .216 to .017 for Llama 2. Their task supplied the ordered pair and asked only for polarity. [Hewett et al. (2019), Table 5](https://aclanthology.org/W19-4512.pdf#page=5) added automatic discourse features to a supervised parser. Full-inventory attachment macro-F1 rose from .720 to .732 in repeated cross-validation. Treat cues as evidence and test the chosen model directly. Neither reported gain estimates fidelity.

### 2. Separate jointly necessary and independent reasons

Review proposed groups and pairs of individual moves sharing a target and type. Ask whether the author still offers each as a reason when the other is absent. Keep the target and type fixed. Skip unclear edits. If an undercut would lose its target group, reserve the change for experiment 3.

Test on new contrast pairs. For example, units 2 and 3 establish that Lee has a badge and a permit respectively. Vary unit 1 between admitting Lee under a rule requiring both credentials (`2+3>1`) and admitting Lee under a rule accepting either (`2>1 3>1`). Require both variants correct. Count spurious merges and splits separately. The [development comparison](../../benchmarks/microtexts.results.json) has only four reference linked moves, so confirm any gain on independently annotated passages.

### 3. Select compatible moves jointly

Ask for two ranked alternatives per source combining both questions. Keep the incumbent as a fallback. Enumerate combinations covering each non-thesis source once. Require every undercut to hit the exact proposed group and validate paths to the thesis with [`as_argument`](../../benchmarks/microtexts.py). Minimize summed ranks per source, scoring unlisted choices third and breaking ties by fewest changed sources. Compare with the first valid combination in source and rank order over the same options. On development only, measure the best attainable score per document among complete candidates after predictions are sealed. A low ceiling calls for better proposals. A large gap to the ceiling calls for better ranking.

[Peldszus and Stede (2015), §§3 and 5](https://aclanthology.org/D15-1110.pdf) provide a precedent for joint decoding. Their tree transformation redirects edge targets and reduces functions to support and attack. Preserve typed moves and groups through decoding here.

## Budget and decision

The development run requires no training and at most 108 calls for 18 texts. Each gets one initial call and five reviews (generic, fixed target, free target, grouping, combined). Pin model, prompts, sampling settings and token caps. Log tokens, latency, invalid outputs and fallbacks. Retain the initial graph on invalid review. Missing initial graphs fail.

Compare paired changes in [argument-weighted fidelity](../../docs/fidelity.md), decisive recall, false support and unassessed rate. Advance a treatment only if fidelity beats both direct and generic controls without worse guardrails. Keep answer graphs and interventions out of generation and selection. The public 94-text comparison is retrospective. Freeze the winner and confirm on fresh articles, essays and debates because these segments already supply the claim boundaries.

## Reproduce the development counts

Use the [pinned corpus setup](README.md#reproduce-the-diagnostics) and run from the package root. The loader checks the corpus digest and returns development paths only. Output gives the denominators, the four table rows, then the attack-to-support, target, grouping and overlap counts.

```sh
PYTHONPATH=benchmarks uv run --frozen python - "$work/corpus" <<'PY'
import json, sys
from pathlib import Path
from xml.etree import ElementTree
from fidelity_microtexts import DEV, corpus_paths, predicted, reference
from microtexts import signature

def index(moves):
    return {i: (k == ">", k, t, s) for s, k, t in signature(moves) for i in s}

answers, docs = json.loads(DEV.read_text()), []
for key, path in corpus_paths(Path(sys.argv[1]), "development").items():
    root, gold = reference(ElementTree.parse(path).getroot())
    thesis, guess = predicted(answers[key])
    if root == thesis:
        a, b = index(gold), index(guess)
        assert a.keys() == b.keys()
        docs.append([(a[i], b[i]) for i in a])

pairs = [pair for doc in docs for pair in doc]
print(len(pairs), len(docs))
for n in range(1, 5):
    hits = [[x[:n] == y[:n] for x, y in doc] for doc in docs]
    print(sum(map(sum, hits)), sum(map(all, hits)))
targets = {i for i, (x, y) in enumerate(pairs) if x[2] != y[2]}
groups = {i for i, (x, y) in enumerate(pairs) if x[3] != y[3]}
print(sum(not x[0] and y[0] for x, y in pairs),
      len(targets), len(groups), len(targets & groups))
PY
```
