"""Queue first-round plans without assigning correctness to the unflagged set."""

import json
from pathlib import Path

import pytest

from holdsup import ContrastInput, ContrastQueue, contrast_plan, queue_contrasts

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/contrasts/workflow.json"


def plan(*, identical=False, context=None, **options):
    panel = ContrastInput.model_validate(json.loads(EXAMPLE.read_text())["panel"])
    for graph in panel.readings.values():
        graph.source.context = context
    if identical:
        base = panel.readings["reading_1"]
        panel.readings = {"alpha": base, "bravo": base.model_copy(deep=True)}
    return contrast_plan(panel, **options)


def test_queue_counts_different_draws_and_preserves_source_context():
    plans = {
        "x": plan(),
        "repeat": plan(identical=True),
        "other": plan(identical=True, context="Another issue."),
        "suppressed": plan(limit=0),
    }
    result = queue_contrasts({"plans": plans})
    assert result.questioned == ["suppressed", "x"]
    assert result.needs_packet == ["suppressed"]
    assert not result.related and not result.incomplete
    assert result.unflagged == ["other", "repeat"] and not result.audit
    assert result.plan_revisions == {k: p.revision for k, p in plans.items()}
    assert "caretaker" not in result.model_dump_json()
    assert ContrastQueue.from_json(result.model_dump_json()) == result
    grouped = queue_contrasts({"plans": plans, "by_source": True, "audit_size": 1})
    assert grouped.related == ["repeat"]
    assert grouped.audit == ["other"] and not grouped.unflagged


def test_incomplete_compares_are_never_unflagged():
    panel = json.loads(EXAMPLE.read_text())["panel"]
    pending = contrast_plan({**panel, "max_cases": 1})
    plans = {"limited": pending, "other": plan(identical=True)}
    result = queue_contrasts({"plans": plans, "by_source": True, "audit_size": 10})
    assert result.incomplete == ["limited"] and result.related == ["other"]
    assert not result.questioned and not result.audit and not result.unflagged


def test_repeatable_audit_is_counted_in_panels_or_whole_sources():
    plans = {str(i): plan(identical=True, context=f"issue {i // 2}") for i in range(12)}
    for grouped in (True, False):
        request = {"plans": plans, "by_source": grouped, "audit_size": 2, "seed": 1912}
        queue = queue_contrasts(request)
        assert queue == queue_contrasts({**request, "plans": dict(reversed(plans.items()))})
        assert len(queue.audit) == (4 if grouped else 2)
        assert sorted(queue.audit + queue.unflagged) == sorted(plans)
        # Distinct seeds can legitimately sample the same two groups.
        assert any(
            queue.audit != queue_contrasts({**request, "seed": seed}).audit for seed in range(8)
        )
        if grouped:
            assert len({int(i) // 2 for i in queue.audit}) == 2


def test_queue_revalidates_supplied_plans_and_rejects_invalid_budget():
    original = plan()
    with pytest.raises(ValueError):
        queue_contrasts({"plans": {"item": original}, "audit_size": -1})
    original.packet.questions.clear()
    with pytest.raises(ValueError):
        queue_contrasts({"plans": {"item": original}})
