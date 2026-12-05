from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from src.ingestion.extractor import extract_facts
from src.ingestion.resolver import resolve_fact, resolve_name
from src.reasoning.engine import decide
from src.reasoning.rules import DecisionResult
from src.retrieval import Answer, answer_question
from src.schema import Decision, DecisionEvent, Fact, FactStatus, SourceType, normalize_key, now_utc
from src.storage.graph_store import GraphStore

DEPENDENCY_ATTRIBUTES = {"runs_on", "hosted_on", "uses", "depends_on"}


class ProcessedFact(BaseModel):
    fact: Fact
    result: DecisionResult
    impacted: list[dict] = Field(default_factory=list)
    event_id: str


class MemoryMesh:
    """Message in -> extract -> resolve -> decide -> update graph -> log -> impact alerts."""

    def __init__(self, store: Optional[GraphStore] = None):
        self.store = store or GraphStore()

    def process_message(self, message: str, source: SourceType,
                        when: Optional[datetime] = None) -> list[ProcessedFact]:
        when = when or now_utc()
        names = self.store.get_known_names()

        facts = extract_facts(message, source, when,
                    known_subjects=names["subjects"],
                    known_attributes=names["attributes"],
                    known_facts_by_subject=self.store.get_facts_by_subject())
        processed = []
        for fact in facts:
            fact = resolve_fact(fact, names["subjects"], names["attributes"], names["contexts"])
            if fact.attribute in DEPENDENCY_ATTRIBUTES:
                target = resolve_name(normalize_key(fact.value), names["subjects"])
                fact = fact.model_copy(update={"value": target})

            existing = self.store.get_current(fact.subject, fact.attribute)
            result = decide(fact, existing)
            stored = self._apply(fact, result)

            impacted = []
            if result.decision in (Decision.REPLACE, Decision.MODIFY):
                impacted = self.store.get_impacted(fact.subject)

            event = DecisionEvent(
                time=when, message=message, source=source,
                decision=result.decision, reason=result.reason, method=result.method,
                new_fact_id=stored.fact_id,
                old_fact_ids=[f.fact_id for f in result.affected],
            )
            self.store.log_event(event)
            processed.append(ProcessedFact(fact=stored, result=result,
                                           impacted=impacted, event_id=event.event_id))
        return processed

    def ask(self, question: str) -> Answer:
        """Answer a question from memory: current facts, a past moment, or the full history."""
        return answer_question(self.store, question)

    def _apply(self, fact: Fact, result: DecisionResult) -> Fact:
        """Turn a decision into graph changes. Returns the fact as it was stored."""
        if result.decision == Decision.REJECT:
            # Keep rejected info for provenance, but it never becomes current
            fact = fact.model_copy(update={"status": FactStatus.REJECTED})
            self.store.add_fact(fact)
            return fact

        if result.decision in (Decision.REPLACE, Decision.MODIFY):
            for old in result.affected:
                self.store.close_fact(old.fact_id, valid_to=fact.valid_from)
                if fact.attribute in DEPENDENCY_ATTRIBUTES:
                    self.store.remove_dependency(fact.subject, old.value)
            if result.rule == "same_value":
                best = max([fact.confidence] + [f.confidence for f in result.affected])
                fact = fact.model_copy(update={"confidence": best})

        # ADD, COEXIST, REPLACE and MODIFY all store the new fact as current
        self.store.add_fact(fact)
        if fact.attribute in DEPENDENCY_ATTRIBUTES:
            self.store.add_dependency(fact.subject, fact.value, fact.attribute)
        return fact