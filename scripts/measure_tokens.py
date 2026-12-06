"""Measure real token usage and latency for three typical scenarios.

Scenario 1 and 2 do not write to the database. Scenario 3 only reads the demo memory,
so run `python -m scripts.seed_demo` first.
"""
import time
from datetime import datetime, timezone

from src.ingestion.extractor import extract_facts
from src.llm import client
from src.reasoning.engine import decide
from src.retrieval import answer_question
from src.schema import SOURCE_TRUST, Fact, SourceType
from src.storage.graph_store import GraphStore

calls = []
_create = client.chat.completions.create


def counting_create(*args, **kwargs):
    response = _create(*args, **kwargs)
    usage = response.usage
    calls.append((usage.prompt_tokens, usage.completion_tokens))
    return response


client.chat.completions.create = counting_create


def run(name, fn):
    calls.clear()
    start = time.perf_counter()
    result = fn()
    seconds = time.perf_counter() - start
    prompt = sum(c[0] for c in calls)
    completion = sum(c[1] for c in calls)
    print(f"\n{name}\n  result: {result}\n  LLM calls: {len(calls)} | input tokens: {prompt} | "
          f"output tokens: {completion} | total: {prompt + completion} | time: {seconds:.2f} s")


NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
OLD = datetime(2025, 9, 1, tzinfo=timezone.utc)


def old_fact(subject, attribute, value, source):
    return Fact(subject=subject, attribute=attribute, value=value, valid_from=OLD,
                source=source, confidence=SOURCE_TRUST[source])


def scenario(message, source, existing):
    facts = extract_facts(message, source, NOW,
                          known_subjects=[f.subject for f in existing],
                          known_attributes=[f.attribute for f in existing])
    if not facts:
        return "nothing extracted"
    fact = facts[0]
    same = [f for f in existing if f.subject == fact.subject and f.attribute == fact.attribute]
    result = decide(fact, same)
    return f"{fact.subject} | {fact.attribute} = {fact.value} -> {result.decision.value} ({result.method})"


run("Scenario 1: conflict decided by rules (web-app moved to server B)",
    lambda: scenario("web-app has been moved to server B.", SourceType.DEPLOY_LOG,
                     [old_fact("web_app", "runs_on", "server_a", SourceType.DEPLOY_LOG)]))

run("Scenario 2: implausible value, decided by the LLM judge (port 0)",
    lambda: scenario("The API gateway now listens on port 0.", SourceType.DEPLOY_LOG,
                     [old_fact("api_gateway", "port", "443", SourceType.DEPLOY_LOG)]))

store = GraphStore()
run("Scenario 3: question answered from memory (read only)",
    lambda: answer_question(store, "Which server does the web app run on?").text)
store.close()
