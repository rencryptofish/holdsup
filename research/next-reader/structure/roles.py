"""Conservative, source-only suggestions for quoted rules that can be withdrawn.

Research prototype. Callers choose whether to adopt the returned alternate reading.
A lexical match cannot settle a disputed role.
"""

from __future__ import annotations

import re

from holdsup import Argument, Claim
from holdsup.grounding import check_warrants

# Analyze the kind of statement made by a quoted bridge. Do not use
# external identities, document identifiers, passage labels or key order.
_POLICY = re.compile(
    r"\b(?:polic(?:y|ies)|rules?|by-?laws?|code|charter|regulations?|terms|"
    r"statutes?|legislation|agreement|custom|tradition|protocol|requirement|"
    r"committed|agreed|adopted|promis(?:e|ed)|pledged|undertook|vowed|"
    r"stipulat(?:es?|ed)|ratified|decided|resolved|approved|signed|mandated)\b"
)
_REGULARITY = re.compile(
    r"\b(?:typically|normally|usually|traditionally|habitually|customarily|"
    r"routinely|regularly|frequently|consistently|in practice|as a rule)\b"
)
_CONDITION = re.compile(
    r"\b(?:if|provided|whenever|unless|when|until|once|as long as|so long as)\b"
)
_CONTEXT = re.compile(
    r"\b(?:my|our|their|her|his|your|here|there|t(?:his|hese)|that|those|i|we|you)\b"
)
# Discourage widening if the clause explains an abstract principle.
_LICENSE = re.compile(
    r"\b(?:in general|in principle|generally speaking|as a general|should|ought|"
    r"sufficient|necessary|justif(?:y|ies|ied)|reason to|reason for|feasible|"
    r"implies|means that|it follows|is enough|are enough)\b"
)


def signal(text: str) -> str | None:
    """Highlight adopted commitments and empirically testable behavioral rules."""
    t = " ".join(text.casefold().split())
    if _LICENSE.search(t):
        return None
    if _POLICY.search(t):
        return "commitment"
    if _REGULARITY.search(t):
        return "regularity"
    if _CONDITION.search(t):
        if _CONTEXT.search(t):
            return "situated_condition"
        if re.search(r"\bonly\b.{1,85}\bwhen\b", t):
            return "necessary_condition"
    return None


def variant(graph: Argument, gate=signal) -> Argument:
    """Make a separate reading, preserving the source and validating every change."""
    out = graph.model_copy(deep=True)
    if out.source is None:
        return out
    anchors = check_warrants(out)
    for sid, step in graph.steps.items():
        q = step.warrant_quote
        if not q or q != step.warrant or step.warrant_origin != "stated":
            continue
        if step.force != "defeasible" or not gate(q):
            continue
        anchor = anchors[sid]
        if anchor.location != "unique" or anchor.issues or graph.source.text.count(q) != 1:
            continue
        candidates = [k for k, c in out.claims.items() if c.quote == q]
        if len(candidates) > 1:
            continue
        trial = out.model_copy(deep=True)
        if candidates:
            key = candidates[0]
            c = trial.claims[key]
            if c.proposition != q or c.origin != "stated" or c.speaker != anchor.source_speaker:
                continue
        else:
            occupied = trial.claims.keys() | trial.objections.keys() | trial.steps.keys()
            key = next(
                f"rule{i}" for i in range(1, len(occupied) + 2) if f"rule{i}" not in occupied
            )
            trial.claims[key] = Claim(
                proposition=q,
                quote=q,
                speaker=anchor.source_speaker,
                selector=step.warrant_selector,
                layer=step.layer,
                available_on=step.available_on,
                depends_on=step.depends_on,
            )
        s = trial.steps[sid]
        if key not in s.inputs:
            s.premises.append(key)
        s.warrant = s.warrant_quote = s.warrant_selector = None
        s.warrant_origin = "reconstructed"
        try:
            out = Argument.model_validate(trial.model_dump())
        except ValueError:
            # Adding a dependency might create a support cycle.
            continue
    return out
