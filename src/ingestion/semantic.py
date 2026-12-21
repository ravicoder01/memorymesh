"""High precision, single-clause extractions. Leave ambiguous prose to the model."""
import re

from src.schema import Fact, SOURCE_TRUST, normalize_key

NAME = r"[\w-]+(?: [\w-]+){0,4}?"
SUBJECT = rf"(?:the )?(?P<subject>{NAME})"
VALUE = rf"(?P<value>{NAME})"
PATTERNS = [
    ("owner", rf"(?:the )?{VALUE} owns {SUBJECT}"),
    ("owner", rf"{SUBJECT} is owned by {VALUE}"),
    ("port", rf"{SUBJECT} (?:now )?(?:listens|is listening) on port (?P<value>\d+)"),
    ("runs_on", rf"{SUBJECT} (?:runs on|was moved to|moved to) (?P<value>(?:node|server|host|vm|cluster)[ -][\w-]+)"),
    ("memory", rf"{SUBJECT} (?:now )?has (?P<value>\d+(?:\.\d+)?\s*[kmgt]i?b) (?:of )?(?:ram|memory)"),
    ("timeout", rf"{SUBJECT}(?:'s)? timeout (?:is|was set to) (?P<value>\d+(?:\.\d+)?\s*[a-z]+)"),
    *[(product + "_version", rf"{SUBJECT} (?:uses|runs) {product} (?P<value>\d+(?:\.\d+)+)")
      for product in ("python", "java", "node", "kubernetes")],
    ("tool", rf"{SUBJECT} (?:is|was) built (?:with|using) {VALUE}"),
    ("hosted_on", rf"{SUBJECT} (?:is|was) hosted on {VALUE}"),
    ("depends_on", rf"{SUBJECT} depends on (?:the )?{VALUE}"),
    ("encryption", rf"{SUBJECT} (?:is|are) encrypted with {VALUE}"),
    ("refresh_interval", rf"{SUBJECT} refresh(?:es)? every (?P<value>\d+(?:\.\d+)? [a-z]+)"),
    ("slack_channel", rf"{SUBJECT}'s slack channel is (?P<value>#[\w-]+)"),
    ("location", rf"{SUBJECT} is in {VALUE}, (?:zone|region) (?P<zone>[\w-]+)"),
    ("owner", rf"(?:the )?(?P<value>{NAME} team in {NAME}) owns {SUBJECT}"),
    ("destination", rf"{SUBJECT} writes to (?:the )?(?P<value>[\w-]+ bucket [\w.-]+)"),
    ("protocol", rf"{SUBJECT} uses (?P<value>[\w.-]+ on (?:tcp|udp) port \d+)"),
]


def explicit_fact(message, source, when, known, by_subject=None):
    text = message.strip().removesuffix(".").lower()
    if re.search(r"\b(said|reported|heard|thinks|might|could|may|allegedly)\b", text):
        return None
    text = text.removesuffix(" now")
    context = None
    environment = r"(production|prod|staging|development|dev|testing|qa)"
    prefix = re.match(rf"in {environment},? ", text)
    suffix = re.search(rf" in {environment}$", text)
    if prefix and suffix:
        return None
    if prefix or suffix:
        context = (prefix or suffix)[1]
        text = text[prefix.end():] if prefix else text[:suffix.start()]
    if re.search(r"\b(and|or|not|possibly|maybe|formerly|if|in production|in staging)\b", text):
        return None
    for attribute, pattern in PATTERNS:
        match = re.fullmatch(pattern, text)
        if not match:
            continue
        subject = normalize_key(match["subject"])
        if subject.startswith("new_") and subject not in known and text.startswith("the new "):
            subject = subject[4:]
        if attribute == "memory" and text.endswith(" ram"):
            attribute = "ram"
        if attribute == "tool":
            candidates = set((by_subject or {}).get(subject, [])) & {"tool", "platform", "framework"}
            if len(candidates) > 1:
                return None
            if candidates:
                attribute = candidates.pop()
        if not subject or subject.startswith(("for_", "in_", "when_")):
            return None
        if subject.endswith("_team") and subject not in known:
            subject = "team_" + subject[:-5]
        value = match["value"]
        if attribute == "location":
            value += ", " + match["zone"]
        return Fact(subject=subject, attribute=attribute, value=value,
                    source=source, context=context, valid_from=when, confidence=SOURCE_TRUST[source],
                    source_detail=message)


def recover_qualifiers(fact, message):
    """Restore explicit scope and units only for a single extracted assertion."""
    text = message.lower().strip().removesuffix(".")
    if re.search(r"\b(and|but|or|except)\b|;", text):
        return fact
    value, context = fact.value, fact.context
    if fact.attribute == "rate_limit":
        rate = re.search(r"\b([\d,]+) requests? per (second|minute|hour|day)\b", text)
        if rate:
            count = rate[1].replace(",", "")
            if value.replace(",", "") in {count, f"{count} per {rate[2]}"}:
                value = f"{count} requests per {rate[2]}"

    if context:
        # Reduce the type suffix only when the complete phrase is explicit.
        if context.replace("_", " ") in text:
            context = re.sub(r"_(transactions|payments|customers|app)$", "", context)
    else:
        for pattern in (
            r"^in the ([\w-]+(?: [\w-]+)?) app,",
            r"^([\w-]+) (?:notifications|emails) (?:are|go) ",
            r"^([\w-]+(?: [\w-]+)?) (replica)s? of ",
            r"^the ([\w-]+(?: [\w-]+)?) copy of ",
            r"^([\w-]+ partners) are limited to ",
            r"^for ([\w-]+(?: [\w-]+)?) (?:payments|transactions) ",
            r"\b(?:timeout|limit|threshold) for ([\w-]+) (?:=|is) ",
            r"\bsign in to the ([\w-]+ panel) with ",
        ):
            match = re.search(pattern, text)
            if match:
                context = normalize_key(" ".join(match.groups()))
                break
    return fact.model_copy(update={"context": context, "value": value})
