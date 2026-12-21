from unittest.mock import MagicMock, patch

import pytest

from src.storage.graph_store import GraphDatabase, GraphStore


def test_normal_store_cannot_reset():
    with patch.object(GraphDatabase, "driver") as driver:
        store = GraphStore()
        with pytest.raises(PermissionError):
            store.reset_graph()
        driver.return_value.execute_query.assert_not_called()


@pytest.mark.parametrize("sandbox", ["test", "demo"])
def test_sandbox_fails_closed(monkeypatch, sandbox):
    prefix = f"MEMORYMESH_{sandbox.upper()}"
    local = "bolt://127.0.0.1:17687"
    monkeypatch.setenv("NEO4J_URI", local)
    with patch.object(GraphDatabase, "driver") as driver:
        for uri, enabled in [(local, "yes"), ("neo4j+s://remote", "yes"),
                             ("bolt://127.0.0.1:17688", "no")]:
            monkeypatch.setenv(prefix + "_URI", uri)
            monkeypatch.setenv(prefix + "_DISPOSABLE", enabled)
            with pytest.raises(PermissionError):
                GraphStore(sandbox=sandbox)
        driver.assert_not_called()
        monkeypatch.setenv(prefix + "_DISPOSABLE", "yes")
        query = driver.return_value.execute_query
        query.return_value = ([{"foreign": True}], None, None)
        with pytest.raises(PermissionError):
            GraphStore(sandbox=sandbox)
        assert query.call_count == 1
        assert "DELETE" not in query.call_args.args[0]


def test_transaction_queries_share_bound_session():
    with patch.object(GraphDatabase, "driver") as factory:
        store = GraphStore()
        store._ready = True
        session = factory.return_value.session.return_value.__enter__.return_value
        tx = MagicMock()
        session.execute_write.side_effect = lambda work: work(tx)

        def work(bound):
            bound.lock_subject("api")
            bound.get_current("api")
            bound.add_dependency("api", "db")
            raise RuntimeError("abort")

        with pytest.raises(RuntimeError, match="abort"):
            store.atomic(work)
        assert tx.run.call_count == 3
        factory.return_value.execute_query.assert_not_called()
        assert store._tx is None


def test_reset_rechecks_ownership(monkeypatch):
    monkeypatch.setenv("MEMORYMESH_TEST_URI", "bolt://127.0.0.1:17688")
    monkeypatch.setenv("NEO4J_URI", "bolt://127.0.0.1:7687")
    monkeypatch.setenv("MEMORYMESH_TEST_DISPOSABLE", "yes")
    with patch.object(GraphDatabase, "driver") as driver:
        query = driver.return_value.execute_query
        query.return_value = ([], None, None)
        store = GraphStore(sandbox="test")
        store.reset_graph()
        statement, params = query.call_args.args
        assert "mm_scope: $scope" in statement and params["scope"]
        query.return_value = ([{"foreign": True}], None, None)
        with pytest.raises(PermissionError):
            store.reset_graph()
        assert "DELETE" not in query.call_args.args[0]
