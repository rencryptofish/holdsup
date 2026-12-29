import json
from pathlib import Path

import pytest

from holdsup import (
    Argument,
    Completion,
    EnsembleRequest,
    EnsembleResult,
    extract_ensemble,
    parse_relations,
)
from holdsup.cli import main

SOURCE = Path(__file__).parents[1] / "examples/ensemble.json"


def sample():
    return json.loads(SOURCE.read_bytes())


def test_pending_run_isolates_prompts():
    job = sample()
    responses = job.pop("responses")
    job.pop("draft")
    result = extract_ensemble(job)
    assert result.selected is None and not result.calls and not result.fallback
    assert set(result.pending) == {"draft", "analogy", "independent"}
    assert "taxi" in result.pending["analogy"] and "video" not in result.pending["analogy"]
    assert all("taxi" not in result.pending[n] for n in ("draft", "independent"))
    job["responses"] = {"independent": responses["independent"]}
    step = extract_ensemble(job)
    data = json.loads(step.pending["revision"].split("\n\n")[-1])
    assert data["draft"] == responses["independent"]
    assert data["corrections"] == job["corrections"]
    assert "taxi" not in step.pending["revision"]
    assert step.calls[0].reading == responses["independent"]
    assert step.selected is None


def test_same_graph_with_reader_or_saved_responses_and_fallback():
    job = sample()
    saved = extract_ensemble(EnsembleRequest.model_validate(job))
    replies = job.pop("responses")
    answers = iter([job.pop("draft"), *replies.values()])
    got = extract_ensemble(job, lambda s: Completion(text=next(answers), input_tokens=10))
    assert got.selected == saved.selected == "1 2!1 3~2 4>1"
    assert saved.consensus == got.consensus
    assert got.consensus.matches == [3, 4, 4]
    assert got.consensus.total == 12
    assert len(got.calls) == 4 and sum(x.completion.input_tokens for x in got.calls) == 40
    assert len(saved.calls) == 3
    assert not got.fallback and not got.pending
    kept = extract_ensemble({**sample(), "max_new_acceptance": 0})
    assert kept.fallback and kept.selected == sample()["draft"]
    assert kept.consensus.proposed == got.selected


def test_failure_logs_and_no_invalid_graph_votes():
    job = sample()
    job["responses"]["revision"] = "1 2!1 3~1 4>1"
    result = extract_ensemble(job)
    assert result.fallback and result.selected == job["draft"] and result.consensus is None
    assert result.calls[-1].error
    job.pop("responses")

    def failed(prompt):
        raise ConnectionError("private access data")

    err = extract_ensemble(job, failed)
    assert [c.task for c in err.calls] == ["analogy"]
    assert err.selected == job["draft"] and err.fallback
    assert "private access data" not in err.model_dump_json()
    job.pop("draft")
    empty = extract_ensemble(job, failed)
    assert len(empty.calls) == 1 and empty.selected is None and empty.consensus is None


def test_input_boundaries_and_examples():
    job = sample()
    for change in (
        {"draft": "1 2>1"},
        {"responses": {"grant": "4"}},
        {"responses": {"draft": job["draft"]}},
        {"corrections": job["examples"]},
        {"examples": [{"units": job["units"], "reading": job["draft"]}]},
        {"examples": [{"units": {"1": "One."}, "reading": "2 1>2"}]},
        {"responses": {"revision": job["draft"]}},
    ):
        with pytest.raises(ValueError):
            extract_ensemble({**job, **change})


def test_cli(capfd):
    assert main(["ensemble", str(SOURCE)]) == 0
    got = EnsembleResult.from_json(capfd.readouterr().out)
    assert got == extract_ensemble(sample())
    assert main(["ensemble", str(SOURCE), "--argument"]) == 0
    expected = parse_relations(sample()["units"], got.selected).argument(sample()["units"])
    assert Argument.from_json(capfd.readouterr().out) == expected
    assert main(["schema", "ensemble"]) == 0
    assert json.loads(capfd.readouterr().out)["title"] == "EnsembleRequest"


def test_cli_two_pass_preserves_null_rates(tmp_path, capfd):
    job = sample()
    job["second_pass"] = True
    job["responses"] = dict.fromkeys(
        [*job["responses"], "dialogue", "skeptic", "adjudicate"], job["draft"]
    )
    path = tmp_path / "unanimous.json"
    path.write_text(json.dumps(job))
    assert main(["ensemble", str(path)]) == 0
    result = EnsembleResult.from_json(capfd.readouterr().out)
    assert result == extract_ensemble(job)
    assert result.consensus.acceptance.rate is None
    assert result.second_consensus.acceptance.rate is None


