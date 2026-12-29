"""Exercise archived policies without external corpora or third-party models."""

import json
from fractions import Fraction
from pathlib import Path
from statistics import mean

import pytest
from blind import collect, digest, shuffle
from chart import chart_rows, refresh
from efficiency import placeholders, verify
from folds import group_folds
from policy import build
from prose_study import METHODS, make_tasks
from reproduce import BASE, HERE, formatted, load
from search import COLUMNS, propose, screen, summarize_search


def test_anonymous_tasks_preserve_missing_invalid_and_duplicate_errors():
    row = {"1": "A.", "2": "B."}
    sources = {"old": {"source-a": row, "source-b": row}, "new": {"source-c": row}}
    key, text = shuffle(sources, 39)
    assert (key, text) == shuffle(sources, 39)
    assert "source-" not in text and "old" not in text
    outputs, issues = collect(sources, key, "001 2 1>2\n002 1 2~1")
    assert issues["missing"] == ["003"] and set(issues["invalid"]) == {"002"}
    for ticket, (split, subject) in key.items():
        assert outputs[split][subject] == ("2 1>2" if ticket == "001" else None)
    for lines in ("001 2 1>2\n001 1 2>1", "abc 1 2>1"):
        with pytest.raises(ValueError, match="unknown or repeated"):
            collect(sources, key, lines)


def test_whole_topic_folds_are_deterministic_and_include_extra_only_for_testing():
    groups = {("new", str(i)): str(i % 4) for i in range(15)}
    groups[("extra", "two")] = "2"
    groups[("extra", "four")] = "4"
    first = group_folds(groups)
    assert first == group_folds(dict(reversed(groups.items())))
    assert sorted(k for row in first for k in row) == sorted(groups)
    for row in first:
        assert {groups[x] for x in row}.isdisjoint(groups[x] for x in groups.keys() - set(row))
    for n in (0, 1, 6):
        with pytest.raises(ValueError):
            group_folds(groups, n)


def test_reproduce_selections_and_cost_without_licenced_source_text():
    archive = load(HERE / "predictions.json")
    checks = verify(archive)
    assert checks == load(HERE / "efficiency.json")
    assert sum(len(rows) for rows in checks.values()) == 14
    for table in archive["relations"].values():
        arms = table["readings"]
        selected, counts = build(placeholders(arms["a"]), arms, list(table["usage"]))
        assert selected == table["selected"] and counts == table["usage"]


def test_reject_incorrect_reviewer_routing():
    sources = {"doc": {"1": "Yes.", "2": "A reason."}}
    arms = {n: {"doc": "1 2>1"} for n in ("a", "b", "c", "abc", "e", "g", "i", "r", "d", "x")}
    _selected, usage = build(sources, arms, ["i"])
    assert usage["i"]["second_panels"] == 1
    arms["r"]["doc"] = "1 2!1"
    with pytest.raises(ValueError, match="routing"):
        build(sources, arms, ["i"])


def test_screen_alternatives_and_eligibility():
    units = {"1": "Choose.", "2": "It works."}
    readings = dict.fromkeys("hbxfacdryjk", "1 2>1")
    readings["d"] = readings["r"] = "1 2!1"
    proposed = propose(units, readings, "h")
    assert proposed["first"]["bx-0.25"] == readings["h"]
    assert proposed["second"]["stable dr"] == readings["d"]
    assert len(proposed["first"]) == 294 and len(proposed["second"]) == 113
    saved = load(HERE / "search-results.json")
    assert saved["columns"] == COLUMNS
    assert set(saved) == {"columns", "old", "new", "selection"}
    assert summarize_search(saved["old"]) == saved["selection"]
    assert saved["selection"]["first"]["best"] == "bx-0.25"
    assert saved["selection"]["second"]["best"] == "stable dr"
    with pytest.raises(ValueError, match="reserved"):
        screen("extra", None, {})


def test_same_public_v1_benchmarks_and_macro_scores():
    benchmark = BASE / "benchmarks"
    full = load(HERE / "results.json")
    archive = load(HERE / "predictions.json")["relations"]["old"]
    current = load(benchmark / "fidelity_microtexts.ensemble.results.json")
    base = load(benchmark / "fidelity_microtexts.results.json")
    for field in ("protocol", "xml_sha256", "suite_revision", "scope", "split"):
        assert base[field] == current[field]
    assert base["per_argument"].keys() == current["per_argument"].keys()
    for key, name, report, readings in [
        ("h", "held-out", base, archive["readings"]["h"]),
        ("h_stage2", "ensemble", current, archive["selected"]["h_stage2"]),
    ]:
        path = benchmark / f"microtexts.{name}.json"
        assert (
            report["submission_sha256"] == digest(path.read_bytes()) and load(path) == readings
        )
        assert (
            report["prediction_revision"] == full["old"]["readers"][key]["prediction_revision"]
        )
        per_case = report["per_argument"]
        assert all(v["total"] == base["per_argument"][k]["total"] for k, v in per_case.items())
        macro = mean(Fraction(r["passed"], r["total"]) for r in per_case.values())
        assert (
            float(macro)
            == report["summary"]["score"]
            == full["old"]["readers"][key]["macro_fidelity"]
        )


