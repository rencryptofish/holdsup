# From a passage to a checkable argument

Use a model to propose a reading. Keep evidence and your decisions about that reading in a separate [Review](inputs.md). A validated extraction tells you that the graph is well formed and its quotations can be located. The author can still be misunderstood.

| Starting point | Python | CLI |
| --- | --- | --- |
| Article, essay or transcript with implied premises or multiple claims in one sentence | `extract_passage` | `holdsup extract` |
| Short text with one assertion per sentence | `extract_sentences` | `holdsup extract --sentences` |
| Multi-step argument with shared premises and one claim per sentence | [`extract_outline`](ensemble.md#map-sentences-to-an-argument) | `holdsup extract --outline` |
| Already numbered argumentative units with one outgoing move each | `extract_relations` | `holdsup relations` |
| Numbered units with a draft to check | [`extract_ensemble`](ensemble.md#ask-for-independent-readings) | `holdsup ensemble` |
| Alternative readings of the same numbered units | [`consensus_relations`](ensemble.md#combine-existing-readings) | `holdsup consensus` |
| A reading with verbatim claims and source text | [`suggest_literals`](ensemble.md#inspect-literal-fields) | `holdsup literals` |
| Saved predictions and a separately prepared passage benchmark | `audit_fidelity` | `holdsup fidelity-audit` |

The basic passage and numbered relation readers each make **one direct reading, D** by default. Reviews are opt-in. No provider is bundled. Without a callable or a stored answer, a request returns its next prompts in `pending`. Passing a callable sends the prompt, including the text, to that callable. Use a provider appropriate for the material. Treat returned prompts, quotations and model logs as private.

## Try the offline examples

```sh
uv run --frozen holdsup extract examples/passage.json --argument D
uv run --frozen holdsup extract examples/passage.json --argument T
uv run --frozen holdsup extract --sentences examples/sentences.json --argument D
uv run --frozen holdsup relations examples/relations.json
uv run --frozen holdsup relations examples/relations.json --argument T
```

In [the debate](../examples/passage.json), Tess infers that the club gained members from a rise in ticket sales. Ira says the audience can grow without any new members. D misreads this as denying the sales figure. T preserves the figure and targets the inference. Inspect both versions before choosing which one to evaluate.

To try your own source, send JSON on stdin. The response contains the prompt for D. Have your reader answer it, put that answer under `responses.D` in the original request and call again. Add any requested review responses the same way. Each value can be a JSON object or its raw JSON string.

```sh
printf '%s\n' '{"source":{"text":"We should take the train. The road is closed."},"reviews":["T"]}' | uv run --frozen holdsup extract -
uv run --frozen holdsup schema passage
uv run --frozen holdsup schema passage-revision
```

### Connect a model

For an unrestricted passage you can also [provide worked examples](ensemble.md#read-the-whole-passage). The callback takes one plain prompt. Start a fresh conversation on each invocation. Return raw JSON text or a `Completion` with optional token counts and cost in a consistent currency. This self-contained example uses saved replies for reproducibility.

```python
import json
from pathlib import Path

from holdsup import Completion, extract_passage

example = json.loads(Path("examples/passage.json").read_text())
answers = iter([example["responses"]["D"], example["responses"]["T"]])


def reader(prompt: str) -> Completion:
    return Completion(text=json.dumps(next(answers)))


run = extract_passage(example["source"]["text"], reader, reviews=["T"])
draft, revision = run.readings["D"], run.readings["T"]
assert draft and revision
assert draft.objections["difference"].target == "tickets"
assert revision.objections["difference"].target == "count"
```

A model producing a complete [Argument](inputs.md) can omit the source. The caller attaches it and validates every stated quote. If a stated claim omits its proposition, the quoted text becomes its proposition. The same shorthand works for explicit `warrant_quote` with `warrant_origin="stated"`. Mark any implied premise as reconstructed, with a proposition and no quote. A step can have several necessary premises and backing. Alternative steps can reuse the same premise. Provide the speaker separately for attributed claims. The reader accepts only defeasible steps. It cannot supply a review, decisions, grants, evidence or verdicts.

### Review specific parts of a reading

Give a reviewer the source and the same unedited draft for each task. Request the tasks you need under `reviews`. Inspect `calls` for the proposed edits and failures. Each task produces a separate graph in `readings`. The original stays at `D`.

| Task | Allowed change | Source requirement |
| --- | --- | --- |
| `M` | Record an explicit degree of certainty on a claim without an existing interpretation | Quote one matching modal word in an unambiguous statement. |
| `O` | Add, retarget or remove objections among existing claims and steps | Copy a cue from the attacking claim. A retargeted objection keeps the attacking claim. |
| `A` | Supply a proposed missing assumption as backing for one or more steps | Point to a phrase in a premise or conclusion of a relevant step. The assumption itself remains unquoted and reconstructed. |

In the [lunch order example](../examples/patches.json), an organizer forecasts that orders will probably double based on poll responses. A critic questions who saw the poll. M preserves the tentative forecast. O treats the criticism as an attack on the inference. A proposes that the conversion rate would have to hold steady. Adding that assumption makes it an explicit dependency and does not grant it.

```sh
uv run --frozen holdsup schema passage-patch
uv run --frozen holdsup extract examples/patches.json
uv run --frozen holdsup extract examples/patches.json --argument M+O
uv run --frozen holdsup extract examples/patches.json --argument A
```

```python
from pathlib import Path

from holdsup import PassageInput, extract_passage

job = PassageInput.from_json(Path("examples/patches.json").read_bytes())
run = extract_passage(job.source, reviews=job.reviews, responses=job.responses)
revised = run.combine("M", "O")
assert revised.objections["bias"].target == "predict"
assert "conversion" not in revised.claims
assert "conversion" in run.combine("M", "O", "A").steps["predict"].backing
```

An empty edit object preserves the draft. A failed edit also preserves the draft and records an error. Combining edits explicitly requires every requested task to have succeeded. For a manually specified edit, use `PassagePatch.model_validate(data).apply(argument)`. The cue and graph checks cannot determine whether the interpretation is correct. In particular, a modal verb could indicate permission or ability. Inspect the passage before accepting a proposed meaning.

### Compare complete passage readings

Use the two graphs from the preceding example, or supply independent readings in a `readings` mapping to `holdsup review-passages panel.json`. This works with ordinary graphs where premises can be reused.

```python
from holdsup import review_passages

panel = review_passages({"readings": {"draft": draft, "revision": revision}})
change = panel.differences[0]
assert change.verdict_impact == 0
assert change.path_impact == 0.75
```

In this example changing the objection changes the explanation on three of four hypothetical withdrawals. The verdict stays the same throughout. Each difference lists changed IDs in the selected graph and the alternative, plus a witness in the selected graph's claim IDs when available. Multiple changes are measured together.

The comparison checks the original source, unique quote occurrences, speaker and claim content before voting. Ambiguous or conflicting readings produce `issues` and no selection. The step comparison aligns premises, conclusion, backing and warrant. Objections keep the kind, target and optional `via` link. Selectors use the same first, link, verdict or path policies as the numbered reader. Run votes on independent draws. The draft and its own revisions are useful for inspecting consequences but are correlated.

**B** rereads freely, keeping the main claim. **T** can redirect one inference, change one objection's kind or target, or exchange a direct one-premise step for a direct objection from that premise. **G** can split or merge two otherwise identical routes. T and G preserve all claims, warrants and backing. They cannot silently change an inference that an objection already targets or depends on. Every review starts from D.

### Sentence mode

`extract_sentences(text, reader, target_first=True)` asks for a compact [sentence plan](../src/holdsup/sentence_reader.py). Inspect the exact numbered spans with `sentence_claims(text)`. The reader chooses a thesis and assigns the remaining sentences roles as reasons, objections, rules or context. A reason can occur in multiple steps. The compiler copies quotes and speakers from the passage and keeps the entire original source. With `target_first=True` the prompt asks for the immediate conclusion, then whether a basis is single or joint. The CLI flags are `--sentences --target-first`. Use `holdsup schema sentence-plan` to inspect the response.

This is an **extractive** option. It can omit background sentences from the graph and cannot express a missing implicit premise, split a sentence into claims, or reliably interpret every abbreviation or speaker label. Check the segmentation. A general passage reading remains available when these limits matter. Sentence mode has only a D arm. Its optional guided decoder supports up to 16 sentences, up to four premises per step and one objection per sentence classified as an objection. It builds a step starting with the first unused reason, allowing reuse of earlier premises. Some multi-route graphs require the unrestricted passage reader.

## Numbered relations

The [numbered example](../examples/relations.json) uses a compact notation. Every non-thesis unit occurs on the left exactly once. All moves must lead to the thesis. To check general prose where one premise has several destinations, use the passage reader.

| Notation | Meaning |
| --- | --- |
| `1 2!1 3~2 4>1` | Claim 1 is the thesis. Claim 2 argues against it. Claim 3 attacks the force of that objection. Claim 4 independently supports the thesis. |
| `3!2` | Claim 3 disputes statement 2 itself. |
| `2+3>1` | Both reasons are required in this step. |
| `2>1 3>1` | Either reason supplies its own route. |
| `2+3!1 4~2` | Claim 4 attacks the entire joint objection. The spelling `4~3` has the same meaning. |

```python
from holdsup import ReaderOptions, extract_relations, parse_relations

units = {
    "1": "Keep the park open.",
    "2": "The extra staff cost money.",
    "3": "The grant already covers the full cost.",
    "4": "Residents need the space.",
}
run = extract_relations(
    units,
    options=ReaderOptions(arms=["T"], review_format="edit"),
    responses={
        "D": {"reading": "1 2!1 3>1 4>1", "cue": "Keep the park open"},
        "T": {"action": "replace", "moves": ["3 undercuts 2"], "cue": "grant"},
    },
)
assert run.readings["T"] == "1 2!1 3~2 4>1"
graph = parse_relations(units, run.readings["T"]).argument(units)
```

The compiler represents an attacking move as a step deriving a reconstructed defeater. That lets a further objection challenge the specific inference. Those technical nodes do not constitute new source statements. Keep the original passage for source-level audits. The numbered adapter only has the supplied segments and joins them in numerical order.

### Model responses and reviews

Choose the draft format with `ReaderOptions(response_format=...)`. All three formats require a `cue` copied verbatim from one segment or the literal `implicit`. A substring check establishes traceability only.

| Format | Example fields besides cue |
| --- | --- |
| `notation` | `"reading":"1 2!1 3~2"` |
| `explicit` | `"thesis":1,"moves":["2!1","3~2"]` |
| `descriptive` | `"thesis":1,"moves":["2 opposes 1","3 undercuts 2"]` |

For a descriptive draft, `classify_sides=True` also asks for a mapping such as `"sides":{"2":"against","3":"for"}`. Support must link the same side and an attack must cross sides. This is an experimental consistency constraint. It cannot tell whether the initial side assignments were sound.

| Arm | Extra model calls per argument | Constraint and output |
| --- | ---: | --- |
| B | 1 | Generic reread with the same thesis |
| F | 1 | Change at most one relation type at the same written destination |
| T | 1 | Change at most one target, type or both, keeping source groups |
| G | 1 | One split or merge, conserving the outgoing type and destination and protecting incoming undercuts |
| J | 1 | Rank one or two proposals per source. Compare the first feasible combination (`greedy`) with the lowest summed ranks (`J`) over the same pool |
| S | 2 plus optional questions | Obtain two independent readings using D's thesis and groups, with D's links hidden. Choose a full reading and optionally request one local clarification per policy |

For F, T and G, `review_format="edit"` requests only the change. Allowed actions are `keep` with no moves, `replace` with one new move, `merge` with one joint move and `split` with two separate moves. Use descriptive move strings in source order. The program checks the legal menu and the final graph. The default `full` response repeats the whole reading. A malformed review, invalid cue, provider exception or out-of-policy edit keeps the draft. A missing or invalid D yields no completed readings. Inspect `calls` for prompt digests, completions, timing and errors. A pending prompt has no result yet.

J covers each non-thesis source once. It requires exact group targets for undercuts, acyclic paths and a connected graph. A proposal unlisted by a constituent costs three for that source. Ties favor fewer changed sources. The original graph is always feasible. A search reaching `node_budget` before completion returns the original for J and reports truncation. Use `keep_candidates` only on small development examples.

### Decide what to clarify

```python
from holdsup import LinkAnswer, apply_link_answer, review_relations

review = review_relations(units, ["1 2!1 3>1 4>1", "1 2!1 3~2 4>1"])
question = review.questions["combined"]
chosen = apply_link_answer(
    units,
    review.selected,
    question,
    LinkAnswer(kind="~", target=[2], cue="covers the full cost"),
)
assert chosen == "1 2!1 3~2 4>1"
```

The question is bound to the text, selected reading and source group. Pass the original question back with the answer. A changed reading requires a new question. An answer of `unclear` or `wrong_group` preserves the graph. Give an undercut the entire target group. Invalid direct calls raise an error. The orchestrated S arm records it and keeps the selected reading.

- `selector` chooses the first reading, the one with most matching links, or the one with smallest aggregate disagreement on paired verdicts or paired verdicts and paths. Values are `first`, `links`, `verdict` and `path`. Repeated model draws count. Hypothetical edits never get votes.
- The same withdrawal panel is used for every reading. It starts from the draft's leaf claims with defeasible inferences enabled. Small panels contain all single withdrawals. Larger ones sample single and paired withdrawals with a recorded seed. A new graph can turn a leaf into an intermediate claim. These probes estimate sensitivity only.
- The `combined` policy averages the fraction of changed verdict or path pairs when substituting each other reader's proposed move. Agreements and illegal replacements contribute zero. Compare with `disagreement`, `impact` over legal changes, or `random`. If no legal disagreement exists, no question is asked. Use `questions=[]` to run only automatic selection. For a separate fourth reading set `fourth_control="unrestricted"`. Boolean true retains the earlier fixed-group control.
- The maximum number of sampled pairs, alternatives for exhaustive controls and joint search nodes is configurable. Budget choices and raw text exposure are the caller's responsibility. The guided relation decoder accepts up to 16 units and normally proposes new groups up to size three. Ordinary graph validation has no such menu limit.

A `GuidedReader` wraps a callable taking a prompt and a generator of allowed JSON fragments. Get the first tuple with `next`, select one fragment and pass it back with `send` until the generator stops. Return the concatenated text or a `Completion`. [The optional local driver](../benchmarks/pilot.py) demonstrates token-level selection. Use explicit or descriptive responses for guided numbered readings. The package has no dependency on MLX.

## Check a submission

```sh
uv run --frozen python benchmarks/fidelity.py --export no_objections | uv run --frozen holdsup fidelity-audit -
```

`audit_fidelity(suite, submission, split="held_out")` accepts a [passage benchmark](fidelity.md) and one graph per ID. It rejects decisions in predictions. `automatic_fidelity` reuses the original v1 evaluator. `normalized_scheme_fidelity` reruns it with only scheme names canonicalized on copies. The audit lists missing claims and objections, unmatched extra items, changed objection prose and new structured details for checking. A flagged addition may be a defensible alternative reading. The audit cannot independently establish that an addition is false.

Coverage is the mean over sources of the fraction of reference claims and objections recovered. Missing and invalid readings recover zero. The ordinary false-support rate divides by answered negative endpoints. The conservative bound counts each unanswered negative as an additional error. Read both alongside decisive recall and unassessed probes.

Use `--adjudications file.json` for separately supplied dated revision-bound decisions on eligible wording. The automatic result stays available. A separate file enforces a data boundary. Reviewers must still be independent in practice. See [the experimental results](../research/fidelity-next/RESULTS.md) for the measured limitations before adopting any automatic policy.

The same file can contain `assessments` of the entire source. An independent reviewer lists unsupported additions by node ID, including issues outside the active reasoning path. The audit reports the assessed count and withholds `unsupported_addition_rate` until every source has been assessed. See [the two-reviewer procedure](../research/fidelity-next/study.md) for private packets and collection.
