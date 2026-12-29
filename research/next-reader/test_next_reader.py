"""Protect the separation between prompts, answer keys and evaluation."""

from __future__ import annotations

import json

import pytest
from reader_study import BASE, answers, digest, packets, pools, read
from select_reader import PROFILES, choose

from holdsup import extract_passage, extract_with_checks


def test_selection_reproduces_without_scoring_transfer():
    chosen = read(BASE / "selection.json")
    assert choose() == chosen
    assert chosen["profile"] in PROFILES
    assert chosen["table"][chosen["profile"]]["eligible"]


@pytest.mark.parametrize("group", ("known", "transfer", "validation", "prospective"))
def test_installed_reader_is_the_frozen_reader(group):
    suites = pools(group)
    profile = read(BASE / "final-selection.json")["profile"]
    prior = list(packets(suites, "roles", "D"))
    selected = list(packets(suites, profile, "D"))
    assert len(selected) == len(prior) == 6
    for a, b in zip(prior, selected, strict=True):
        assert a[:3] == b[:3]
        files = b[3]
        assert a[3]["passages.jsonl"] == files["passages.jsonl"]
        assert a[3]["instructions.txt"] != files["instructions.txt"]
        assert len(b[2]) == 21
        for row in files["passages.jsonl"].splitlines():
            ticket, payload = json.loads(row)
            group_name, key = b[2][ticket]
            src = suites[group_name].passages()[key]
            assert payload == {"source": {"text": src.text}}
            assert extract_passage(src, strategy="roles").pending["D"] == "\n\n".join(
                (
                    a[3]["instructions.txt"].rstrip(),
                    json.dumps(payload, ensure_ascii=False),
                    a[3]["suffix.txt"].rstrip(),
                )
            )
            prompt = extract_passage(src, strategy="dependencies").pending["D"]
            assert prompt == "\n\n".join(
                (
                    files["instructions.txt"].rstrip(),
                    json.dumps(payload, ensure_ascii=False),
                    files["suffix.txt"].rstrip(),
                )
            )


@pytest.mark.parametrize(
    "name",
    (
        *PROFILES,
        "scope",
        "grounded",
        "transfer/focused",
        "transfer/roles",
        "transfer/scope",
        "transfer/grounded",
        "prospective/roles",
        "routing/grounded",
        "validation/roles",
        "validation/" + read(BASE / "final-selection.json")["profile"],
    ),
)
def test_preserve_every_archived_run(name):
    root = BASE / name
    data = read(root / "results.json")
    for file, sha in data["checksums"].items():
        assert digest((root / file).read_bytes()) == sha
    d = answers(root, "D")
    m = answers(root, "M")
    assert len(d) == 126
    assert set(m) <= set(d)
    assert (
        sum(sum(row["reviews"].values()) for key, row in data.items() if key != "checksums")
        == 126
    )


def test_held_out_tests_are_frozen():
    from authoring import build
    from final_selection import select
    from frozen.verify import verify
    from prospective.assemble import assemble as fresh
    from validation.assemble import assemble

    frozen = read(BASE / "final-selection.json")
    assert select() == frozen
    initial = build([BASE / "transfer" / f"author{i}.json" for i in range(1, 7)])
    assert initial == pools("transfer")["transfer"]
    assert assemble() == (BASE / "validation.json").read_text()
    texts = set()
    for label in ("known", "transfer", "validation", "prospective"):
        for suite in pools(label).values():
            for src in suite.passages().values():
                normalized = tuple(src.text.casefold().split())
                assert normalized not in texts
                texts.add(normalized)
    assert len(texts) == 168
    assert fresh() == (
        (BASE / "prospective.json").read_text(),
        (BASE / "prospective/inputs.sha256").read_text(),
    )
    verify()


def test_comparison_includes_both_authoring_methods_and_all_arms():
    from final_selection import COUNTS
    from reader_study import comparison

    data = read(BASE / "final-results.json")
    for group, count in (COUNTS | {"validation": 42, "separate": 21, "joint": 21}).items():
        for arm in ("baseline", "candidate"):
            row = data[arm][group]
            assert row["pooled"]["total"] == sum(row["outcomes"].values())
            assert row["pooled"]["passed"] == row["outcomes"]["pass"]
            assert len(row["runs"]) == 3
            assert all(len(run["passages"]) == count for run in row["runs"])
        for field in ("passed", "paths", "verdicts"):
            verified = comparison(data["baseline"], data["candidate"], group, field)
            assert verified == data["paired"][group][field]
            assert sum(verified["won_tied_lost"]) == count
    for side in ("baseline", "candidate"):
        combined = data[side]["validation"]["pooled"]
        for field, v in combined.items():
            assert v == sum(
                data[side][label]["pooled"][field] for label in ("separate", "joint")
            )


def test_frozen_study_prompts_survive_review_and_replay():
    from reader_study import score

    choice = read(BASE / "final-selection.json")["profile"]
    root = BASE / "validation" / choice
    selected = pools("validation")["validation"]
    submissions = answers(root, "D")
    reviews = answers(root, "M")
    for _, _, tickets, request in packets({"validation": selected}, choice, "M", submissions):
        for row in request["passages.jsonl"].splitlines():
            tick, payload = json.loads(row)
            group, key = tickets[tick]
            assert group == "validation" and payload["source"] == {
                "text": selected.passages()[key].text
            }
            assert payload.keys() == {"source", "initial"}
    assert set(reviews) <= set(submissions)
    assert score(root) == read(root / "results.json")


