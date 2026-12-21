import json
from datetime import datetime
from uuid import uuid4
from typing import Optional

from pydantic import BaseModel, Field, TypeAdapter

from src.ingestion.extractor import extract_facts
from src.ingestion.semantic import recover_qualifiers
from src.ingestion.resolver import resolve_fact, resolve_name
from src.reasoning.engine import decide
from src.reasoning.rules import DecisionResult, norm, refines
from src.retrieval import Answer, answer_question
from src.schema import Decision, DecisionEvent, Fact, FactStatus, SourceType, normalize_key, now_utc
from src.storage.graph_store import GraphStore

DEPENDENCY_ATTRIBUTES = {"runs_on", "hosted_on", "uses", "depends_on"}


class ProcessedFact(BaseModel):
    fact: Fact
    result: DecisionResult
    impacted: list[dict] = Field(default_factory=list)
    event_id: str


class StaleDecision(Exception):
    """A different version committed between planning and locking."""


RESPONSE = TypeAdapter(list[ProcessedFact])


def _version(current):
    # Every accepted mutation creates a fresh immutable fact ID. Compare the
    # whole attribute, since COEXIST and multi-value rules also read siblings.
    return frozenset(f.fact_id for f in current)


def _stored(fact, result):
    if result.decision == Decision.REJECT:
        return fact.model_copy(update={"status": FactStatus.REJECTED})
    if result.decision == Decision.MODIFY and len(result.affected) == 1:
        old = result.affected[0]
        # A partial confirmation must not erase a previously recorded qualifier.
        if old.key == fact.key and refines(norm(fact.value), norm(old.value)):
            fact = fact.model_copy(update={"value": old.value})
    if result.rule == "same_value":
        best = max([fact.confidence] + [f.confidence for f in result.affected])
        return fact.model_copy(update={"confidence": best})
    return fact


class MemoryMesh:
    """Plan without locks, then validate and commit one complete message."""

    def __init__(self, store: Optional[GraphStore] = None):
        self.store = store or GraphStore()

    def process_message(self, message: str, source: SourceType,
                        when: Optional[datetime] = None, *,
                        request_id: Optional[str] = None) -> list[ProcessedFact]:
        """Reuse request_id across deliveries of the same message and timestamp."""
        if request_id is not None and not request_id.strip():
            raise ValueError("request_id cannot be blank")
        key = request_id if request_id is not None else uuid4().hex
        payload = json.dumps([message, source.value, when.isoformat() if when else None])
        if request_id is not None:
            prior = self.store.lookup_request(key, payload)
            if prior is not None:
                return RESPONSE.validate_json(prior)

        when = when or now_utc()
        names = self.store.get_known_names()
        by_subject = self.store.get_facts_by_subject()
        extracted = extract_facts(
            message, source, when, known_subjects=names["subjects"],
            known_attributes=names["attributes"],
            known_facts_by_subject=by_subject,
        )
        facts = []
        for raw in extracted:
            if len(extracted) == 1:
                raw = recover_qualifiers(raw, message)
            subject = resolve_name(raw.subject, names["subjects"])
            fact = resolve_fact(raw, names["subjects"], by_subject.get(subject, []), names["contexts"])
            if fact.attribute in DEPENDENCY_ATTRIBUTES:
                target = resolve_name(normalize_key(fact.value), names["subjects"])
                fact = fact.model_copy(update={"value": target})
            facts.append(fact)

        for _ in range(10):
            versions, plan = self._plan(facts)
            try:
                response = self.store.atomic(lambda tx: self._commit(
                    tx, versions, plan, key, payload, message, source, when))
                return RESPONSE.validate_json(response)
            except StaleDecision:
                # The transaction has rolled back. Re-run rules/judge outside locks.
                continue
        raise RuntimeError("Concurrent changes prevented commit after 10 attempts")

    def _plan(self, facts):
        versions, working, plan = {}, {}, []
        for fact in facts:
            key = fact.subject, fact.attribute
            if key not in working:
                working[key] = self.store.get_current(*key)
                versions[key] = _version(working[key])
            result = decide(fact, working[key])
            stored = _stored(fact, result)
            plan.append((stored, result))
            if result.decision != Decision.REJECT:
                removed = {f.fact_id for f in result.affected}
                working[key] = [f for f in working[key] if f.fact_id not in removed] + [stored]
        return versions, plan

    @staticmethod
    def _commit(tx, versions, plan, key, payload, message, source, when):
        prior = tx.claim_request(key, payload)
        if prior is not None:
            return prior
        for subject in sorted({subject for subject, _ in versions}):
            tx.lock_subject(subject)
        for identity, version in versions.items():
            if _version(tx.get_current(*identity)) != version:
                raise StaleDecision()

        processed = []
        for fact, result in plan:
            change = result.decision in (Decision.REPLACE, Decision.MODIFY)
            dependency = fact.attribute in DEPENDENCY_ATTRIBUTES
            if change:
                for old in result.affected:
                    tx.close_fact(old.fact_id, valid_to=fact.valid_from)
                    if dependency:
                        tx.remove_dependency(fact.subject, old.value)
            tx.add_fact(fact)
            if dependency and result.decision != Decision.REJECT:
                tx.add_dependency(fact.subject, fact.value, fact.attribute)
            impacted = tx.get_impacted(fact.subject) if change else []
            event = DecisionEvent(
                time=when, message=message, source=source,
                decision=result.decision, reason=result.reason, method=result.method,
                new_fact_id=fact.fact_id, old_fact_ids=[f.fact_id for f in result.affected],
            )
            tx.log_event(event)
            processed.append(ProcessedFact(fact=fact, result=result,
                                           impacted=impacted, event_id=event.event_id))
        response = RESPONSE.dump_json(processed).decode()
        tx.save_request(key, payload, response)
        return response

    def ask(self, question: str) -> Answer:
        """Answer a question from memory: current facts, a past moment, or the full history."""
        return answer_question(self.store, question)
