# How to tell whether an extractor actually improved

The [completed pilots](RESULTS.md) and [independent review tools](study.md) implement the design below. The original v1 scorer is still the comparison standard. The [additional adapter](extended.py) handles the other Part 2 slices separately.

**Run the incumbent and one frozen challenger on the same new sources.** Preserve the [published v1 result](../../benchmarks/fidelity_microtexts.results.json) as a regression check. The 56.99% measures a single assistant's relation predictions on 94 presegmented arguments. The 81.33% verdict agreement includes probes with wrong explanations. The benchmark replaces text with [segment symbols](../../benchmarks/microtexts.py) during replay. A better paraphrase checker alone cannot raise this score.

| Priority | Experiment | What would count as progress |
| --- | --- | --- |
| 1 | Freeze v1 and run the controls below | Every reported gain can be attributed to predictions, grading or human review separately |
| 2 | Repeat extraction on a second public corpus | A paired increase in macro fidelity on new relation inputs at matched cost |
| 3 | Test fresh articles, essays and debates under independent review | A gain from raw text that survives the coverage and false-support checks below |

## 1. Check the evaluator before choosing a model

These are **local development probes** on HoldsUp 0.4.0. Start each row from a fresh reference copy. All five retain perfect verdict agreement.

| Development edit | Fidelity before → after | Interpretation |
| --- | ---: | --- |
| `dev01`, set `steps["arrange"].scheme = " GENERAL "` | 100% → 0% | [Scheme lookup](../../src/holdsup/schemes.py) strips whitespace. [Step matching](../../src/holdsup/extraction.py) turns it into underscores. |
| `dev02`, set `claims["claim"].meaning = Proposition(modality="recommended")` | 100% → 0% | The source already says “should”. Adding correct metadata conflicts with an unspecified reference field. |
| `dev01`, add disconnected `claims["extra"] = Claim(origin="reconstructed", proposition="Attendance doubled.")` | 100% → 100% | An invented detail outside the tested paths escapes the local meaning check. |
| `dev03`, set `objections["error"].reason = "The scanner is accurate."` | 100% → 100% | The attack still targets the right inference. Its prose contradicts its premise. |
| `dev02`, replace `keep` with `sell` in the thesis proposition only | 100% → 0%, then 100% with a test approval | The changed wording is unassessed. An equivalence decision supplied in the same submission can override it. |

Reproduce from the repository root with `uv run --frozen python`. The first two edits test grading policy. The last three measure its limits.

```python
from holdsup.fidelity import load_fidelity_suite, score_fidelity
from holdsup.models import Claim, Proposition


def run(key, edit):
    suite = load_fidelity_suite()
    suite.cases = {key: suite.cases[key]}
    arg = suite.cases[key].reference.model_copy(deep=True)
    edit(arg)
    data = {"predictions": {key: arg}}
    result = score_fidelity(suite, data, split="development")
    print(key, result.summary.score, result.summary.verdict_score)
    item = result.cases[key].reading.claims["claim"]
    if item.status == "unassessed":
        data["decisions"] = [
            dict(
                passage=key,
                reading="primary",
                target="claim",
                item="claim",
                revision=item.revision,
                equivalent=True,
                reviewer="Test fixture",
                reason="Negative control",
            )
        ]
        print(
            "with test approval", score_fidelity(suite, data, split="development").summary.score
        )


run("dev01", lambda a: setattr(a.steps["arrange"], "scheme", " GENERAL "))
run(
    "dev02",
    lambda a: setattr(a.claims["claim"], "meaning", Proposition(modality="recommended")),
)
run(
    "dev01",
    lambda a: a.claims.update(
        extra=Claim(origin="reconstructed", proposition="Attendance doubled.")
    ),
)
run("dev03", lambda a: setattr(a.objections["error"], "reason", "The scanner is accurate."))
run(
    "dev02",
    lambda a: setattr(
        a.claims["claim"], "proposition", "We should sell the local radio station."
    ),
)
```

**A denominator trap.** Restrict `suite.cases` to `dev01` and `dev02`. Submit both reference copies, changing only `dev01.steps["arrange"].premises` to `["booking"]`. Then omit `dev01`. Macro fidelity stays at 50% while [false support](../../src/holdsup/fidelity.py) falls from 2/5 to 0/2 and unassessed probes rise from 0/8 to 4/8. Missing predictions already score zero. Report answered negatives over all eligible negatives alongside the existing rate. Also show the conservative bound `(false supports + unanswered negatives) / all negatives`, here 2/5 → 3/5.

