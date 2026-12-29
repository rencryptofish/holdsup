# Check what an extraction says

A quotation locates words. An extraction adds an interpretation of those words. A graph can preserve every link while reversing the recommendation, so inspect the interpretation before reasoning about the graph.

## Inspect a claim in context

```python
from holdsup import Argument, check_grounding, check_passage

reading = Argument.from_extraction(
    {
        "thesis": "open",
        "claims": {
            "open": {
                "quote": "The library will open on Sundays",
                "proposition": "The library will open on Sundays.",
            }
        },
    },
    source="The library will open on Sundays only if funding passes.",
)
finding = check_grounding(reading)["open"]
assert finding.location == "unique"
assert finding.blocked and finding.issues[0].field == "condition"
assert finding.context == reading.source.text

assert not check_passage("Some members did not vote.", "Not all members voted.")
assert not check_passage("Load hit 1 GW.", "Load hit 1,000 MW.")
```

`start` and `end` select the actual quote. `context_start` and `context_end` select the surrounding sentence and a following qualification when recognized. Both use Python character offsets with an exclusive end. A repeated quote needs an adjacent `selector.prefix` or `selector.suffix` to identify the intended occurrence. `speaker` records the attributed speaker, while `source_speaker` can come from the source or a line label.

Use `check_warrants(argument)` for supplied warrants, keyed by step ID. A reconstructed warrant has no quoted span. Use `check_passage(quote, claim_or_text, context=surrounding_text)` for a passage you have located independently. If present, the context must contain the supplied quote. Passing a `Claim` also checks relevant structured fields. This helper does not locate the passage.

The rules inspect English cues for participant reversal, direction, polarity, quantifiers, uncertainty, comparisons, changed units and rates, populations, dates, conditions, denials and reported speech. A `conflict` blocks a fresh review binding. A `review` finding flags a question for the reviewer. For example, a nearby denial can concern a different sentence. Absence of a finding cannot establish fidelity or truth. Sentence splitting, reference resolution and the vocabulary of paraphrases are limited. Keep the original words available.

## Grade a reading against a reference

Use the [counterfactual fidelity benchmark](fidelity.md) to check whether a reading explains the effects of each intervention. The extraction grader below compares an entire graph against one or more references.

The [minimal pairs](../benchmarks/meaning.py) change only the three held-out theses. Run the examples from the project root.

```sh
uv run --frozen python benchmarks/meaning.py
uv run --frozen python benchmarks/meaning.py --export reversal | uv run --frozen holdsup grade -
```

| Variant | Structure exact | Reference coverage exact | Meaning exact | Different | Unassessed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Limited paraphrases | 3 | 3 | 3 | 0 | 0 |
| Reversed recommendations or direction | 3 | 3 | 0 | 3 | 0 |
| Freer rewrites | 3 | 3 | 0 | 0 | 3 |

These are controlled regressions on fictional passages. They do not estimate accuracy on new text.

- `structure_exact` checks the thesis, nodes, grouped premises, backing, force, scheme, objection targets and downstream probes. Probes run on the graph alone so a meaning conflict cannot silently change the structural score.
- `coverage_exact` checks the presence, origin, speaker and selected occurrence of the reference claims and warrants. A passage omitted from every reference can still escape this score. Use the source audit for document-wide coverage.
- `meaning_exact` requires agreement on every aligned claim and supplied warrant. `meaning_different` counts readings with a material difference. `meaning_unassessed` counts readings with unresolved comparisons and no established difference. Inspect `claims` and `warrants` for item-level results, including unresolved items in an otherwise different reading. A warrant absent from both readings has no text to compare.
- `exact` requires all three dimensions to agree in one reading. Missing predictions are listed separately and remain in `total`. Scores use the closest complete reading by fewest errors, with ties sorted by reading ID. `per_reading` includes every admissible alternative.

To adjudicate a freer paraphrase, inspect the source, reference and candidate. For an unassessed item with a matching anchor, add an `ExtractionDecision` to the query's `decisions`. Copy `revision` from the item's score and use the reference claim or step ID. The following example records a specific judgment about the rooms debate.

