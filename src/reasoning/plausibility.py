"""Cheap sanity checks on a new value before it is allowed to replace memory.

A trusted source can still send an impossible value (a bug, a unit mix-up, a typo).
These checks do not reject anything on their own: a suspicious value is sent to the
LLM judge instead of being accepted automatically by the trust rule.
"""
import re
from datetime import date
from typing import Optional

PORT_MIN, PORT_MAX = 1, 65535
MAX_PERCENT = 100
MAX_STORAGE_TB = 1000  # 1 PB: far beyond any single machine, disk or cache

STORAGE_UNITS_TB = {"kb": 1e-9, "mb": 1e-6, "gb": 1e-3, "tb": 1, "pb": 1e3, "eb": 1e6}
STORAGE_PATTERN = re.compile(r"(-?\d+(?:\.\d+)?)\s*(kb|mb|gb|tb|pb|eb)\b")
PERCENT_PATTERN = re.compile(r"(-?\d+(?:\.\d+)?)\s*%")
DATE_PATTERN = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
NEGATIVE_PATTERN = re.compile(r"^\s*-\s*\d")
PORT_ATTRIBUTE = re.compile(r"(^|_)ports?($|_)")  # port, db_port, port_http; not "transport"

# Attributes where a negative number never makes sense
NON_NEGATIVE_HINTS = ("port", "replica", "node", "count", "size", "disk", "memory", "ram",
                      "cpu", "core", "timeout", "worker", "instance", "storage", "version")


def check_plausibility(attribute: str, value: str) -> Optional[str]:
    """Return a short reason if the value looks impossible, otherwise None."""
    attr = attribute.lower()
    text = value.lower().strip()

    if PORT_ATTRIBUTE.search(attr):
        if not text.isdigit():
            return f"Port '{value}' is not a whole number."
        if not PORT_MIN <= int(text) <= PORT_MAX:
            return f"Port {text} is outside the valid range {PORT_MIN}-{PORT_MAX}."

    match = PERCENT_PATTERN.search(text)
    if match and not 0 <= float(match.group(1)) <= MAX_PERCENT:
        return f"{match.group(1)}% is outside 0-{MAX_PERCENT}%."

    match = STORAGE_PATTERN.search(text)
    if match:
        size_tb = float(match.group(1)) * STORAGE_UNITS_TB[match.group(2)]
        if size_tb < 0:
            return f"Size '{value}' is negative."
        if size_tb > MAX_STORAGE_TB:
            return f"Size '{value}' is larger than {MAX_STORAGE_TB} TB, which is implausible here."

    if NEGATIVE_PATTERN.match(text) and any(hint in attr for hint in NON_NEGATIVE_HINTS):
        return f"'{attribute}' cannot be negative ('{value}')."

    match = DATE_PATTERN.search(text)
    if match:
        try:
            date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return f"'{match.group(0)}' is not a real calendar date."

    return None


def suspicious_device_memory(new, old):
    """Quarantine extreme per-device RAM jumps on constrained hardware."""
    from src.quantities import quantity

    if new.attribute not in {"memory", "ram", "ram_size"}:
        return False
    description = new.subject.replace("_", " ") + " " + (new.source_detail or "")
    if not re.search(r"\b(raspberry pi|microcontroller|single.board computer|smartwatch)\b",
                     description, re.I) or re.search(r"\b(cluster|fleet|aggregate)\b", description, re.I):
        return False
    before, after = quantity(old.value), quantity(new.value)
    return bool(before and after and before[0] == after[0] == "bytes"
                and after[1] >= 10**12 and after[1] >= 64 * before[1] > 0)
