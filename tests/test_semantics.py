import json
import pytest
from evaluation.e2e_eval import DATASETS, strict_state
from src.pipeline import MemoryMesh, _stored
from src.ingestion.resolver import resolve_fact
from src.reasoning.engine import decide
from src.reasoning.rules import DecisionResult
from src.schema import ConflictCase, Decision
from tests.test_concurrent_writes import SimulatedStore, fact


def failures():
    for name in ("test", "stress", "fresh"):
        for row in json.loads(DATASETS[name].read_text()):
            if row["case_id"] in {
                "modify_t06", "modify_s02", "modify_s05", "modify_s07", "add_s03",
                "add_s08", "reject_fh10", "add_f04", "add_f05", "add_f06", "add_f07",
            }:
                yield ConflictCase(**row)


@pytest.mark.parametrize("case", list(failures()), ids=lambda c: c.case_id)
def test_regression(case, monkeypatch):
    store = SimulatedStore()
    for f in case.existing_facts:
        store.add_fact(f)
    monkeypatch.setattr(store, "get_known_names", lambda: {
        "subjects": [f.subject for f in case.existing_facts],
        "attributes": [f.attribute for f in case.existing_facts],
        "contexts": [],
    })
    monkeypatch.setattr(store, "get_facts_by_subject", lambda: {
        f.subject: [f.attribute] for f in case.existing_facts
    })
    result, = MemoryMesh(store).process_message(case.new_message, case.new_message_source,
                                               case.new_message_time)
    assert result.result.decision == case.expected_decision
    assert result.fact.key == case.expected_fact.key
    assert strict_state(case, [f for f in store.state["facts"].values() if f.status == "current"])


@pytest.mark.parametrize("old,new", [("60 seconds", "1 min"), ("1 TB", "1000 GB"),
                                     ("4 KiB", "4096 bytes")])
def test_units(old, new):
    assert decide(fact(new, 2, "size"), [fact(old, 1, "size")]).decision == Decision.MODIFY


def test_server_upgrade():
    assert decide(fact("2TB", 2, "memory"), [fact("8GB", 1, "memory")]).decision == Decision.REPLACE


def test_alias():
    f = fact("12gb", 2, "ram", "prod")
    assert resolve_fact(f, [], ["memory"], ["production"]).key == ("api", "memory", "production")


def test_partial_modify():
    old = fact("Ubuntu LTS", 1, "os")
    result = DecisionResult(decision=Decision.MODIFY, reason="confirmation", affected=[old])
    assert _stored(fact("Ubuntu", 2, "os"), result).value == old.value


def test_state_detects_wrong_value_context_and_extra():
    case = next(failures())
    f = case.expected_fact
    assert not strict_state(case, [f.model_copy(update={"value": "wrong"})])
    assert not strict_state(case, [f.model_copy(update={"context": "other"})])
    assert not strict_state(case, [f, f])


def test_context_and_qualifiers():
    from src.ingestion.semantic import explicit_fact
    from src.schema import SourceType, now_utc
    f = explicit_fact("In QA, Orion uses TLS on TCP port 9443.", SourceType.USER, now_utc(), [])
    assert f.key == ("orion", "protocol", "qa")
    assert f.value == "tls on tcp port 9443"
    assert explicit_fact("Orion is not hosted on Pluto.", SourceType.USER, now_utc(), []) is None


def test_distinct_units_and_entities():
    from src.ingestion.resolver import resolve_name
    from src.quantities import quantity
    assert quantity("1 GB") != quantity("1 GiB")
    assert quantity("1 GB encrypted") is None
    assert resolve_name("ledger_database", ["ledger_db"]) == "ledger_db"
    assert resolve_name("ledger_db_backups", ["ledger_db"]) == "ledger_db_backups"


def test_subject_modifiers_and_known_property():
    from src.ingestion.semantic import explicit_fact
    from src.schema import SourceType, now_utc
    args = SourceType.USER, now_utc(), ["portal"], {"portal": ["framework"]}
    assert explicit_fact("Portal is built with Vue 3.", *args).attribute == "framework"
    assert explicit_fact("Ava owns the portal now.", *args).subject == "portal"
    assert explicit_fact("Someone said Portal runs on server B.", *args) is None
    assert explicit_fact("The new mail service runs on host 6.", *args).subject == "mail_service"


def test_scope_and_rate_are_grounded():
    from src.ingestion.semantic import recover_qualifiers
    raw = fact("300", 2, "rate_limit")
    result = recover_qualifiers(raw, "Internal partners are limited to 300 requests per hour.")
    assert (result.context, result.value) == ("internal_partners", "300 requests per hour")
    assert recover_qualifiers(raw, "Allow 400 requests per hour.").value == "300"
    assert recover_qualifiers(raw, "In the Android app, allow 300.").context == "android"
    assert recover_qualifiers(raw, "In the Android app, allow 300 but block others.") == raw
