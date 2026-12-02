from datetime import datetime, timezone

from src.ingestion.extractor import extract_facts
from src.schema import SourceType

messages = [
    ("Server A has been migrated to Python 3.12.", SourceType.DEPLOY_LOG),
    ("In production, web-app uses db-prod-1.", SourceType.USER),
    ("Server B runs Ubuntu 24.04 and has 32GB RAM.", SourceType.MONITORING),
    ("Good morning team!", SourceType.USER),
]

for text, source in messages:
    facts = extract_facts(text, source, datetime.now(timezone.utc))
    print(f"\nMessage: {text}")
    if not facts:
        print(" (no facts)")
    for fact in facts:
        print(f" {fact.subject} | {fact.attribute} | {fact.value} |"
              f"context={fact.context} | confidence={fact.confidence}")