# Checking a graph against its sources

Keep the extractor's graph, the reviewer's judgments and the source documents
separate. `audit_sources(argument, review, pack)` answers four questions.

| Question | Where to look |
| --- | --- |
| Where does the wording occur? | `location`, `document`, `revision`, `start`, `end`, `quote_revision` |
| Does the reading preserve what was said? | `meaning`, `speaker`, `context`, `attestation`, `issues` |
| Does a particular evidence link agree with its declared stance? | `findings[id].declared_stance` and `stance_check` |
| Which parts of the source still need attention? | `coverage.mapped`, `omitted`, `unresolved`, `unavailable` and `excerpts` |

Whether the conclusion follows is a separate question for `Analyzer`. A verified
quotation can be false. Two sources can also quote the same underlying study.
Check source reliability and evidence families in the review.

## Run a complete example offline

The [trial example](../examples/sources/) contains minutes, a policy and a
separate attendance ledger. The ledger paraphrases a premise. Sam's sample
attestation records why the count refers to the same trial.

```sh
case_dir=examples/sources
uv run --frozen holdsup sources "$case_dir/argument.json" \
  --review "$case_dir/review.json" --sources "$case_dir/pack.json"

uv run --frozen holdsup bind-sources "$case_dir/argument.json" \
  --review "$case_dir/review.json" --sources "$case_dir/pack.json" --without-text \
  | uv run --frozen holdsup analyze "$case_dir/argument.json" \
    --review "$case_dir/review.json" --sources - --require sources --no-explore
```

The initial audit locates the ledger quotation. Its evidence stance still needs a
bound review. The second command records the review against this exact reading
and these documents. The trial rule now supports renewal. The Python equivalent
shows which checks changed.

```python
from pathlib import Path
from holdsup import Analyzer, Argument, Review, SourcePack, audit_sources, bind_sources

path = Path("examples/sources")
argument = Argument.from_json((path / "argument.json").read_bytes())
review = Review.from_json((path / "review.json").read_bytes())
pack = SourcePack.from_json((path / "pack.json").read_bytes())

audit = audit_sources(argument, review, pack)
assert audit.blocked_findings == ["count"]
assert audit.coverage.complete

bound = bind_sources(argument, review, pack)
portable = bound.without_text()
replay = audit_sources(argument, review, portable)
assert replay.findings["count"].archived
assert replay.findings["count"].stance_check == "reviewed"

engine = Analyzer(argument, review, sources=portable, options={"require": ["sources"]})
assert engine.evaluate(explore=False).claims["renew"].status == "supported"
```

## Supply the source material

A source pack is JSON. Run `holdsup schema sources` for its input schema.
No package operation fetches a URL. Give the library independently obtained
plain text. Keep the extractor's own quotations in the argument or review.

- `documents` maps IDs to snapshots. Use `role: "argument"` for the article or
  debate, `"evidence"` for an external record, or `"both"` for a document that
  serves both roles. Only argument documents enter reverse coverage. The
  default role is `"argument"`. Use separate IDs for distinct versions.
- Supply `text` plus optional `title`, `speaker`, `context`, `url`, `snapshot` and
  `published_on`. A supplied `revision` must match the lowercase SHA-256 of the
  exact UTF-8 text. Even whitespace changes the revision. Use `scope: "excerpt"`
  for partial input. Excerpts require interpretation review and leave the rest
  of an argument document unaccounted for. Use `unavailable_reason` without
  text or revision for a known gap such as a chart requiring visual review.
- Set `medium` to `"transcription"` for a reading of visual or audio material.
  Give the original recording or image identifier in `snapshot` and identify
  the transcriber and region or time range in `context`. Offsets and the text
  revision describe the transcription. Even a verbatim match needs a separate
  review against the original.
- An embedded `argument.source` automatically has ID `source`. The ID cannot be
  replaced in the pack. An existing single-source extraction works with no pack.
  Running `analyze` on an embedded article automatically checks passage coverage.
