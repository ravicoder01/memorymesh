from typing import Literal, Optional

from pydantic import BaseModel, ValidationError

from src.llm import MODEL, client
from src.reasoning.rules import DecisionResult
from src.schema import Decision, Fact

JUDGE_PROMPT = """You are the decision judge of a memory system for IT infrastructure.
Memory already holds a fact. A new message gives a different value for the same thing in the same context.
Simple rules could not decide, so you must.

Choose exactly one decision:
- "replace": the new value is plausible and should become the current truth. The old fact becomes history.
- "modify": the new value is a more precise or corrected version of the old value (same meaning, more detail).
- "reject": the new value should not be trusted. For example it is technically impossible or implausible
  for this kind of system, looks like a typo, or contradicts a more trusted and recent source without good reason.

Check plausibility carefully with general IT knowledge: valid ranges, typical sizes and units.

Return ONLY JSON: {"decision": "replace" | "modify" | "reject", "reason": "<one short sentence>"}

Example
Existing: laptop_7 | cpu_cores = 8 (source: monitoring, trust 0.9, since 2026-05-01)
New: laptop_7 | cpu_cores = 6400 (source: user, trust 0.75, at 2026-06-01)
Output: {"decision": "reject", "reason": "6400 cores is implausible for a laptop and is likely a typo."}
"""


class JudgeOutput(BaseModel):
    decision: Literal["replace", "modify", "reject"]
    reason: str


def describe(fact: Fact) -> str:
    context = f" [context: {fact.context}]" if fact.context else ""
    return (f"{fact.subject} | {fact.attribute} = {fact.value}{context} "
            f"(source: {fact.source.value}, trust {fact.confidence}, since {fact.valid_from.date()})")


def judge(new: Fact, existing: list[Fact], warning: Optional[str] = None,
          max_retries: int = 2) -> DecisionResult:
    """Ask the LLM to decide when the rules can't. Falls back to REJECT if it fails."""
    affected = [f for f in existing if f.context == new.context]
    user_prompt = (
        "Existing:\n" + "\n".join(describe(f) for f in affected)
        + f"\nNew: {describe(new)}"
    )
    if warning:
        user_prompt += f"\nSanity check warning: {warning}"

    for _ in range(max_retries + 1):
        try:
            response = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": JUDGE_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0,
                max_tokens=600,
                reasoning_effort="medium",
            )
            output = JudgeOutput.model_validate_json(response.choices[0].message.content or "")
            return DecisionResult(decision=Decision(output.decision), reason=output.reason,
                                  method="llm_judge", rule="llm_judge", affected=affected)
        except (ValidationError, Exception):
            continue

    return DecisionResult(decision=Decision.REJECT, method="fallback", rule="judge_failed",
                          affected=affected,
                          reason="The judge could not decide, so memory was kept unchanged.")