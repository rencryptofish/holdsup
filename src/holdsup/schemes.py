"""Small, editable set of critical questions inspired by argumentation schemes."""

import re

from .models import Step


def scheme_name(name: str) -> str:
    """Normalize the same spelling variants for questions and for review policy."""
    return re.sub(r"[\s_-]+", "_", name.strip().upper())


SCHEMES: dict[str, tuple[str, ...]] = {
    "GENERAL": (
        "What connects these premises to this conclusion?",
        "Could all the premises hold while the conclusion fails?",
    ),
    "COMPOSITION": (
        "Could changes in the remaining parts reverse the result?",
        "Do the units, populations and time periods match?",
    ),
    "GENERALIZATION": (
        "Who had no chance of being included in the sample?",
        "Does the sampling method support this generalization?",
    ),
    "CORRELATION_TO_CAUSE": (
        "What would have happened without the proposed cause?",
        "Could a third factor or reverse causation explain the association?",
    ),
    "CAUSE_TO_EFFECT": (
        "Does the proposed mechanism operate in these conditions?",
        "What competing influences could prevent this effect?",
    ),
    "EXPERT_OPINION": (
        "Did the source actually endorse this proposition with this degree of certainty?",
        "Does the expertise cover this population and question?",
        "What evidence or qualified dissent bears on the claim?",
    ),
    "ANALOGY": (
        "Are the cases similar on the features that explain the outcome?",
        "What difference would break the analogy?",
    ),
    "POSITIVE_CONSEQUENCES": (
        "How likely is the proposed benefit, and for whom?",
        "Could costs or harms outweigh it?",
        "Which alternative achieves the same goal at lower cost?",
    ),
    "NEGATIVE_CONSEQUENCES": (
        "How likely and severe is the alleged harm?",
        "Would the alternatives create comparable harms?",
    ),
    "POSITIVE_VALUES": (
        "Whose values and interests are being prioritized?",
        "Which competing values could change this decision?",
    ),
    "PRACTICAL_REASONING": (
        "Would the proposed action achieve the stated goal?",
        "What other actions could achieve it, and with what trade-offs?",
    ),
    "DEDUCTION": (
        "Are the premises jointly consistent?",
        "Can the premises hold while the conclusion fails?",
    ),
}


def questions_for(step: Step) -> list[str]:
    """Lead with the passage-specific question. A question never defeats a step."""
    scheme = scheme_name(step.scheme)
    questions = [step.question] if step.question else []
    questions.extend(SCHEMES.get(scheme, SCHEMES["GENERAL"]))
    if step.warrant:
        questions.append(f"What justifies this warrant? {step.warrant}")
    else:
        questions.append("Which unstated premise would make this inference work?")
    return list(dict.fromkeys(questions))
