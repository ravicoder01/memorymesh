import re 
from typing import Optional

from pydantic import BaseModel, Field

from src.schema import Decision, Fact

TRUST_GAP = 0.3
MIN_REFINE_LEN = 3

class DecisionResult(BaseModel):
    decision : Decision
    reason: str
    method: str = "rule"
    rule: Optional[str] = None
    affected: list[Fact] = Field(default_factory=list)

def norm(text: str)-> str:
    return re.sub(r"(^a-z0-9)", "", text.lower())

def decide_by_rules(new: Fact, existing: list[Fact]) -> Optional[DecisionResult]:
    """Decide what to do with a new fact. Returns None if the rules are not sure."""

    # Rule 1: nothing known about this subject + attribute yet
    if not existing:
        return DecisionResult(decision=Decision.ADD, rule="new_key",
                              reason="No existing fact for this subject and attribute.")

    # Rule 2: known, but only in other situations
    same_context = [f for f in existing if f.context == new.context]
    if not same_context:
        others = ", ".join(sorted({f.context or "general" for f in existing}))
        return DecisionResult(decision=Decision.COEXIST, rule="different_context",
                              reason=f"Holds in '{new.context or 'general'}', existing facts are for: {others}.")

    old = same_context[0]

    # Rule 3: the new information is older than what memory already has
    if new.valid_from < old.valid_from:
        return DecisionResult(decision=Decision.REJECT, rule="older_than_memory", affected=[old],
                              reason=f"Message is dated {new.valid_from.date()}, but memory has newer info "
                                     f"from {old.valid_from.date()}.")

    # Rule 4: same value again
    if norm(new.value) == norm(old.value):
        return DecisionResult(decision=Decision.MODIFY, rule="same_value", affected=[old],
                              reason="Same value confirmed by another message.")

    # Rule 5: much less trusted source than memory
    if new.confidence < old.confidence - TRUST_GAP:
        return DecisionResult(decision=Decision.REJECT, rule="much_less_trusted", affected=[old],
                              reason=f"Source trust {new.confidence} is far below memory's {old.confidence} "
                                     f"({old.source.value}).")

    # Rule 6: the new value adds detail to the old one
    old_n, new_n = norm(old.value), norm(new.value)
    if len(old_n) >= MIN_REFINE_LEN and old_n in new_n:
        return DecisionResult(decision=Decision.MODIFY, rule="refines_old_value", affected=[old],
                              reason=f"'{new.value}' adds detail to '{old.value}'.")

    # Rule 7: newer, and at least as trusted
    if new.confidence >= old.confidence:
        return DecisionResult(decision=Decision.REPLACE, rule="newer_and_trusted", affected=[old],
                              reason=f"Newer value from an equally or more trusted source "
                                     f"({new.source.value} {new.confidence} vs {old.source.value} {old.confidence}).")

    # Rule 8: not sure -> let the LLM judge decide
    return None