from src.ingestion.semantic import explicit_fact
from src.llm import MODEL, client
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ValidationError

from src.schema import SOURCE_TRUST, Fact,SourceType


SYSTEM_PROMPT = """You extract facts about IT systems from a single message.

Return ONLY a JSON object in this exact shape:
{"facts": [{"subject": "...", "attribute": "...", "value": "...", "context": null}]}

Field rules:
- subject: the server, service, database, team or model the fact is about, in snake_case (e.g. "server_a", "payments_db").
- attribute: the property being described, in snake_case (e.g. "python_version", "owner", "db_host").
- value: only the value itself, in lowercase, without filler words (e.g. "3.12", "rahul", "github actions").
- context: the situation where the fact holds (e.g. "production", "staging", "mobile"), or null if it holds in general.

Subject vs context:
- Phrases like "for mobile users", "for UPI transactions", "for file uploads", "in staging" or "in production" describe a SITUATION. Put them in context, never in subject.
- The subject is the system that owns the property, even if the message names it only indirectly.

Naming rules:
- If one of the existing subject names refers to the same thing, reuse it exactly.
- If one of the existing attribute names fits, reuse it exactly.
- Use attribute "runs_on" only when the value is a server, host, machine, VM or cluster that the service runs on (e.g. "moved to server B"). Never use "location" for this; "location" is only for a physical place such as a city or data center.
- Switching from one tool, product or provider to another is NOT "runs_on". Keep the existing attribute for that kind of thing (e.g. "tool", "platform", "provider").
- If a service uses or calls another service or database, use attribute "uses" with that service as the value.
- Use the list of existing subjects with their attributes to find the owner. If the message describes an attribute that an existing subject already has, that subject is usually the owner.

- Preserve the complete noun phrase identifying the resource, including its type.
- Keep qualifiers intrinsic to the value together (edition, zone, transport and port,
  team location, bucket type, schedule and timezone). Do not discard the base value.
- Explicit dependency uses depends_on, hosting uses hosted_on and built with uses tool.
- Reuse a known attribute only for the same property on the same subject.

Other rules:
- Extract the stated value even if the message sounds unsure or wrong. Judging it is not your job.
- One message can contain several facts. Return each one separately.
- If the message has no fact, return {"facts": []}.

Example 1
Message: "In production, web-app uses db-prod-1."
Output: {"facts": [{"subject": "web_app", "attribute": "db_host", "value": "db-prod-1", "context": "production"}]}

Example 2
Message: "For batch jobs, the worker timeout is 2 hours."
Existing subject names: job_worker, search_service
Output: {"facts": [{"subject": "job_worker", "attribute": "timeout", "value": "2 hours", "context": "batch_jobs"}]}

Example 3
Message: "Desktop users of search get 20 results per page."
Existing subject names: job_worker, search_service
Output: {"facts": [{"subject": "search_service", "attribute": "results_per_page", "value": "20", "context": "desktop"}]}

Example 4
Message: "The reporting job now runs on worker-3."
Existing subject names: reporting_job, worker_3
Output: {"facts": [{"subject": "reporting_job", "attribute": "runs_on", "value": "worker_3", "context": null}]}

Example 5
Message: "The marketing site moved from WordPress to Webflow."
Existing subject names: marketing_site
Existing attribute names: platform, runs_on
Output: {"facts": [{"subject": "marketing_site", "attribute": "platform", "value": "webflow", "context": null}]}
"""

class RawFact(BaseModel):
    """Only what the LLM is allowd to tell us"""

    subject: str
    attribute: str
    value: str
    context: Optional[str] = None

class ExtractionOutput(BaseModel):
    facts: list[RawFact]

def extract_facts(
    message: str,
    source: SourceType,
    message_time: datetime,
    known_subjects: Optional[list[str]] = None,
    known_attributes: Optional[list[str]] = None,
    known_facts_by_subject: Optional[dict[str, list[str]]] = None,
    max_retries: int= 2,
) -> list[Fact]:
    """Turn one message into a list of validated Facts."""
    explicit = explicit_fact(message, source, message_time, known_subjects or [], known_facts_by_subject)
    if explicit:
        return [explicit]
    user_prompt = f"Message: {message}"
    if known_subjects:
        user_prompt += f"\nExisting subject names: {', '.join(sorted(set(known_subjects)))}"
    if known_attributes:
        user_prompt += f"\nExisting attribute names: {', '.join(sorted(set(known_attributes)))}"
    if known_facts_by_subject:
        summary = "; ".join(f"{s} ({', '.join(sorted(set(attrs)))})"
        for s, attrs in sorted(known_facts_by_subject.items()))
        user_prompt += f"\nExisting subjects with their attributes: {summary}"

    last_error = None
    for attempt in range(max_retries + 1):
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0,
            max_tokens=1000,
            reasoning_effort="low",
        )
        content = response.choices[0].message.content or ""
        try:
            output = ExtractionOutput.model_validate_json(content)
            break
        except ValidationError as error:
            last_error = error
    else:
        raise RuntimeError(f"Extraction failed after {max_retries + 1} attempts: {last_error}")

    return [
        Fact(
            subject=raw.subject,
            attribute=raw.attribute,
            value=raw.value.lower(),
            context=raw.context,
            valid_from=message_time,
            source=source,
            source_detail=message,
            confidence=SOURCE_TRUST[source],
        )
        for raw in output.facts
    ]