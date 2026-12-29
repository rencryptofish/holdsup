"""Integrity, negative controls and witness checks for the offline research artifacts."""

from __future__ import annotations

import json
import re
from collections import Counter

import pytest
from behavior import correspondence, engine_frame
from contrasts import jobs, make_suite
from panel import SEEDS, judgments, packet
from path_audit import combinations_of_edits
from path_inputs import HERE, apply, inputs, read, sites, switches
from raw_study import collections, tasks

from holdsup._counterfactual import FidelityState, reference_frame


@pytest.fixture(scope="module")
def data():
    return inputs()


@pytest.fixture(scope="module")
def batch(data):
    return data["natural"]


def test_preserve_frozen_v1(batch):
    result = batch.baseline
    saved = read(HERE / "results.json")["suites"]["natural"]
    assert result.prediction_revision == saved["prediction_revision"]
    assert result.suite_revision == saved["suite_revision"]
    s = result.summary
    assert (s.verdicts.count, s.paths.count, s.probes.count, s.probes.total) == (
        148,
        52,
        48,
        163,
    )
    assert s.correct_verdict_wrong_path == 96
    assert s.score == pytest.approx(0.2996031746031746)
    assert s.verdict_score == pytest.approx(0.9107142857142857)


def test_switches_are_idempotent_and_do_not_change_original(batch):
    for g in batch.graphs.values():
        before = g.model_dump_json()
        for name in combinations_of_edits():
            changed = switches(g, name)
            assert switches(changed, name) == changed
            assert g.claims == changed.claims
            assert g.source == changed.source and g.thesis == changed.thesis
        assert g.model_dump_json() == before


def test_do_not_promote_ambiguous_quotes_or_used_inputs(batch):
    g = batch.graphs["a05"].model_copy(deep=True)
    [item] = [s for s in sites(g) if s.kind == "R"]
    g.source.text += " " + g.claims[item.link].quote
    assert not list(sites(g))
    h = batch.graphs["a05"].model_copy(deep=True)
    h.steps[item.item].backing.append(item.link)
    assert not list(sites(h))
    with pytest.raises(ValueError, match="Unknown answer"):
        apply(h, {item: "invalid"})


def test_rule_controls_address_different_checks(batch):
    for variant, score_parts in [
        (None, (163, 92, 88)),
        ("retain", (163, 92, 48)),
        ("drop", (148, 52, 48)),
    ]:
        result = batch.score({k: switches(g, "R", variant) for k, g in batch.graphs.items()})
        s = result.summary
        assert (s.verdicts.count, s.paths.count, s.probes.count) == score_parts


def test_two_opposite_direction_changes(batch):
    before = batch.baseline.cases["b03"]
    modified = batch.score({k: switches(g, "R") for k, g in batch.graphs.items()}).cases["b03"]
    assert before.observed["no_pledge"].verdict == "conditional"
    assert modified.observed["no_pledge"].verdict == "unsupported"
    assert before.observed["suspect"].verdict == "defeated"
    assert modified.observed["suspect"].verdict == "conditional"


def test_removing_a_gate_can_flip_a_verdict_outside_the_given_states(batch):
    graph = batch.graphs["a08"]
    case = batch.suite.cases["a08"]
    names, _, _ = correspondence("a08", case.reference, graph)
    rev = {value: key for key, value in names.items()}
    alt = switches(graph, "V")
    assert all("green" not in st.grants for st in case.states.values())
    alt_state = FidelityState(grants=[rev[k] for k in ("fleck", "green", "promise")])
    assert engine_frame(graph, alt_state).verdict == "conditional"
    assert engine_frame(alt, alt_state).verdict == "unsupported"
    for st in case.states.values():
        given = FidelityState(
            grants=[rev[k] for k in st.grants], contradicts=[rev[k] for k in st.contradicts]
        )
        assert reference_frame(graph, given) == reference_frame(alt, given)


def test_posthoc_decomposition_and_transfers():
    result = read(HERE / "results.json")
    attr = result["attribution"]
    assert sum(row.get("path", 0) for code, row in attr["joint"].items() if "R" in code) == 57
    assert (
        sum(row.get("verdict", 0) for code, row in attr["joint"].items() if "R" in code) == 15
    )
    assert attr["counts"] == {"meaning": 4, "pass": 48, "path": 96, "verdict": 15}
    assert result["behavior"]["pairs"]["path_miss"]["basis"] == 27
    assert result["behavior"]["pairs"]["path_miss"]["claims"] == 0
    for key, change in [
        ("natural", 90),
        ("existing", -21),
        ("authored", -9),
        ("previous", -11),
    ]:
        rows = result["suites"][key]["matrix"]
        assert len(rows) == 16
        assert rows["RVLB"]["passes"] - rows["original"]["passes"] == change


def test_panel_is_blind_and_replay_is_locked(data):
    archive = read(HERE / "panel-answers.json")
    votes = judgments(data, archive)
    assert len(votes) == 69 and all(row.keys() == SEEDS.keys() for row in votes.values())
    for role in SEEDS:
        _, files = packet(data, role)
        for row in files["questions.jsonl"].splitlines():
            assert json.loads(row).keys() <= {
                "ticket",
                "passage",
                "task",
                "reasons",
                "conclusion",
                "statement",
                "challenge",
                "target",
                "argument_for_challenge",
            }
    archive["one"]["answers"]["001"][2] = "A fabricated cue."
    with pytest.raises(ValueError, match="Unanchored"):
        judgments(data, archive)


