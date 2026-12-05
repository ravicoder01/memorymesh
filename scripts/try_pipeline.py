from src.pipeline import MemoryMesh
from src.schema import SourceType

STORY = [
    ("Server A has been migrated to Python 3.12.", SourceType.DEPLOY_LOG),
    ("Server A is in the Andheri data center in Mumbai.", SourceType.USER),
    ("Mobile app tokens for the auth service expire after 30 days.", SourceType.DOCUMENT),
    ("I think server A still runs Python 2.7?", SourceType.UNKNOWN),
    ("web-app has been moved to server B.", SourceType.DEPLOY_LOG),
    ("redis-cache maxmemory is 8TB.", SourceType.USER),
]


def main():
    mesh = MemoryMesh()
    for message, source in STORY:
        print(f"\n>>> {message}  [{source.value}]")
        for item in mesh.process_message(message, source):
            f, r = item.fact, item.result
            print(f"    {r.decision.value.upper():8} {f.subject} | {f.attribute} = {f.value}"
                  f"{' [' + f.context + ']' if f.context else ''}  ({r.method})")
            print(f"    why: {r.reason}")
            if item.impacted:
                names = ", ".join(f"{i['name']} ({i['hops']} hop)" for i in item.impacted)
                print(f"    ⚠ impact: {names}")
    mesh.store.close()


if __name__ == "__main__":
    main()