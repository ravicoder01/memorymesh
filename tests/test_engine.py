from datetime import datetime, timezone

from src.reasoning.engine import decide
from src.schema import Decision, Fact, SourceType


def fact(attribute, value, day):
    return Fact(subject="web_app", attribute=attribute, value=value,
                valid_from=datetime(2026, 11, day, tzinfo=timezone.utc),
                source=SourceType.DEPLOY_LOG, confidence=0.95)


def test_new_dependency_is_added_not_replaced():
    existing = [fact("uses", "payments_db", 1), fact("uses", "redis_cache", 1)]
    result = decide(fact("uses", "kafka", 5), existing)
    assert result.decision == Decision.ADD


def test_single_valued_attribute_is_replaced():
    existing = [fact("runs_on", "server_a", 1)]
    result = decide(fact("runs_on", "server_b", 5), existing)
    assert result.decision == Decision.REPLACE

def test_trusted_but_impossible_value_is_not_auto_replaced():
    from src.reasoning.rules import decide_by_rules
    existing = [fact("port", "443", 1)]
    assert decide_by_rules(fact("port", "0", 5), existing) is None  # goes to the judge


def test_new_version_number_is_replaced_not_modified():
    existing = [fact("node_version", "20.1", 1)]
    result = decide(fact("node_version", "20.11", 5), existing)
    assert result.decision == Decision.REPLACE
