import re
from typing import Optional

from pydantic import BaseModel, Field

from src.reasoning.plausibility import check_plausibility, suspicious_device_memory
from src.quantities import quantity
from src.schema import Decision, Fact

TRUST_GAP = 0.3
MIN_REFINE_LEN = 2

class DecisionResult(BaseModel):
    decision : Decision
    reason: str
    method: str = "rule"
    rule: Optional[str] = None
    affected: list[Fact] = Field(default_factory=list)

def norm(text: str) -> str:
    """Lowercase, turn punctuation and spaces into single spaces. Dots stay, so versions keep their meaning."""
    return re.sub(r"[^a-z0-9.]+", " ", text.lower()).strip()


def refines(old: str, new: str) -> bool:
    """True if the new value keeps the old value as a whole word and only adds detail.

    'postgres' -> 'postgres 15'  : refines (detail added)
    'm5'       -> 'm5.2xlarge'   : refines (more specific size of the same family)
    '20.1'     -> '20.11'        : NOT a refinement, it is a different version number
    """
    if len(old) < MIN_REFINE_LEN or old == new:
        return False
    for match in re.finditer(re.escape(old), new):
        before = new[match.start() - 1] if match.start() > 0 else " "
        after = new[match.end()] if match.end() < len(new) else " "
        if not before.isalnum() and not after.isalnum():
            return True
    return False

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
    if suspicious_device_memory(new, old):
        return DecisionResult(decision=Decision.REJECT, rule="device_memory_jump", affected=[old],
                              reason="Extreme RAM jump on constrained hardware requires verification.")
    amount = quantity(new.value)
    if (amount and amount == quantity(old.value)) or (
            not amount and not quantity(old.value) and norm(new.value) == norm(old.value)):

        return DecisionResult(decision=Decision.MODIFY, rule="same_value", affected=[old],
                              reason="Same value confirmed by another message.")

    # Rule 5: much less trusted source than memory
    if new.confidence < old.confidence - TRUST_GAP:
        return DecisionResult(decision=Decision.REJECT, rule="much_less_trusted", affected=[old],
                              reason=f"Source trust {new.confidence} is far below memory's {old.confidence} "
                                     f"({old.source.value}).")

    # Safety check: a trusted source can still send an impossible value (port 0, 140%).
    # Do not accept it automatically; let the LLM judge look at it.
    if check_plausibility(new.attribute, new.value):
        return None

    # Rule 6: the new value adds detail to the old one
    if refines(norm(old.value), norm(new.value)):
        return DecisionResult(decision=Decision.MODIFY, rule="refines_old_value", affected=[old],
                              reason=f"'{new.value}' adds detail to '{old.value}'.")

    # Rule 7: newer, and at least as trusted
    if new.confidence >= old.confidence:
        return DecisionResult(decision=Decision.REPLACE, rule="newer_and_trusted", affected=[old],
                              reason=f"Newer value from an equally or more trusted source "
                                     f"({new.source.value} {new.confidence} vs {old.source.value} {old.confidence}).")

    # Rule 8: not sure -> let the LLM judge decide
    return None
