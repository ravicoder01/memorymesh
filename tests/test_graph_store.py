import os
from datetime import datetime, timezone

import pytest

from src.schema import Decision, DecisionEvent, Fact, FactStatus, SourceType
from src.schema import Fact, FactStatus, SourceType
from src.storage.graph_store import GraphStore

pytestmark = pytest.mark.skipif(
    not os.getenv("NEO4J_URI"), reason="Neo4j credentials not available"
)


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


@pytest.fixture
def store():
    s = GraphStore()
    s.reset_graph()
    s.setup()
    yield s
    s.reset_graph()
    s.close()


def make_fact(value: str, when: datetime) -> Fact:
    return Fact(subject="server_a", attribute="python_version", value=value,
                valid_from=when, source=SourceType.DEPLOY_LOG, confidence=0.95)


def test_add_and_get_current(store):
    store.add_fact(make_fact("3.10", utc(2025, 1, 10)))
    current = store.get_current("server_a", "python_version")
    assert [f.value for f in current] == ["3.10"]


def test_replace_keeps_history(store):
    old = make_fact("3.10", utc(2025, 1, 10))
    new = make_fact("3.12", utc(2026, 11, 20))
    store.add_fact(old)
    store.close_fact(old.fact_id, valid_to=new.valid_from)
    store.add_fact(new)

    assert [f.value for f in store.get_current("server_a", "python_version")] == ["3.12"]

    history = store.get_history("server_a", "python_version")
    assert [f.value for f in history] == ["3.10", "3.12"]
    assert history[0].status == FactStatus.HISTORICAL
    assert history[0].valid_to == utc(2026, 11, 20)


def test_entity_is_created_only_once(store):
    store.add_fact(make_fact("3.10", utc(2025, 1, 10)))
    store.add_fact(Fact(subject="server_a", attribute="os", value="ubuntu 24.04"))
    records = store._run("MATCH (e:Entity {name: 'server_a'}) RETURN count(e) AS n")
    assert records[0]["n"] == 1

def test_time_travel_returns_old_value(store):
    old = make_fact("3.10", utc(2025, 1, 10))
    new = make_fact("3.12", utc(2026, 11, 20))
    store.add_fact(old)
    store.close_fact(old.fact_id, valid_to=new.valid_from)
    store.add_fact(new)

    on_oct_1 = store.get_as_of("server_a", utc(2026, 10, 1), "python_version")
    on_dec_1 = store.get_as_of("server_a", utc(2026, 12, 1), "python_version")
    before_anything = store.get_as_of("server_a", utc(2024, 1, 1), "python_version")

    assert [f.value for f in on_oct_1] == ["3.10"]
    assert [f.value for f in on_dec_1] == ["3.12"]
    assert before_anything == []


def test_time_travel_ignores_rejected_facts(store):
    store.add_fact(make_fact("3.12", utc(2026, 11, 20)))
    store.add_fact(Fact(subject="server_a", attribute="python_version", value="2.7",
                        valid_from=utc(2026, 11, 25), status=FactStatus.REJECTED))

    result = store.get_as_of("server_a", utc(2026, 12, 1), "python_version")
    assert [f.value for f in result] == ["3.12"]


def test_impact_follows_dependency_chain(store):
    store.add_dependency("web_app", "server_a", "runs_on")
    store.add_dependency("checkout_page", "web_app", "uses")
    store.add_dependency("billing_service", "payments_db", "uses")

    impacted = store.get_impacted("server_a")
    assert impacted == [
        {"name": "web_app", "hops": 1},
        {"name": "checkout_page", "hops": 2},
    ]

def test_event_log_links_facts(store):
    old = make_fact("3.10", utc(2025, 1, 10))
    new = make_fact("3.12", utc(2026, 11, 20))
    store.add_fact(old)
    store.close_fact(old.fact_id, valid_to=new.valid_from)
    store.add_fact(new)

    store.log_event(DecisionEvent(
        message="Server A has been migrated to Python 3.12.",
        source=SourceType.DEPLOY_LOG,
        decision=Decision.REPLACE,
        reason="Newer value from a more trusted source",
        method="rule",
        new_fact_id=new.fact_id,
        old_fact_ids=[old.fact_id],
    ))

    events = store.get_events()
    assert len(events) == 1
    assert events[0].decision == Decision.REPLACE
    assert events[0].new_fact_id == new.fact_id
    assert events[0].old_fact_ids == [old.fact_id]