- `claims` and `warrants` map stated claim IDs and stated-warrant step IDs to
  references. Reconstructed items have no quotation obligation. With a single
  argument source, HoldsUp can select it automatically. Use explicit references
  for several documents.
- `findings` maps each individual evidence ID to a reference. A source name
  matching a document ID, or a URL matching one eligible document, can select
  that document automatically. URL matching disregards fragments. Check named
  sections separately when converting HTML to text. A supplied finding
  snapshot must match the document's snapshot or content revision. For older
  reviews, `holdsup.provenance.finding_ids(review)` returns generated keys in
  evidence order. Stable explicit IDs simplify future edits.

A reference needs `document`. It inherits the item's `quote` or
`warrant_quote`. When the item lacks a quotation, add a `quote` to the reference
or supply `start` and `end`. Positions are zero-based Python string offsets with
an exclusive end. Letter case and punctuation matter. Whitespace runs can
differ. A `selector` with an immediate `prefix` or `suffix` disambiguates repeated
text. Every supplied locator has to agree. The check stores the actual selected
span's SHA-256 as `quote_revision`.

## Interpret and review findings

The link status is `checked`, `incomplete`, `conflict` or `stale`. Location alone
does not establish meaning. A matching whole sentence with no detected issues
can count as `verbatim`. A directly matching support finding then has stance
`consistent`. Paraphrases, partial quotations and non-supporting stances require
a reviewer. A reversal such as changed direction or an altered unit can flag
a supporting finding even before its first binding. A contradictory finding
needs a separate stance judgment. A different unit alone cannot establish
that two events conflict.

A finding that repeats the claim's own passage from the same document revision
needs a separate bound stance review, even when the entire sentence matches.
An attestation dated before the document's publication is a conflict.

After reading the source in context, attach a decision to the relevant
reference. This example checks a single finding.

```json
{
  "document": "ledger",
  "attestation": {
    "decision": "accepted",
    "evaluator": "Sam",
    "reviewed_on": "2026-09-05",
    "reason": "The ledger and the minutes count the same two trial evenings."
  }
}
```

An open decision leaves the link incomplete. A rejection records a conflict.
Acceptance counts once the reviewer runs `bind_sources`. A detected direct
reversal in a supporting link still requires correction. Binding preserves
incomplete and conflicting results, so a current receipt may contain both.
Supply `as_of="2026-09-04"` to `audit_sources` to withhold later documents or
reviews. Analyzer also applies its normal evidence availability rules.

With `--require sources`, `blocked_claims` withholds unverified stated claims,
`blocked_steps` withholds steps with unverified stated warrants and
`blocked_findings` removes only the affected evidence links, including
unsupported vetoes. Other evidence and independent routes remain available.
Supplying a pack alone adds the audit. `--strict` enables the other reasoning
requirements as well. Source receipts and review receipts are separate.

## Check coverage in the opposite direction

The scanner divides argument text at sentence, clause and quotation boundaries.
A quote ending before “only if funding passes” leaves that condition visible.
English cues highlight exceptions, alternatives, qualifications, objections and
reasons. Unmarked prose still counts. Segments are review prompts. Their count
does not estimate how many arguments the extractor missed.

Unique stated anchors provide automatic structural mappings. An interpretation
can still be wrong on a mapped span. Add `passages` for explicit dispositions.
Targets are existing claim, step or objection IDs. Omissions require reasons.

```json
{
  "passages": [
    {"document": "minutes", "quote": "Meeting notes", "disposition": "omitted",
     "reason": "Heading only."},
    {"document": "minutes", "quote": "A festival drew visitors.", "disposition": "mapped",
     "targets": ["festival_objection"]},
    {"document": "minutes", "quote": "Except on Fridays.", "disposition": "unresolved",
     "reason": "Is the exception relevant to the trial?"}
  ]
}
```

Overlapping, conflicting dispositions stay unresolved. `coverage.complete`
requires full argument documents and an accounting of each scanned segment.
An incomplete inventory raises a warning. It cannot decide which independent
graph routes fail. A reviewer still needs to inspect omissions and determine
whether a qualification affects a particular claim.