@pytest.mark.parametrize("group", ("known", "transfer", "validation", "prospective"))
def test_internal_checks_use_only_source_and_preserve_drafts(group):
    from checked_study import ROOT, calls
    from checked_study import answers as checked_answers

    saved = read(ROOT / group / "results.json")
    drafts = checked_answers(group, "D")
    assert len(drafts) == 126
    assert checked_answers(group, "R") == {}
    for _, n, _, tickets, files in calls(group, "D"):
        for row in files["passages.jsonl"].splitlines():
            tick, payload = json.loads(row)
            g, k = tickets[tick]
            assert payload.keys() == {"source"} and payload["source"].keys() == {"text"}
            reply = drafts[n, (g, k)]
            assert reply.keys() == {"interpretation", "graph", "tests"}
            if tick == next(iter(tickets)):
                run = extract_with_checks(payload["source"]["text"], responses={"D": reply})
                assert run.consistent and run.selected == "D" and not run.pending
    for g in pools(group):
        assert saved[g]["D"] == saved[g]["final"]
        total = saved[g]["totals"]
        assert total["passages"] == total["consistent"]
        assert total["sought_repair"] == 0
        assert total["tests"] == sum(
            len(row["tests"]) for (_, (key, _)), row in drafts.items() if key == g
        )
    if group in ("validation", "prospective"):
        shorter = checked_answers(group, "D", ablation=True)
        assert shorter.keys() == drafts.keys()
        assert all(v.keys() == {"graph", "interpretation"} for v in shorter.values())
    if group == "known":
        assert checked_answers(group, "D", blend=True).keys() == drafts.keys()
        pilot = read(BASE / "blend/known/results.json")
        assert pilot["natural"]["screen"] and not pilot["existing"]["screen"]


def test_explorer_embeds_complete_trials_and_reproduces_the_headlines():
    from statistics import mean

    from explore import render
    from rollup import rollup

    marker = '<script type="application/json" id="records">'

    def payload(page):
        return json.loads(page.split(marker, 1)[1].split("</script>", 1)[0])

    injected = {"text": "</script><script>alert(42)</script>"}
    assert payload(render(injected)) == injected
    contents = payload((BASE / "report.html").read_text())
    expected = read(BASE / "self-check/all.json")
    assert rollup() == expected
    assert contents["selected"] == read(BASE / "final-selection.json")["profile"]
    groups = contents["corpora"]
    assert {k: len(v) for k, v in groups.items()} == expected["groups"]
    scores = read(BASE / "routing/results.json")["table"]["all"]
    flags = read(BASE / "triage/results.json")["readings"]
    grouped = {(r["collection"], r["case"]): r["triple"] for r in flags}
    for reader in ("roles", "checked", "grounded", "match", "always"):
        ratios = []
        false_accepts = negatives = 0
        for name, cases in groups.items():
            for key, row in cases.items():
                assert row["agreement"] == grouped[name, key]
                if reader in ("match", "always"):
                    runs = [
                        row["arms"]["grounded" if switch else "checked"][n]
                        for n, switch in enumerate(row["routes"][reader])
                    ]
                else:
                    runs = row["arms"][reader]
                assert len(runs) == 3
                if name in ("natural", "existing"):
                    assert len(row["arms"]["blend"]) == 3
                for run in runs:
                    graph = run["graph"]
                    assert graph["thesis"] in graph["claims"]
                    assert run["trials"].keys() == row["probes"].keys()
                    false_accepts += sum(t[3] for t in run["trials"].values())
                    negatives += sum(t[4] for t in run["trials"].values())
                    rates = [
                        [verdict and path and not errors, path, verdict]
                        for verdict, path, errors, _, _ in run["trials"].values()
                    ]
                    ratios.append([mean(column) for column in zip(*rates, strict=True)])
        assert len(ratios) == 504
        summary = scores[reader]["summary"]
        assert summary["false_accepts"] == false_accepts and summary["negatives"] == negatives
        for field, values in zip(
            ["macro_passed", "macro_paths", "macro_verdicts"],
            zip(*ratios, strict=True),
            strict=True,
        ):
            assert mean(values) == pytest.approx(summary[field])
        if reader in ("roles", "checked"):
            assert summary["macro_passed"] == pytest.approx(expected[reader]["macro"])


def test_triage_and_switches_keep_every_case_and_only_choose_complete_readings():
    from rollup import GROUPS
    from route_rules import verify_inputs
    from triage import contrast

    verify_inputs()
    triage = read(BASE / "triage/results.json")
    assert triage["plan"] == digest((BASE / "triage/plan.md").read_bytes())
    readings = triage["readings"]
    assert (
        len(readings) == len({(r["collection"], r["case"], r["run"]) for r in readings}) == 504
    )
    for name in ("triple", "pair", "roles"):
        assert contrast(readings, name) == triage["summary"]["all"][name]
    study = read(BASE / "routing/results.json")
    for group, count in GROUPS.items():
        logs = study["selection"][group]
        assert len(logs) == 3
        for row in logs:
            assert set(row["switches"]["match"]) <= set(row["switches"]["always"])
            assert set(row["switches"]["always"]) <= set(row["request"])
            assert set(row["request"]) <= {
                r["case"] for r in readings if r["collection"] == group
            }
            assert len(row["request"]) <= count
        for mode, result in study["table"][group].items():
            if mode == "checked":
                continue
            for key in ("passed", "paths", "verdicts"):
                metric = result["paired"][key]
                assert sum(metric["won_tied_lost"]) == count
                if mode in ("match", "always", "match_roles"):
                    selected = {k for row in logs for k in row["switches"][mode]}
                    assert {k for k, v in metric["deltas"].items() if v} <= selected
