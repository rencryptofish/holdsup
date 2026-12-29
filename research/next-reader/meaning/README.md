# Meaning failures after the reasoning path matches

**GPT-6.3 matched both verdicts and paths on 284 of 489 intervention pairs using the revised instructions and certainty review.** Only 238 passed fully. Two reviewable metadata proposals recover 29 more on these saved graphs. Neither changes any solver trace. This is a diagnostic replay on inspected texts. Fresh generations and independently labeled prose are still needed.

[Projection code](metadata.py) · [Replayer](replay.py) · [Per-run counts](results.json) · [Original experiment](../../path-audit/gpt-6.3/README.md)

## Why 46 interventions still failed

| Exclusive cause on the target 24 | Interventions |
|---|---:|
| Attribution alone | 15 |
| Certainty metadata alone | 15 |
| Both attribution and certainty | 8 |
| Unassessed implicit premise wording | 8 |

The term *speaker* has two possible interpretations. A line labeled with a name identifies the person speaking. A report that a neighbor saw something can mention that neighbor without changing the narrator. Readers often used the second interpretation while the references used the first. In the revised draft prompt, give a rule for direct speaking turns and retain reported attribution in the complete quote. Use a separate field for people or sources mentioned by the narrator. Preserve original speaker candidates for review.

For certainty, the current M reviewer cannot emit a supported edit for “I suspect” because the cue is absent from its allowed vocabulary. The reference annotates that phrase as plausible. This affects **one distinct text** across three reads and 18 intervention pairs. Other apparent certainty errors arise from a defensible annotation of “could therefore explain” as possible where the reference left the field blank. Dropping uncertainty indiscriminately would discard useful information.

The remaining implicit premises are expressed in different words from unquoted reference text. Two pairs of interventions involve first-person phrasing versus “the writer,” and six involve scope of the field of eligible candidates. One proposed alternative assumes other candidates have lower scores, a different and potentially weaker condition than assuming only two candidates exist. Use the existing separate adjudication mechanism on defensible paraphrases and retain meaningful distinctions. We used no waivers.

## Replay of proposed metadata edits

The prototype suggests moving a speaker attached to a complete unquoted narrative sentence to an accompanying provenance record. It preserves labeled turns, direct quotations, known source speakers, ambiguous spans, paraphrases and existing explicit attribution. A second proposal flags certain first-person conjectures as plausible and excludes common ambiguity, negation, nested uncertainty and accusation patterns. Both proposals require review. The rules have limited English coverage, and the sentence-length guard cannot reliably distinguish all object phrases from clauses. A single quoted phrase anywhere in a passage disables both edits by design. This leaves four attribution misses on the target texts.

| Frozen readings | As read | Speaker alone | Conjecture alone | Both |
|---|---:|---:|---:|---:|
| GPT-6.3 target 24, revised and reviewed | 48.91% | 51.16% | 51.88% | **54.73%** |
| GPT-6.3 earlier 18, revised and reviewed | 56.04% | 56.04% | 56.04% | 56.04% |
| Prior target 24, revised and reviewed | 48.51% | 56.91% | 50.89% | 60.48% |
| Prior earlier 18, revised and reviewed | 56.22% | 58.07% | 56.22% | 58.07% |
| Controlled 36 passages, revised drafts | 60.88% | 94.44% | 60.88% | 94.44% |
| Separate 30 development passages | 63.33% | 63.33% | 63.33% | 63.33% |

These are averages over equally weighted passages and all available repetitions. The report also includes both prompt variants, both stages, historical predictions and the controls with a second source deleted. No intervention lost a full pass in these replays. The gain on the controlled contrasts reflects a convention for representing attribution and says little about the ability to recover dependencies. It is important to preserve the attribution record alongside the alternative graph.

Among the 30 development passages, all 29 failures with correct verdicts and paths involve explicit joint or alternative conditions quoted as warrants where the references omit the corresponding warrant text. This is another annotation convention. Inspect such cases before treating higher scores as a reason to throw away a quotation.

## Reproduce offline

From the repository root, run the following. The replay checks the archived predictions, compares all proposed readings with the unchanged fidelity evaluator, and verifies that the observed traces are identical. A full replay takes about one minute on the development machine.

```sh
uv run --frozen python research/next-reader/meaning/replay.py --check
uv run --frozen python -m pytest -q research/next-reader/meaning
```

Omitting `--check` writes the generated results. All original archived drafts, reference graphs and scores stay intact.
