"""Reproduce the solver timing locally with 'uv run python benchmarks/solver.py'."""

import itertools
from platform import machine, python_version, system
from statistics import median
from time import perf_counter

from holdsup import Framework, analyze


def measure(task):
    task()  # warm imports, caches and allocation pools
    samples = []
    for _ in range(9):
        start = perf_counter()
        task()
        samples.append((perf_counter() - start) * 1000)
    return median(samples)


def chain(n):
    nodes = [str(i) for i in range(n)]
    graph = Framework(nodes, itertools.pairwise(nodes))

    def run():
        labels = graph.grounded()
        assert labels[nodes[-1]] == ("out" if n % 2 == 0 else "in")

    return run


def shared(n):
    # Two alternatives for each step create 2**n possible proof paths.
    claims = {f"c{i}": {"proposition": f"Proposition {i}."} for i in range(n + 1)}
    steps = {
        f"{letter}{i}": {"premises": [f"c{i}"], "conclusion": f"c{i + 1}"}
        for i in range(n)
        for letter in "ab"
    }
    argument = {"thesis": f"c{n}", "claims": claims, "steps": steps}
    grants = ["c0", *steps]

    def run():
        report = analyze(argument, assume=grants, explore=False)
        assert report.verdict == "conditional"
        assert len(report.claims[report.thesis].supporting_steps) == 2

    return run


if __name__ == "__main__":
    print(f"Python {python_version()} on {system()} {machine()}, median of 9 warm runs")
    for n in (1_000, 10_000, 100_000):
        print(f"Grounded pass over a {n:,}-node chain  {measure(chain(n)):.2f} ms")
    for n in (50, 1_000):
        print(
            f"Validate, solve and report {n * 2:,} competing steps  {measure(shared(n)):.2f} ms"
        )
