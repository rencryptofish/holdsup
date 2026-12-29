from copy import deepcopy

import pytest

from holdsup import Analyzer, Argument, Review, analyze, check_entailment
from holdsup.grounding import check_grounding
from holdsup.numeric import bounds, compare_precision
from holdsup.provenance import audit_review, bind_review


def test_changed_meaning_and_changed_formula_are_separate(case):
    a, r = case("power")
    bound = bind_review(a, r, reviewed_on="2026-11-21")
    assert bound == Review.from_json(bound.model_dump_json())
    assert analyze(a, r).audit.revisions.status == "unbound"
    assert analyze(a, bound).audit.revisions.status == "current"
    with pytest.raises(ValueError, match="already bound"):
        bind_review(a, bound)
    with pytest.raises(ValueError, match="unbound"):
        analyze(a, r, options={"require_bound": True})
    change = deepcopy(a)
    change["claims"]["energy"]["proposition"] = change["claims"]["energy"][
        "proposition"
    ].replace("87.6", "876")
    report = analyze(change, bound)
    assert report.verdict == "unsupported"
    assert set(report.audit.revisions.affected_claims) == {"energy", "state_scale"}
    assert len(report.audit.revisions.stale) == 3
    assert not report.steps["convert"].translation
    # The very first extraction is independently checked, even on legacy inputs.
    assert analyze(change, r).audit.grounding["energy"].blocked
    assert analyze(change, r).verdict == "unsupported"
    bound.checks["compare_washington"].premises["energy"] = "cluster == 876"
    assert set(audit_review(a, bound).stale) == {"check:compare_washington"}
    report = analyze(a, bound)
    assert report.verdict == "unsupported" and report.steps["convert"].label == "in"
    with pytest.raises(ValueError, match="stale"):
        analyze(a, bound, options={"require_bound": True})


def test_deadline_negation_warrant_policy_and_independent_route(simple, approval):
    review = {
        "assessments": {"joint": approval, "other": approval},
        "evidence": [
            {"claim": cid, "source": "fixture", "stance": "supports"} for cid in ["a", "b", "c"]
        ],
    }
    simple["claims"]["a"]["meaning"] = {"deadline": "2027-12-31", "polarity": "positive"}
    bound = bind_review(simple, review)
    for field, new in [("deadline", "2028-01-01"), ("polarity", "negative")]:
        edited = deepcopy(simple)
        edited["claims"]["a"]["meaning"][field] = new
        result = analyze(edited, bound)
        assert result.audit.revisions.status == "stale"
        assert result.claims["t"].supporting_steps == ["other"]
    simple["steps"]["joint"]["warrant"] = "Assume broad support matters."
    assert set(audit_review(simple, bound).stale) == {"assessment:joint"}
    bound.policy = "new policy"
    assert len(audit_review(simple, bound).stale) == 5


def test_whitespace_preserves_binding_and_anchors_actual_span(library):
    doc, r = library
    original = deepcopy(doc)
    bound = bind_review(doc, r)
    doc["source"]["text"] = doc["source"]["text"].replace("Sunday visits", "Sunday \n visits")
    doc["claims"]["sundays"]["proposition"] = doc["claims"]["sundays"]["proposition"].replace(
        "50%", "  50%  "
    )
    arg = Argument.from_extraction(original, source=doc["source"])
    assert arg.source.text == doc["source"]["text"]
    result = analyze(doc, bound)
    assert result.audit.revisions.status == "current"
    g = result.audit.grounding["sundays"]
    assert g.location == "unique"
    assert doc["source"]["text"][g.start : g.end] == g.quote == "Sunday \n visits rose by 50%."
    doc["source"]["text"] += " Sunday  visits rose by 50%."
    with pytest.raises(ValueError, match="unambiguously"):
        analyze(doc, bound)


def test_ambiguous_quote_requires_a_selector_for_binding():
    a = {
        "source": {"text": "A: Yes. B: Yes."},
        "thesis": "t",
        "claims": {"t": {"proposition": "Yes.", "quote": "Yes."}},
    }
    assert check_grounding(a)["t"].location == "ambiguous"
    with pytest.raises(ValueError, match="ambiguous"):
        bind_review(a, {})
    a["claims"]["t"]["selector"] = {"prefix": "B: "}
    assert check_grounding(a)["t"].start == 11
    bind_review(a, {})


