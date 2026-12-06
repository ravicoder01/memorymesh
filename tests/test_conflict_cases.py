import json
from collections import Counter
from pathlib import Path

from src.schema import ConflictCase, Decision

DATA_FILE = Path(__file__).parent.parent / "data" / "conflict_cases.json"

def load_cases() -> list[ConflictCase]:
    raw = json.loads(DATA_FILE.read_text())
    return [ConflictCase(**item) for item in raw]

def test_all_cases_are_valid():
    cases = load_cases()
    assert len(cases) >= 20

def test_cases_ids_Are_unique():
    ids = [c.case_id for c in load_cases()]
    assert len(ids) == len(set(ids))

def test_each_decision_has_enough_csaes():
    counts = Counter(c.expected_decision for c in load_cases())
    for decision in Decision:
        if decision == Decision.ADD:
            continue
        assert counts[decision] >= 5, f"{decision.value}: only {counts[decision]} cases"



TEST_FILE = Path(__file__).parent.parent / "data" / "test_cases.json"


def test_test_set_is_valid_and_separate():
    test_cases = [ConflictCase(**item) for item in json.loads(TEST_FILE.read_text())]
    dev_ids = {c.case_id for c in load_cases()}
    test_ids = {c.case_id for c in test_cases}
    assert len(test_cases) == 30
    assert len(test_ids) == 30
    assert not (dev_ids & test_ids), "dev and test sets must not share cases"


STRESS_FILE = Path(__file__).parent.parent / "data" / "stress_cases.json"


def test_stress_set_is_valid_and_separate():
    stress = [ConflictCase(**item) for item in json.loads(STRESS_FILE.read_text())]
    other_ids = {c.case_id for c in load_cases()} | {
        item["case_id"] for item in json.loads(TEST_FILE.read_text())}
    stress_ids = {c.case_id for c in stress}
    assert len(stress) == 70
    assert len(stress_ids) == 70
    assert not (stress_ids & other_ids), "stress cases must be new"


FRESH_FILE = Path(__file__).parent.parent / "data" / "fresh_cases.json"


def test_fresh_set_is_valid_and_separate():
    fresh = [ConflictCase(**item) for item in json.loads(FRESH_FILE.read_text())]
    other_ids = {c.case_id for c in load_cases()} | {
        item["case_id"] for path in (TEST_FILE, STRESS_FILE)
        for item in json.loads(path.read_text())}
    fresh_ids = {c.case_id for c in fresh}
    assert len(fresh) == 50
    assert len(fresh_ids) == 50
    assert not (fresh_ids & other_ids), "fresh cases must be new"
    counts = Counter(c.expected_decision for c in fresh)
    assert all(counts[d] == 10 for d in Decision)
