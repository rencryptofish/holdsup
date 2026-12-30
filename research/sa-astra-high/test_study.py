"""Small, offline regression checks for this specific argument study."""

import json
from fractions import Fraction

from archive import canonical, decode, encode
from build import summary
from evaluate import fingerprints
from probes import solve_pair
from sources import HERE, NAMES, digest, read, source
from stress import positive_ancestors

from holdsup import Analyzer, Argument


def make(steps):
    names = {name for output, inputs in steps.values() for name in [output, *inputs]}
    return Argument.model_validate(
        {
            "thesis": "t",
            "claims": {k: {"proposition": k} for k in sorted(names)},
            "steps": {
                k: {"conclusion": output, "premises": inputs}
                for k, (output, inputs) in steps.items()
            },
        }
    )


def test_simultaneous_counterexample_needs_the_same_inputs():
    g = make({"first": ("u", ["p"]), "second": ("t", ["p"])})
    e = Analyzer(g)
    # A common cause can create a logical co-occurrence without a directed path.
    assert "u" not in positive_ancestors(g, "t")
    assert solve_pair(g, e, "t", "u")["coverage"] == "required"
    optional = solve_pair(g, e, "t", "u", True)
    assert optional["coverage"] == "can_be_absent"
    assert optional["witnesses"]["out"]["steps"] == ["second"]


def test_alternative_route_and_joint_requirements():
    g = make({"direct": ("t", ["p", "q"]), "later": ("t", ["p", "r"])})
    e = Analyzer(g)
    assert solve_pair(g, e, "t", "p")["coverage"] == "required"
    assert solve_pair(g, e, "t", "q")["witnesses"]["out"]["grants"] == ["p", "r"]
    assert solve_pair(g, e, "t", "t") == {"coverage": "same_node"}


def test_source_boundaries_and_multiple_matches():
    text = "Yesterday.\nTomorrow. Now. Now."
    g = Argument.model_validate(
        {
            "source": {"text": text},
            "claims": {
                k: {"quote": q, "proposition": q, "origin": "stated"}
                for k, q in [("y", "Yesterday."), ("n", "Now."), ("t", "Tomorrow.")]
            },
            "steps": {"joint": {"premises": ["y", "n"], "conclusion": "t"}},
            "thesis": "t",
        }
    )
    f = fingerprints(g)
    assert len(f["spans"]) == 2 and len(f["arcs"]) == 1 and not f["groups"]
    body = {"quote": "Yesterday. Tomorrow."}
    assert decode(encode(body, text), text) == body


def test_all_responses_and_claim_spans_round_trip():
    settings = read(HERE / "settings.json")
    assert (settings["model"], settings["reasoning_effort"]) == ("gpt-6.3-astra", "high")
    rows = list((HERE / "readings").glob("*.json"))
    assert len(rows) == 39
    for path in rows:
        key, arm = path.stem.split("-")
        text = source(key).text
        record = read(path)
        assert record["source_sha256"] == digest(text)
        expected = (
            settings["drafts"][f"{key}-{arm}-D"]
            if key != "series"
            else read(HERE / "series.json")["prompt_sha256"]
        )
        assert record["requests"]["D"]["prompt_sha256"] == expected
        for obj in record["requests"].values():
            assert digest(canonical(decode(obj["answer"], text))) == obj["answer_sha256"]
        if "R" in record["requests"]:
            assert (
                record["requests"]["D"]["answer"]["graph"]
                == record["requests"]["R"]["answer"]["graph"]
            )


def test_aggregate_keeps_series_and_fallbacks_separate():
    rollup = summary(["series", *NAMES])
    assert rollup == read(HERE / "summary.json")
    assert rollup["checked"]["pages"] == 27
    assert rollup["checked"]["matches"] == rollup["checked"]["tests"] == 189
    assert rollup["per_reader"]["dependencies"]["applied"] == 0
    counts = read(HERE / "certainty.json")["counts"]
    assert counts["fallbacks"] == len(NAMES)
    assert counts["passed"] + counts["rejected"] == 256
    assert rollup["overlap"]["groups"] == {"common": 799, "union": 2803}


def test_exact_matched_forecasts_and_sensitivity():
    data = read(HERE / "scope.json")
    for key, row in data["original"].items():
        assert row["forecast/compression"]["coverage"] == "required"
        assert row["forecast/role"]["coverage"] == (
            "required" if key == "C" else "can_be_absent"
        )
    assert data["sensitivity"]["tests"]["forecast/role"]["coverage"] == "can_be_absent"
    assert not data["sensitivity"]["issues"]
    scenarios = {s["key"]: s for s in read(HERE / "sensitivity.json")["cases"]}
    assert scenarios["no_upgrade"]["grants"] == scenarios["recover"]["grants"]
    assert scenarios["no_upgrade"]["targets"]["gradual"] == "conditional"
    assert scenarios["no_upgrade"]["targets"]["super"] == "unsupported"
    assert scenarios["recover"]["targets"]["super"] == "conditional"
    assert scenarios["no_compression"]["targets"]["agi"] == "conditional"
    assert scenarios["no_compression"]["targets"]["super"] == "unsupported"


def test_timing_boundaries():
    rows = read(HERE / "schedule.json")
    assert len(rows) == 162
    for row in rows:
        s, d, t = (row[k] for k in ("speed", "delay", "window"))
        f = Fraction(s * (t - d) - 120, 120 * (s - 1))
        if f < 0:
            assert row["limit"] is None
        else:
            assert Fraction(row["limit"]["maximum_fixed_share"]) == f


def test_delivered_viewer_contains_no_raw_source_documents():
    html = (HERE / "report.html").read_text()
    payload = html.split('<script id="model" type="application/json">')[1].split("</script>")[0]
    data = json.loads(payload)
    assert data["rollup"] == read(HERE / "summary.json")
    assert set(data["graphs"]) == {"series", "bridges", *NAMES}
    assert sum(g["checks"] for g in data["graphs"].values()) == 620
    assert sum(map(len, data["queries"].values())) == 43
    assert not any(source(k).text in html for k in NAMES)
    assert all(
        "quote" not in row for g in data["graphs"].values() for row in g["claims"].values()
    )
