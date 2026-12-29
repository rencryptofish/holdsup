# Check a reading against other interpretations

A grant covers the cost of a workshop. Is that a reason to keep the workshop even if rent is free? Or does the grant answer the objection that rent is too high? Both readings favor the same decision. They predict different outcomes when the other evidence disappears.

HoldsUp can compare the readings, identify the disputed link and produce a single valid graph. It also retains the alternatives. No model, API key or third-party service is required to run these examples. For new text you can supply a callable or fill in the requested replies yourself.

| Input | Start here |
| --- | --- |
| Several interpretations of numbered claims | [Combine existing readings](#combine-existing-readings) |
| A draft reading and a model to check it | [Ask for independent readings](#ask-for-independent-readings) |
| Ordinary prose with one assertion per sentence | [Map sentences to an argument](#map-sentences-to-an-argument) |
| Multiple claims per sentence, implied premises or a missing thesis | [Read the whole passage](#read-the-whole-passage) |
| A graph with exact quotations | [Inspect literal fields](#inspect-literal-fields) |

## Combine existing readings

Run the following from the checkout. For an installed package, use the command without the uv prefix.

```sh
uv run --frozen holdsup consensus examples/consensus.json
uv run --frozen holdsup consensus examples/consensus.json --argument
```

The [input](../examples/consensus.json) contains four numbered statements.

1. The club should keep the workshop.
2. Rent is expensive.
3. But the new grant covers rent.
4. Local artists need studio space.

The first reading says `3>1`, treating the grant as independent support. The other two say `3~2`. They accept that rent is expensive and challenge whether that expense is a reason to close the workshop. The studio need remains independent support. The combined reading is `1 2!1 3~2 4>1`.

```python
import json
from pathlib import Path

from holdsup import Analyzer, consensus_relations, parse_relations

panel = json.loads(Path("examples/consensus.json").read_text())
decision = consensus_relations(**panel)
assert decision.selected == "1 2!1 3~2 4>1"
assert decision.votes["3"][0].readers == [1, 2]
assert decision.acceptance.added == decision.acceptance.lost == 3

units = panel["units"]
argument = parse_relations(units, decision.selected).argument(units)
engine = Analyzer(argument, {"assumptions": list(argument.steps)})
assert engine.evaluate(assume=["3"], explore=False).verdict == "unsupported"
assert engine.evaluate(assume=["2", "3", "4"], explore=False).verdict == "conditional"
```

The example provisionally grants the inferences and explicitly named facts to expose their consequences. A selected reading by itself grants no evidence. For actual analysis, check the source and supply a [separate review](inputs.md).

### How the vote works

Use this format when each non-thesis segment makes one outgoing move. See the [notation](reader.md#numbered-relations) for the full rules. A linked premise set and the target of an attack on an inference must stay intact. For example, in `1 2+3>1 4~3`, the last move attacks the whole step from 2 and 3.

Each reader votes once per segment for a complete move or for the thesis. Optional `weights` are positive integers in reader order. The algorithm searches for the valid graph with the greatest total agreement. It can combine witnessed moves into a graph no one proposed in full. It cannot invent a new move. Scores use whole groups and targets, so a vote for a linked pair differs from a vote for either premise alone.

Ties favor agreement counts in reader order, then canonical graph text. When `node_budget` runs out, `truncated` is true and the proposal is the best complete input. Check `proposed`, `selected`, `votes`, `matches` and `acceptance` before acting on it. Reader indices start at zero. The score is weighted agreement and carries no probability interpretation.

### How the withdrawal check works

`consensus_relations` applies the check if you supply `max_new_acceptance`. The ensemble uses 0.25 by default. Use `None` in Python or `null` in JSON to disable the check.

1. A changed thesis is a different question. If the check is active, it retains the draft.
2. For a changed graph with the same thesis, take non-thesis units that have no incoming support **in the draft**. Treat only these as grantable inputs and provisionally grant each graph's inferences. Use identical input sets for both graphs.
3. For a small graph enumerate every single withdrawal from every combination of grants. For larger ones, sample single and double withdrawals with a default limit of 96 pairs and seed 1789. An endpoint counts once per occurrence in a pair.
4. Count endpoints where the new graph newly supports the thesis. If their share exceeds the limit, keep the draft. Also report lost acceptances and one set of grants witnessing a gain, if present.

The check estimates sensitivity within that panel. It cannot bound real false support. Granting an intermediate claim directly, revising evidence or changing the input set can give different results. Even a zero limit can miss such changes. For an unchanged graph or a changed thesis the comparison has zero endpoints and a null rate.

## Ask for independent readings

```sh
uv run --frozen holdsup ensemble examples/ensemble.json
uv run --frozen holdsup ensemble examples/ensemble-review.json --argument
uv run --frozen holdsup schema ensemble
```

The first [request](../examples/ensemble.json) changes the draft on the first pass. The second [request](../examples/ensemble-review.json) enables both passes, skips already decided votes and changes the draft on the second pass.

```python
import json
from pathlib import Path

from holdsup import extract_ensemble

job = json.loads(Path("examples/ensemble-review.json").read_text())
replies = job.pop("responses")
while True:
    run = extract_ensemble(job)
    if not run.pending:
        break
    for role, prompt in run.pending.items():
        # For live use, give each prompt its own fresh context.
        job.setdefault("responses", {})[role] = replies[role]

assert run.selected == "1 2!1 3~2 4>1"
assert run.skipped == ["revision"]
assert run.consensus.selected == job["draft"]
assert run.second_consensus.selected == run.selected
```

For online use, remove `responses` and call `extract_ensemble(job, reader=my_reader)`. The [callable](reader.md#connect-a-model) receives a prompt and returns a move string such as `1 2!1 3~2 4>1` or a `Completion` containing that string. The model receives the text and any examples relevant to the task. Use a fresh context for every call and keep completions private where appropriate.

| Stage | What the model sees | Who votes |
| --- | --- | --- |
| Starting point | If you omit `draft`, request one reading of the units. | The draft has first priority on both panels. |
| First pass | `analogy` sees any worked examples. `independent` sees the units alone. `revision` sees that independent reading and any separate paired corrections. | Draft, analogy, revision |
| Optional second pass | If the first pass kept the draft, `dialogue` reads the exchange, `skeptic` considers objections, and `adjudicate` receives the distinct analogy, independent and dialogue readings in shuffled order. It can propose a different graph. | Draft, skeptic, adjudication |

Supply `examples` as records with `units` and `reading`. For `corrections`, also include the earlier `draft` to illustrate an actual fix. Keep the target text out of both lists. Hold out whole source groups when evaluating calibration. The API rejects an exact copy of the current text after case and whitespace normalization. It cannot detect topic leakage for you.

The default `second_pass` is false. With an existing draft, the first pass takes three additional readings and the second takes three more if reached. Set `skip_decided` to true to stop a panel when its first two complete readings agree. They win at every unit regardless of a third vote. If adjudication still needs an independent reading, the runner requests it then. Counts and diagnostics include actual votes. A skipped task never receives an invented vote. Supplying cached responses can cause them to be consumed even when a live call could be skipped.

Inspect `pending` for unfinished calls, `calls` for errors and `fallback` for a retained draft after a failed check or rejected revision. A missing or invalid model draft cannot produce a selected graph. An invalid draft supplied as an input fails validation. The CLI's `--argument` exports just the selected argument.

### Pair two independent revisions

With `strategy="paired"`, start from the draft and ask twice for an independent reading followed by a correction. Each reviser sees one independent answer. The starting draft, `revision` and `revision_2` vote once each. The independent answers provide inputs to the revisers and never cast votes.

```sh
uv run --frozen holdsup ensemble examples/paired.json
uv run --frozen holdsup ensemble examples/paired.json --argument
```

The [paired example](../examples/paired.json) supplies two sets of corrected examples. Put the first reader's worked cases in `corrections` and the second reader's in `alternate_corrections`. If you omit the latter, both see the same examples. An empty list explicitly gives the second reader no examples. The `examples` list and `second_pass` apply only to the default `panel` strategy.

Use fresh contexts even when two prompts have identical text. If caching replies, key them by role as well as prompt. The two original tasks are `independent` and `independent_2`. After those replies arrive, the corresponding revisions receive their own drafts. With a supplied starting draft this takes four additional readings. Setting `skip_decided=True` cuts that to two whenever the first revision agrees exactly with the draft.

### Try just one revision

If you have a collection of corrected examples and a two-call budget, you can obtain one revised reading through the same prompts. This was the [single-revision control](../research/ensemble/README.md#did-the-vote-itself-help). The code below requests only the two relevant replies and leaves the voting process incomplete. The returned revision has passed graph validation. No vote or withdrawal check has run.

```python
import json
from pathlib import Path

from holdsup import extract_ensemble


def one_revision(units, corrections, reader):
    replies = {}
    job = dict(units=units, strategy="paired", corrections=corrections, responses=replies)
    for task in ("independent", "revision"):
        prompt = extract_ensemble(job).pending[task]
        replies[task] = reader(prompt)  # Return a move string.
        checked = extract_ensemble(job)
        if checked.readings.get(task) is None:
            raise ValueError(f"Invalid {task} reading")
    return checked.readings["revision"]


sample = json.loads(Path("examples/paired.json").read_text())
answers = iter(sample["responses"][role] for role in ("independent", "revision"))
reading = one_revision(sample["units"], sample["corrections"], lambda _: next(answers))
assert reading == "1 2!1 3~2 4>1"
```

## Map sentences to an argument

```sh
uv run --frozen holdsup extract examples/outline.json --outline --examples --argument D
```

The [festival debate](../examples/outline.json) uses `{"outline":"1 2>1 3>4 4!1/s2 5~s2"}`. An objection based on a sound measurement depends on the second step. The reply questions the meter and attacks that particular inference. The compiler copies original words, speakers and locations. It numbers supporting steps from one in the order written.

| Notation | Meaning |
| --- | --- |
| `1` at the beginning | Sentence 1 is the thesis. |
| `2+3>1` | Both reasons are needed. |
| `2>1 3>1` | Each reason is sufficient on its own. |
| `2+3>1@4` | Sentence 4 explicitly licenses this inference. |
| `5?2` | Undermine the direct basis of 2. Independent support can survive. |
| `5!2` | Rebut statement 2 itself. |
| `5~s1` | Challenge the first supporting step. |
| `4!1/s2` | Rebut 1 via the second step, which must derive 4. |

Use `extract_outline(text, examples=True)` for a prompt, or `Outline(outline="1 2>1").argument(text)` to compile a plan. Unused sentences remain in the source. A sentence can support multiple conclusions. The compiler rejects duplicate supports so copying a step cannot evade an objection to it. The optional `--examples` adds fixed demonstrations to the prompt. It has no effect on an already saved reply.

## Read the whole passage

Use `extract_passage(source, reader, examples=worked_graphs)` for multiple statements per sentence or implied premises. Each worked example is an `Argument` with its own source. The CLI accepts the same list under `examples` in a passage request. This is separate from the built-in outline demonstrations. The reader receives worked graphs and text only. No test interventions, answers or review decisions are needed. The [whole-passage comparison](reader.md#compare-complete-passage-readings) can examine alternatives without selecting a winner.

## Inspect literal fields

```sh
uv run --frozen holdsup literals examples/literals.json
uv run --frozen holdsup literals examples/literals.json --argument
```

The [example](../examples/literals.json) reports 120 visitors in 2024 and says the exhibit will probably attract visitors. `suggest_literals(argument)` annotates a copy. Each suggested field includes the exact cue in the claim's quote and zero-based character offsets with an exclusive end. The original graph stays unchanged. Inspect the suggestions before reusing the annotated copy or binding any reviews.

For additional relative periods and tentative events, try `suggest_contextual_literals(argument)` or add `--contextual` to the literals command. A period such as “next week” stays relative. The tool cannot establish a publication date or resolve all uses of an auxiliary verb. For a separate model reading that can distinguish degrees of certainty in context, see [focused edits](reader.md#review-specific-parts-of-a-reading).

The rules are deliberately narrow. They look for explicit quantities, calendar periods and uncertainty in unambiguous English quotations. They skip reconstructions, supplied structured meanings and ambiguous contexts. They do not resolve relative dates, infer reference classes, check quantities against the world or prove that a reader understood the argument.

## Measured limits

On the original 94 segmented arguments the two passes together raised fidelity from 56.99% to 67.31%. This was an adaptive experiment with model readings and labeled examples from other texts. On a separate 114 arguments the first group of reviewers produced little change. A [fresh group](../research/ensemble/README.md#fresh-readers-in-every-role) gained 4.29 and 4.64 points on new drafts, and lost 1.78 points on the archived draft. The [paired repeat](../research/ensemble/README.md#repeat-with-new-revisions) gained 6.54 and 2.38 points on new drafts. The study includes single-reader comparisons, raw passage tests and replay commands. Calling the API without comparable readings and demonstrations has no established score.
