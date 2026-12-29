"""Score the locked responses only after all matched variants have been collected."""

from __future__ import annotations

from collections import Counter
from statistics import mean

from contrasts import ARMS, FOLDER, SEEDS, fingerprint, jobs, make_suite
from path_inputs import digest, dump, read

from holdsup import extract_passage, score_fidelity


def meaning_loss(trial):
    if trial.meaning:
        return "none"
    if trial.unassessed:
        return "unassessed"
    if any(issue.startswith("attribution ") for issue in trial.meaning_issues):
        return "attribution"
    return "other"


def passage(row):
    probes = list(row.trials.values())
    return {
        "status": row.status,
        "paths": sum(t.paths for t in probes),
        "verdicts": sum(t.verdicts for t in probes),
        "passed": row.passed.count,
        "count": len(probes),
        "false_accepts": sum(t.false_supports for t in probes),
        "negatives": sum(
            e.verdict != "conditional"
            for t in probes
            for e in (row.expected[t.before], row.expected[t.after])
        ),
        "unassessed": sum(t.unassessed for t in probes),
        "wrong_path_right_verdict": sum(t.verdicts and not t.paths for t in probes),
        "meaning_misses": dict(Counter(meaning_loss(t) for t in probes if not t.meaning)),
        "errors": sorted(Counter(e.kind for e in row.reading.errors).items())
        if row.reading
        else [],
    }


def summarize(cases):
    n = len(cases)
    out = {
        "passages": n,
        "valid": sum(c["status"] == "scored" for c in cases.values()),
        **{
            key: sum(c[key] for c in cases.values())
            for key in (
                "paths",
                "verdicts",
                "passed",
                "count",
                "false_accepts",
                "negatives",
                "unassessed",
                "wrong_path_right_verdict",
            )
        },
    }
    for kind in ("attribution", "unassessed", "other"):
        out["meaning_" + kind] = sum(c["meaning_misses"].get(kind, 0) for c in cases.values())
    for key in ("paths", "verdicts", "passed"):
        out["macro_" + key] = mean(c[key] / c["count"] for c in cases.values())
        out["full_" + key] = sum(c[key] == c["count"] for c in cases.values())
    return out


def contrast(cases):
    paired = {}
    for key, case in cases.items():
        pair = key.split("_", 1)[0]
        paired.setdefault(pair, []).append(case)
    assert all(len(group) == 2 for group in paired.values())
    return {
        "pairs": len(paired),
        "both_paths": sum(
            all(c["paths"] == c["count"] for c in group) for group in paired.values()
        ),
        "both_full": sum(
            all(c["passed"] == c["count"] for c in group) for group in paired.values()
        ),
        **summarize(cases),
    }


def group_results(cases):
    out = {}
    for subset, family in (
        ("main", "RVL"),
        ("R", "R"),
        ("V", "V"),
        ("L", "L"),
        ("deletion", "D"),
    ):
        rows = {k: c for k, c in cases.items() if k[0] in family}
        out[subset] = contrast(rows)
        if subset == "main":
            continue
        for choice in sorted({k.split("_", 1)[1] for k in rows}):
            out[subset + "_" + choice] = summarize(
                {k: c for k, c in rows.items() if k.endswith("_" + choice)}
            )
    return out


def aggregate(run_data):
    summary = {}
    for arm in ARMS:
        rows = [r[arm] for r in run_data.values()]
        groups = {}
        for group in rows[0]:
            groups[group] = {
                metric: (mean if metric.startswith("macro_") else sum)(
                    r[group][metric] for r in rows
                )
                for metric in rows[0][group]
            }
        summary[arm] = groups
    return summary


def compare(cases):
    """The independent unit here is a topic pair, not each probe or reader repetition."""
    result = {}
    for pair in sorted({k.split("_")[0] for k in cases["1"][ARMS[0]]}):
        rates = {}
        for arm in ARMS:
            group = [
                {k: c for k, c in run[arm].items() if k.startswith(pair + "_")}
                for run in cases.values()
            ]
            rates[arm] = sum(contrast(c)["both_paths"] for c in group)
        result[pair] = rates
    return result


def role_swap(suite):
    """Post-hoc sensitivity control, independent of reader skill or source batch."""
    from holdsup import Argument, Claim

    predictions = {}
    for key, case in suite.cases.items():
        alt = case.reference.model_copy(deep=True)
        if key.startswith("R"):
            main = alt.steps["main"]
            if key.endswith("_warrant"):
                alt.claims["change"] = Claim(proposition=main.warrant, quote=main.warrant_quote)
                main.premises.append("change")
                main.warrant_origin = "reconstructed"
                main.warrant_quote = main.warrant = None
            else:
                main.premises.remove("change")
                main.warrant_origin = "stated"
                main.warrant_quote = main.warrant = alt.claims["change"].quote
        else:
            obj = alt.objections["challenge"]
            if key.startswith("V"):
                obj.via = None if obj.via else "rival"
            else:
                obj.kind = "rebut" if obj.kind == "undermine" else "undermine"
        predictions[key] = Argument.model_validate(alt)
    result = score_fidelity(suite, {"predictions": predictions})
    assert not result.summary.invalid
    return group_results({k: passage(c) for k, c in result.cases.items()})


def evaluate():
    suite = make_suite()
    saved = read(FOLDER / "manifest.json")
    archive = read(FOLDER / "responses.json")
    assert saved["suite_revision"] == score_fidelity(suite, baseline="reference").suite_revision
    specs = list(jobs(suite))
    assert archive.keys() == {j[0] for j in specs} == saved.keys() - {"suite_revision"}
    run_data = {}
    cases = {}
    for i in range(1, len(SEEDS) + 1):
        scores = run_data[str(i)] = {}
        outputs = cases[str(i)] = {}
        for arm in ARMS:
            predictions = {}
            for name, ids, files in specs:
                if name[0] != str(i) or not name.endswith(arm):
                    continue
                assert saved[name] == fingerprint(ids, files)
                assert not archive[name].keys() - ids.keys()
                for ticket, k in ids.items():
                    assert k not in predictions
                    source = suite.cases[k].reference.source
                    raw = archive[name].get(ticket)
                    if raw is None:
                        predictions[k] = None
                    else:
                        predictions[k] = extract_passage(source, responses={"D": raw}).readings[
                            "D"
                        ]
            assert predictions.keys() == suite.cases.keys()
            result = score_fidelity(suite, {"predictions": predictions})
            outputs[arm] = {k: passage(c) for k, c in result.cases.items()}
            scores[arm] = group_results(outputs[arm])
    return {
        "manifest_sha256": digest((FOLDER / "manifest.json").read_bytes()),
        "responses_sha256": digest((FOLDER / "responses.json").read_bytes()),
        "plan_sha256": digest((FOLDER / "plan.md").read_bytes()),
        "aggregate": aggregate(run_data),
        "wrong_role_control": role_swap(suite),
        "runs": run_data,
        "by_pair": compare(cases),
        "details": cases,
    }


if __name__ == "__main__":
    result = evaluate()
    (FOLDER / "results.json").write_text(dump(result))
    for arm, data in result["aggregate"].items():
        for family, line in data.items():
            if "both_paths" in line:
                print(
                    arm,
                    family,
                    line["both_paths"],
                    "/",
                    line["pairs"],
                    "full",
                    line["macro_passed"],
                    "verdicts",
                    line["macro_verdicts"],
                )
