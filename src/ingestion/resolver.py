from difflib import SequenceMatcher
from typing import Optional

from src.schema import Fact


def tokens(name: str) -> set[str]:
    """'team_platform' -> {'team', 'platform'}"""
    return {part for part in name.split("_") if part}

def identifiers(name: str) -> set[str]:
    """Tokens that specify a specific instance: singke letters or numbers ('a', 'b', '2'.)"""
    return { t for t in tokens(name) if len(t)==1 or t.isdigit()}

def resolve_name(name: Optional[str], known: list[str], min_similarity: float= 0.75) -> Optional[str]:
    """Map a new name to the exisiting one if they share the the same meaning"""
    if name is None or not known or name in known:
        return name

    name_tokens = tokens(name)
    candidates = []

    for existing in known:
        existing_tokens= tokens(existing)

        # Rule 1: server_a and server_b are different things
        if identifiers(name) != identifiers(existing):
            continue

        # Rule 2: same words, different order
        if name_tokens == existing_tokens:
            return existing

        # Rule 3: all words of one name appear in the other (ci -> ci_pipeline)
        if name_tokens <= existing_tokens or existing_tokens <= name_tokens:
            candidates.append(existing)

        # Rule 4: almost the same spelling (payment_db -> payments_db)
        elif SequenceMatcher(None, name, existing).ratio() >= min_similarity:
            candidates.append(existing)

        # Only accept a match if exactly one candidate fits, guessing is worse than missing
    return candidates[0] if len(candidates) == 1 else name


def resolve_fact(
    fact: Fact,
    known_subjects: list[str],
    known_attributes: list[str],
    known_contexts: list[str],
) -> Fact:
    """Return a copy of the fact with names mapped to existing names where possible."""
    return fact.model_copy(update={
        "subject": resolve_name(fact.subject, known_subjects),
        "attribute": resolve_name(fact.attribute, known_attributes),
        "context": resolve_name(fact.context, known_contexts),
    })