def test_all_report_inputs_are_current():
    report = load(HERE / "results.json")
    assert report["archive_sha256"] == digest((HERE / "predictions.json").read_bytes())
    for file in ("protocol.md", "decision.md"):
        assert report[file] == digest((HERE / file).read_bytes())
    chart = (HERE / "report.html").read_text()
    replication = load(HERE / "replication-results.json")
    paired = load(HERE / "paired-results.json")
    rows = chart_rows(report, replication, paired)
    assert [sum(x["stage"] == n for x in rows) for n in range(1, 5)] == [10, 10, 7, 9]
    assert (
        refresh(chart, report, replication, paired, load(HERE / "patch-results.json")) == chart
    )
    raw = load(HERE / "prose-results.json")
    sealed = load(HERE / "prose-predictions.json")
    assert raw["responses"] == digest(formatted(sealed).encode())
    assert raw["plan"] == digest((HERE / "prose-plan.md").read_bytes())
    for name in METHODS:
        key, files = make_tasks(name)
        assert set(sealed[name]["responses"]) == set(key)
        if name == "more":
            assert {split for split, k in key.values()} == {"existing"}
        assert sealed[name]["tasks"] == digest(formatted(files).encode())
        assert "expected_verdict" not in files["cases.jsonl"]


def test_evidence_hashes_and_frozen_literal_results():
    import literals_study

    from holdsup import literals

    stats = load(HERE / "literals-results.json")
    assert stats["implementation"] == digest((BASE / "src/holdsup/literals.py").read_bytes())
    assert stats["plan"] == digest((HERE / "literals-plan.md").read_bytes())
    assert literals_study.literals is literals
    for group in ("existing", "authored"):
        suite, split, data, _fields = literals_study.submissions(group, "worked")
        for name, batch in data.items():
            row = stats[group]["readers"][name]
            result = literals_study.score_prose(suite, split, {name: batch}, [])
            assert result["readers"][name] == row


def test_batch_cost_totals():
    metadata = load(HERE / "generation.json")
    for kind in ("relation", "passage"):
        records = metadata[f"{kind}_batches"]
        assert sum(v["tickets"] for v in records.values()) == metadata[f"{kind}_tickets"]
        assert all(sum(v["split_counts"].values()) == v["tickets"] for v in records.values())


def test_all_fresh_selections_without_the_external_corpora():
    from efficiency import replay_one
    from replication import NAMES

    sealed = load(HERE / "replication-predictions.json")
    report = load(HERE / "replication-results.json")
    assert report["responses"] == digest(formatted(sealed).encode())
    assert report["plan"] == digest((HERE / "replication-plan.md").read_bytes())
    assert sealed["batches"].keys() == set(NAMES)
    assert sum(row["tasks"] for row in sealed["batches"].values()) == 1456
    for split, data in sealed["answers"].items():
        assert len(data) == 7
        assert all(v.keys() == data["draft"].keys() for v in data.values())
        rows = report[split]
        assert rows["arguments"] == len(data["draft"])
        for name, cost in rows["usage"].items():
            start = (
                data["draft"]
                if name == "fresh"
                else load(BASE / "benchmarks/microtexts.held-out.json")
            )
            units = placeholders(start)
            actual = 0
            for k, draft in start.items():
                answers = {role: batch[k] for role, batch in data.items()}
                run = replay_one(units[k], draft, answers, True)
                assert run.consensus.selected == rows["selections"][name + "_stage1"][k]
                assert run.selected == rows["selections"][name + "_stage2"][k]
                actual += len(run.calls)
            assert actual + cost["generated_drafts"] == cost["shortened"]


def test_paired_selection_used_no_reserved_cases_and_meets_search_constraints():
    from paired_search import earlier_readings, grid, ranking

    search = load(HERE / "paired-search.json")
    assert search["columns"] == COLUMNS
    assert len(list(grid())) == 249
    assert len(search["old"]) == len(search["new"]) == 499
    assert search["selection"] == ranking(search)
    assert search["selection"]["eligible"] == 15
    assert search["selection"]["best"] == "x-1-0.25"
    with pytest.raises(ValueError, match="reserved"):
        earlier_readings("extra")