```python
from pathlib import Path
from holdsup import ExtractionSet, grade_extractions

dataset = ExtractionSet.from_json(Path("benchmarks/extraction.json").read_bytes())
guess = dataset.cases["rooms"].readings["primary"].model_copy(deep=True)
guess.claims["conclusion"].proposition = "We should lease the rehearsal rooms."
query = {"dataset": dataset, "predictions": {"rooms": guess}}
before = grade_extractions(query).closest["rooms"].claims["conclusion"]
assert before.status == "unassessed"

query["decisions"] = [{
    "passage": "rooms", "reading": "primary", "target": "claim",
    "item": "conclusion", "revision": before.revision,
    "equivalent": True, "reviewer": "Ari",
    "reason": "Lease and rent refer to the same rehearsal-room arrangement.",
}]
after = grade_extractions(query).closest["rooms"].claims["conclusion"]
assert after.status == "equivalent"
assert after.comparison.relation == "unassessed"
```

The original comparison stays visible. Set `target` to `warrant` for a step. A changed source, reference or prediction requires a new judgment. Duplicate, stale or unused decisions fail validation. This path cannot remove a grounding conflict, a missing anchor or a changed structured field.

## Compare claims across documents

Run `holdsup identity query.json` or pass the same object to `compare_identity`. Use `holdsup schema identity` and `holdsup schema identity-result` for the contracts.

```json
{
  "documents": {
    "article": {
      "thesis": "visits",
      "claims": {"visits": {"proposition": "Visits rose by 5%."}}
    },
    "debate": {
      "thesis": "visits",
      "claims": {
        "visits": {"proposition": "Visits increased by 5 percent."},
        "reversal": {"proposition": "Visits fell by 5%."},
        "testimony": {"kind": "attribution", "proposition": "Jo said visits rose by 5%."}
      }
    }
  }
}
```

Each pair has a machine `comparison` with a reason, method and changed fields. The effective `relation` reflects any recorded decision. The example compares one article claim with three debate claims. The increased-visits claim is equivalent, the decreased-visits claim is contradictory, and testimony about what Jo said is distinct.

| Relation | Interpretation |
| --- | --- |
| `equivalent` | The supplied readings agree by matching wording or a supported paraphrase with compatible fields. |
| `overlap` | The exact numeric ranges intersect without matching, or a common assertion has different qualifications. A qualitative overlap says nothing about the size of a shared population. |
| `contradiction` | The same factual predicate has opposite polarity, direction, Boolean values or disjoint quantitative bounds under matching scopes. |
| `distinct` | Different subjects, attributions, scenarios, or incompatible readings of a proposal make the claims separate. Two possible outcomes can both be possible. |
| `unassessed` | The available text or metadata leaves the comparison open. This includes unresolved references, grounding issues and unfamiliar paraphrases. |

The comparison supports exact scaled units from a small table, including common SI power and energy prefixes, metric lengths and masses, hours, minutes, percentages and percentage points. It distinguishes inclusive and exclusive bounds. It cannot infer a conversion, common population or shared scenario from similar wording alone. The two-claim helper `compare_claims(left, right)` compares the supplied readings directly. Reserve `same_context=True` for two interpretations of the same occurrence.

By default, document and claim IDs are sorted and the first 1,000 cross-document pairs are evaluated. `max_pairs` can range from 1 to 100,000. Inspect `complete`, `total_pairs` and `unassessed`. An incomplete enumeration leaves unseen pairs unclassified. To select candidates explicitly, add a `pairs` array. Each entry contains two references.

```json
{
  "left": {"document": "article", "claim": "visits"},
  "right": {"document": "debate", "claim": "reversal"}
}
```

Explicit pairs may refer to different claims in one document. A duplicated or reversed duplicate pair is rejected. For a human judgment add a `decisions` entry containing the result's `pair` and `revision`, a `relation`, `reviewer`, `reason` and optional `reviewed_on` date. Revisions cover both documents. A changed input invalidates the decision. Keep judgments under reviewer control because a revision does not authenticate the reviewer.

The API returns pairwise comparisons. It never pools evidence, changes graph nodes, infers transitive links or transfers an approval between documents. Check evidence independence separately.
