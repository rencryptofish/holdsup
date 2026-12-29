"""Offline regression checks for the real essay case. No HTTP in the test suite."""

import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from holdsup import Analyzer, Argument, Review

ROOT = Path(__file__).resolve().parents[1] / "examples" / "situational-awareness"


def engine(name):
    return Analyzer(
        Argument.from_json((ROOT / f"{name}.json").read_bytes()),
        Review.from_json((ROOT / f"{name}.review.json").read_bytes()),
    )


@pytest.fixture(scope="module")
def results():
    output = subprocess.check_output([sys.executable, str(ROOT / "run.py"), "--json"])
    return json.loads(output)


def test_manifest_has_one_page_per_stated_claim_and_all_pages_are_used():
    manifest = json.loads((ROOT / "sources.json").read_bytes())
    used = set()
    for name, anchors in manifest["anchors"].items():
        arg = Argument.from_json((ROOT / f"{name}.json").read_bytes())
        assert set(anchors) == {key for key, c in arg.claims.items() if c.origin == "stated"}
        assert all(arg.claims[key].quote for key in anchors)
        used.update(anchors.values())
    assert used == set(range(len(manifest["pages"])))


def test_graphs_have_no_skipped_searches_or_disconnected_claims(results):
    for graph in results.values():
        assert not graph["warnings"]
        assert all(not t["skipped"] for t in graph["targets"].values())
        assert set(graph["logic"].values()) <= {"entailed"}


def test_2027_role_requires_three_grants_under_this_review(results):
    trajectory = results["trajectory"]
    role = trajectory["targets"]["agi_2027"]
    assert role["status"] == "unsupported"
    assert role["minimal_grants"] == [["autonomy", "sustain", "transfer"]]
    assert (
        trajectory["role_alternatives"]["without_later_task_evidence"] == role["minimal_grants"]
    )
    assert trajectory["role_alternatives"]["require_integrated_demo"] == [
        ["autonomy", "substitution", "sustain", "transfer"]
    ]
    model = engine("trajectory")
    baseline = model.evaluate()
    assert baseline.steps["proxy"].status == "defeated"
    assert baseline.steps["autonomy"].active_objections == []
    assert baseline.claims["envelope"].status == "supported"
    assert baseline.claims["slots"].status == "supported"
    actual = model.evaluate(assume=role["minimal_grants"][0])
    assert actual.claims["agi_2027"].status == "conditional"
    assert actual.claims["super_2030"].status == "unsupported"


def test_all_256_scenarios_agree_with_direct_conditions(results):
    data = results["trajectory"]["scenarios"]
    assert len(data["accepted_masks"]) == 2 ** len(data["inputs"]) == 256
    for mask, outcome in enumerate(data["accepted_masks"]):
        on = {key: bool(mask & (1 << i)) for i, key in enumerate(data["inputs"])}
        growth = on["sustain"] and not on["data_wall"]
        expert = growth and on["transfer"]
        agent = growth and on["autonomy"]
        role = expert and agent
        fleet = role and on["deploy"]
        fast = fleet and on["compress"] and not on["serial_limit"]
        expected = {
            "growth": growth,
            "expert": expert,
            "agent": agent,
            "agi_2027": role,
            "fleet": fleet,
            "fast": fast,
            "super_2030": fast and on["leap"],
        }
        assert {
            key: bool(outcome & (1 << i)) for i, key in enumerate(data["outputs"])
        } == expected


def test_each_grant_is_pivotal_and_an_objection_can_remove_late_support(results):
    trajectory = results["trajectory"]
    (grants,) = trajectory["targets"]["super_2030"]["minimal_grants"]
    assert sorted(grants) == sorted(trajectory["scenarios"]["inputs"][:6])
    model = engine("trajectory")
    with_all = model.evaluate(assume=grants)
    assert with_all.verdict == "conditional"
    assert all(with_all.sensitivity.pivotal_withdrawals[key] == "out" for key in grants)
    for remove in grants:
        assert model.evaluate(assume=set(grants) - {remove}).verdict == "unsupported"
    serial = model.evaluate(assume=[*grants, "serial_limit"])
    assert serial.claims["agi_2027"].status == "conditional"
    assert serial.steps["compress"].status == "defeated"
    assert serial.verdict == "unsupported"


def test_false_citation_blocks_one_route_while_other_survives(results):
    report = engine("power").evaluate()
    assert report.steps["compare_oregon"].logic.status == "entailed"
    assert report.claims["oregon"].status == "contradicted"
    assert report.steps["compare_oregon"].missing_inputs == ["oregon"]
    assert report.claims["state_scale"].supporting_steps == ["compare_washington"]
    assert report.verdict == "supported"
    assert results["power"]["after_correction"] == {
        "status": "supported",
        "via": ["compare_oregon", "compare_washington"],
    }
    assert report.claims["oregon"].quote == "consumes about 27 TWh"


def test_government_engagement_and_project_have_different_burdens(results):
    targets = results["institutions"]["targets"]
    assert targets["engagement"]["status"] == "supported"
    assert set(targets["engagement"]["via"]) == {"science", "defense"}
    assert targets["project_2028"]["status"] == "unsupported"
    assert targets["project_2028"]["minimal_grants"] == [
        ["exclusive", "security_trigger"],
        ["mobilize", "recognition", "strategic"],
    ]


def test_probes_test_stronger_claims_separately(results):
    probes = results["trajectory"]["probes"]
    for key, bound in [("bands_force_best_guess", 5), ("bands_match_past_minimum", 4.5)]:
        witness = probes[key]["result"]["counterexample"]
        h, e = Fraction(witness["hardware"]), Fraction(witness["efficiency"])
        assert 2 <= h <= 3 and 1 <= e <= 3 and h + e < bound
    slots = probes["rounded_inputs_buy_100m_streams"]["result"]["counterexample"]
    assert Fraction(slots["labor"]) / Fraction(slots["per_worker"]) == Fraction(250000000, 3)
    assert probes["serial_floor_exceeds_one_year"]["result"]["status"] == "entailed"
    assert probes["continuous_100gw"]["result"]["status"] == "entailed"
    assert probes["domestic_100gw_fits_iea_base_case"]["result"]["status"] == "counterexample"
