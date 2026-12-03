import os
from datetime import datetime
from typing import Optional

from dotenv import load_dotenv
from groq import Groq
from pydantic import BaseModel, ValidationError

from src.schema import SOURCE_TRUST, Fact,SourceType

load_dotenv()

client = Groq()
MODEL = os.getenv("GROQ_MODEL")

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
    max_retries: int= 2,
) -> list[Fact]:
    """Turn one message into a list of validated Facts."""
    user_prompt = f"Message: {message}"
    if known_subjects:
        user_prompt += f"\nExisting subject names: {', '.join(sorted(set(known_subjects)))}"
    if known_attributes:
        user_prompt += f"\nExisting attribute names: {', '.join(sorted(set(known_attributes)))}"
        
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