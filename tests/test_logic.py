from itertools import product

import pytest

from holdsup import FormalCheck, check_entailment


def problem(conclusion, premises=None, domain=None):
    return {
        "symbols": {"x": "int", "y": "real", "p": "bool", "q": "bool"},
        "domain": domain or [],
        "premises": premises or {"a": "p", "b": "implies(p, q)"},
        "conclusion": conclusion,
    }


def test_boolean_proof_with_irrelevant_input():
    item = FormalCheck.model_validate(
        problem("q", {"a": "p", "b": "implies(p, q)", "extra": "x >= 4"})
    )
    proof = check_entailment(item)
    assert proof.status == "entailed"
    assert set(proof.core) == {"a", "b"}
    assert len(proof.warnings) == 1 and "extra" in proof.warnings[0]
    assert proof.counterexample is None
    assert check_entailment(problem("q and (not p or q)")).status == "entailed"
    assert check_entailment(problem("p == q")).status == "entailed"
    assert check_entailment(problem("p != q")).status == "counterexample"


def test_repeating_the_conclusion_is_valid_but_flagged():
    proof = check_entailment(problem("x > 9", {"a": " (x>9) "}))
    assert proof.status == "entailed"
    assert len(proof.warnings) == 1 and "repeat the conclusion" in proof.warnings[0]
    assert not check_entailment(problem("q")).warnings


def test_affirming_the_consequent_produces_real_countermodel():
    item = problem("p", {"a": "q", "b": "implies(p, q)", "c": "x == -2", "d": "y == 1 / 3"})
    result = check_entailment(item)
    assert result.status == "counterexample"
    assert result.counterexample == {"p": False, "q": True, "x": -2, "y": "1/3"}


def test_library_witness_respects_every_condition_and_falsifies_total(library):
    _, review = library
    report = check_entailment(review["checks"]["scope"])
    w = report.counterexample
    assert all(type(i) is int and i >= 0 for i in w.values())
    assert w["sundays_before"] > 0
    assert 2 * w["sundays_after"] == 3 * w["sundays_before"]
    assert w["sundays_after"] + w["other_after"] <= w["sundays_before"] + w["other_before"]


def test_exact_decimals_and_division_of_integers():
    assert check_entailment(problem("x / 2 == 0.5", {"a": "x == 1"})).status == "entailed"
    assert check_entailment(problem("x / -2 == -0.5", {"a": "x == 1"})).status == "entailed"
    assert check_entailment(problem("y == 0.3", {"a": "y == 0.1 + 0.2"})).status == "entailed"
    tiny = "0.1000000000000000000000000000000001"
    assert check_entailment(problem("y > 0.1", {"a": f"y == {tiny}"})).status == "entailed"
    assert check_entailment(problem("x * -2 <= -4", {"a": "+x > 1"})).status == "entailed"
    assert check_entailment(problem("y - x != 0", {"a": "x < y"})).status == "entailed"


def test_inconsistent_premises_never_prove_the_conclusion():
    result = check_entailment(problem("q", {"a": "x > 1", "b": "x < 2"}))
    assert result.status == "inconsistent"
    assert set(result.core) == {"a", "b"}
    result = check_entailment(problem("q", domain=["p", "not p"]))
    assert result.status == "inconsistent"
    assert result.core == []


def test_domain_only_and_tautology_are_flagged():
    assert check_entailment(problem("q", domain=["q"])).status == "vacuous"
    assert check_entailment(problem("True")).status == "vacuous"


@pytest.mark.parametrize(
    "expression",
    [
        'open("nope")',
        "(lambda: True)()",
        "p.__class__",
        "[p][0]",
        '"True"',
        "p # q",
        "x * y < 0",
        "x / y < 0",
        "x / -0.0 < 0",
        "x ** 2 == 4",
        "x & 2",
        "x % 2 < 4",
        "0 < x < 1",
        "x is y",
        "p == 1",
        "p > q",
        "p - p",
        "x or p",
        "not x",
        "-p",
        "~x",
        "x + 2",
        "1e3 > x",
        "0x10 > x",
        "implies(p)",
        "implies(x, q)",
        "implies(p, q, extra=False)",
        "True if p else False",
        "missing",
        "x <= π",
        "q\\",
        "p\x00",
        "x + (",
        ("1" * 65) + " > x",
        " or ".join(["p"] * 150),
        "not " * 600 + "p",
    ],
)
def test_restricted_language_rejects_invalid_expressions(expression):
    with pytest.raises(ValueError):
        check_entailment(problem(expression))


@pytest.mark.parametrize("symbol", ["bad-name", "1", "x()", "or", "True", "implies", "_hidden"])
def test_bad_symbol_names(symbol):
    with pytest.raises(ValueError):
        check_entailment({**problem("True"), "symbols": {symbol: "int"}})


@pytest.mark.parametrize("timeout", [-1, 0, 60001, True, 1.5])
def test_invalid_budget(timeout):
    with pytest.raises(ValueError, match="timeout_ms"):
        check_entailment(problem("q"), timeout_ms=timeout)


@pytest.mark.parametrize("queries", [1, 2, 3])
def test_timeout_at_any_solver_stage_stays_unknown(queries, monkeypatch):
    times = iter([0.0] * queries + [3.0])
    monkeypatch.setattr("holdsup.logic.monotonic", lambda: next(times))
    assert check_entailment(problem("q")).status == "unknown"


def test_integer_proofs_against_finite_enumeration():
    domain = ["x >= -3", "x <= 3", "y >= -3", "y <= 3"]
    for factor, limit, target in product([-2, 1, 3], [-5, 0, 4, 12], [-3, 0, 2]):
        worlds = list(product(range(-3, 4), repeat=2))
        possible = [(x, y) for x, y in worlds if factor * x + y >= limit]
        item = {
            "symbols": {"x": "int", "y": "int"},
            "premises": {"a": f"{factor} * x + y >= {limit}"},
            "conclusion": f"x > {target}",
            "domain": domain,
        }
        result = check_entailment(item)
        if not possible:
            assert result.status == "inconsistent"
        elif all(x > target for x, _ in possible):
            assert result.status == "entailed"
        else:
            assert result.status == "counterexample"
            w = result.counterexample
            assert (w["x"], w["y"]) in possible and w["x"] <= target
