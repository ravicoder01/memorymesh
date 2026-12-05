"""Context-aware retrieval: answer questions from memory, with sources and time."""

from datetime import datetime, time, timezone
from typing import Optional

from pydantic import BaseModel, Field

from src.ingestion.resolver import resolve_name
from src.llm import chat_json
from src.schema import Fact, FactStatus, normalize_key, now_utc
from src.storage.graph_store import GraphStore

PLAN_PROMPT = """You turn a question about IT systems into a lookup in a memory graph.

Return ONLY JSON in this shape:
{"subject": "...", "attribute": "..." or null, "context": "..." or null, "as_of": "YYYY-MM-DD" or null, "history": true or false}

Rules:
- subject: the system the question is about. Reuse an existing subject name exactly when one fits. Use null if the question is not about any system in memory.
- attribute: the property asked about. Reuse an existing attribute name of that subject when one fits. Use null if the question asks about the subject in general.
- context: the situation asked about (e.g. "mobile", "production") if the question names one, else null. Reuse an existing context name when one fits.
- as_of: if the question asks about a past moment ("in October 2026", "on 1 March 2025"), give that date. Use the last day of the month if only a month is given. Otherwise null.
- history: true if the question asks how something changed over time or for its history, else false.
"""

ANSWER_PROMPT = """You answer questions using ONLY the memory facts given below.

Rules:
- Use only the listed facts. Never add outside knowledge.
- Cite the facts you use with their ids, like [1] or [2].
- If facts differ by context, mention each context.
- If facts are historical or rejected, say so and give their dates.
- If there are no facts, say the memory has no information about this.
- Answer in 1 to 3 short sentences.

Return ONLY JSON: {"answer": "..."}
"""


class QueryPlan(BaseModel):
    subject: Optional[str] = None
    attribute: Optional[str] = None
    context: Optional[str] = None
    as_of: Optional[str] = None
    history: bool = False


class AnswerText(BaseModel):
    answer: str


class Answer(BaseModel):
    question: str
    plan: QueryPlan
    mode: str = Field(..., description="'current', 'as_of' or 'history'")
    when: Optional[datetime] = None
    facts: list[Fact]
    text: str


def _end_of_day(day: str) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(day).date()
    except ValueError:
        return None
    return datetime.combine(d, time(23, 59, 59), tzinfo=timezone.utc)


def _filter_context(facts: list[Fact], context: Optional[str]) -> list[Fact]:
    """Prefer facts for the asked context; fall back to general facts, then to everything."""
    if not context:
        return facts
    exact = [f for f in facts if f.context == context]
    general = [f for f in facts if f.context is None]
    return exact or general or facts


def _describe(i: int, fact: Fact) -> str:
    context = f" [context: {fact.context}]" if fact.context else ""
    if fact.status == FactStatus.CURRENT:
        period = f"current since {fact.valid_from.date()}"
    elif fact.status == FactStatus.HISTORICAL:
        period = f"historical, valid {fact.valid_from.date()} to {fact.valid_to.date()}"
    else:
        period = f"REJECTED, reported on {fact.valid_from.date()}"
    return (f"[{i}] {fact.subject} | {fact.attribute} = {fact.value}{context} "
            f"({period}; source {fact.source.value}, trust {fact.confidence})")


def answer_question(store: GraphStore, question: str) -> Answer:
    names = store.get_known_names()
    schema = store.get_facts_by_subject()
    summary = "; ".join(f"{s} ({', '.join(sorted(a))})" for s, a in sorted(schema.items()))
    user = (f"Today: {now_utc().date()}\nQuestion: {question}\n"
            f"Existing subjects with their attributes: {summary}\n"
            f"Existing contexts: {', '.join(sorted(c for c in names['contexts'] if c))}")

    plan = chat_json(PLAN_PROMPT, user, QueryPlan) or QueryPlan()

    # Clean the plan with the same resolver used for writing, so reads and writes agree
    subject = resolve_name(normalize_key(plan.subject), names["subjects"]) if plan.subject else None
    attribute = resolve_name(normalize_key(plan.attribute), names["attributes"]) if plan.attribute else None
    context = resolve_name(normalize_key(plan.context), names["contexts"]) if plan.context else None
    plan = plan.model_copy(update={"subject": subject, "attribute": attribute, "context": context})

    when = _end_of_day(plan.as_of) if plan.as_of else None
    if not subject:
        facts, mode = [], "current"
    elif plan.history and attribute:
        facts, mode = store.get_history(subject, attribute), "history"
    elif when:
        facts, mode = store.get_as_of(subject, when, attribute), "as_of"
    else:
        facts, mode = store.get_current(subject, attribute), "current"

    if mode != "history":
        facts = _filter_context(facts, context)

    if not facts:
        return Answer(question=question, plan=plan, mode=mode, when=when, facts=[],
                      text="My memory has no information about this.")

    fact_lines = "\n".join(_describe(i + 1, f) for i, f in enumerate(facts))
    reply = chat_json(ANSWER_PROMPT, f"Question: {question}\n\nFacts:\n{fact_lines}", AnswerText)
    text = reply.answer if reply else "Here is what memory holds:\n" + fact_lines
    return Answer(question=question, plan=plan, mode=mode, when=when, facts=facts, text=text)
