import json
import re
import time
from pathlib import Path

from collections import defaultdict 
from src.ingestion.resolver import resolve_fact
from src.ingestion.extractor import extract_facts
from src.schema import ConflictCase, Fact

ROOT = Path(__file__).parent.parent
CASES_FILE = ROOT / "data" / "conflict_cases.json"
VERSION = "v4"
RESULTS_FILE = ROOT / "evaluation" / "results" / f"extraction_{VERSION}.json"
METRICS = ["key_ok", "subject_ok", "attribute_ok", "context_ok", "value_ok"]


def norm(text) -> str:
    """Keep only lowercase letters and digits, so formatting differences don't count."""
    if text is None:
        return ""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def pick_prediction(predicted: list[Fact], expected: Fact):
    """If the extractor returned several facts, pick the one about the expected thing."""
    for fact in predicted:
        if fact.subject == expected.subject and fact.attribute == expected.attribute:
            return fact
    return predicted[0] if predicted else None


def describe(fact) -> str:
    if fact is None:
        return "NOTHING EXTRACTED"
    return f"{fact.subject} | {fact.attribute} | {fact.value} | context={fact.context}"


def main():
    cases = [ConflictCase(**item) for item in json.loads(CASES_FILE.read_text())]
    all_subjects = sorted({f.subject for c in cases for f in c.existing_facts})
    all_attributes = sorted({f.attribute for c in cases for f in c.existing_facts})
    all_contexts = sorted({f.context for c in cases for f in c.existing_facts if f.context})
    facts_by_subject = defaultdict(set)
    for c in cases:
        for f in c.existing_facts:
            facts_by_subject[f.subject].add(f.attribute)
    facts_by_subject = {s: sorted(a) for s, a in facts_by_subject.items()}
    rows = []

    for case in cases:

        start = time.perf_counter()
        predicted = extract_facts(
            case.new_message,
            case.new_message_source,
            case.new_message_time,
            known_subjects=all_subjects,
            known_attributes=all_attributes,
            known_facts_by_subject=facts_by_subject,
        )
        predicted = [resolve_fact(f, all_subjects, all_attributes, all_contexts) for f in predicted]
        latency = time.perf_counter() - start

        expected = case.expected_fact
        got = pick_prediction(predicted, expected)

        row = {
            "case_id": case.case_id,
            "message": case.new_message,
            "expected": describe(expected),
            "got": describe(got),
            "subject_ok": got is not None and got.subject == expected.subject,
            "attribute_ok": got is not None and got.attribute == expected.attribute,
            "context_ok": got is not None and norm(got.context) == norm(expected.context),
            "value_ok": got is not None and norm(got.value) == norm(expected.value),
            "latency_s": round(latency, 2),
        }
        row["key_ok"] = row["subject_ok"] and row["attribute_ok"] and row["context_ok"]
        rows.append(row)

        status = "PASS" if row["key_ok"] and row["value_ok"] else "FAIL"
        print(f"[{status}] {case.case_id}")
        if status == "FAIL":
            print(f"        expected: {row['expected']}")
            print(f"        got:      {row['got']}")

    total = len(rows)
    summary = {metric: round(100 * sum(r[metric] for r in rows) / total, 1) for metric in METRICS}
    summary["avg_latency_s"] = round(sum(r["latency_s"] for r in rows) / total, 2)
    summary["cases"] = total

    print(f"\n===== Extraction {VERSION} summary =====")
    for name, value in summary.items():
        unit = "%" if name in METRICS else ""
        print(f"{name:15} {value}{unit}")

    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2))
    print(f"\nSaved to {RESULTS_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()