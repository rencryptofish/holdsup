# Transfer design

Each author has a fresh GPT-6.3 Astra context at medium effort. Give each one a private directory containing the [assignment](assignment.md) and a copy of the [consistency checker](build.py), with permission to call the checker only on their own work. No reader, prior data, benchmark outcomes or other assignments are supplied. They set their own intended interpretations before extraction. The study uses every authored passage. Neither the package nor the coordinator selects a preferred interpretation after seeing predictions.

| Author | Domain | Articles | Essays | Debates |
|---|---|---:|---:|---:|
| 1 | Food, home and shared spaces | 3 | 2 | 2 |
| 2 | Work, training and communications | 2 | 3 | 2 |
| 3 | Arts, local history and public events | 2 | 2 | 3 |
| 4 | Amateur sports, travel and leisure | 3 | 2 | 2 |
| 5 | City services, transport and public space | 2 | 3 | 2 |
| 6 | Nature, animals and small community projects | 2 | 2 | 3 |

The main comparison uses the previous revised instructions and the frozen candidate on the 42 new texts. The same six development examples precede each source. Three paired runs each use the same source order in both arms and the same separate certainty review. Measure full v1 fidelity, exact paths, paired verdicts, false acceptance and decisive recovery. Count malformed or missing drafts as zero, and retain valid drafts if review fails. Score each variant on each text, without exclusions or annotated overrides. The primary contrast averages three paired full fidelity differences within each passage, then across passages. The same model family generates and reads the cases. New authorship tests dependence on the earlier texts. It does not establish accuracy on real journalism.
