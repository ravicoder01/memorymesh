from src.pipeline import MemoryMesh

QUESTIONS = [
    "Which Python version does server A run?",
    "What was server A's Python version in October 2026?",
    "How has server A's Python version changed over time?",
    "How long do auth tokens last on mobile?",
    "When do auth service tokens expire?",
    "Which server does web-app run on?",
    "Who is on call for the platform team?",
    "What is the weather in Delhi?",
]


def main():
    mesh = MemoryMesh()
    for q in QUESTIONS:
        a = mesh.ask(q)
        when = f" @ {a.when.date()}" if a.when else ""
        print(f"\nQ: {q}")
        print(f"   lookup: {a.plan.subject} | {a.plan.attribute} | context={a.plan.context} | {a.mode}{when}")
        print(f"   A: {a.text}")
    mesh.store.close()


if __name__ == "__main__":
    main()