**Separate changes to the metric.** Retain v1 outputs. In a new version use one scheme normalizer, flag extra structured details for source review, and keep explicit conflicts failing. Add [behavioral controls](https://aclanthology.org/2020.acl-main.442/) that preserve a reading under ID, order and spelling changes and reject changes to polarity, units, speaker and attack target. Run both frozen prediction files under both graders. Compare extractors within each grader and graders on each file. Only a within-grader difference measures extraction lift.

## 2. Run a public transfer experiment now

We verified the [second Arg-Microtexts release](https://github.com/discourse-lab/arg-microtexts-part2/tree/99b652352212d69b76200f7ad85660b5b597c42a) locally. Skeppstedt, Peldszus and Stede (2018) describe [crowdsourcing and changes to annotation](https://aclanthology.org/W18-5218/) and specify CC BY-NC-SA 4.0. Keep the corpus separate from the package. Its public availability makes prior model exposure possible.

| Structure | Explicit main claim | Implicit main claim |
| --- | ---: | ---: |
| One text segment per argument unit, bijective mapping | 114 | 30 |
| Other segmentation | 23 | 4 |

The **114** compatible passages span **34** topic IDs. The reference control reproduced **6,153/6,153** probes using the current converter. This establishes compatibility only. The other 57 documents contain harder cases, so label this slice explicitly. The [extended adapter](extended.py) collects split units and removes `implicit="true"` text before constructing reader input. The upstream file inserts the answer in uppercase. Renumber visible segments and test implicit thesis reconstruction separately.

[The local transfer script](transfer.py) checks a pinned digest across 171 XML files, selects eligible arguments and uses the v1 intervention policy and scorer. Its suite name and provenance are specific to this slice. Only `--export` emits source text. Obtain the corpus separately for permitted uses. From the repository root run these commands.

```sh
work=$(mktemp -d)
d=research/fidelity-next
git clone --quiet https://github.com/discourse-lab/arg-microtexts-part2.git "$work/second"
git -C "$work/second" checkout --quiet --detach 99b652352212d69b76200f7ad85660b5b597c42a
uv run --frozen python "$d/transfer.py" "$work/second" --reference > "$work/control.json"
uv run --frozen python "$d/transfer.py" "$work/second" --export > "$work/segments.json"
```

Keep all evaluation files outside the prediction environment. Show each reader just one numbered text from the export. Strip even the opaque passage ID, using it only to reassociate answers. The [pilot](pilot.md) gives the move syntax and prompts. Lock one baseline and one challenger before the experiment. If the original assistant setup cannot be reproduced, use a fresh documented incumbent. Record model revision, prompt, decoding, retries, tokens, cost and latency. A larger inference budget needs a separate cost comparison.

After sealing both ID-to-move submission maps, score them as follows. The [paired comparison](compare.py) uses the evaluator’s embedded topic groups for this corpus. Detailed reports contain answer traces and belong in the evaluation environment.

```sh
for arm in incumbent challenger; do
  uv run --frozen python "$d/transfer.py" "$work/second" \
    --submission "$work/$arm.json" --details > "$work/$arm.details.json"
done
uv run --frozen python "$d/compare.py" "$work/incumbent.details.json" "$work/challenger.details.json"
```

For broader transfer, [persuasive essays](https://aclanthology.org/J17-3005/) support span and relation diagnostics. [DialAM](https://aclanthology.org/2024.argmining-1.8/) offers speaker turns and propositional and speech-act links. Both need independent judgments of which reasons work jointly and what happens when evidence changes before reporting counterfactual fidelity.

## 3. Confirm on unseen prose

1. **Collect a separate pilot.** Start with 30 unpublished, permissioned English sources, ten each from opinion articles, essays and transcribed debates. Include linked reasons, independent alternatives, exceptions, attacks on inferences, speaker changes and plausible distractions. Keep author, topic family, event and transcript disjoint across pilot and test. Check exact and near duplicates against development examples, demonstrations and retrieval data. Commissioned material reduces exposure but may sound artificial. Retain natural excerpts with sufficient context and report results by origin.
2. **Freeze the answer key independently.** Two annotators working separately record spans, speaker, thesis, implied assumptions, steps and objections. A third resolves disputes before predictions exist. Publish pre-resolution agreement and ambiguity counts. Predeclare one primary reading and report sensitivity to agreed alternatives. Never pick the best reading per submission. For each source include withdrawals that change acceptance and controls that preserve it where possible. Have reviewers record the expected verdict and active or blocked reasons at both endpoints. Check these against the evaluator before freezing. [Reference and candidate replay](../../src/holdsup/fidelity.py) compute labels separately but share [the trace builder](../../src/holdsup/_counterfactual.py).
3. **Run once against sealed labels.** Give both systems identical raw passages, schema and budget, with no access to repository files, probe outcomes, decisions or labels. Freeze one graph per ID and hash inputs, configuration and outputs. Reject model-supplied decisions. Blind independent reviewers to system identity and scores, record dated revision-bound decisions separately, and publish automatic and reviewed scores side by side. Audit [whole-source coverage](../../docs/sources.md), unsupported added claims, objection prose and speaker attribution as separate outcomes. Keep missing and invalid graphs in the denominator. Retire a test set to regression use after inspection.
4. **Estimate uncertainty in paired gains.** Compute one difference in pass rates per argument. Report the mean, wins/ties/losses and a 95% percentile interval from 10,000 [paired bootstrap](https://aclanthology.org/W04-3250/) draws with a recorded seed. Draw independent source groups within genre, retaining all related documents and probes together. For Part 2 resample topic IDs, recomputing the document-weighted mean in each draw. With only 34 topics treat this as exploratory. Show decisive recall, wrong paths, answered negatives, false support, unassessed rate and cost alongside it.
5. **Size the test before looking.** For a two-sided 5% test against zero and 80% power at a true five-point gain, an independent-pairs normal approximation gives `ceil((2.802 × SD(paired differences) / 0.05)²)`. At SD 0.25 this means 197 independent arguments, at 0.35 it means 385. These are planning examples. Use [pilot simulations](https://aclanthology.org/2020.emnlp-main.745/) with observed clustering, score variation and missingness to choose final counts. A balanced 210-source test is a starting option only under the lower variance assumption and independent sampling.

**Proposed decision rule.** Select one challenger on development data. Confirm an improvement only if the paired lower bound exceeds zero. For adoption also require the prespecified worthwhile gain (illustratively five percentage points) and check the following against the incumbent.

- Preserve the share of valid submissions, the fraction of eligible negative endpoints answered and decisive recall.
- Preserve source coverage, measured as the mean fraction of each source's independently marked material claims and objections recovered. Missing graphs recover zero.
- Avoid increases in the conservative false-support bound and the share of sources containing any unsupported addition.

Report uncertainty on each guardrail. A noisy non-worsening point estimate is weak evidence of safety. The power examples concern detection against zero, so simulate the complete adoption rule separately.
