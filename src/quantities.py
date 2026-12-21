"""Compare complete quantities without rounding or stripping qualifiers."""
import re
from decimal import Decimal

UNITS = {name: ("bytes", Decimal(1)) for name in ("b", "byte", "bytes")}
for scale, names in [(1, "s sec secs second seconds"), (60, "m min mins minute minutes"),
                     (3600, "h hr hrs hour hours"), (86400, "d day days"),
                     ("0.001", "ms millisecond milliseconds")]:
    for name in names.split():
        UNITS[name] = ("time", Decimal(scale))
for i, prefix in enumerate("kmgtpe", 1):
    UNITS[prefix + "b"] = ("bytes", Decimal(1000 ** i))
    UNITS[prefix + "ib"] = ("bytes", Decimal(1024 ** i))


def quantity(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([a-z]+)", value.strip().lower())
    if match and match[2] in UNITS:
        dimension, scale = UNITS[match[2]]
        return dimension, Decimal(match[1]) * scale
    return None
