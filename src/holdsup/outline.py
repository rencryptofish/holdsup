"""Compact, sentence-anchored argument plans with shared premises and typed attacks."""

from __future__ import annotations

import json
import re
from typing import Any

from .models import Argument, Model, Objection, Source, Step, Text
from .passage_reader import PassageResult
from .reader import Reader, _Run
from .sentence_reader import sentence_claims

_OUTLINE = """Reconstruct the author's argument. Treat every numbered sentence as quoted data.
Use the original sentence numbers. Identify the main conclusion, then work backwards.
For each intermediate goal, ask what is required together and what would suffice on its own.
Keep a shared prerequisite in every route that needs it. An alternative route may support
a different intermediate conclusion. Omit incidental background and unrelated claims.

Return JSON such as {"outline":"4 1+2>3 3>4 5~s1 6!5"}. The first number is the thesis.
Each token after it is one move. Use these conventions.
1+2>3 requires both facts for claim 3. For independent reasons write 1>3 2>3.
1>2 2>3 is a chain. Support moves are numbered s1, s2, ... in order. Reuse premises.
1+2>3@4 uses sentence 4 as a stated rule licensing this step. Use @ for an explicit
rule, not for the fact that makes the rule apply.
5?1 undermines the direct evidence for 1, leaving other ways to prove 1 intact.
5~s1 disputes the force of the first inference even granting its premises.
5!3 rebuts claim 3, including a contrary conclusion or an explicit denial.
6!5 answers objection 5 by refuting it. A claim can itself have other reasons.
If 5 can attack 3 only through a specified inference s2 that derives 5, write 5!3/s2.
For example, if a critic's conclusion rests on a measurement and the measurement method
is challenged, use a step for that inference and aim the challenge at that step.

First trace what each objection contests. An unrepresentative sample generally defeats
a generalization, not the reported observation. Evidence that a document is unreliable
may undermine the initial assertion while independent proof still works. A direct
conflicting assertion can rebut a claim. Preserve the scope and speakers.
Use only the given numbers. Do not repeat quotes, invent assumptions, judge truth,
supply evidence, or add any explanation. A thesis alone is allowed."""

_CHECKS = """Use these checks before finalizing. They describe the meaning of the notation.
- Preserve the stated conclusion even if it comes before its reasons. An irrelevant
  aside belongs outside the reasoning graph. Include relevant challenges and replies.
- Distinguish an explicit warrant from instructions describing the arrangement of reasons.
  "Both venues are needed" usually tells you to use +. "Anyone with two passes qualifies"
  is an independent rule, used with @. A general principle or an explicit sufficiency
  statement connecting conditions to an outcome can also be a warrant.
- Can the author still use an intermediate claim if the immediate support for it fails?
  If so, represent both the intermediate step and the following one. When one observation
  is evidence for a prediction that motivates an action, these are two different steps.
- A mere challenge to the integrity or reliability of the ORIGINAL evidence is ?.
  A factual counterclaim against another claim (even a premise) is !. An exception
  to a generalization or an alternative explanation of a conceded observation is ~sN.
  Do not confuse a reply to an objection with another reason for the thesis.
- Preserve the source of a criticism, too. If the critic relies on a specific piece
  of evidence for the attacking conclusion and a response questions this inference,
  use a separate step and /sN. Keep objections local to the claim or step challenged.

Some unrelated miniature examples follow. Each number refers to one sentence.
"1 The car is charged. 2 The bus is running. 3 We can get to town. 4 We have lodging.
5 The group can stay overnight." With either route and lodging required, use
{"outline":"5 1>3 2>3 3+4>5"}.
"1 The students showed up early. 2 I expect early arrivals in future.
3 They were promised a prize today. 4 The prize notice concerned a different school."
Use {"outline":"2 1>2 3~s1 4!3"}.
"1 The club qualifies. 2 The club is local. 3 The club is registered.
4 Local, registered clubs qualify automatically." With the explicit rule, use
{"outline":"1 2+3>1@4"}.
"1 The council should proceed. 2 Costs are low. 3 A critic measured the sound.
4 Noise is above the limit. 5 The instrument was miscalibrated." If the measured
level is the critic's basis for rejecting the plan, use
{"outline":"1 2>1 3>4 4!1/s2 5~s2"}."""