def test_only_worked_source_and_argument_go_to_the_first_pass(tmp_path, capfd):
    from holdsup import extract_passage, load_fidelity_suite

    suite = load_fidelity_suite()
    examples = [c.reference for c in suite.select("development").values()]
    text = "Lower fares will help cyclists."
    result = extract_passage(text, examples=examples)
    prompt = result.pending["D"]
    assert "worked examples" in prompt and "lifeguard" in prompt
    assert '"probes"' not in prompt and '"expected"' not in prompt
    with pytest.raises(ValueError, match="current passage"):
        extract_passage(examples[0].source, examples=examples)
    with pytest.raises(ValueError, match="supply the source"):
        extract_passage(text, examples=[examples[0].model_copy(update={"source": None})])
    path = tmp_path / "request.json"
    path.write_text(
        json.dumps({"source": {"text": text}, "examples": [x.model_dump() for x in examples]})
    )
    assert main(["extract", str(path)]) == 0
    assert json.loads(capfd.readouterr().out)["pending"]["D"] == prompt
    for option in ["--outline", "--sentences"]:
        assert main(["extract", str(path), option]) == 2
        assert "require whole-passage mode" in capfd.readouterr().err


def test_second_pass_keeps_votes_separate_and_hides_vote_counts():
    job = sample()
    job["second_pass"] = True
    replies = job["responses"]
    replies["analogy"] = replies["independent"] = replies["revision"] = job["draft"]
    stop = extract_ensemble(job)
    assert not stop.selected and set(stop.pending) == {"dialogue", "skeptic"}
    second = "1 2!1 3~2 4>1"
    replies.update(dialogue=job["draft"], skeptic=second)
    wait = extract_ensemble(job)
    assert set(wait.pending) == {"adjudicate"}
    data = json.loads(wait.pending["adjudicate"].split("\n\n")[-1])
    assert data["proposals"] == [job["draft"]]
    assert "draft" not in data and "skeptic" not in data
    assert second not in data["proposals"]
    replies.update(adjudicate=second)
    result = extract_ensemble(job)
    assert result.consensus.selected == job["draft"] and result.selected == second
    assert result.second_consensus.selected == second and not result.fallback
    assert len(result.calls) == 6 and not result.pending
    job["max_new_acceptance"] = 0.01
    blocked = extract_ensemble(job)
    assert blocked.selected == job["draft"] and blocked.fallback
    assert blocked.second_consensus.proposed == second


def test_second_pass_skipped_if_changed_and_no_voting_on_failure():
    job = sample()
    job["second_pass"] = True
    adopted = extract_ensemble(job)
    assert len(adopted.calls) == 3 and adopted.selected != job["draft"]
    assert not adopted.pending and adopted.second_consensus is None
    job["responses"].update(
        analogy=job["draft"], revision=job["draft"], dialogue="nonsense", skeptic=job["draft"]
    )
    failed = extract_ensemble(job)
    assert failed.fallback and failed.selected == job["draft"]
    assert not failed.pending and len(failed.calls) == 5 and failed.calls[3].error


def test_offline_draft_failure_does_not_discard_other_requested_replies():
    job = sample()
    job.pop("draft")
    job["responses"].pop("revision")
    job["responses"]["draft"] = "oops"
    result = extract_ensemble(job)
    assert [c.task for c in result.calls] == ["draft", "analogy", "independent"]
    assert result.calls[0].error and result.calls[1].reading and result.calls[2].reading
    assert not result.pending and result.selected is None and not result.fallback

    job = sample()
    job["responses"].pop("revision")
    job["responses"]["analogy"] = "0"
    failed = extract_ensemble(job, lambda _: pytest.fail("no more calls required"))
    assert failed.selected == job["draft"] and failed.fallback
    assert not failed.pending and len(failed.calls) == 2
    job.pop("draft")
    deferred = extract_ensemble(job)
    assert set(deferred.pending) == {"draft"} and not deferred.selected


def test_skip_decided_two_agreements_need_just_two_more_readings():
    job = sample()
    job.pop("responses")
    job.update(second_pass=True, skip_decided=True)
    stage = extract_ensemble(job)
    assert set(stage.pending) == {"analogy"}
    job.update(responses={"analogy": job["draft"]})
    assert set(extract_ensemble(job).pending) == {"skeptic"}
    assert set(extract_ensemble({**job, "second_pass": False}).skipped) == {
        "independent",
        "revision",
    }
    result = extract_ensemble(job, lambda _: job["draft"])
    assert result.selected == job["draft"] and not result.fallback
    assert [c.task for c in result.calls] == ["analogy", "skeptic"]
    assert result.skipped == ["independent", "revision", "dialogue", "adjudicate"]
    assert result.consensus.matches == result.second_consensus.matches == [4, 4]


