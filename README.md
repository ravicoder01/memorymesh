# MemoryMesh

**Conflict-aware long-term memory for AI agents** · SNH'26 SpectoV National Hackathon · AI Track · SNH-AI-03

[Streamlit demo](https://memorymesh-ravi.streamlit.app/) · [Concurrency case study](docs/concurrency-case-study.md) · [Evaluation report](docs/evaluation-report.md) · [Build log](LEARNING.md)

## The problem

A deployment moves an API from server A to server B. An older document still says A, and staging still runs there. An assistant that retrieves all three statements can give a plausible but wrong answer. MemoryMesh records which claim applies to which environment, when it applies, and why a new message changed or preserved it.

In the live run at `9d3c809`, **190/190 decision labels matched and 174/190 complete current fact sets matched**. The 16 discrepancies illustrate why choosing the expected action alone cannot establish correct memory.

## Architecture

```mermaid
flowchart TD
    M[Message, source and effective time] --> R{Saved request?}
    R -->|Same ID and payload| P[Return stored response]
    R -->|New| X{Local parser recognizes claim?}
    X -->|Yes| N[Resolve subject, attribute, context and targets]
    X -->|No| G[Groq extraction and validation]
    G --> N
    N --> S[Read current facts and plan changes]
    S --> D{Rules decisive?}
    D -->|No| J[Groq judge or rejection fallback]
    D -->|Yes| T
    J --> T[Claim request and lock subjects in Neo4j]
    T --> V{Active fact IDs unchanged?}
    V -->|No| B[Roll back stale plan]
    B --> S
    V -->|Yes| C[Commit facts, dependencies, events and response together]
    C --> P
    Q[Question] --> L[Groq query plan]
    L --> F[Neo4j current, as-of or history read]
    F --> A[Answer with retrieved evidence]
```

The [pipeline](src/pipeline.py) loads graph vocabulary before extraction. It resolves attributes against the identified subject, recovers qualifiers for single-fact messages and plans a batch in message order. Later claims in the same message see earlier planned changes. The diagram shows the normal write path. A concurrent replay can also return the winner's response at the transactional request check.

## Rules-first decisions

The [engine](src/reasoning/engine.py) compares a single-valued claim with current facts for its subject and attribute. For `uses` and `depends_on` it first filters by normalized value, so distinct targets can remain active together.

| Action | Typical trigger | Effect on memory |
|---|---|---|
| ADD | No matching fact | Create a current version |
| COEXIST | Matching attribute in a different context | Preserve both contexts |
| REJECT | Older claim, suspicious device RAM jump or substantially lower trust | Keep current state and record the rejected claim |
| MODIFY | Equivalent quantity, confirmation or added detail | Close the affected version and preserve relevant qualifiers |
| REPLACE | Changed value from an equally or more trusted source | Close the affected version and insert its successor |

[Rules](src/reasoning/rules.py) run in order. New keys and new contexts can bypass plausibility checks. In an existing context, older claims are rejected before equivalence checks. After checking equivalence, a trust drop greater than 0.3 can trigger rejection. Plausibility warnings and unresolved conflicts go to the [judge](src/reasoning/judge.py), which can replace, modify or reject. Exhausted judge attempts yield a recorded fallback rejection. Extraction and answering can still use Groq even when rules settle a decision.

## Temporal memory and concurrent writes

An `Entity` owns versions through `HAS_FACT`. Each `Fact` carries a value, context, source, confidence, status and validity interval. A replacement ends the old interval at the new effective time. As-of reads include the start and exclude the end. They exclude rejected facts, while history includes them. `DEPENDS_ON` supports impact queries up to three hops. `Event` nodes link to created and affected facts.

One message commits in one managed Neo4j write transaction. The pipeline locks subjects in sorted order and validates the set of active fact IDs for each affected subject and attribute. A stale plan rolls back and is recomputed outside the locks, with at most ten planning attempts. Model calls stay outside the transaction. See the [two-worker trace and rollback tests](docs/concurrency-case-study.md).

Pass a stable, globally unique `request_id` for retries. Reuse the same message, source and timestamp representation, or consistently omit the timestamp. A matching replay returns the stored response. A different payload under the same ID raises an error. Omitting the ID treats each call as a new delivery.

## Install and run

Use Python 3.12, a dedicated Neo4j database and a Groq account for model-backed paths. Run these commands from a shell with Git installed.

```bash
git clone https://github.com/ravicoder01/memorymesh.git
cd memorymesh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

Set `GROQ_API_KEY` in the ignored `.env` file. The template defaults to `GROQ_MODEL=openai/gpt-oss-120b`, the model used for Phase 2. If you already have a `.env` file, update that setting manually. Set `NEO4J_URI`, `NEO4J_USERNAME` and `NEO4J_PASSWORD` for an isolated development graph. The first write needs permission to create missing indexes and uniqueness constraints. Keep credentials local. Model requests can send messages and graph context to Groq and may incur charges.

Start the UI with `streamlit run app/streamlit_app.py`, or run this Python example on an empty development graph.

```python
from src.pipeline import MemoryMesh
from src.schema import SourceType

mesh = MemoryMesh()
try:
    result = mesh.process_message(
        "The API runs on server B.", SourceType.DEPLOY_LOG,
        request_id="example-deployment-001",
    )
    print([item.result.decision.value for item in result])
    print(mesh.ask("Where does the API run?").text)
finally:
    mesh.store.close()
```

The normal store refuses resets. For a resettable demo, use another empty local container following the [disposable setup](docs/concurrency-case-study.md#disposable-neo4j). Substitute `MEMORYMESH_DEMO_` for `MEMORYMESH_TEST_` in the environment variable names. Run `python -m scripts.seed_demo` and Streamlit in that shell. Seeding resets owned demo data.

## Testing and results

Run the default suite without a graph or live API calls. The placeholder satisfies client initialization. Real database tests skip unless explicitly enabled.

```bash
PYTHON_DOTENV_DISABLED=1 MEMORYMESH_TEST_DISPOSABLE=no GROQ_API_KEY=offline python -m pytest -q
```

[Real and simulated concurrency instructions](docs/concurrency-case-study.md#reproduce-the-tests) · [Evaluation procedure and all 190 cases](docs/evaluation-report.md)

| Live dataset | Cases | Decision | Legacy state | Strict state |
|---|---:|---:|---:|---:|
| Dev | 20 | 100% | 100% | 85.0% |
| Test | 30 | 100% | 100% | 96.7% |
| Stress | 70 | 100% | 100% | 88.6% |
| Fresh | 50 | 100% | 100% | 92.0% |
| Unseen | 20 | 100% | 100% | 100% |
| **Total** | **190** | **100%** | **100%** | **91.6%** |

The unseen set was frozen before Phase 2 changes. It contains 20 author-written synthetic cases. The other 170 had appeared in earlier experiments. The [historical live results](evaluation/results/e2e_v3.json) and [offline comparison](evaluation/PHASE2.md) retain their original scoring and denominators.

## Known limitations

- Strict scoring found wording differences, extra facts, a dependency naming error and lost context. It does not validate every historical interval or audit edge.
- Current reads use status. Future-effective writes can appear immediately. Equal timestamps have no independent tie-breaker, and late corrections do not rebuild history.
- Subject locks can serialize independent attributes. Direct storage calls bypass the pipeline protocol. Replay records have no automatic expiry. Concurrent duplicate requests may both perform inference before one wins the commit.
- This is a research prototype. Two-worker regressions and isolated cases do not establish production performance, cluster failover behavior or accuracy on real customer data.

## Project credits

**Ravi Raj** · B.Tech CSE (AI & ML), IILM University · [GitHub](https://github.com/ravicoder01) · [LinkedIn](https://linkedin.com/in/raviraj12)

The original hackathon build used Claude for coding, prompts, UI, documentation and drafting synthetic evaluation cases. Codex assisted with subsequent engineering and release documentation. ShopKart is fictional. The project uses Neo4j, Groq, Streamlit, Pydantic, pandas, pyvis, python-dotenv and pytest.
