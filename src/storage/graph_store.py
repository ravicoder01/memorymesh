import os
from datetime import datetime
from typing import Optional
from src.schema import DecisionEvent, Fact, FactStatus

from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()


def _to_fact(subject: str, node) -> Fact:
    """Turn a Neo4j Fact node back into our Fact model."""
    props = dict(node)
    for key in ("valid_from", "valid_to"):
        if props.get(key) is not None:
            props[key] = props[key].to_native()
    return Fact(subject=subject, **props)


class GraphStore:
    """Every read and write to the Neo4j memory graph goes through this class."""

    def __init__(self):
        self.driver = GraphDatabase.driver(
            os.getenv("NEO4J_URI"),
            auth=(os.getenv("NEO4J_USERNAME"), os.getenv("NEO4J_PASSWORD")),
            max_connection_lifetime=200,
        )

    def close(self) -> None:
        self.driver.close()

    def _run(self, query: str, **params):
        records, _, _ = self.driver.execute_query(query, params)
        return records

    def setup(self) -> None:
        """Create constraints and indexes. Safe to run many times."""
        self._run("CREATE CONSTRAINT entity_name IF NOT EXISTS "
                  "FOR (e:Entity) REQUIRE e.name IS UNIQUE")
        self._run("CREATE CONSTRAINT fact_id IF NOT EXISTS "
                  "FOR (f:Fact) REQUIRE f.fact_id IS UNIQUE")
        self._run("CREATE INDEX fact_lookup IF NOT EXISTS "
                  "FOR (f:Fact) ON (f.attribute, f.status)")

    def reset_graph(self) -> None:
        """Delete everything. Only for tests and demo resets."""
        self._run("MATCH (n) DETACH DELETE n")

    def add_fact(self, fact: Fact) -> None:
        self._run(
            """
            MERGE (e:Entity {name: $subject})
            CREATE (e)-[:HAS_FACT]->(:Fact {
                fact_id: $fact_id, attribute: $attribute, value: $value,
                context: $context, valid_from: $valid_from, valid_to: $valid_to,
                status: $status, source: $source, source_detail: $source_detail,
                confidence: $confidence
            })
            """,
            subject=fact.subject,
            fact_id=fact.fact_id,
            attribute=fact.attribute,
            value=fact.value,
            context=fact.context,
            valid_from=fact.valid_from,
            valid_to=fact.valid_to,
            status=fact.status.value,
            source=fact.source.value,
            source_detail=fact.source_detail,
            confidence=fact.confidence,
        )

    def close_fact(self, fact_id: str, valid_to: datetime,
                   status: FactStatus = FactStatus.HISTORICAL) -> None:
        """Mark a fact as no longer current (used by REPLACE and MODIFY)."""
        self._run(
            """
            MATCH (f:Fact {fact_id: $fact_id})
            SET f.status = $status, f.valid_to = $valid_to
            """,
            fact_id=fact_id, status=status.value, valid_to=valid_to,
        )

    def get_current(self, subject: str, attribute: Optional[str] = None) -> list[Fact]:
        records = self._run(
            """
            MATCH (e:Entity {name: $subject})-[:HAS_FACT]->(f:Fact {status: "current"})
            WHERE $attribute IS NULL OR f.attribute = $attribute
            RETURN e.name AS subject, f
            ORDER BY f.attribute, f.context
            """,
            subject=subject, attribute=attribute,
        )
        return [_to_fact(r["subject"], r["f"]) for r in records]

    def get_history(self, subject: str, attribute: str) -> list[Fact]:
        """All versions of one attribute, oldest first (rejected ones included)."""
        records = self._run(
            """
            MATCH (e:Entity {name: $subject})-[:HAS_FACT]->(f:Fact {attribute: $attribute})
            RETURN e.name AS subject, f
            ORDER BY f.valid_from
            """,
            subject=subject, attribute=attribute,
        )
        return [_to_fact(r["subject"], r["f"]) for r in records]

    def get_as_of(self, subject: str, when: datetime,
                attribute: Optional[str] = None) -> list[Fact]:
        """What did memory believe about this subject at a given moment?"""
        records = self._run(
        """
        MATCH (e:Entity {name: $subject})-[:HAS_FACT]->(f:Fact)
        WHERE f.status <> "rejected"
            AND f.valid_from <= $when
            AND (f.valid_to IS NULL OR f.valid_to > $when)
            AND ($attribute IS NULL OR f.attribute = $attribute)
        RETURN e.name AS subject, f
        ORDER BY f.attribute, f.context
        """,
        subject=subject, when=when, attribute=attribute,
    )
        return [_to_fact(r["subject"], r["f"]) for r in records]

    def add_dependency(self, source: str, target: str, relation: str = "depends_on") -> None:
        """source depends on target, e.g. web_app --runs_on--> server_a"""
        self._run(
            """
            MERGE (a:Entity {name: $source})
            MERGE (b:Entity {name: $target})
            MERGE (a)-[r:DEPENDS_ON]->(b)
            SET r.relation = $relation
            """,
            source=source, target=target, relation=relation,
        )

    def get_impacted(self, target: str) -> list[dict]:
        """Everything that depends on target, directly or through a chain (up to 3 hops)."""
        records = self._run(
            """
            MATCH path = (a:Entity)-[:DEPENDS_ON*1..3]->(:Entity {name: $target})
            RETURN a.name AS name, min(length(path)) AS hops
            ORDER BY hops, name
            """,
            target=target,
        )
        return [{"name": r["name"], "hops": r["hops"]} for r in records]

    def log_event(self, event: DecisionEvent) -> None:
        """Store a decision and link it to the facts it touched"""
        self._run(
            """
            CREATE (:Event {
                event_id: $event_id, time: $time, message: $message, source: $source,
                decision: $decision, reason: $reason, method: $method
            })
            """,
            event_id= event.event_id, time= event.time, message= event.message,
            source= event.source.value, decision= event.decision.value,
            reason= event.reason, method=event.method,
        )
        if event.new_fact_id:
            self._run(
                """
                MATCH (ev:Event {event_id: $event_id}), (f:Fact {fact_id: $fact_id})
                MERGE (ev)-[:CREATED]->(f)
                """,
                event_id=event.event_id, fact_id=event.new_fact_id,
            )
        if event.old_fact_ids:
            self._run(
                """
                MATCH (ev:Event {event_id: $event_id})
                UNWIND $fact_ids AS fid
                MATCH (f:Fact {fact_id: fid})
                MERGE (ev)-[:AFFECTED]->(f)
                """,
                event_id=event.event_id, fact_ids=event.old_fact_ids,
            )

    def get_events(self, limit: int = 50) -> list[DecisionEvent]:
        """Most recent decisions first."""
        records = self._run(
            """
            MATCH (ev:Event)
            OPTIONAL MATCH (ev)-[:CREATED]->(new:Fact)
            OPTIONAL MATCH (ev)-[:AFFECTED]->(old:Fact)
            RETURN ev, new.fact_id AS new_fact_id, collect(old.fact_id) AS old_fact_ids
            ORDER BY ev.time DESC
            LIMIT $limit
            """,
            limit=limit,
        )
        events = []
        for r in records:
            props = dict(r["ev"])
            props["time"] = props["time"].to_native()
            events.append(DecisionEvent(**props, new_fact_id=r["new_fact_id"],
                                        old_fact_ids=r["old_fact_ids"]))
        return events

    def get_known_names(self) -> dict:
        """All subject, attribute and context names in memory (for the extractor and resolver)."""
        records = self._run(
            """
            MATCH (e:Entity)
            OPTIONAL MATCH (e)-[:HAS_FACT]->(f:Fact)
            RETURN collect(DISTINCT e.name) AS subjects,
                collect(DISTINCT f.attribute) AS attributes,
                collect(DISTINCT f.context) AS contexts
            """
        )
        r = records[0]
        return {"subjects": r["subjects"], "attributes": r["attributes"], "contexts": r["contexts"]}

    def remove_dependency(self, source: str, target: str) -> None:
        self._run(
            """
            MATCH (:Entity {name: $source})-[r:DEPENDS_ON]->(:Entity {name: $target})
            DELETE r
            """,
            source=source, target=target,
        )

    def get_facts_by_subject(self) -> dict[str, list[str]]:
        """Which attributes each subject currently has, e.g. {'auth_service': ['owner', 'token_expiry']}."""
        records = self._run(
            """
            MATCH (e:Entity)-[:HAS_FACT]->(f:Fact {status: "current"})
            RETURN e.name AS subject, collect(DISTINCT f.attribute) AS attributes
            """
        )
        return {r["subject"]: r["attributes"] for r in records}
    def get_all_as_of(self, when: datetime) -> list[Fact]:
        """Every fact that memory believed at a given moment (all subjects). Used by the UI."""
        records = self._run(
            """
            MATCH (e:Entity)-[:HAS_FACT]->(f:Fact)
            WHERE f.status <> "rejected"
              AND f.valid_from <= $when
              AND (f.valid_to IS NULL OR f.valid_to > $when)
            RETURN e.name AS subject, f
            ORDER BY subject, f.attribute, f.context
            """,
            when=when,
        )
        return [_to_fact(r["subject"], r["f"]) for r in records]

    def get_first_date(self) -> Optional[datetime]:
        """The earliest valid_from in memory (start of the time-travel slider)."""
        records = self._run("MATCH (f:Fact) RETURN min(f.valid_from) AS first")
        first = records[0]["first"] if records else None
        return first.to_native() if first is not None else None