def test_skip_decided_still_requests_the_input_to_the_adjudicator():
    job = sample()
    other = job["responses"]["analogy"]
    job.update(
        second_pass=True,
        skip_decided=True,
        responses={"analogy": job["draft"], "skeptic": other},
    )
    reading = extract_ensemble(job)
    assert set(reading.pending) == {"dialogue", "independent"}
    job["responses"].update(dialogue=other, independent=job["draft"])
    judge = extract_ensemble(job)
    assert set(judge.pending) == {"adjudicate"}
    assert set(json.loads(judge.pending["adjudicate"].split("\n\n")[-1])["proposals"]) == {
        job["draft"],
        other,
    }
    job["responses"]["adjudicate"] = other
    replay = extract_ensemble(job)
    assert replay.skipped == ["revision"] and replay.selected == other
    assert len(replay.calls) == 5
    job["responses"]["revision"] = other
    full = extract_ensemble(job)
    assert full.selected == replay.selected and not full.skipped
    assert full.second_consensus == replay.second_consensus


def test_skip_decided_errors_do_not_spend_the_remaining_budget():
    job = sample()
    job.update(second_pass=True, skip_decided=True, responses={"analogy": job["draft"]})
    out = extract_ensemble(job, lambda _: "invalid")
    assert out.selected == job["draft"] and out.fallback
    assert out.calls[-1].task == "skeptic" and out.calls[-1].error
    assert len(out.calls) == 2 and not out.pending


PAIRED = SOURCE.with_name("paired.json")


def paired():
    return json.loads(PAIRED.read_bytes())


def test_paired_review_separates_drafts_and_corrections(capfd):
    job = paired()
    full = extract_ensemble(job)
    assert [c.task for c in full.calls] == list(job["responses"])
    assert full.consensus.matches == [3, 4, 4]
    assert full.selected == "1 2!1 3~2 4>1"
    assert main(["ensemble", str(PAIRED)]) == 0
    assert EnsembleResult.from_json(capfd.readouterr().out) == full
    answers = job.pop("responses")
    prompts = extract_ensemble(job).pending
    assert set(prompts) == {"independent", "independent_2"}
    assert prompts["independent"] == prompts["independent_2"]
    assert "video" not in prompts["independent"] and job["draft"] not in prompts["independent"]
    job["responses"] = {k: v for k, v in answers.items() if k.startswith("independent")}
    review = extract_ensemble(job).pending
    assert set(review) == {"revision", "revision_2"}
    for suffix, name in [("", "corrections"), ("_2", "alternate_corrections")]:
        data = json.loads(review["revision" + suffix].split("\n\n")[-1])
        assert data == dict(
            draft=answers["independent" + suffix], units=job["units"], corrections=job[name]
        )
    job.pop("alternate_corrections")
    assert "video" in extract_ensemble(job).pending["revision_2"]
    job["alternate_corrections"] = []
    assert "video" not in extract_ensemble(job).pending["revision_2"]


def test_paired_shortcut_and_equivalent_reader():
    job = paired()
    expected = extract_ensemble(job)
    responses = job.pop("responses")
    job["skip_decided"] = True
    assert set(extract_ensemble(job).pending) == {"independent"}
    replies = iter(responses.values())
    full = extract_ensemble(job, lambda _: next(replies))
    assert full.consensus == expected.consensus and not full.skipped
    assert len(full.calls) == 4
    job["responses"] = {"independent": responses["independent"], "revision": job["draft"]}
    short = extract_ensemble(job, lambda _: pytest.fail("already decided"))
    assert short.selected == job["draft"] and len(short.calls) == 2
    assert short.skipped == ["independent_2", "revision_2"]
    assert short.consensus.matches == [4, 4]
    job["responses"] = {**responses, "revision": job["draft"]}
    assert extract_ensemble(job).selected == short.selected


def test_paired_checks_invalid_replies_and_example_leakage():
    job = paired()
    bad = {**job["responses"], "revision": "nonsense"}
    kept = extract_ensemble({**job, "responses": bad})
    assert kept.selected == job["draft"] and kept.fallback and not kept.pending
    assert kept.calls[1].error and len(kept.calls) == 4 and not kept.consensus
    job["responses"] = {"independent": "nonsense"}
    fail = extract_ensemble(job, lambda _: pytest.fail("failed first reading"))
    assert fail.fallback and len(fail.calls) == 1
    for change in (
        {"strategy": "panel"},
        {"second_pass": True},
        {"examples": sample()["examples"]},
        {"alternate_corrections": sample()["examples"]},
        {
            "alternate_corrections": [
                dict(units=job["units"], draft=job["draft"], reading=job["draft"])
            ]
        },
        {"responses": {"analogy": job["draft"]}},
        {"responses": {"revision_2": job["draft"]}},
    ):
        with pytest.raises(ValueError):
            extract_ensemble({**job, **change})