@pytest.mark.parametrize(
    ("quote", "proposition", "field"),
    [
        ("Some schools agree.", "All schools agree.", "quantifier"),
        ("Sales may rise.", "Sales will rise.", "modality"),
        ("It is likely.", "It is not likely.", "polarity"),
        ("Available by 2027.", "Available by 2030.", "period"),
        ("It consumes 87.6 TWh.", "It consumes 876 TWh.", "value"),
        ("Use rose from 3 TWh to 7 TWh.", "Use rose from 3 TWh to 9 TWh.", "value"),
        ("Between 2 and 3 GW.", "Exactly 3 GW.", "value"),
        ("2\u20133 GW.", "3 GW.", "value"),
        ("2 to 3 GW.", "At least 3 GW.", "value"),
        ("Sales rose by 50%.", "Sales rose by 70 percent.", "value"),
        ("Sales may rise.", "Sales are likely to rise.", "modality"),
        ("Sunday visits increased.", "Weekly visits increased.", "period"),
    ],
)
def test_first_extraction_checks(quote, proposition, field):
    a = {
        "source": {"text": quote},
        "thesis": "t",
        "claims": {"t": {"proposition": proposition, "quote": quote}},
    }
    result = check_grounding(a)["t"]
    assert result.blocked and result.issues[0].field == field


def test_grounding_reports_named_speaker_separately_from_attribution():
    arg = {
        "thesis": "t",
        "source": {"text": "Alex: Something may change."},
        "claims": {
            "t": {
                "proposition": "Something may change.",
                "quote": "Something may change.",
                "speaker": "Jordan",
            }
        },
    }
    g = check_grounding(arg)["t"]
    assert (g.speaker, g.source_speaker) == ("Jordan", "Alex")
    assert g.issues[0].field == "attribution" and not g.blocked


@pytest.mark.parametrize(
    ("prefix", "expected"),
    [
        ("The gates open at 6:45. ", None),
        ("At 5:00 the ratio was 4:3. ", None),
        ("Rin: A delay. The race starts at 8:00. ", "Rin"),
        ("Panelist 2: ", "Panelist 2"),
        ("Sam:", "Sam"),
    ],
)
def test_times_and_ratios_do_not_name_a_speaker(prefix, expected):
    quote = "It might rain."
    graph = {
        "source": {"text": prefix + quote},
        "thesis": "t",
        "claims": {"t": {"quote": quote, "proposition": quote}},
    }
    assert check_grounding(graph)["t"].source_speaker == expected


def test_quote_can_start_in_the_middle_of_a_time():
    graph = {
        "source": {"text": "The gates open at 6:45."},
        "thesis": "t",
        "claims": {"t": {"quote": "45.", "proposition": "45."}},
    }
    assert check_grounding(graph)["t"].source_speaker is None


def test_structured_ranges_and_deadlines():
    claim = {
        "proposition": "Expected load is 2 to 3 GW by 2027-06-30.",
        "quote": "Expected load is 2\u20133 GW by 2027-06-30.",
        "meaning": {
            "value": {"lower": "2.5", "upper": "3"},
            "unit": "GW",
            "deadline": "2027-10-31",
        },
    }
    arg = {"thesis": "t", "claims": {"t": claim}}
    assert {i.field for i in check_grounding(arg)["t"].issues} == {"value", "deadline"}
    claim["meaning"].update(value={"lower": "2", "upper": "3"}, deadline="2027-06-30")
    assert not check_grounding(arg)["t"].issues


@pytest.mark.parametrize(
    ("quote", "proposition"),
    [
        ("Between 2 and 3 GW.", "At least 2 GW."),
        ("Sales rose by 50%.", "Sales rose by 50 percent."),
        ("May 2025 plans will change.", "The plans will change in May 2025."),
        ("In May 2025 the project opens.", "The project will open in May 2025."),
        ("2\u20133 GW.", "2 to 3 GW."),
        ("2 to 3 GW.", "At most 3 GW."),
    ],
)
def test_faithful_readings(quote, proposition):
    arg = {"thesis": "t", "claims": {"t": {"proposition": proposition, "quote": quote}}}
    assert not check_grounding(arg)["t"].issues


