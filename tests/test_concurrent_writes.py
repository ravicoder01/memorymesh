"""Force both workers to decide from the same snapshot before either writes."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from threading import Barrier, RLock

import pytest

import src.pipeline as pipeline
from src.schema import Fact, FactStatus, SourceType
from src.storage.graph_store import GraphStore


def day(n):
    return datetime(2026, 1, n, tzinfo=timezone.utc)


def fact(value, n, attribute="owner", context=None):
    return Fact(subject="api", attribute=attribute, value=value, context=context,
                valid_from=day(n), source=SourceType.USER, confidence=.75)


class SimulatedStore:
    """Transactional state double. Real Cypher is exercised by the store fixture."""
    def __init__(self):
        self.lock = RLock()
        self.state = dict(facts={}, events=[], requests={}, edges=set())

    def get_known_names(self):
        return dict(subjects=[], attributes=[], contexts=[])

    def get_facts_by_subject(self):
        return {}

    def get_current(self, subject, attribute=None):
        with self.lock:
            return [f for f in self.state["facts"].values() if f.subject == subject
                    and (not attribute or f.attribute == attribute) and f.status == FactStatus.CURRENT]

    def add_fact(self, f):
        self.state["facts"][f.fact_id] = f

    def close_fact(self, fact_id, valid_to):
        facts = self.state["facts"]
        facts[fact_id] = facts[fact_id].model_copy(update=dict(
            status=FactStatus.HISTORICAL, valid_to=valid_to))

    def log_event(self, event):
        self.state["events"].append(event)

    def get_events(self):
        return self.state["events"]

    def get_impacted(self, target):
        return [dict(name=s, hops=1) for s, t in self.state["edges"] if t == target]

    def add_dependency(self, source, target, relation):
        self.state["edges"].add((source, target))

    def remove_dependency(self, source, target):
        self.state["edges"].discard((source, target))

    def lookup_request(self, key, payload):
        with self.lock:
            entry = self.state["requests"].get(key)
            if entry and entry[0] != payload:
                raise ValueError("request_id conflict")
            return entry[1] if entry else None

    def atomic(self, callback):
        with self.lock:
            backup = deepcopy(self.state)
            try:
                return callback(self)
            except Exception:
                self.state = backup
                raise

    def claim_request(self, key, payload):
        return self.lookup_request(key, payload)

    def save_request(self, key, payload, response):
        self.state["requests"][key] = payload, response

    def lock_subject(self, subject):
        pass  # atomic() already serializes the simulation.


@pytest.fixture(params=["simulated", "neo4j"])
def backend(request):
    if request.param == "simulated":
        return SimulatedStore()
    return request.getfixturevalue("store")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(pipeline, "extract_facts", lambda msg, src, when, **kw:
                        [fact(msg, when.day)])


def race(store, monkeypatch, duplicate=False):
    barrier = Barrier(2)
    original = pipeline.decide
    calls = []

    def synchronized(new, old):
        result = original(new, old)
        calls.append(result.decision)
        if len(calls) <= 2:
            barrier.wait(timeout=10)
        return result

    monkeypatch.setattr(pipeline, "decide", synchronized)

    def worker(n):
        mesh = pipeline.MemoryMesh(store)
        if duplicate:
            return mesh.process_message("bob", SourceType.USER, day(2), request_id="same")
        return mesh.process_message({2: "bob", 3: "carol"}[n], SourceType.USER, day(n))

    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(worker, (2, 3)))
    return calls, responses


@pytest.mark.parametrize("seed", [False, True], ids=["insert", "replace"])
def test_two_writers(backend, monkeypatch, seed):
    if seed:
        backend.add_fact(fact("alice", 1))
    calls, responses = race(backend, monkeypatch)
    assert [f.value for f in backend.get_current("api")] == ["carol"]
    assert len(calls) == 3
    assert len(backend.get_events()) == 2
    assert {r[0].event_id for r in responses} == {e.event_id for e in backend.get_events()}


def test_concurrent_delivery_and_replay(backend, monkeypatch):
    _, responses = race(backend, monkeypatch, duplicate=True)
    assert responses[0] == responses[1]
    assert len(backend.get_events()) == len(backend.get_current("api")) == 1
    monkeypatch.setattr(pipeline, "extract_facts", lambda *a, **kw: pytest.fail("re-extracted"))
    mesh = pipeline.MemoryMesh(backend)
    assert mesh.process_message("bob", SourceType.USER, day(2), request_id="same") == responses[0]
    with pytest.raises(ValueError, match="request_id"):
        mesh.process_message("carol", SourceType.USER, day(2), request_id="same")


@pytest.mark.parametrize("failure", [
    "close_fact", "remove_dependency", "add_fact", "add_dependency", "log_event", "save_request",
])
def test_rollback_then_retry(backend, monkeypatch, failure):
    old = fact("host_a", 1, "runs_on")
    backend.add_fact(old)
    backend.add_dependency("api", "host_a", "runs_on")
    mesh = pipeline.MemoryMesh(backend)
    monkeypatch.setattr(pipeline, "extract_facts", lambda *a, **kw:
                        [fact("host_b", 2, "runs_on"), fact("bob", 2)])
    original = getattr(type(backend), failure)

    def fail_after_write(self, *args, **kwargs):
        original(self, *args, **kwargs)
        raise RuntimeError("injected failure")

    with monkeypatch.context() as patch:
        patch.setattr(type(backend), failure, fail_after_write)
        with pytest.raises(RuntimeError, match="injected"):
            mesh.process_message("move", SourceType.USER, day(2), request_id="move")
    assert backend.get_current("api") == [old]
    assert backend.get_impacted("host_a") == [dict(name="api", hops=1)]
    assert not backend.get_impacted("host_b")
    assert not backend.get_events()
    if isinstance(backend, GraphStore):
        assert backend.get_history("api", "runs_on") == [old]
        assert not backend._run("MATCH (r:MemoryRequest) RETURN r")
    else:
        assert not backend.state["requests"]
    result = mesh.process_message("move", SourceType.USER, day(2), request_id="move")
    assert len(result) == len(backend.get_events()) == 2
    assert not backend.get_impacted("host_a")
    assert backend.get_impacted("host_b") == [dict(name="api", hops=1)]
    events = {e.event_id: e for e in backend.get_events()}
    assert events[result[0].event_id].old_fact_ids == [old.fact_id]
    assert events[result[0].event_id].new_fact_id == result[0].fact.fact_id


def test_same_message_contexts_and_multi_values(backend, monkeypatch):
    facts = [fact("alice", 1), fact("bob", 2), fact("alice", 2, context="mobile")]
    for attr in ("uses", "depends_on"):
        facts.extend([fact("db_a", 1, attr), fact("db_b", 1, attr), fact("db_a", 2, attr)])
    monkeypatch.setattr(pipeline, "extract_facts", lambda *a, **kw: facts)
    response = pipeline.MemoryMesh(backend).process_message("batch", SourceType.USER, day(2))
    assert [r.result.decision.value for r in response] == [
        "add", "replace", "coexist", "add", "add", "modify", "add", "add", "modify"]
    assert sorted(f.value for f in backend.get_current("api", "owner")) == ["alice", "bob"]
    for attr in ("uses", "depends_on"):
        assert sorted(f.value for f in backend.get_current("api", attr)) == ["db_a", "db_b"]


def test_judge_outside_transaction(monkeypatch):
    from src.reasoning import engine
    store = SimulatedStore()
    store.add_fact(fact("alice", 1).model_copy(update={"confidence": .9}))
    calls = []

    def judge(new, existing, warning):
        assert not store.lock._is_owned()
        calls.append(new)
        return pipeline.DecisionResult(decision=pipeline.Decision.REJECT, method="llm_judge",
                                       affected=existing, reason="offline")

    monkeypatch.setattr(engine, "judge", judge)
    pipeline.MemoryMesh(store).process_message("bob", SourceType.USER, day(2))
    assert len(calls) == 1
    assert [f.value for f in store.get_current("api")] == ["alice"]


def test_partial_audit_links_rollback(store, monkeypatch):
    original = GraphStore._run

    def fail_link(self, query, **params):
        if "[:CREATED]" in query:
            raise RuntimeError("injected link failure")
        return original(self, query, **params)

    monkeypatch.setattr(GraphStore, "_run", fail_link)
    with pytest.raises(RuntimeError, match="injected link"):
        pipeline.MemoryMesh(store).process_message("bob", SourceType.USER, day(2))
    assert not store._run("MATCH (n) RETURN n")


def test_stale_retry_limit_rolls_back(monkeypatch):
    store = SimulatedStore()

    def change_version(subject):
        store.add_fact(fact("conflict", 1))

    monkeypatch.setattr(store, "lock_subject", change_version)
    with pytest.raises(RuntimeError, match="10 attempts"):
        pipeline.MemoryMesh(store).process_message("bob", SourceType.USER, day(2))
    assert not any(store.state.values())


def test_concurrent_multivalue_adds(backend, monkeypatch):
    monkeypatch.setattr(pipeline, "extract_facts", lambda msg, src, when, **kw:
                        [fact(msg, when.day, "uses")])
    calls, _ = race(backend, monkeypatch)
    assert len(calls) == 3
    assert sorted(f.value for f in backend.get_current("api", "uses")) == ["bob", "carol"]
    for target in ("bob", "carol"):
        assert backend.get_impacted(target) == [dict(name="api", hops=1)]
