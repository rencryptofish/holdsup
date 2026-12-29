"""Rebuild the preselected first and second panels using only the readers' graphs."""

from collections import Counter

from holdsup import consensus_relations, extract_ensemble, parse_relations


def first_vote(sources, arms):
    out = {}
    for key, units in sources.items():
        vote = consensus_relations(units, [arms[n][key] for n in "bca"])
        if vote.truncated:
            raise ValueError("unexpected consensus cutoff")
        out[key] = vote.selected
    return out


def replay_panels(sources, arms, anchor):
    """Archived completions are enough for deterministic policy replay.

    The research readers were prompted in batches. This checks graph decisions,
    not the exact messages that the single-text API would send to a model.
    """
    stage, selected, counts = {}, {}, Counter()
    for k, units in sources.items():
        draft = arms[anchor][k]
        readings = {
            role: arms[name][k]
            for role, name in (("analogy", "b"), ("independent", "a"), ("revision", "x"))
        }
        first = consensus_relations(
            units,
            [draft, readings["analogy"], readings["revision"]],
            max_new_acceptance=0.25,
        )
        if first.truncated:
            raise ValueError("unexpected cutoff")
        counts["drafts"] += 1
        counts["first_proposed"] += first.proposed != draft
        counts["first_retained_by_guard"] += first.acceptance.retained_first
        if first.selected == draft:
            counts["second_panels"] += 1
            readings.update(
                dialogue=arms["c"][k], skeptic=arms["d"][k], adjudicate=arms["r"][k]
            )
        run = extract_ensemble(
            {
                "units": units,
                "draft": draft,
                "responses": readings,
                "second_pass": True,
            }
        )
        if not run.selected or run.pending or run.consensus != first:
            raise ValueError("incomplete or different ensemble replay")
        counts["additional_readings"] += len(run.calls)
        if second := run.second_consensus:
            if second.truncated:
                raise ValueError("unexpected cutoff")
            counts["second_proposed"] += second.proposed != draft
            counts["second_retained_by_guard"] += second.acceptance.retained_first
        stage[k] = first.selected
        selected[k] = run.selected
        counts["changed"] += draft != run.selected
    return stage, selected, dict(counts)


def build(sources, arms, anchors):
    for reader, rows in arms.items():
        if rows.keys() != sources.keys():
            raise ValueError(f"unexpected roster for {reader}")
        for k, u in sources.items():
            if parse_relations(u, rows[k]).code() != rows[k]:
                raise ValueError(f"non-canonical graph from {reader}")
    vote = first_vote(sources, arms)
    if vote != arms["abc"]:
        raise ValueError("first ensemble changed")
    for k in sources:
        unanimous = len({arms[n][k] for n in "abc"}) == 1
        policy = "g" if unanimous else "e"
        other = "e" if unanimous else "g"
        if arms["r"][k] != arms[policy][k] or arms[other][k] != vote[k]:
            raise ValueError("incorrect adjudication routing")
    output = {}
    usage = {}
    for anchor in anchors:
        primary, selected, cost = replay_panels(sources, arms, anchor)
        output[f"{anchor}_stage1"] = primary
        output[f"{anchor}_stage2"] = selected
        usage[anchor] = cost
    return output, usage
