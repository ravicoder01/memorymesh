import json 
from pathlib import Path
from src.schema import SOURCE_TRUST, Fact, SourceType
from src.storage.graph_store import GraphStore

SEED_FILE= Path(__file__).parent.parent / "data"/ "demo_seed.json"

def main():
    data= json.loads(SEED_FILE.read_text())
    store = GraphStore()
    store.reset_graph()
    store.setup()

    for item in data["facts"]:
        source = SourceType(item["source"])
        store.add_fact(Fact(**item, confidence=SOURCE_TRUST[source]))

    for dep in data["dependencies"]:
        store.add_dependency(dep["source"], dep["target"], dep["relation"])
        store.add_fact(Fact(
            subject=dep["source"], attribute=dep["relation"], value=dep["target"],
            valid_from="2025-01-01T00:00:00Z", source=SourceType.DOCUMENT,
            confidence=SOURCE_TRUST[SourceType.DOCUMENT],
        ))
        
    print(f"Loaded {len(data['facts'])} facts and {len(data['dependencies'])} dependencies.")
    print("Impacted if server_A changes:", store.get_impacted("server_a"))
    store.close()

if __name__ == "__main__":
    main()