def test_joint_consistency_and_explicit_conversion(case):
    a, r = case("power")
    del a["claims"]["energy"]["meaning"]
    check = r["checks"]["compare_washington"]
    check["premises"]["energy"] = "cluster == 876"
    report = analyze(a, r)
    assert all(
        report.steps[s].logic.status == "entailed" for s in ("convert", "compare_washington")
    )
    assert report.verdict == "unsupported" and any(
        "jointly inconsistent" in w for w in report.warnings
    )
    assert Analyzer(a, r).robust(candidates=[]).coverage == "no"
    check["premises"]["energy"] = "cluster == 87600"
    check["conclusion"] = "10 * cluster >= 9000 * state"
    binding = check["bindings"]["cluster"]
    binding["unit"] = "GWh"
    assert analyze(a, r).verdict == "unsupported"
    binding["conversion"] = {
        "unit": "TWh",
        "period": binding["period"],
        "scenario": binding["scenario"],
        "factor": "0.001",
        "reason": "1000 GWh per TWh.",
    }
    assert analyze(a, r).verdict == "supported"
    binding["conversion"]["scenario"] = "other"
    assert analyze(a, r).verdict == "unsupported"
    check["bindings"] = {}
    assert any("matching quantity" in w for w in analyze(a, r).warnings)


def test_joint_checks_do_not_mix_incompatible_alternatives(case):
    a, r = case("power")
    del a["claims"]["energy"]["meaning"]
    a["steps"]["other"] = deepcopy(a["steps"]["convert"])
    other = deepcopy(r["checks"]["convert"])
    other["premises"]["load"] = "consumption == 100 * hours / 1000"
    other["conclusion"] = "consumption == 876"
    r["checks"]["other"] = other
    e = Analyzer(a, r)
    good = e.evaluate()
    assert good.verdict == "supported" and good.steps["other"].label == "in"
    assert e.evaluate(withdraw=["convert"]).verdict == "unsupported"
    assert e.evaluate(withdraw=["other"]).verdict == "supported"
    assert e.withdrawals(candidates=["convert", "other"]).minimum_cost.on == ["convert"]
    r["checks"]["convert"]["conclusion"] = "consumption > 85"
    assert analyze(a, r).verdict == "unsupported"


def test_feasibility_boundaries_precision_and_domain_only(case):
    _, r = case("trajectory")
    spec = r["checks"]["add_bands"]
    for threshold, expected in [(3, "required"), (5, "possible_either_way"), (7, "ruled_out")]:
        spec["conclusion"] = f"hardware + efficiency >= {threshold}"
        result = check_entailment(spec)
        assert result.feasibility == expected
        assert (result.witness is None) == (threshold == 7)
        assert (result.counterexample is None) == (threshold == 3)
    spec["conclusion"] = "hardware + efficiency >= 5"
    for h in (2, 3):
        b = bounds(spec, "efficiency", given=[f"hardware == {h}"], require_conclusion=True)
        assert b.minimum.value == str(5 - h) and b.maximum.value == "3"
        assert b.minimum.witness["hardware"] == str(h)
    assert bounds(spec, "hardware", given=["hardware > 3"]).status == "inconsistent"
    spec["premises"]["hardware_band"] = "hardware > 2"
    b = bounds(spec, "hardware")
    assert b.minimum.value == "2" and not b.minimum.attained and b.minimum.witness is None
    assert b.maximum.value == "+infinity"
    spec["domain"] = ["hardware > 10"]
    spec["conclusion"] = "hardware < 9"
    assert check_entailment(spec).domain_only
    _, r = case("power")
    spec = r["checks"]["compare_washington"]
    for t in (90, 95):
        spec["conclusion"] = f"100 * cluster >= {t} * state"
        x = compare_precision(
            spec, "washington", {"essay": "state == 92", "profile": "state == 92.3"}
        )
        assert x.sensitive == (t == 95)


