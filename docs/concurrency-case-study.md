# Two workers, one current owner

[MemoryMesh](../README.md) · [Pipeline](../src/pipeline.py) · [Graph store](../src/storage/graph_store.py) · [Concurrency tests](../tests/test_concurrent_writes.py)

## Original race

Suppose `api.owner` is Alice from January 1. Two equally trusted reports name Bob on January 2 and Carol on January 3. For this single-valued key, Carol should be current after both reports. An earlier implementation let both workers decide from Alice and then execute separate autocommitted queries.

```mermaid
sequenceDiagram
    participant A as Worker A
    participant G as Neo4j
    participant B as Worker B
    A->>G: Read current owner
    G-->>A: Alice
    B->>G: Read current owner
    G-->>B: Alice
    A->>G: Close Alice at Jan 2
    B->>G: Close Alice again at Jan 3
    A->>G: Create current Bob
    B->>G: Create current Carol
    Note over A,B: Both successors are current
```

Both decisions were individually plausible. The second close could overwrite the first end time. Both events could point to Alice. A crash between close and create could leave no current owner. The same race on an empty key required no close at all. Both workers read an empty set and chose ADD.

The root cause was a gap between reading state and committing the decision. Unique entity names and fact IDs permit distinct versions of the same logical fact. They cannot by themselves enforce a single current version.

## Write protocol at 0df0856

1. **Plan outside locks.** Extract and resolve claims. Snapshot all current fact IDs per subject and attribute, including sibling contexts. Evaluate rules and any judge calls against a working copy in message order.
2. **Claim the request.** Inside a managed write transaction, merge the unique request ID. Return a prior committed response for the same payload or reject conflicting reuse.
3. **Lock subjects in sorted order.** Merge each unique entity and increment its revision property to acquire a write lock. This works even when the attribute has no facts yet. The revision increment acquires the lock. The actual version check compares active fact IDs.
4. **Validate before mutating.** Re-read each affected attribute while holding the locks. On any mismatch, raise `StaleDecision`, roll back, release locks and replan using the already extracted claims. Ten unsuccessful attempts end in an error.
5. **Commit the message.** Close affected current versions, update dependency edges, insert facts, compute impacts, link audit events and save the serialized response in the same transaction. A failed write rolls the transaction back, including the request claim.

```mermaid
sequenceDiagram
    participant A as Worker A
    participant G as Neo4j
    participant B as Worker B
    A->>G: Read Alice and plan Bob
    B->>G: Read Alice and plan Carol
    A->>G: Lock API and validate Alice
    B->>G: Request API lock
    A->>G: Commit Alice to Bob with event
    G-->>B: Lock acquired, current ID is Bob
    B->>G: Roll back stale Alice plan
    B->>G: Read Bob and re-evaluate outside locks
    B->>G: Lock API and validate Bob
    B->>G: Commit Bob to Carol with event
```

If Carol wins first, the retry sees Bob's older effective date and records a rejection. Both schedules leave Carol current. Their histories legitimately differ. With two different `uses` targets, the second decision instead preserves the first target. The engine compares only matching normalized values for `uses` and `depends_on`.

## Historically reported results

The regression harness pauses two threads after both initial decisions. Each has a separate `MemoryMesh` instance. A shared store supplies independent transaction sessions on the real backend. Synthetic extraction removes model variability. The assertions require Carol alone to be current, three decisions including one replan, and two matching event IDs.

| Environment | Recorded result | What it demonstrates |
|---|---|---|
| Simulation before the fix | Insert and replacement both left Bob and Carol current | Forced interleaving reproduced both defects |
| Simulation after the fix | 50/50 inserts and 50/50 replacements passed | Pipeline retries under an in-memory transaction double |
| Disposable Neo4j 5.26, Phase 1 | 19/19 integration tests passed | Graph behavior, rollback, links, duplicate delivery and multi-value writes |
| Disposable Neo4j 5.26, repeated verification | 100/100 runs, 400/400 concurrency test executions passed | Repeated checks against the database backend |

