# Independent confirmation on articles, essays and debates

The [recorded experiment](RESULTS.md) is exploratory. The thirty new examples were authored for these tests. They are useful for debugging. A new confirmation set needs different authors and real independent annotations. None of the commands below contact a reviewer or a model service.

## Before generating predictions

Collect permissioned sources and preserve their exact text, speakers and context. Start a pilot with ten opinion excerpts, ten essays and ten debate transcripts. Use a different set to test a frozen candidate once it clears development checks. Keep the same author, event, topic family and transcript in a single split. Include varied lengths, dependencies crossing paragraphs, exceptions, irrelevant details, shared premises and attacks on reasons. Review close matches against demonstrations and retrieval data as well as the corpus itself. Record natural versus commissioned material and exclusions.

Give two annotators the same source IDs, genres, split and original text. Each independently prepares a [FidelitySuite](../../docs/fidelity.md#add-independent-cases) including expected endpoint verdicts. Ask a third person to resolve disagreements and freeze the primary reading. Track ambiguity and test agreed alternatives separately, with one fixed reading used for both contenders. Record the adjudicator's independently expected explanation at each endpoint using the IDs from the agreed reading. Never choose a reference after seeing predictions.

```sh
d=research/fidelity-next
uv run --frozen python "$d/study.py" freeze first.json second.json agreed.json registry.json > lock.json
uv run --frozen holdsup fidelity --suite agreed.json --split held_out --export > sources.json
```

Use the fields below for the registry. This is a fragment showing one endpoint. Supply one case per passage and an entry in `reasons` for every named state. The sorted lists must match the [trace contract](../../src/holdsup/_counterfactual.py). Have reviewers record these expectations before running the check. A perfect self-replay alone cannot detect shared mistakes in the trace builder.

```json
{
  "first": "Reader A",
  "second": "Reader B",
  "adjudicator": "Reader C",
  "reviewed_on": "2026-12-28",
  "cases": {
    "example": {
      "author": "author-1",
      "family": "family-1",
      "event": "event-1",
      "transcript": "session-1",
      "ambiguous": true,
      "rationale": "The second speaker disputes the premise.",
      "reasons": {"initial": []}
    }
  }
}
```

Omit event or transcript when inapplicable. The tool validates matching sources, checks splits, compares independent explanation labels, counts pre-resolution agreement on thesis, structure, coverage and meaning, and records revisions. The text overlap check uses a token-sequence similarity cutoff of 0.85. Inspect the within-split matches and reconcile cross-split alerts. It cannot detect every paraphrase. The names and review dates are declarations. Actual blinding and independence are procedural safeguards.

## Generation and review

Run only against the exported `Source` objects. Keep one prediction per source for each system, including nulls for failures. The [generation instructions](RESULTS.md#run-a-new-experiment) keep labels and traces in the evaluation environment. Hash the configurations and predictions before comparing or adjudicating. Each file below is a standard `FidelitySubmission` with a `predictions` mapping.

```sh
uv run --frozen python "$d/study.py" pack agreed.json packets a.json b.json --split held_out
```

The output directory must be new. Each `packet-N.json` is for a different reviewer. Keep `private-key.json` with the coordinator. Each packet hides system names, scores and the other predictions. The reviewer sees the source, frozen reference, candidate, a random ticket and any eligible wording items. A graph's style can still hint at its origin. Missing and invalid predictions never enter the review pool and remain zero-scoring.

Have each reviewer return a JSON array with one answer per ticket. Check the entire source for unsupported additions, including disconnected content. Refer to candidate IDs as `claim c1`, `step s2`, `warrant s2` or `objection o1`. Use an empty list if the reading adds nothing unsupported. Wording rulings are optional and limited to the eligible labels shown in the packet. Unresolved wording remains unassessed. An answer looks like this.

```json
[
  {
    "ticket": "replace-with-issued-ticket",
    "reviewer": "Reviewer 1",
    "reviewed_on": "2026-12-28",
    "unsupported": ["claim extra"],
    "reason": "The source gives no attendance figure.",
    "wording": {
      "claim rate": {
        "equivalent": true,
        "reason": "Both use the same denominator and time period."
      }
    }
  }
]
```

```sh
uv run --frozen python "$d/study.py" collect agreed.json rulings a.json b.json \
  --key packets/private-key.json --returns answers-0.json answers-1.json
uv run --frozen holdsup fidelity-audit a.json --suite agreed.json \
  --adjudications rulings/adjudications-0.json
uv run --frozen holdsup fidelity-audit b.json --suite agreed.json \
  --adjudications rulings/adjudications-1.json
```

Keep the same submission order. Collection checks for missing, repeated and unknown tickets, changed submissions, incompatible items and a person assessing two systems on one passage. A change to the wording or graph invalidates a recorded equivalence decision. The automatic score stays visible next to any reviewed score. `unsupported_addition_rate` remains null until every passage has a valid prediction and a whole-source assessment. It is distinct from the automatic count of unmatched items. Treat a missing review as unresolved.

## Sample size and decision

Use the [paired design](evaluation.md#3-confirm-on-unseen-prose). First choose an effect size worth detecting, how many independent topics or authors will be sampled per genre, and a maximum cost. Use the pilot distribution to simulate the number of independent groups needed. Repeated prompts, probes and excerpts from the same source do not count as independent new passages. The 30 invented examples cannot establish a real-world variance estimate.

For a sensitivity analysis, supply two `holdsup fidelity --details` reports and a JSON object mapping each passage to its independent source group. Each group must stay within one genre. Omit `--clusters` only for independent documents or reports containing their own cluster maps.

```sh
uv run --frozen python "$d/size.py" a.details.json b.details.json \
  --clusters groups.json --effect 5 --counts 30 60 100 150 --draws 5000
```

The simulator resamples groups within each genre, centers paired differences and estimates the chance of exceeding the upper 2.5% tail of the zero-gain distribution under a fixed shift. It assumes equal genre weights in the proposed trial. It also reports a simpler independent-document approximation. Neither calculation simulates the joint probability of passing safety checks.

Freeze the decision before the confirmation set. Require a paired lower bound above zero and a practically useful gain, illustratively five points. Check valid submissions, negative coverage, recall on decisive changes, unassessed cases, source coverage, conservative false support and independently verified unsupported additions. Report intervals even when the point estimate looks harmless. Track actual tokens, reviewer time, omissions and failures. Promote no policy on the strength of the authored or public sets alone.
