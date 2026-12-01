import os

from dotenv import load_dotenv
from groq import Groq
from neo4j import GraphDatabase

# .env file ki values ko environment variables mein load karta hai
load_dotenv()


def check_groq():
    client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    response = client.chat.completions.create(
        model=os.getenv("GROQ_MODEL"),
        messages=[{"role": "user", "content": "Reply with exactly: Groq OK"}],
        max_tokens=200,
        reasoning_effort="low"
    )
    choice= response.choices [0]
    print("Groq  ->", choice.message.content, f"(finish_reason={choice.finish_reason})")

def check_neo4j():
    driver = GraphDatabase.driver(
        os.getenv("NEO4J_URI"),
        auth=(os.getenv("NEO4J_USERNAME"), os.getenv("NEO4J_PASSWORD")),
    )
    driver.verify_connectivity()
    with driver.session() as session:
        result = session.run("RETURN 'Neo4j OK' AS msg").single()
        print("Neo4j ->", result["msg"])
    driver.close()


if __name__ == "__main__":
    check_groq()
    check_neo4j()