`0df0856` identifies the implementation and tests. The separate Phase 1 completion summary reported 19 integration passes and 400 repeated database test passes (419 executions including repeats). No raw Neo4j run log is available in the repository to independently verify those counts. The simulation uses an in-process lock and copied state. Only the database run exercises Cypher and driver transactions. The separate [live evaluation](evaluation-report.md) runs isolated cases sequentially.

Failure injection covers closing a version, removing a dependency, inserting a fact, adding an edge, logging an event and persisting the response. The tests check prior state and retry the same ID. A database-only case interrupts the `CREATED` link and checks for residual nodes.

## Reproduce the tests

Use the [installation instructions](../README.md#install-and-run). For the Phase 1 implementation, use a separate checkout of `0df0856`. The linked files above follow the current branch. Run commands at the repository root in Bash with the virtual environment active.

```bash
export PYTHON_DOTENV_DISABLED=1 GROQ_API_KEY=offline
export MEMORYMESH_TEST_DISPOSABLE=no
python -m pytest -q tests/test_concurrent_writes.py -k simulated
files=()
for i in {1..50}; do files+=(tests/test_concurrent_writes.py); done
python -m pytest -q --keep-duplicates -k 'simulated and two_writers' "${files[@]}"
```

**Release correction check (offline).** With the tests and pipeline from `ed4e27f`, the repeated simulation above produced this sanitized pytest summary. Each copy selects one first insertion and one replacement. No Neo4j server or model was involved.

```text
100 passed, 1150 deselected in 0.81s
```

### Disposable Neo4j

Use Docker on the local machine. Start an empty container with a random loopback port, generated password and no host data mounts. Use a new shell for each sandbox. Stop if any setup step fails.

```bash
set -e
export MEMORYMESH_TEST_USERNAME=neo4j
MEMORYMESH_TEST_PASSWORD="$(python -c 'import secrets; print(secrets.token_hex(24))')"
export MEMORYMESH_TEST_PASSWORD
export MEMORYMESH_TEST_DISPOSABLE=yes
cid=$(NEO4J_AUTH="neo4j/$MEMORYMESH_TEST_PASSWORD" docker run -d --rm \
  -p 127.0.0.1::7687 -e NEO4J_AUTH neo4j:5.26-community)
trap 'docker stop "$cid" >/dev/null' EXIT
addr=$(docker port "$cid" 7687/tcp)
[[ "$addr" =~ ^127\.0\.0\.1:[0-9]+$ ]]
export MEMORYMESH_TEST_URI="bolt://$addr"
python - <<'PY'
import os, time
from neo4j import GraphDatabase
auth = (os.environ["MEMORYMESH_TEST_USERNAME"], os.environ["MEMORYMESH_TEST_PASSWORD"])
with GraphDatabase.driver(os.environ["MEMORYMESH_TEST_URI"], auth=auth) as driver:
    for attempt in range(60):
        try:
            driver.verify_connectivity()
            break
        except Exception:
            if attempt == 59:
                raise
            time.sleep(2)
PY
```

Run the integration selection and repeated races in the same shell. Check that the database cases actually execute. The selector includes both first-write and replacement variants, duplicate delivery and multi-valued insertion.

```bash
python -m pytest -q -rs tests/test_graph_store.py tests/test_concurrent_writes.py \
  -k 'test_graph_store or neo4j or partial_audit_links'
for i in {1..100}; do
  python -m pytest -q -rs tests/test_concurrent_writes.py \
    -k 'neo4j and (two_writers or concurrent_delivery or concurrent_multivalue)'
done
```

Exit the shell to trigger cleanup. The fixture refuses foreign nodes and resets its own data between tests. Do not share the instance with another runner. Discard the container after an interrupted test.

## Limits of the evidence

- The barrier forces one specific collision under two threads. There is no measured throughput or guarantee under process crashes, cluster failover or sustained contention.
- All cooperating writers must use the pipeline. A direct store write can bypass version checks. Existing duplicates are not repaired.
- Replanning reuses extraction and name resolution. The vocabulary snapshot can age. A concurrent duplicate can incur extra model calls even when its database write is deduplicated.
- Locks cover whole subjects. Hot subjects can exhaust the retry bound. Request records retain payloads and responses indefinitely, so plan storage and privacy controls before using real messages.
