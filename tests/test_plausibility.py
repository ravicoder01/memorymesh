import pytest

from src.reasoning.plausibility import check_plausibility
from src.reasoning.rules import norm, refines


@pytest.mark.parametrize("attribute, value", [
    ("port", "0"), ("port", "99999"), ("db_port", "abc"),
    ("uptime_sla", "140%"), ("disk", "500PB"), ("replicas", "-3"),
    ("release_date", "2026-02-30"),
])
def test_impossible_values_are_flagged(attribute, value):
    assert check_plausibility(attribute, value) is not None


@pytest.mark.parametrize("attribute, value", [
    ("port", "443"), ("uptime_sla", "99.9%"), ("disk", "2TB"), ("memory", "64 GB"),
    ("replicas", "3"), ("transport", "grpc"), ("release_date", "2026-02-28"),
    ("runs_on", "server_b"),
])
def test_normal_values_pass(attribute, value):
    assert check_plausibility(attribute, value) is None


@pytest.mark.parametrize("old, new, expected", [
    ("postgres", "postgres 15", True),
    ("m5", "m5.2xlarge", True),
    ("20.1", "20.11", False),
    ("6.1", "6.10", False),
    ("postgres 14", "postgres 15", False),
    ("server_a", "server_b", False),
])
def test_refines_understands_versions(old, new, expected):
    assert refines(norm(old), norm(new)) is expected
