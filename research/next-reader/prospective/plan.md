# Do review suggestions transfer?

Measure the frozen [passage review](../../../src/holdsup/passage_suggestions.py) on fresh writing. Primary comparison is the **same reviewed roles graph** with and without all default suggestions. Measure all suggestions including rules separately as secondary. No selecting by result, matching to references, rewriting failed answers or choosing draws. Review copies are applied in full to measure them, even if a human would reject a suggestion. Include every passage.

Use the exact [first transfer brief](../transfer/assignment.md) and checker, with six new contexts. Writers choose content and labels together. This is the controlled, relatively explicit writing condition. It tests the narrative attribution convention used by these authors. It does not address the other question of independent interpretations. No author receives examples, reader instructions, or requests to include a particular phrase or reasoning problem.

| Group | Domain | Articles | Essays | Debates |
|---|---|---:|---:|---:|
| 1 | Neighborhood stores, deliveries and shopping | 3 | 2 | 2 |
| 2 | Music, crafts and community workshops | 2 | 3 | 2 |
| 3 | Animal care, gardens and the environment | 2 | 2 | 3 |
| 4 | Libraries, informal learning and campus life | 3 | 2 | 2 |
| 5 | Shared offices, volunteer organizations and clubs | 2 | 3 | 2 |
| 6 | Travel, outdoor recreation and tourism | 2 | 2 | 3 |

After saving the texts and references, run the same GPT-6.3 Astra medium, three shuffles, examples, 21-passage batches and independent M check as the previous comparisons. All writers and readers are separate Codex contexts. Save and check all output before scoring. D is an additional reference point. A missing or malformed draft counts as zero, a missing or failed review keeps D. Measure v1 full fidelity averaged equally by passage across all runs. Also report exact paths, verdicts, negative endpoints falsely accepted, decisive passes, intervention gains and losses, passage wins, ties and losses and the same paired passage bootstrap as before. Test whether all observed traces are unchanged with metadata alone. Do not change defaults or the scorer.

[Method fingerprints](method.sha256) date to before authorship. Membership and all author answers will be recorded before extraction. The result is an additional test, independent of the two earlier prompt comparisons. All passages are synthetic and have no independent human adjudication.