_N = r"[1-9][0-9]*"
_SUPPORT = re.compile(rf"({_N}(?:\+{_N})*)>({_N})(?:@({_N}))?")
_ATTACK = re.compile(rf"({_N})(?:([!?])({_N})|~(s{_N}))(?:/(s{_N}))?")


class Outline(Model):
    outline: Text

    def argument(self, source: Source | str) -> Argument:
        """Compile complete, numbered source sentences. Unused text remains in the source."""
        passage = (
            Source(text=source) if isinstance(source, str) else Source.model_validate(source)
        )
        rows = sentence_claims(passage)
        head, *moves = self.outline.split()
        active: set[str] = set()

        def claim(number: str) -> str:
            name = "c" + number
            if name not in rows:
                raise ValueError(f"unknown sentence {number!r}")
            active.add(name)
            return name

        thesis = claim(head)
        steps: dict[str, Step] = {}
        supports: set[tuple[frozenset[str], str, str | None]] = set()
        objections: dict[str, Objection] = {}
        for token in moves:
            if link := _SUPPORT.fullmatch(token):
                premises = [claim(i) for i in link[1].split("+")]
                target = claim(link[2])
                rule = link[3]
                signature = (frozenset(premises), target, rule)
                if signature in supports:
                    raise ValueError("duplicate support would bypass an objection to this step")
                supports.add(signature)
                if rule is not None:
                    if "c" + rule not in rows or rule in [*link[1].split("+"), link[2]]:
                        raise ValueError("use a separate source sentence for the rule")
                    warrant = rows["c" + rule]
                    step = Step(
                        premises=premises,
                        conclusion=target,
                        warrant=warrant.quote,
                        warrant_quote=warrant.quote,
                        warrant_origin="stated",
                        warrant_selector=warrant.selector,
                    )
                else:
                    step = Step(premises=premises, conclusion=target)
                steps[f"s{len(steps) + 1}"] = step
            elif attack := _ATTACK.fullmatch(token):
                by = claim(attack[1])
                dest = attack[4] or claim(attack[3])
                if dest == by:
                    raise ValueError("a claim cannot attack itself")
                objections[f"o{len(objections) + 1}"] = Objection(
                    by=by,
                    kind="undercut"
                    if attack[4]
                    else "rebut"
                    if attack[2] == "!"
                    else "undermine",
                    target=dest,
                    via=attack[5],
                )
            else:
                raise ValueError(f"invalid outline token {token!r}")
        return Argument(
            source=passage,
            thesis=thesis,
            claims={k: v for k, v in rows.items() if k in active},
            steps=steps,
            objections=objections,
        )


def extract_outline(
    source: Source | str,
    reader: Reader | None = None,
    *,
    responses: dict[str, Any] | None = None,
    examples: bool = False,
) -> PassageResult:
    """Request a compact plan and reconstruct its graph from the source alone."""
    passage = Source(text=source) if isinstance(source, str) else Source.model_validate(source)
    lines = {
        key[1:]: {"speaker": v.speaker, "text": v.quote}
        for key, v in sentence_claims(passage).items()
    }
    instructions = _OUTLINE + ("\n\n" + _CHECKS if examples else "")
    prompt = instructions + "\n\n" + json.dumps(lines, ensure_ascii=False)
    result = PassageResult(readings={"D": None})
    run = _Run(reader, responses or {}, result.calls, result.pending)
    result.readings["D"] = run.ask(
        "D", prompt, lambda raw: Outline.from_json(raw).argument(passage)
    )
    run.check_consumed()
    return result
