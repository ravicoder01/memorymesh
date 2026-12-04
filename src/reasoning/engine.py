from src.reasoning.judge import judge
from src.reasoning.rules import DecisionResult, decide_by_rules
from src.schema import Fact


def decide(new: Fact, existing: list[Fact]) -> DecisionResult:
    """Rules first (fast, free, explainable); the LLM judge only when rules are unsure."""
    result = decide_by_rules(new, existing)
    if result is not None:
        return result
    return judge(new, existing)