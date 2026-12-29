"""Check the installed rule comparison against the frozen match and the v1 scorer."""

from __future__ import annotations

import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(FOLDER.parent))

from reader_study import read  # noqa: E402
from route_rules import batches, measure, verify_inputs  # noqa: E402
from rule_match import compare_rule_roles as frozen  # noqa: E402

from holdsup import compare_rule_roles, score_fidelity  # noqa: E402


def verify():
    verify_inputs()
    results = read(FOLDER / "results.json")
    total = 0
    for g, suite, n, methods in batches():
        records = results["selection"][g][n - 1]
        for choice, arm in (("match", "grounded"), ("match_roles", "roles")):
            pair = {}
            selected = []
            for k, graph in methods["checked"].items():
                other = methods[arm][k]
                differences = compare_rule_roles(graph, other)
                assert [x.model_dump() for x in differences] == [
                    x.model_dump() for x in frozen(graph, other)
                ]
                pair[k] = other if differences else graph
                if differences:
                    selected.append(k)
                total += 1
            assert selected == records["switches"][choice]
            direct = score_fidelity(suite, {"predictions": pair})
            assert direct.suite_revision == records["suite"]
            for k, row in measure(direct).items():
                if k in selected:
                    assert row == records["changed"][k][choice]
    assert total == 1008
    print(f"Validated {total} paired readings against archived choices.")


if __name__ == "__main__":
    verify()
