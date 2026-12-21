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

    def canonical(key):
        return tuple(sorted("db" if part == "database" else part for part in key.split("_")))

    exact = [key for key in known if canonical(key) == canonical(name)]
    if exact:
        return exact[0] if len(exact) == 1 else name
    # Drop hardware descriptors only when the remaining identifier is known.
    short = name.removeprefix("raspberry_").removesuffix("_node")
    if name.startswith("raspberry_pi_") and short in known:
        return short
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
        if name_tokens < existing_tokens:
            candidates.append(existing)

        # Rule 4: almost the same spelling (payment_db -> payments_db)
        elif (len(name_tokens) == len(existing_tokens)
              and SequenceMatcher(None, name, existing).ratio() >= max(min_similarity, 0.9)):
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
        "attribute": alias(fact.attribute, known_attributes, ATTRIBUTES),
        "context": alias(fact.context, known_contexts, CONTEXTS, canonicalize=True),
    })


ATTRIBUTES = {"ram": "memory", "ram_size": "memory", "operating_system": "os"}
CONTEXTS = {"prod": "production", "stg": "staging", "dev": "development"}


def alias(name, known, aliases, canonicalize=False):
    if name is None or name in known:
        return name
    canonical = aliases.get(name, name)
    matches = [k for k in known if aliases.get(k, k) == canonical]
    return matches[0] if len(matches) == 1 else (canonical if canonicalize else name)
