import json
from collections import Counter
from pathlib import Path

from src.reasoning.rules import decide_by_rules
from src.schema import SOURCE_TRUST, ConflictCase

ROOT = Path(__file__).parent.parent
CASES_FILE = ROOT / "data" / "conflict_cases.json"
RESULTS_FILE = ROOT / "evaluation" / "results" / "decision_rules_v1.json"

def main():
    cases =[ConflictCase(**item) for item in json.loads(CASES_FILE.read_text())]
    rows= []
    
    for case in cases:
        new= case.expected_fact.model_copy(update={
            "valid_from": case.new_message_time,
            "source":case.new_message_source,
            "confidence": SOURCE_TRUST[case.new_message_source],
        })
        existing = [f for f in case.existing_facts
                    if f.subject == new.subject and f.attribute == new.attribute]
        result = decide_by_rules(new, existing)
        if result is None:
            status, got, rule = "JUDGE", "-", "-"
        else:
            got, rule = result.decision.value, result.rule
            status = "PASS" if result.decision == case.expected_decision else "FAIL"

        rows.append({"case_id": case.case_id, "expected": case.expected_decision.value,
                     "got": got, "rule": rule, "status": status})
        print(f"[{status:5}] {case.case_id:12} expected={case.expected_decision.value:8} got={got:8} rule={rule}")

    counts = Counter(r["status"] for r in rows)
    decided = counts["PASS"] + counts["FAIL"]
    summary = {
        "cases": len(rows),
        "decided_by_rules": decided,
        "sent_to_judge": counts["JUDGE"],
        "rule_accuracy_pct": round(100 * counts["PASS"] / decided, 1) if decided else 0.0,
    }
    print("\n===== Rules v1 summary =====")
    for k, v in summary.items():
        print(f"{k:20} {v}")

    RESULTS_FILE.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2))


if __name__ == "__main__":
    main()