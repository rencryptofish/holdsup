"""Refresh the data embedded in the offline report."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
GROUPS = {"old": "Original", "new": "Transfer", "extra": "Reserved"}
READERS = {"h": "Archived draft", "i": "Fresh draft", "l": "Post-selection draft"}


def chart_rows(results, replication, paired):
    rows = []

    def add(group, title, label, name, stage, suffix):
        target = label + "_" + suffix
        draft = group["readers"][label]
        comparison = group["contrasts"][f"{label}_to_{target}"]
        trial = group["readers"][target]
        low, high = comparison["paired_95_interval_points"]
        if not -10 <= low <= high <= 20:
            raise ValueError("rescale the plot to include all intervals")
        rows.append(
            dict(
                collection=title,
                n=group["arguments"],
                reader=name,
                stage=stage,
                low=low,
                high=high,
                gain=comparison["gain_points"],
                start=100 * draft["macro_fidelity"],
                end=100 * trial["macro_fidelity"],
                wins=comparison["wins"],
                losses=comparison["losses"],
                ties=comparison["ties"],
                negatives=trial["negative_endpoints"],
                false0=draft["false_acceptances"],
                false1=trial["false_acceptances"],
                decisive=group["decisive"],
                correct0=draft["decisive_correct"],
                correct1=trial["decisive_correct"],
            )
        )

    for key, title in GROUPS.items():
        versions = [(results[key], label, name) for label, name in READERS.items()]
        if key in replication:
            versions.extend(
                [
                    (replication[key], "archived", "Archived, new checks"),
                    (replication[key], "fresh", "All new readings"),
                ]
            )
        for group, label, name in versions:
            if label in group["readers"]:
                for stage in (1, 2):
                    add(group, title, label, name, stage, f"stage{stage}")
        if key in paired:
            group = paired[key]
            for label, name in {
                **READERS,
                "N": "Replication draft",
                "M": "All new readings",
            }.items():
                if label not in group["readers"]:
                    continue
                if label != "M":
                    add(group, title, label, name, 3, "search")
                add(group, title, label, name, 4, "paired")
    return rows


def prose_rows(report, patch):
    rows = []
    for batch, group, label in [
        ("history", "existing", "Original 18 · archived"),
        ("fresh", "existing", "Original 18 · fresh"),
        ("fresh", "natural", "New 24 · fresh"),
        ("history", "authored", "Earlier 30 · archived"),
    ]:
        study = patch[batch][group]
        readers = study["readers"]
        plain = readers["plain"] if batch == "fresh" else report[group]["readers"]["passage"]
        direct, revised = readers["D"], readers["M"]
        metrics = [f"{item['macro_fidelity']:.2%}" for item in (plain, direct, revised)]
        metrics.extend(
            [
                f"{revised['verdict_agreement']:.2%}",
                f"{revised['correct_verdict_wrong_path']} / {study['probes']}",
            ]
        )
        cells = "".join(f"<td>{v}</td>" for v in metrics)
        rows.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    return "\n".join(rows)


def refresh(template, report, replication, paired, patch):
    table = '<tbody id="passages">'
    top, body = template.split(table)
    _, bottom = body.split("</tbody>", 1)
    template = f"{top}{table}\n{prose_rows(report, patch)}\n</tbody>{bottom}"
    marker = '<script type="application/json" id="measurements">'
    header, rest = template.split(marker)
    _, footer = rest.split("</script>", 1)
    data = json.dumps(chart_rows(report, replication, paired), separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    return f"{header}{marker}{data}</script>{footer}"


if __name__ == "__main__":
    path = HERE / "report.html"
    path.write_text(
        refresh(
            path.read_text(),
            json.loads((HERE / "results.json").read_text()),
            json.loads((HERE / "replication-results.json").read_text()),
            json.loads((HERE / "paired-results.json").read_text()),
            json.loads((HERE / "patch-results.json").read_text()),
        )
    )
