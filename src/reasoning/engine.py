from src.reasoning.judge import judge
from src.reasoning.plausibility import check_plausibility
from src.reasoning.rules import DecisionResult, decide_by_rules, norm
from src.schema import Fact

# Attributes that can hold several values at once (an app can use many services)
MULTI_VALUED_ATTRIBUTES = {"uses", "depends_on"}


def decide(new: Fact, existing: list[Fact]) -> DecisionResult:
    """Rules first (fast, free, explainable); the LLM judge only when rules are unsure."""
    if new.attribute in MULTI_VALUED_ATTRIBUTES:
        # Only the same value counts as "already known"; other values live side by side
        existing = [f for f in existing if norm(f.value) == norm(new.value)]

    result = decide_by_rules(new, existing)
    if result is not None:
        return result
    return judge(new, existing, warning=check_plausibility(new.attribute, new.value))
