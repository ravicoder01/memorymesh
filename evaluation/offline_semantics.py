"""Run without network model access. Historical fallback uses only recorded extractions.

The v3 log contains only one picked fact per message. Replay cannot verify
other extractions or simulate a fresh model call. Unavailable judgments and
unparsed holdout messages count as misses in the full-denominator scores.
"""
import json
import re
from unittest.mock import patch

from evaluation.e2e_eval import DATASETS, ROOT, run_case
from src.ingestion.semantic import explicit_fact
from src.pipeline import MemoryMesh
from src.schema import ConflictCase, Fact, SOURCE_TRUST
from src.storage.graph_store import GraphStore


class ModelRequired(Exception):
    pass


def offline_case(store, mesh, case, recorded):
    method = "local"

    def extract(message, source, when, **kwargs):
        nonlocal method
        fact = explicit_fact(message, source, when, kwargs["known_subjects"], kwargs["known_facts_by_subject"])
        if fact:
            return [fact]
        match = re.fullmatch(r"(.+?) \| (.+?) = (.+) \[(.*?)\]", recorded)
        if not match:
            raise ModelRequired("extraction")
        method = "v3_extraction"
        subject, attribute, value, context = match.groups()
        return [Fact(subject=subject, attribute=attribute, value=value,
                     context=None if context == "None" else context,
                     source=source, valid_from=when, source_detail=message,
                     confidence=SOURCE_TRUST[source])]

    with patch("src.pipeline.extract_facts", extract), patch(
        "src.reasoning.engine.judge", side_effect=ModelRequired("judge")
    ):
        try:
            row = run_case(store, mesh, case)
        except ModelRequired as e:
            row = dict(case_id=case.case_id, unavailable=str(e), decision_ok=False,
                       state_ok=False, legacy_state_ok=False)
    return dict(row, extraction=method if row.get("unavailable") != "extraction" else None)


def main():
    folder = ROOT / "evaluation" / "results"
    historical = json.loads((folder / "e2e_v3.json").read_text())
    results = {}
    store = GraphStore(sandbox="test")
    try:
        store.setup()
        mesh = MemoryMesh(store)
        for name, path in DATASETS.items():
            records = {r["case_id"]: r["extracted"]
                       for r in historical.get(name, {}).get("cases", [])}
            rows = [offline_case(store, mesh, ConflictCase(**c), records.get(c["case_id"], ""))
                    for c in json.loads(path.read_text())]
            summary = {k: sum(r[k] for r in rows)
                       for k in ("decision_ok", "legacy_state_ok", "state_ok")}
            summary.update(cases=len(rows), unavailable=sum("unavailable" in r for r in rows),
                           replayed=sum(r["extraction"] == "v3_extraction" for r in rows))
            results[name] = dict(summary=summary, cases=rows)
            print(name, summary, flush=True)
    finally:
        try:
            store.reset_graph()
        finally:
            store.close()
    (folder / "phase2_offline.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