def test_eleven_formal_inputs_reuse_the_full_path_instead_of_expanding_grants():
    arg = {
        "thesis": "total",
        "claims": {"total": {"proposition": "Total equals eleven."}},
        "steps": {},
    }
    review = {"evidence": [], "checks": {}}
    bindings = {}
    terms = {}
    for i in range(11):
        x, c, p, s = f"x{i}", f"c{i}", f"p{i}", f"s{i}"
        for key in (p, c):
            arg["claims"][key] = {"proposition": key}
        review["evidence"].append(dict(claim=p, stance="supports", source="fixture"))
        arg["steps"][s] = dict(premises=[p], conclusion=c, force="necessary")
        bindings[x] = dict(claim=c, unit="TWh", period="year", scenario="base")
        terms[c] = x + " == 1"
        review["checks"][s] = dict(
            symbols={x: "real"},
            premises={p: x + " == 1.0"},
            conclusion=x + " == 1",
            bindings={x: bindings[x]},
        )
    arg["steps"]["together"] = dict(premises=list(terms), conclusion="total", force="necessary")
    review["checks"]["together"] = dict(
        symbols={x: "real" for x in bindings},
        premises=terms,
        conclusion=" + ".join(bindings) + " == 11",
        bindings=bindings,
    )
    report = analyze(arg, review)
    assert report.verdict == "supported" and not report.context.incomplete_checks
    chain = report.steps["together"].chain
    assert chain.covers_subsets and chain.complete and len(chain.paths) == 1


def test_boolean_handoff_rejects_reversed_polarity():
    arg = {
        "thesis": "t",
        "claims": {k: {"proposition": k} for k in "abcpt"},
        "steps": {
            "infer": {"premises": ["a", "b"], "conclusion": "p", "force": "necessary"},
            "conclude": {"premises": ["p", "c"], "conclusion": "t", "force": "necessary"},
        },
    }
    scope = {"claim": "p", "period": "today", "scenario": "base"}
    review = {
        "evidence": [{"claim": k, "stance": "supports", "source": "test"} for k in "abc"],
        "checks": {
            "infer": {
                "symbols": {"a": "bool", "x": "bool"},
                "premises": {"a": "a", "b": "implies(a,x)"},
                "conclusion": "x",
                "bindings": {"x": scope},
            },
            "conclude": {
                "symbols": {"y": "bool", "z": "bool"},
                "premises": {"p": "y", "c": "implies(y,z)"},
                "conclusion": "z",
                "bindings": {"y": scope},
            },
        },
    }
    assert analyze(arg, review).verdict == "supported"
    review["checks"]["conclude"]["premises"] = {"p": "not y", "c": "implies(not y,z)"}
    report = analyze(arg, review)
    assert (
        report.steps["conclude"].logic.status == "entailed" and report.verdict == "unsupported"
    )


def test_interval_scope_and_model_validation(case):
    arg, r = case("power")
    meaning = arg["claims"]["energy"]["meaning"]
    meaning["value"] = {"lower": "87.59", "upper": "87.60"}
    assert analyze(arg, r).verdict == "supported"
    meaning["value"]["upper_inclusive"] = False
    assert analyze(arg, r).verdict == "unsupported"
    meaning["value"]["lower"] = "87.61"
    with pytest.raises(ValueError, match="empty interval"):
        analyze(arg, r)
    meaning["value"] = "87.6"
    meaning["unresolved"] = ["unit"]
    with pytest.raises(ValueError, match="already specified"):
        analyze(arg, r)


def test_saved_scenario_cannot_silently_change_graph_or_policy(case):
    arg, r = case("trajectory")
    example = Analyzer(arg, r).robust().minimum_cost
    with pytest.raises(ValueError, match="changed"):
        example.replay(Analyzer(arg, r, as_of="2024-06-30"))
    arg["claims"]["growth"]["proposition"] = "Different forecast."
    with pytest.raises(ValueError, match="changed"):
        example.replay(Analyzer(arg, r))


def test_incomplete_formal_review_is_visible_only_on_affected_paths(case, monkeypatch):
    from holdsup import LogicResult, probability_bounds, render_text

    monkeypatch.setattr(
        "holdsup.analysis.check_entailment",
        lambda *a, **kw: LogicResult(status="unknown", reason="timeout"),
    )
    engine = Analyzer(*case("power"))
    report = engine.evaluate()
    assert "convert" in report.context.incomplete_checks
    assert "Provisional result" in render_text(engine.evaluate(explore=False))
    assert not report.sensitivity.complete
    assert report.sensitivity.minimal_assumptions is None
    assert report.sensitivity.pivotal_withdrawals is None
    assert engine.robust().coverage == "unknown"
    assert engine.robust(target=next(iter(report.steps["convert"].premises))).complete
    result = probability_bounds(
        engine,
        {"population": "test", "candidates": ["energy"], "marginals": {"energy": "1/2"}},
    )
    assert result.status == "unknown" and not result.complete and result.lower is None


