"""Keep the free Neo4j Aura database awake.

AuraDB Free pauses an instance after 72 hours without activity, and the live demo then fails with
"Cannot resolve address". A GitHub Action runs this script every two days (.github/workflows/keep-neo4j-awake.yml).

It writes one small node, (:KeepAlive {id: "memorymesh"}), with the time of the last ping. The node has no
relationships, so it does not appear in the memory graph or in any answer. "Reset demo memory" deletes it; the
next ping creates it again.
"""
import os
import sys

from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()


def main() -> int:
    uri = os.getenv("NEO4J_URI")
    if not uri:
        print("NEO4J_URI is not set. Add NEO4J_URI, NEO4J_USERNAME and NEO4J_PASSWORD as repository secrets.")
        return 1
    driver = GraphDatabase.driver(uri, auth=(os.getenv("NEO4J_USERNAME"), os.getenv("NEO4J_PASSWORD")))
    try:
        driver.verify_connectivity()
        records, _, _ = driver.execute_query(
            "MERGE (k:KeepAlive {id: 'memorymesh'}) SET k.last_ping = datetime() RETURN toString(k.last_ping) AS at"
        )
        print("Neo4j is awake. Ping written at", records[0]["at"])
        return 0
    except Exception as error:  # the message never contains the password
        print("Could not reach Neo4j:", type(error).__name__)
        print("If the instance is paused or deleted, open console.neo4j.io and resume it (or create a new one).")
        return 1
    finally:
        driver.close()


if __name__ == "__main__":
    sys.exit(main())
