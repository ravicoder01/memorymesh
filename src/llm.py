import os
from typing import Optional, TypeVar

from dotenv import load_dotenv
from groq import Groq
from pydantic import BaseModel, ValidationError

load_dotenv()

client = Groq()
MODEL = os.getenv("GROQ_MODEL")

T = TypeVar("T", bound=BaseModel)


def chat_json(system: str, user: str, output_model: type[T], effort: str = "low",
              max_tokens: int = 800, retries: int = 2) -> Optional[T]:
    """Ask the LLM for JSON and validate it with a Pydantic model. Returns None if it keeps failing."""
    for _ in range(retries + 1):
        try:
            response = client.chat.completions.create(
                model=MODEL,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user}],
                response_format={"type": "json_object"},
                temperature=0,
                max_tokens=max_tokens,
                reasoning_effort=effort,
            )
            return output_model.model_validate_json(response.choices[0].message.content or "")
        except (ValidationError, Exception):
            continue
    return None
