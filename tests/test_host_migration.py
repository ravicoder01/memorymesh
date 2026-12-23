"""Host changes must replace the original entity's dependency."""
import pytest

from scripts.seed_demo import load_demo
from src.ingestion.semantic import explicit_fact
from src.pipeline import MemoryMesh
from src.retrieval import QueryPlan
from src.schema import Decision, FactStatus, SourceType
from tests.test_concurrent_writes import SimulatedStore, day


@pytest.mark.parametrize("message,subject", [
    ("web-app has been moved to server B.", "web_app"),
    ("The billing service had been moved to server B.", "billing_service"),
    ("API workers have been moved to server B.", "api_workers"),
    ("Queue was moved to server B.", "queue"),
    ("Workers were moved to server B.", "workers"),
    ("Search has moved to server B.", "search"),
    ("Cache has just been moved to server B.", "cache"),
    ("Reports have been successfully moved to server B.", "reports"),
    ("Analytics moved to server B.", "analytics"),
    ("Has Been Archive runs on server B.", "has_been_archive"),
    ("Has-been was moved to server B.", "has_been"),
    ("Billing_has_been moved to server B.", "billing_has_been"),
    ("The North Region Orders API has been moved to server B.", "north_region_orders_api"),
])
def test_host_change_subject(message, subject):
    f = explicit_fact(message, SourceType.DEPLOY_LOG, day(2), [])
    assert f.key == (subject, "runs_on", None)
    assert f.value == "server b"


def test_scoped_move_and_known_name():
    f = explicit_fact("In staging, Worker Pool has now been moved to node-7.",
                      SourceType.USER, day(2), ["worker_pool"])
    assert f.key == ("worker_pool", "runs_on", "staging")
    assert f.value == "node-7"
    # A known name may itself end with a word used as an auxiliary.
    f = explicit_fact("Project Has moved to host 4.", SourceType.USER, day(2), ["project_has"])
    assert f.subject == "project_has"
    # A previous bad extraction must not steal the migration from the base entity.
    f = explicit_fact("Worker pool has been moved to VM 3.", SourceType.USER,
                      day(2), ["worker_pool", "worker_pool_has_been"])
    assert f.subject == "worker_pool"


@pytest.mark.parametrize("verb", ["has not been", "is being", "will be", "should be"])
def test_non_completed_move_abstains(verb):
    assert explicit_fact(f"API {verb} moved to host 4.", SourceType.USER, day(2), ["api"]) is None


class DemoStore(SimulatedStore):
    """Supply seed and history reads for the offline pipeline test."""
    def setup(self):
        pass

    def reset_graph(self):
        self.state = SimulatedStore().state

    def get_known_names(self):
        return dict(subjects=list(self.get_facts_by_subject()), attributes=[], contexts=[])

    def get_facts_by_subject(self):
        result = {}
        for f in self.state["facts"].values():
            if f.status == FactStatus.CURRENT:
                result.setdefault(f.subject, []).append(f.attribute)
        return result

    def get_history(self, subject, attribute):
        return [f for f in self.state["facts"].values()
                if (f.subject, f.attribute) == (subject, attribute)]


@pytest.mark.parametrize("backend", ["offline", "neo4j"])
def test_migration_updates_graph_history_and_ask(backend, request, monkeypatch):
    store = DemoStore() if backend == "offline" else request.getfixturevalue("store")
    load_demo(store)
    mesh = MemoryMesh(store)
    before = set(store.get_known_names()["subjects"])
    result, = mesh.process_message("web-app has been moved to server B.",
                                   SourceType.DEPLOY_LOG, day(2))
    assert result.result.decision == Decision.REPLACE
    assert set(store.get_known_names()["subjects"]) == before
    assert result.fact.key == ("web_app", "runs_on", None)
    assert [f.value for f in store.get_current("web_app", "runs_on")] == ["server_b"]
    old, new = store.get_history("web_app", "runs_on")
    assert (old.value, old.status, old.valid_to) == ("server_a", FactStatus.HISTORICAL, day(2))
    assert new.valid_from == old.valid_to and new.fact_id == result.fact.fact_id
    event, = store.get_events()
    assert event.old_fact_ids == [old.fact_id] and event.new_fact_id == new.fact_id
    direct = {"name": "web_app", "hops": 1}
    assert direct not in store.get_impacted("server_a")
    assert direct in store.get_impacted("server_b")
    assert {"name": "checkout_page", "hops": 1} in result.impacted
    if backend == "neo4j":
        assert store.get_as_of("web_app", day(1), "runs_on") == [old]
        assert store.get_as_of("web_app", day(2), "runs_on") == [new]

    # Supply only query plans. Exercise real retrieval and the no-model answer fallback.
    def offline_chat(system, question, model):
        if model is QueryPlan:
            return QueryPlan(subject="web-app", attribute="runs_on", history="history" in question)
        return None

    monkeypatch.setattr("src.retrieval.chat_json", offline_chat)
    current = mesh.ask("Which server does web-app run on?")
    assert current.facts == [new]
    assert "server_b" in current.text and "server_a" not in current.text
    history = mesh.ask("Show web-app host history")
    assert history.facts == [old, new]
    assert "server_a" in history.text and "server_b" in history.text
