# How to check or reproduce the run

[Analysis](README.md) · [Interactive report](report.html) · [Results by reading](results/) · [Corpus manifest](sources.json)

The report works from a local file with JavaScript enabled. It loads no remote scripts or fonts. Source links go to the original websites. Each claim label is a short model paraphrase. A text-block number refers to the normalized page, starting at 1. A link points to the nearest available section or the page, so it may take further scrolling to reach the precise line.

## What ran

- **Code.** HoldsUp 0.6.0, repository revision [4996a01](https://github.com/rencryptofish/holdsup/commit/4996a01b792d036f949d19f6446d47a9aadd928d). The study lives outside the package. The local environment used Python 3.13.13, Pydantic 2.14.4, Z3 5.5.0 and Node 22.22.2.
- **Text.** The introduction and eight essays were fetched from [situational-awareness.ai](https://situational-awareness.ai/) on 29 December 2026. The [collector](sources.py) keeps headings, prose, lists, HTML table text, captions and 120 text notes. It excludes navigation, repeated home-page blurbs and link markers. The resulting 48,547 words are counted by whitespace. Figures, equations rendered only as images, and the separate PDF were outside the text input.
- **Model.** Fresh Codex agents configured with `gpt-6.3-astra`, high reasoning effort and no parent history performed the model work. The package generated prompts through its offline response interface. The agents read prompt files, could inspect the same source in plain text and use local code to assemble and check JSON, and wrote a response per request. This is an agent-assisted run. It does not measure one-call API performance, token cost or latency. Some short or related assignments in a single arm were batched. A, B and C for the same input always had separate contexts. These repeated readings share a model and prompt, so they can share errors. No previous hand-built argument graph served as extraction input.
- **Checked readings.** The nine pages each had three calls to `extract_with_checks` with the same prompt per page. Three further runs read the nine texts joined in order with two newlines between pages. [Page prompts](settings.json) and the [combined prompt](series.json) are pinned by digest. The initial choice for display was A. There was no ranking or best-of-three selection.
- **Dependency comparison.** Each page also had one `extract_passage` run with the dependencies strategy, followed by an independent M certainty review. This makes 39 initial graphs in all. The combined text has no fourth arm. The 30 extra assumptions form a separate variant using the package’s A assumption review against the first combined graph.
- **Language review.** A separate model pass per input labeled A, compared the readings and mapped specific [questions](questions.json) to claim IDs, allowing no match. IDs and coverage are checked by [annotate.py](annotate.py). This pass could not change the extracted graphs. The displayed questions, selected comparisons and counterfactuals are exploratory. The exact five-sentence comparison uses matching spans in [scope.py](scope.py), independently of these semantic mappings.
- **External review.** Extraction received only article material and the package prompt. Later, two separate model contexts received identical source selections and [reference notes](references.json). The notes summarize public sources and a calculation as of 29 December 2026. A date at month-end may denote a source giving only a month. Each reviewer gave one judgment per claim, grouping citations into one assessment, and assessed relevance, sufficiency and warrant separately for the selected inferences. The 17 claims and 13 inferences were chosen for importance or checkability after inspection. There is no representative sampling claim. These judgments are provisional where revision binding was unavailable. The source documents behind the notes may change.

The [readings](readings/) contain structured model answers. When a field reproduces source language, it normally uses a `$span` in the local snapshot. Offsets count Unicode characters and exclude the end. A `spaces` flag indicates normalized whitespace. The [archive](archive.py) round-trips each JSON response through HoldsUp and checks source, prompt and canonical response digests, including ineligible tests and rejected patches. It preserves the model’s JSON values, not transport whitespace or a provider attestation. The raw pages, private prompts and locally compiled intermediates are kept under the ignored directory `.holdsup-runs/sa-astra-high`.

## How the logic was tested

**Conditional tests.** An ordinary run with no evidence or assumptions leaves a claim unsupported unless it has an independent basis. A hypothetical grant allows an input or a defeasible step for one scenario. The original checks allow the model to propose what should happen after a set of grants. HoldsUp evaluates the resulting grounded argumentation framework.

Across the nine pages, all 27 checked graphs were valid on their first attempt. The three readers supplied 2,883 claim entries, 2,018 inferences and 377 objections across repetitions. Of 2,756 stated claims, 2,753 had a unique source location. A unique location only establishes that the excerpt can be found. The remaining 127 claims were reconstructions. Four stated entries were withheld due to grounding conflicts. Of the 189 self-predictions, 118 were positive. Withholding all directly granted intermediate claims changed 103 positive results. The original starting inputs and steps were left in place. This test did not substitute every lower-level premise for each removed intermediate. Withdrawing one grant at a time changed 770 of 1,321 results.

For the combined input, 19 of 21 initial checks ran. A and C each proposed one grant on a blocked claim. HoldsUp requested one revision apiece. Those responses changed tests only. A granted `breakthrough` and C granted `later` in the affected tests, moving beyond the disputed inputs. All 21 selected tests ran and matched. The [draft and selected checks](results/series.json) let readers inspect the difference. The method assesses internal consistency. The tests come from the reader that built each graph.

**Structural tests.** [stress.py](stress.py) allows eligible inferences and varies eligible claims that have no incoming rule. It never grants the target, the thesis, or an intermediate claim directly. The 60-second study budget applies per solver operation where specified. It does not change the package default. An incomplete result aborts the corresponding analysis. The script checks for a smaller supporting witness, breaks ties deterministically, and replays witnesses with the package. It separately removes inferences to distinguish rules needed in one case from rules needed across all assignments of starting premises.

[probes.py](probes.py) compiles two predicates over the same named switches, combines them in one solver context and replays each witness. Of 43 questions across three readings, 53 have counterexamples to necessity, 47 require the other claim, five have an unreachable target, seven map both questions to one node and 17 have an unmatched claim. Allowing individual inferences to vary changes the first two counts to 57 and 43. The viewer presents the fixed-inference results. The [probe files](probes/) retain both variants. The exact-match test for the categorical forecast and the question about the plausibility of a slower scenario refer to different sentences.

**Overlap.** For A/B, A/C and B/C on each of the nine pages, [evaluate.py](evaluate.py) takes a set intersection and union. The pooled ratio sums the 27 intersection sizes and divides by the sum of union sizes. Article size therefore matters. The combined series is separate.

| Compared item | Shared | Union | Overlap |
|---|---:|---:|---:|
| Unique source spans | 2,427 | 3,079 | 78.82% |
| Directed support links with unique endpoints | 1,857 | 4,239 | 43.81% |
| Directed links restricted to endpoints both readers selected | 1,857 | 2,970 | 62.53% |
| Complete premise and backing groups with the same conclusion | 799 | 2,803 | 28.51% |

The last row compares direct premise sets and backing sets separately, with the conclusion, requiring every member to have a unique span. It drops a group if a member is reconstructed or ambiguous. It ignores warrant wording, objections, modality, and differences in paraphrase. Splitting a sentence differently can eliminate an exact match. The built-in strict panel chose no merged reading for any of the nine pages or the combined input. These measures have different denominators from the package’s human-labeled benchmark.

**Certainty failure.** The independent dependency graphs contained 1,847 claims, 1,494 inferences and 188 objections. All nine optional M reviews failed validation. HoldsUp leaves the original graph in the M slot on failure. In the detailed results, `selected` identifies the returned slot. In [summary.json](summary.json), `effective` records D when the returned content was the unmodified draft. The original graph and call errors remain available.

[certainty.py](certainty.py) submits each of the 256 proposed edits individually to the existing `PassagePatch.apply` method. Of the 114 rejected edits, 91 failed the strict cue/qualification rule and 23 failed the unambiguous-grounding check. The cue diagnostics overlap because a sentence can have both a negation and multiple certainty cues. The other 142 validated individually and as a subset on each page. These are technically valid edits. Their semantic accuracy is unscored. The [diagnostic](certainty.json) never replaces the submitted batches.

**Viewer.** [graphs.py](graphs.py) exports the compiled framework, gates and objections from the installed package for each A reading and the augmented graph. The browser uses [a small JavaScript implementation](live.js) of the grounded labeling procedure. [check_live.cjs](check_live.cjs) compares every claim, step and objection to Python on 620 scenarios, including randomized grants. The JavaScript viewer makes no model calls. It shows one conclusion’s immediate premises, alternatives, objections and downstream links. The full claims list permits direct grants. The named root-only tests use stricter constraints.

## Reproduce from the repository root

The package lock file pins dependencies. Use the revision above, with uv and Node available. Source collection uses the original local HTML if present. Otherwise it fetches the nine articles, verifies the normalized text against the stored digests and stops if content has changed. No API key or model calls are needed to replay. A new stochastic extraction will generally differ.

```sh
study=research/sa-astra-high
uv run --frozen python "$study/sources.py"
uv run --frozen python "$study/packets.py" prepare
uv run --frozen python "$study/evaluate.py"
uv run --frozen python "$study/annotate.py" verify
uv run --frozen python "$study/probes.py"
uv run --frozen python "$study/scope.py"
uv run --frozen python "$study/series.py"
uv run --frozen python "$study/assumptions.py" verify
uv run --frozen python "$study/certainty.py"
uv run --frozen python "$study/evidence.py" verify
uv run --frozen python "$study/schedule.py"
uv run --frozen python "$study/graphs.py"
uv run --frozen python "$study/build.py" --verify
uv run --frozen python -m pytest -q "$study/test_study.py"
```

For a faster check, start with the study tests after source collection. Use `evaluate.py I II` for a subset or `evaluate.py --uncached` to disable the process-local cache of exact quote locations. Run `build.py` without the verification flag to regenerate the HTML and summary from the compiled data.

To inspect the exact wording and immediate support behind a claim locally, try these examples.

```sh
uv run --frozen python research/sa-astra-high/links.py series decade
uv run --frozen python research/sa-astra-high/links.py series super
uv run --frozen python research/sa-astra-high/links.py II confront
uv run --frozen python research/sa-astra-high/links.py series superintelligence --arm C
```

The project-level regression suite can be run separately with `uv run --frozen python -m pytest -q`. Several tests use wall-clock solver limits. Keep unrelated heavy jobs to a minimum for those tests.