def test_paired_saved_votes_and_shortcuts_without_external_data():
    from paired import BATCHES, deployment
    from paired_search import anchors, earlier_readings

    sealed = load(HERE / "paired-predictions.json")
    report = load(HERE / "paired-results.json")
    assert report["responses"] == digest(formatted(sealed).encode())
    assert report["plan"] == digest((HERE / "paired-plan.md").read_bytes())
    assert report["search"] == digest((HERE / "paired-search.json").read_bytes())
    assert set(sealed) == BATCHES.keys()
    assert sum(row["tasks"] for b in sealed.values() for row in b["batches"].values()) == 1040
    grid = load(HERE / "paired-search.json")
    for split in ["old", "new"]:
        block = report[split]
        earlier, _ = earlier_readings(split)
        draft = sealed["third"]["answers"][split]["draft"]
        jobs = {(split, k): {"units": u} for k, u in placeholders(draft).items()}
        for label in "M" + anchors(split):
            key = label + "_paired"
            start = dict.fromkeys(draft) if label == "M" else earlier[label]
            votes, costs = deployment(split, start, jobs, sealed)
            assert block["selections"][key] == votes
            assert block["usage"][key] == costs
            assert costs["ordinary"] - costs["shortened"] == 2 * costs["agreements"]
            if label != "M":
                row = block["readers"][label + "_search"]
                assert grid[split]["x-1-0.25-0"][label] == [
                    round(100 * row["macro_fidelity"], 3),
                    row["relations"]["exact"],
                    row["decisive_correct"],
                    row["false_acceptances"],
                    round(100 * row["verdict_agreement"], 3),
                ]


def test_both_raw_prose_collections_use_frozen_prompts_and_the_original_scorer():
    import patch_study

    from holdsup import contextual, passage_patch, score_fidelity

    archive = load(HERE / "patch-predictions.json")
    report = load(HERE / "patch-results.json")
    assert report["responses"] == digest(formatted(archive).encode())
    assert report["plan"] == digest((HERE / "patch-plan.md").read_bytes())
    assert report["natural"] == digest((HERE / "natural.json").read_bytes())
    assert report["rules"] == digest(Path(contextual.__file__).read_bytes())
    assert report["patch"] == digest(Path(passage_patch.__file__).read_bytes())
    assert archive.keys() == set(patch_study.ALL)
    assert sum(v["meta"]["tasks"] for v in archive.values()) == 354
    suites = patch_study.studies()
    natural, _ = suites["natural"]
    assert len(natural.cases) == len({c.topic for c in natural.cases.values()}) == 24
    assert {
        g: sum(c.genre == g for c in natural.cases.values())
        for g in ("article", "essay", "debate")
    } == dict.fromkeys(["article", "essay", "debate"], 8)
    controls = score_fidelity(natural, baseline="reference").summary
    assert (
        controls.score == 1
        and controls.probes.total == 163
        and controls.decisive_recall.total == 106
    )
    for batch in ("history", "fresh"):
        submissions, errors = patch_study.project(suites, archive, batch)
        for group, columns in submissions.items():
            suite, split = suites[group]
            assert report[batch][group]["errors"] == errors[group]
            for arm in ("D", "M"):
                row = report[batch][group]["readers"][arm]
                inp = columns[arm]
                assert set(inp) == {"predictions"}
                assert inp["predictions"].keys() == suite.passages(split).keys()
                result = score_fidelity(suite, inp, split=split)
                assert result.summary.score == row["macro_fidelity"]
                if arm == "M" and (batch, group) in {
                    ("history", "existing"),
                    ("fresh", "natural"),
                }:
                    filename = "focused" if group == "existing" else "natural"
                    assert inp == load(BASE / f"benchmarks/fidelity.{filename}.json")
                assert result.prediction_revision == row["prediction_revision"]


def test_input_hash_checks_for_new_prose_examples():
    from patch_study import packet, studies

    suites = studies()
    index, files, meta = packet(suites, "fresh-D")
    assert meta["tasks"] == len(index) == 42
    assert all(
        "reference" not in files[k] and '"expected"' not in files[k]
        for k in ["tasks.jsonl", "instructions.txt"]
    )
    for line in files["tasks.jsonl"].splitlines():
        ticket, body = json.loads(line)
        group, k = index[ticket]
        suite, split = suites[group]
        assert body == {"source": suite.passages(split)[k].model_dump(exclude_none=True)}
