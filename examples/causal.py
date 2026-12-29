"""Optional integration smoke test with a known synthetic effect.

uv run --isolated --python 3.12 --with dowhy==0.14 python examples/causal.py
"""

import networkx as nx
import pandas as pd
from dowhy import CausalModel

from holdsup.empirical import check_causal

# The groups have different mixes of busy days. Within each stratum the
# constructed difference between extended and ordinary hours is exactly 2.
rows = [
    (busy, extended, 10 + 5 * busy + 2 * extended)
    for busy in (0, 1)
    for extended in (0, 1)
    for _ in range(30 if busy == extended else 10)
]
data = pd.DataFrame(rows, columns=["busy", "extended", "visits"])
spec = {
    "treatment": "extended",
    "outcome": "visits",
    "comparison": "One extra hour versus no extension, on otherwise comparable days.",
    "temporal_order": "precedes",
    "alternatives": ["Day type affects both staffing and demand."],
    "assumptions": ["Both schedules occur in each day type.", "Day type blocks confounding."],
    "data_source": "Constructed 80-row example, no observed attendance records.",
}
for cause in ["busy", "unobserved"]:
    graph = nx.DiGraph([(cause, "extended"), (cause, "visits"), ("extended", "visits")])
    model = CausalModel(data=data, treatment="extended", outcome="visits", graph=graph)
    result = check_causal(spec, model=model)
    if cause == "busy":
        assert result.adjustment == ["busy"]
        assert result.status == "estimated" and abs(result.estimate - 2) < 1e-8
    else:
        assert result.status == "not_identified" and result.estimate is None
    print(cause, result.status, result.estimate)
