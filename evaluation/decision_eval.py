import json
import time
from collections import Counter
from pathlib import Path

from src.reasoning.engine import decide
from src.schema import SOURCE_TRUST, ConflictCase

ROOT = Path(__file__).parent.parent
CASES_FILE = ROOT / "data" / "conflict_cases.json"
RESULTS_FILE = ROOT / "evaluation" / "results" / "decision_engine_v2.json"


def main():
    cases = [ConflictCase(**item) for item in json.loads(CASES_FILE.read_text())]
    rows = []

    for case in cases:
        new = case.expected_fact.model_copy(update={
            "valid_from": case.new_message_time,
            "source": case.new_message_source,
            "confidence": SOURCE_TRUST[case.new_message_source],
        })
        existing = [f for f in case.existing_facts
                    if f.subject == new.subject and f.attribute == new.attribute]

        start = time.perf_counter()
        result = decide(new, existing)
        latency = round(time.perf_counter() - start, 3)

        ok = result.decision == case.expected_decision
        rows.append({"case_id": case.case_id, "expected": case.expected_decision.value,
                     "got": result.decision.value, "method": result.method, "rule": result.rule,
                     "reason": result.reason, "ok": ok, "latency_s": latency})
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {case.case_id:12} {result.method:9} got={result.decision.value:8} | {result.reason}")

    by_method = Counter(r["method"] for r in rows)
    judge_rows = [r for r in rows if r["method"] == "llm_judge"]
    summary = {
        "cases": len(rows),
        "accuracy_pct": round(100 * sum(r["ok"] for r in rows) / len(rows), 1),
        "decided_by_rules": by_method["rule"],
        "decided_by_judge": by_method["llm_judge"],
        "fallbacks": by_method["fallback"],
        "avg_rule_latency_s": round(sum(r["latency_s"] for r in rows if r["method"] == "rule")
                                    / max(by_method["rule"], 1), 4),
        "avg_judge_latency_s": round(sum(r["latency_s"] for r in judge_rows)
                                     / max(len(judge_rows), 1), 2),
    }
    print("\n===== Decision engine v2 summary =====")
    for k, v in summary.items():
        print(f"{k:20} {v}")

    RESULTS_FILE.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2))


if __name__ == "__main__":
    main()