def test_removing_assumptions_preserves_the_same_withdrawals(simple, approval):
    review = {
        "evidence": [{"claim": "c", "source": "fixture", "stance": "supports"}],
        "assessments": {"joint": approval, "other": approval},
    }
    engine = Analyzer(simple, review)
    assert engine.evaluate().verdict == "supported"
    changed = engine.evaluate(assume=["a", "b"], withdraw=["c"])
    assert changed.verdict == "conditional"
    assert (
        changed.without_assumptions
        == engine.evaluate(withdraw=["c"]).claims["t"].label
        == "out"
    )
    assert changed.steps["joint"].status == "conditional"
    assert engine.evaluate().without_assumptions == "in"


def test_direct_interval_cannot_be_silently_tightened():
    arg = {
        "thesis": "t",
        "claims": {
            "n": {
                "proposition": "Between 2 and 3 GW.",
                "meaning": {"value": {"lower": "2", "upper": "3"}, "unit": "GW"},
            },
            "t": {"proposition": "Output exceeds 2.5 GW."},
        },
        "steps": {"s": {"premises": ["n"], "conclusion": "t", "force": "necessary"}},
    }
    check = {
        "symbols": {"x": "real"},
        "premises": {"n": "x == 3"},
        "conclusion": "x > 2.5",
        "bindings": {"x": {"claim": "n", "unit": "GW", "period": "day", "scenario": "base"}},
    }
    review = {
        "evidence": [{"claim": "n", "source": "meter", "stance": "supports"}],
        "checks": {"s": check},
    }
    report = analyze(arg, review)
    assert report.steps["s"].logic.status == "entailed"
    assert report.verdict == "unsupported"
    assert "assumes more" in report.steps["s"].chain.paths[0].reason
    # Weaker, faithful use of the same interval is sound.
    check.update(premises={"n": "x >= 2"}, conclusion="x > 1")
    arg["claims"]["t"]["proposition"] = "Output exceeds 1 GW."
    assert analyze(arg, review).verdict == "supported"
    check["bindings"] = {}
    assert analyze(arg, review).verdict == "unsupported"


def test_withdrawing_only_precise_proof_leaves_the_interval(case):
    arg, rev = case("power")
    arg["claims"]["energy"]["meaning"]["value"] = {"lower": "87.59", "upper": "87.60"}
    rev["evidence"].append({"claim": "energy", "stance": "supports", "source": "interval"})
    engine = Analyzer(arg, rev)
    assert engine.evaluate().verdict == "supported"
    report = engine.evaluate(withdraw=["convert"])
    assert report.claims["energy"].status == "supported"
    assert report.verdict == "unsupported"
    chain = report.steps["compare_washington"].chain
    assert not chain.covers_subsets
    assert chain.paths[0].refinements == ["energy"]
    assert chain.paths[1].status == "incompatible"
    assert engine.withdrawals(candidates=["convert"]).minimum_cost.withdraw == ["convert"]


def test_audit_remembers_deleted_and_retargeted_destinations(simple, approval):
    simple["objections"] = {"veto": {"kind": "undercut", "by": "c", "target": "joint"}}
    bound = bind_review(simple, {"assessments": {"other": approval}})
    del simple["objections"]["veto"]
    audit = audit_review(simple, bound)
    assert set(audit.stale) == {"objection:veto"}
    assert audit.affected_claims == ["t"]
    simple["claims"]["new"] = {"proposition": "A rival conclusion."}
    simple["steps"]["other"]["conclusion"] = "new"
    assert audit_review(simple, bound).affected_claims == ["new", "t"]
    del simple["steps"]["other"]
    assert audit_review(simple, bound).affected_claims == ["t"]


def test_backdating_a_saved_review_is_detected(simple, approval):
    bound = bind_review(simple, {"assessments": {"other": approval}}, reviewed_on="2026-02-20")
    assert audit_review(simple, bound).status == "current"
    bound.binding.reviewed_on = "2024-01-01"
    result = analyze(simple, bound, as_of="2024-04-01")
    assert result.audit.revisions.stale == {"assessment:other": ["reviewed_on"]}
    assert result.steps["other"].local == "open"