## Save receipts without redistributing articles

`bind_sources(...).without_text()` removes pack document bodies, automatically
captured sentence contexts and the text of the coverage inventory. It keeps
explicitly supplied fields such as quotes, selectors, context metadata,
titles, reasons and URLs. Inspect those fields before sharing. For a pack
that contains no quotations, use offsets for references and decisions.
An embedded source remains in the argument.

An archived check replays a historical result. Supplying the original bytes
again allows a fresh location check. Changing a document, target, wording,
locator or attestation invalidates dependent receipts. A warrant also depends
on its premise and conclusion readings. `stale_coverage` names argument
documents whose coverage inventory needs rechecking. An evidence-only edit
can invalidate a finding and leave this list empty.
After rechecking edits against actual
text, use `replace=True` or `--replace` to issue new receipts. Digests detect
edits. They cannot authenticate a reviewer, establish document origin or
protect against someone intentionally constructing a new receipt.

## Replay the expanded forecast

From a repository checkout, run the [Situational Awareness source audit](../research/sa-2026-12-28/source_pack.py).

```sh
uv run --frozen python research/sa-2026-12-28/source_pack.py
```

The receipt records four essays, six other public HTML pages, two sets of
rendered-page excerpts and a chart transcription. It locates all 15 stated
claims. The evidence includes **14 textual spans and one AI transcription**
of the [projection chart](https://situational-awareness.ai/wp-content/uploads/2024/06/overview_ooms_2023to2027.png).
The script stores a short reading of the title and left column. The receipt
identifies the pixel region and keeps separate digests for the PNG bytes and
the reading. All claim interpretations and evidence stances remain unassessed.
The 1,293 unresolved text segments include prose outside the selected forecast
argument.

| Evidence source | Located material | Links |
| --- | --- | ---: |
| [Essay I](https://situational-awareness.ai/from-gpt-4-to-agi/#algorithmic) and [Essay II](https://situational-awareness.ai/from-agi-to-superintelligence/#footnote-5-71) | Algorithmic gain and three infrastructure inputs in the cited sections | 4 |
| [Epoch AI](https://epoch.ai/publications/training-compute-of-frontier-ai-models-grows-by-4-5x-per-year) | Historical compute growth estimate | 1 |
| [Language model efficiency](https://arxiv.org/abs/2403.05812), [GPT-4](https://arxiv.org/abs/2303.08774) and [ReAct](https://arxiv.org/abs/2210.03629) | Abstracts of the three cited papers | 3 |
| [METR capability update](https://metr.org/blog/2026-11-20-q4-2026-capability-update/) | Findings in headings 3.A.1 and 3.B.2, including the feedback conditions | 2 |
| [METR acceleration assessment](https://metr.org/blog/2026-11-05-anthropic-ai-rd-acceleration-assessment/) | Capabilities index growth estimate | 1 |
| [Anthropic](https://www.anthropic.com/research/ai-changing-ai-research) and [OpenAI](https://openai.com/index/research-acceleration-jagged-frontier/) | Two rendered workstream passages and one experiment-count update | 3 |
| [Projection chart](https://situational-awareness.ai/wp-content/uploads/2024/06/overview_ooms_2023to2027.png) | AI transcription of the title and compute range | 1 |

The case script has an optional networked `--refresh`. It fetches the four
essays, six additional pages and the chart. It checks specific named sections,
paragraph hashes and the original PNG digest. A matching image digest only
establishes that the image bytes are unchanged. The script preserves the
earlier validated Anthropic and OpenAI receipts.
Those sites returned HTTP 403 to direct scripted requests. To recheck those
three links, add `--exports FILE` with independently obtained, authorized
rendered text in a JSON object. Use string keys `anthropic` and `openai`, with
a newline between paragraphs inside each value. The script selects the
published AL4 share, the workstream-level autonomy qualification and the
December 23 experiment-count update by exact normalized paragraph hashes.
A changed target or missing span stops the refresh before it writes a receipt.