def test_contrast_isolation_and_same_instructions_for_rereads():
    suite = make_suite()
    assert len(suite.cases) == 48
    prompts = {
        arm: files["instructions.txt"] for _, _, arm, _, files in tasks(collections(), "D")
    }
    coverage = Counter()
    for name, ids, files in jobs(suite):
        arm = "stock" if name.endswith("stock") else "roles"
        assert files["instructions.txt"] == prompts[arm]
        assert len(ids) == len({suite.cases[k].topic for k in ids.values()})
        for packed in files["passages.jsonl"].splitlines():
            ticket, row = json.loads(packed)
            assert row.keys() == {"source"} and row["source"].keys() == {"text"}
            key = ids[ticket]
            assert row["source"]["text"] == suite.cases[key].reference.source.text
            coverage[arm, key] += 1
    assert len(coverage) == 96 and set(coverage.values()) == {3}


def test_standalone_explorer_covers_all_traces():
    html = (HERE / "report.html").read_text()
    body = html.split('<script type="application/json" id="data">')[1].split("</script>")[0]
    report = json.loads(body)
    assert not re.search(r"<(?:script|link|img)\b[^>]*(?:src|href)=", html)
    assert sum(len(c["trials"]) for c in report["cases"].values()) == 163
    for mode in ["original", *combinations_of_edits()[1:], "majority"]:
        cases = report["cases"].values()
        snapshots = [c["snapshots"][c["modes"][mode]] for c in cases]
        suite = report["suites"]["natural"]
        row = suite["panel"]["majority"] if mode == "majority" else suite["matrix"][mode]
        assert sum(c["passed"] for c in snapshots) == row["passes"]
        assert sum(t[1] for c in snapshots for t in c["trials"].values()) == row["paths"]


def test_scope_needs_a_second_source_for_verdict_discrimination():
    from contrast_scores import role_swap

    result = role_swap(make_suite())
    assert result["deletion"]["verdicts"] == result["deletion"]["count"] == 12
    assert result["deletion"]["paths"] == 0
    assert (result["L"]["verdicts"], result["L"]["count"]) == (24, 48)


def test_all_reread_tasks_reconstruct_without_exposing_the_key():
    from raw_study import DEST, unpack

    suites = collections()
    drafts = unpack(suites, "D", read(DEST / "drafts.json"))
    reviews = unpack(suites, "M", read(DEST / "reviews.json"), drafts)
    assert len(drafts) == 252
    assert reviews.keys() == drafts.keys()
    for stage, initial in (("D", None), ("M", drafts)):
        for _, _, _, index, files in tasks(suites, stage, initial):
            assert len(index) == 21
            for line in files["passages.jsonl"].splitlines():
                ticket, payload = json.loads(line)
                assert payload.keys() == ({"source"} if stage == "D" else {"source", "initial"})
                group, key = index[ticket]
                assert (
                    payload["source"]["text"] == suites[group].cases[key].reference.source.text
                )


def test_experimental_prompt_is_the_prompt_actually_tested():
    from role_prompt import role_prompt

    suite = make_suite()
    for name, _, files in jobs(suite):
        if not name.endswith("roles") or not name.startswith("1"):
            continue
        for line in files["passages.jsonl"].splitlines():
            _, payload = json.loads(line)
            expected = "\n\n".join(
                (
                    files["instructions.txt"].rstrip(),
                    json.dumps(payload, ensure_ascii=False),
                    files["suffix.txt"].rstrip(),
                )
            )
            assert role_prompt(payload["source"]["text"]) == expected


def test_recover_resampling_from_saved_passages():
    from raw_scores import paired
    from raw_study import DEST

    report = read(DEST / "results.json")
    for group in ("natural", "existing"):
        data = report[group]
        for stage in ("D", "M"):
            assert (
                paired(data["per_passage"][stage], data["resampling_order"])
                == data["paired"][stage]
            )


def test_residual_misses_are_disjoint():
    from raw_study import DEST

    report = read(DEST / "results.json")
    for group in ("natural", "existing"):
        for run in report[group]["runs"]:
            row = run["roles"]
            stats = row["residual"]["RAL"]
            assert (
                sum(
                    stats[k]
                    for k in (
                        "wrong_verdict",
                        "right_verdict_missed_path",
                        "only_meaning",
                        "passed",
                    )
                )
                == row["M"]["probes"]
            )
            remaining = sum(c["pairs"] for c in row["remaining"].values())
            assert (
                remaining
                == stats["wrong_verdict"]
                + stats["right_verdict_missed_path"]
                - stats["repaired_verdict"]
                - stats["recovered_right_verdict_missed_path"]
                + stats["new_path_miss"]
            )


def test_explicit_model_uses_the_original_draft_packets():
    from path_inputs import digest
    from raw_study import ARMS, DEST, SEEDS, unpack

    archive = HERE / "gpt-6.3"
    settings = read(archive / "settings.json")
    assert settings["model_override"] == "gpt-6.3-astra"
    assert settings["order_seeds"] == list(SEEDS)
    assert settings["arms"] == list(ARMS)
    checksums = read(archive / "results.json")["checksums"]
    assert set(checksums) == {"plan.md", "settings.json", "drafts.json", "reviews.json"}
    assert settings["plan_sha256"] == checksums["plan.md"]
    for name, expected in checksums.items():
        assert digest((archive / name).read_bytes()) == expected
    original = read(DEST / "drafts.json")
    fresh = read(archive / "drafts.json")
    assert {k: r["hashes"] for k, r in original.items()} == {
        k: r["hashes"] for k, r in fresh.items()
    }
    suites = collections()
    drafts = unpack(suites, "D", fresh)
    reviews = unpack(suites, "M", read(archive / "reviews.json"), drafts)
    assert len(drafts) == 42 * len(SEEDS) * len(ARMS)
    assert reviews.keys() <= drafts.keys()
