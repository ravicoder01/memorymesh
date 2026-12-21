import json
import re
import time
from collections import Counter
from pathlib import Path

from src.pipeline import MemoryMesh
from src.quantities import quantity
from src.schema import ConflictCase, Decision
from src.storage.graph_store import GraphStore

ROOT = Path(__file__).parent.parent
DATASETS = {
    "dev": ROOT / "data" / "conflict_cases.json",
    "test": ROOT / "data" / "test_cases.json",
    "stress": ROOT / "data" / "stress_cases.json",
    # Written after the v2 engine changes and frozen in git before the first run
    "fresh": ROOT / "data" / "fresh_cases.json",
    "unseen": ROOT / "data" / "phase2_unseen.json",
}
RESULTS_FILE = ROOT / "evaluation" / "results" / "phase2_live.json"


def norm(text) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def state_ok(decision: Decision, old_values: list[str], current_values: list[str]) -> bool:
    """Check memory's state after the decision, without depending on exact wording."""
    old = [norm(v) for v in old_values]
    cur = [norm(v) for v in current_values]
    if decision == Decision.REJECT:
        return sorted(cur) == sorted(old)
    if decision in (Decision.REPLACE, Decision.MODIFY):
        return len(cur) == 1 and not set(old) & set(cur)
    # COEXIST and ADD: everything old is still there, plus exactly one new value
    return all(v in cur for v in old) and len(cur) == len(old) + 1


def strict_state(case, current):
    """Compare complete graph contents including key, context and multiplicity."""
    exp = case.expected_fact
    def entry(f):
        value = " ".join(f.value.casefold().split())
        if f.attribute in {"uses", "runs_on", "hosted_on", "depends_on"}:
            value = re.sub(r"[ -]+", "_", value)
        return (*f.key, quantity(value) or value)

    expected = list(case.existing_facts)
    if case.expected_decision in (Decision.MODIFY, Decision.REPLACE):
        expected = [f for f in expected if f.key != exp.key]
    if case.expected_decision != Decision.REJECT:
        expected.append(exp)
    actual_values = Counter(entry(f)[-1] for f in current if f.key[:2] == exp.key[:2])
    target = Counter(entry(exp.model_copy(update={"value": v}))[-1]
                     for v in case.expected_current_values)
    return actual_values == target and Counter(map(entry, expected)) == Counter(map(entry, current))


def run_case(store: GraphStore, mesh: MemoryMesh, case: ConflictCase) -> dict:
    store.reset_graph()
    for fact in case.existing_facts:
        store.add_fact(fact)

    start = time.perf_counter()
    processed = mesh.process_message(case.new_message, case.new_message_source, case.new_message_time)
    latency = round(time.perf_counter() - start, 2)

    exp = case.expected_fact
    pick = next((p for p in processed
                 if p.fact.subject == exp.subject and p.fact.attribute == exp.attribute),
                processed[0] if processed else None)

    old_values = [f.value for f in case.existing_facts
                  if f.subject == exp.subject and f.attribute == exp.attribute]
    current_values = [f.value for f in store.get_current(exp.subject, exp.attribute)]

    current = [f for subject in store.get_facts_by_subject() for f in store.get_current(subject)]
    got = pick.result.decision if pick else None
    return {
        "case_id": case.case_id,
        "expected": case.expected_decision.value,
        "got": got.value if got else "nothing",
        "method": pick.result.method if pick else "-",
        "reason": pick.result.reason if pick else "",
        "extracted": (f"{pick.fact.subject} | {pick.fact.attribute} = {pick.fact.value}"
                      f" [{pick.fact.context}]") if pick else "",
        "decision_ok": got == case.expected_decision,
        "state_ok": strict_state(case, current),
        "current_graph": [(*f.key, f.value) for f in current],
        "legacy_state_ok": state_ok(case.expected_decision, old_values, current_values),
        "current_values": current_values,
        "latency_s": latency,
    }


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    methods = Counter(r["method"] for r in rows)
    return {
        "cases": n,
        "decision_accuracy_pct": round(100 * sum(r["decision_ok"] for r in rows) / n, 1),
        "legacy_state_accuracy_pct": round(100 * sum(r["legacy_state_ok"] for r in rows) / n, 1),
        "state_accuracy_pct": round(100 * sum(r["state_ok"] for r in rows) / n, 1),
        "by_rules": methods["rule"],
        "by_llm_judge": methods["llm_judge"],
        "fallbacks": methods["fallback"],
        "avg_latency_s": round(sum(r["latency_s"] for r in rows) / n, 2),
    }


def main():
    store = GraphStore(sandbox="test")
    try:
        evaluate(store)
    finally:
        try:
            store.reset_graph()
        finally:
            store.close()


def evaluate(store: GraphStore):
    store.setup()
    mesh = MemoryMesh(store)
    results = {}

    for name, path in DATASETS.items():
        cases = [ConflictCase(**item) for item in json.loads(path.read_text())]
        print(f"\n===== {name.upper()} set ({len(cases)} cases) =====")
        rows = []
        for case in cases:
            row = run_case(store, mesh, case)
            rows.append(row)
            d = "PASS" if row["decision_ok"] else "FAIL"
            s = "ok" if row["state_ok"] else "BAD"
            print(f"[{d}|state {s:3}] {row['case_id']:12} expected={row['expected']:8} "
                  f"got={row['got']:8} ({row['method']})")
            if not (row["decision_ok"] and row["state_ok"]):
                print(f"        extracted: {row['extracted']}")
                print(f"        why: {row['reason']}")
                print(f"        current: {row['current_values']}")
        results[name] = {"summary": summarize(rows), "cases": rows}
        if name in ("stress", "fresh"):
            # Report the deliberately hard cases on their own, so they can't hide inside the average
            hard = [r for r in rows if re.search(r"_f?h\d", r["case_id"])]
            normal = [r for r in rows if r not in hard]
            results[f"{name}_normal"] = {"summary": summarize(normal), "cases": normal}
            results[f"{name}_hard"] = {"summary": summarize(hard), "cases": hard}

    print("\n===== Summary =====")
    for name, data in results.items():
        print(f"{name:5} {data['summary']}")

    RESULTS_FILE.write_text(json.dumps(results, indent=2, default=str))

if __name__ == "__main__":
    main()
