"""Compare selected scope suggestions against the frozen v1 evaluator."""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from archive import authored_trials, controlled_trials, raw_trials
from path_inputs import dump
from scopes import propose

RULES = {
    "target_only": frozenset({"testimony", "source"}),
    "accounts": frozenset({"testimony", "dispute", "source"}),
    "contested": frozenset({"testimony", "dispute", "source", "measurement"}),
    "account": frozenset({"account"}),
    "record": frozenset({"record"}),
    "rival": frozenset({"rival"}),
    "measurement": frozenset({"measurement"}),
    "forgery": frozenset({"forgery"}),
    "evidence": frozenset({"account", "record", "forgery"}),
    "scope": frozenset({"account", "record", "forgery", "rival", "measurement"}),
    "leaves": frozenset({"all"}),
    "direct": frozenset({"direct"}),
    "guarded": frozenset({"direct", "source", "measurement"}),
    "extended": frozenset({"direct", "answer", "source", "measurement"}),
}


def summarize(score):
    cases = score.cases
    return dict(
        verdict=score.summary.verdict_score,
        path=mean(
            sum(t.paths for t in c.trials.values()) / len(c.trials) for c in cases.values()
        ),
        fidelity=score.summary.score,
        passes=score.summary.probes.count,
        paths=score.summary.paths.count,
        false_accepts=sum(t.false_supports for c in cases.values() for t in c.trials.values()),
        trials=score.summary.probes.total,
    )


def run(batch):
    base = batch.score(batch.graphs)
    results = {"unchanged": summarize(base)}
    cache = {(): base}
    for label, rules in RULES.items():
        changed = {}
        edits = {}
        for key, g in batch.graphs.items():
            candidate, suggestions = propose(g, rules)
            changed[key] = candidate
            if suggestions:
                edits[key] = [vars(e) for e in suggestions]
        signature = tuple((k, changed[k].model_dump_json()) for k in edits)
        if signature not in cache:
            cache[signature] = batch.score(changed)
        replay = cache[signature]
        assert not replay.summary.invalid
        gains = Counter()
        for k, c in replay.cases.items():
            for t, row in c.trials.items():
                before = base.cases[k].trials[t]
                for flag in ("passed", "paths", "verdicts"):
                    a, b = getattr(before, flag), getattr(row, flag)
                    if a != b:
                        gains[flag + ("_won" if b else "_lost")] += 1
        results[label] = {**summarize(replay), "edits": edits, "transitions": gains}
    return results


def aggregate(rows):
    out = {}
    for label in rows[0]:
        scores = [r[label] for r in rows]
        out[label] = {
            k: (mean if k in ("fidelity", "path", "verdict") else sum)(s[k] for s in scores)
            for k in rows[0]["unchanged"]
        }
        out[label]["changes"] = dict(
            sum((s.get("transitions", Counter()) for s in scores), Counter())
        )
        out[label]["edited_passages"] = sum(len(s.get("edits", {})) for s in scores)
    return out


def main():
    bank = defaultdict(list)
    for batch in (
        *raw_trials(),
        *raw_trials("replay"),
        *authored_trials(),
        *controlled_trials(),
    ):
        bank[batch.label].append(run(batch))
    data = {}
    for key, rows in bank.items():
        totals = aggregate(rows)
        data[key] = {"aggregate": totals, "runs": rows}
        print(key)
        for name, r in totals.items():
            print(
                name,
                r["edited_passages"],
                f"{r['fidelity']:.2%}",
                f"{r['path']:.2%}",
                f"{r['verdict']:.2%}",
                r["changes"],
            )
    Path(__file__).with_name("results.json").write_text(dump(data))


if __name__ == "__main__":
    main()
