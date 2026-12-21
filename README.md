# 🧠 MemoryMesh

[![tests](https://github.com/ravicoder01/memorymesh/actions/workflows/tests.yml/badge.svg)](https://github.com/ravicoder01/memorymesh/actions/workflows/tests.yml)

### 🔴 Live demo: **[memorymesh-ravi.streamlit.app](https://memorymesh-ravi.streamlit.app/)**

**Conflict-aware long-term memory for AI agents.**
MemoryMesh knows what is true now, what was true before, what to reject, and why.

> SNH'26 SpectoV National Hackathon · AI Track · **SNH-AI-03 (MemoryMesh: Conflict-Aware Long-Term AI Memory)** · Solo build by **Ravi Raj**

| | |
|---|---|
| 🔴 **Live demo** | **[memorymesh-ravi.streamlit.app](https://memorymesh-ravi.streamlit.app/)** — reset is restricted to disposable local demo graphs |
| 📊 **Headline result** | **98% decision accuracy on 50 fresh held-out cases**, frozen in git before the first run (100% on the 30-case test set) |

---

## The problem

AI agents increasingly keep memories about users, systems and tasks. Most memory systems treat memory as
*store → retrieve → generate*. Real information is messier: it becomes **outdated**, **contradictory**,
**duplicated**, **context-dependent** and only **partly reliable**.

A typical vector-store memory that is told *"Server A uses Python 3.10"* and later *"Server A was migrated to
Python 3.12"* simply keeps both, and the agent may answer with either. It also cannot say which one came from
a trustworthy source, or what was true last month.

## The solution

MemoryMesh is a memory layer that sits behind any AI assistant. For every new message it:

1. **Extracts** structured facts (`subject · attribute · value · context`) with an LLM.
2. **Resolves** names to existing entities (`srvr-a` → `server_a`).
3. **Decides** what to do with each fact: **ADD**, **REPLACE**, **MODIFY**, **COEXIST** or **REJECT** —
   with a hybrid engine of ordered rules plus an LLM judge for ambiguous cases.
4. **Stores** it in a **temporal knowledge graph** (Neo4j): nothing is deleted, old facts become history
   with a validity window.
5. **Logs** every decision with its reason (audit trail) and raises **impact alerts** for dependent systems.

And it answers questions with **context-aware, time-aware retrieval**, citing its sources.

**Target users:** teams building AI assistants and agents that must keep long-term memory about changing
things — DevOps/IT assistants, customer support bots, personal and campus assistants.

The demo uses **ShopKart**, a made-up online shop with servers, databases and services.

---

## Features (mapped to the problem statement)

| Required output | How MemoryMesh delivers it |
|---|---|
| **Memory graph** | Neo4j graph of entities, facts and dependencies; interactive view in the UI |
| **Contradiction engine** | 7 ordered rules + LLM judge → ADD / REPLACE / MODIFY / COEXIST / REJECT, each with a reason |
| **Temporal reasoning** | Every fact has `valid_from` / `valid_to`; "as of" queries; time-travel slider in the UI |
| **Provenance tracker** | Source, trust score and original message stored on every fact; per-entity provenance table |
| **Context-aware retrieval** | `ask()` answers using current, past ("as of"), or full-history facts, filtered by context, with citations |
| **Conflicting-information demo** | 6-message demo story that triggers every decision type |
| **Dependency relationships** *(also asked for)* | `runs_on` / `uses` edges; multi-hop impact alerts (`server_a → web_app → checkout_page`) |

**Demo story** (click in order in the app):

| Message | Source | Decision |
|---|---|---|
| Server A has been migrated to Python 3.12. | deploy log | **REPLACE** + impact alert (web_app, checkout_page) |
| Server A is in the Andheri data center in Mumbai. | user | **MODIFY** (adds detail to "mumbai") |
| Mobile app tokens for the auth service expire after 30 days. | document | **COEXIST** (web: 15 min, mobile: 30 days) |
| I think server A still runs Python 2.7? | unknown | **REJECT** (source far less trusted than memory) |
| web-app has been moved to server B. | deploy log | **REPLACE** — the dependency edge moves to `server_b` |
| redis-cache maxmemory is 8TB. | user | **REJECT** by the LLM judge ("likely a typo for GB") |

---

## Architecture

```mermaid
flowchart LR
    M[Message + source] --> E[Fact extractor<br/>Groq LLM + Pydantic]
    E --> R[Entity resolver<br/>word matching]
    R --> D{Decision engine}
    D -->|7 ordered rules| RU[Rules]
    D -->|only if unsure| J[LLM judge]
    RU --> A[Apply to graph]
    J --> A
    A --> G[(Neo4j temporal graph<br/>facts · dependencies · events)]
    A --> I[Impact alerts]
    Q[Question] --> P[Query planner LLM] --> G
    G --> AN[Answer LLM<br/>cites facts only]
    G --> UI[Streamlit UI]
```

**Graph model**

```
(:Entity {name})-[:HAS_FACT]->(:Fact {attribute, value, context, valid_from, valid_to,
                                       status, source, source_detail, confidence})
(:Entity)-[:DEPENDS_ON {relation: runs_on | uses}]->(:Entity)
(:Event {decision, reason, method, message, time})-[:CREATED|AFFECTED]->(:Fact)
```

**Design choices**

- **Rules first, LLM judge second.** Rules are fast, free, repeatable and explainable; they made 84–90% of
  decisions in every evaluation set. The judge handles plausibility questions rules can't ("8TB for a Redis
  cache?"), and falls back to REJECT (keep memory unchanged) if it fails.
- **The LLM gives content, code gives trust.** The extractor only returns subject/attribute/value/context.
  Time, source and confidence are set by code, so a hallucinating LLM can't mark something as trusted.
- **Nothing is deleted.** Replaced facts become `historical` with a `valid_to` date; rejected facts are kept
  with status `rejected` for provenance. This is what makes history and time travel possible.
- **Sanity checks before trust.** A trusted source can still send an impossible value (a buggy deploy
  script writing "port 0"). Rule 7 only fires if the value passes cheap checks (valid port, % ≤ 100,
  size ≤ 1 PB, no negative counts, real dates); otherwise the judge decides. No LLM cost for normal values.
- **Graph database** because impact analysis is a path query: `-[:DEPENDS_ON*1..3]->` finds every dependent
  system in one query.
- **Safety:** all Cypher uses parameters (no string building), user text is HTML-escaped in the UI, secrets
  live only in `.env`.

**Decision rules (in order)**

| # | Rule | Decision |
|---|---|---|
| 1 | No fact yet for this subject + attribute | ADD |
| 2 | Facts exist, but only for other contexts | COEXIST |
| 3 | Message is older than what memory already holds | REJECT |
| 4 | Same value again | MODIFY (confirm) |
| 5 | Source trust is ≥ 0.3 below memory's | REJECT |
| – | Value fails a sanity check (port, %, size, negative count, invalid date) | → LLM judge |
| 6 | New value keeps the old value as a whole word and adds detail (`postgres` → `postgres 15`; but `20.1` → `20.11` is a new version) | MODIFY |
| 7 | Newer and at least as trusted | REPLACE |
| 8 | Otherwise | → LLM judge (replace / modify / reject) |

Source trust: deploy log 0.95 · monitoring 0.90 · user 0.75 · document 0.60 · unknown 0.30.
Multi-valued attributes (`uses`, `depends_on`) only conflict with the same value, so an app can use many services.

---

## Results

All numbers come from real runs of the scripts in [`evaluation/`](evaluation/); raw outputs are in
[`evaluation/results/`](evaluation/results/).

### End-to-end (message → extract → resolve → decide → graph), current engine (v2)

| Set | Cases | Decision accuracy | State accuracy* | Decided by rules / judge |
|---|---|---|---|---|
| Dev (rules were built on these) | 20 | 100% | 100% | 18 / 2 |
| Test (held out) | 30 | 100% | 96.7% | 27 / 3 |
| **Fresh (held out, written for v2)** | **50** | **98.0%** | **90.0%** | 42 / 8 |
| ↳ normal | 35 | 100% | 88.6% | 30 / 5 |
| ↳ deliberately hard | 15 | 93.3% | 93.3% | 12 / 3 |
| Stress (used for v1 error analysis, see below) | 70 | 98.6% | 94.3% | 60 / 10 |

\* *State accuracy* checks the memory itself after the decision (old values gone or kept as expected,
exactly one new value), not just the decision label. It caught a case where the label was right for the
wrong reason.

The 30 hard cases cover multi-fact messages, implicit subjects ("the cert", "login tokens"), typos and slang
("srvr-a upgrded to py 3.13"), replace-vs-modify edge cases, and implausible values from trusted sources.

Average latency: ~2–4 s per message end-to-end (LLM calls). Rule decisions take well under 1 ms; an LLM judge
decision takes ~1 s.

### From v1 to v2: error analysis, then a fresh test

v1 scored **93% decision / 92% state accuracy on 100 held-out cases** (test + stress). I went through every
stress failure and grouped them into four categories (table below). Two were in the decision engine, so I
fixed those in v2: sanity checks before rule 7, and version-aware comparison in rule 6.

Once the stress set had been used for error analysis it no longer counts as held out. So I wrote 50 new cases
with new entities, committed them ([`835075e`](https://github.com/ravicoder01/memorymesh/commit/835075e))
**before** the first run, and evaluated v2 on them. Dev and test results did not change (no regressions).

| | v1 | v2 |
|---|---|---|
| Test (30, held out) | 100% | 100% |
| Stress (70) | 90.0% | 98.6% *(used for error analysis)* |
| Fresh (50, held out) | – | **98.0%** |

### Extraction improvements

| Version | Change | Key accuracy (subject + attribute + context) |
|---|---|---|
| v1 | Baseline prompt | 75% |
| v2 | Subject-vs-context rule, known names, new few-shot examples | 95% |
| v3 | + entity resolver (no regressions) | 95% |
| v4 | + schema-aware prompt (which subject owns which attribute), `runs_on` naming rule | 95% |

Test cases were never used as prompt examples (no data leakage).

### Known limitations

| Category | Example | Effect | Status |
|---|---|---|---|
| **Implausible values from equally trusted sources** | deploy log says "port 0"; SLA "140%" | Memory accepts a wrong value | **Fixed in v2** for impossible values (sanity checks → judge). **Still open** for values that are possible in general but not for this device: "2TB of RAM" on a Raspberry Pi (`reject_fh10`). Next: per-entity-type limits |
| **Replace vs modify for versions** | `20.1 → 20.11` labelled MODIFY | Label wrong, memory still correct | **Fixed in v2** (whole-word comparison) |
| **Detail dropped during extraction** | "DBA team in Bengaluru" → "dba team" | Memory less precise | Open. Next: keep qualifiers inside the value; second-pass check |
| **Names for brand-new entities** | `hosted_on` vs `platform`, `grafana` vs `grafana_dashboards` | Fact is stored, but under a name a later question may not use | Open (main cause of the fresh set's state misses). Next: canonical attribute names per entity type |

Other honest notes:
- The fresh set is the fair estimate for v2, because the stress set was used for error analysis.
- When a fact is only confirmed (same value again), the decision is right but the state check counts it as a
  miss, because it expects a changed value. This affects 3 cases and is a limit of the metric.
- Evaluation cases were drafted with AI assistance and reviewed by hand. They cover one domain
  (IT infrastructure); a larger and more varied set is the next step.
- Entity colours in the graph view are chosen from names (e.g. `server_*`), which is a demo shortcut.

---

## Using MemoryMesh in any assistant

The engine does not depend on the IT domain; only the extractor prompt does. An assistant needs two calls:

```python
from src.pipeline import MemoryMesh
from src.schema import SourceType

mesh = MemoryMesh()

# 1. Write: every incoming message
mesh.process_message("I switched my branch from CSE to AI&ML.", SourceType.USER)

# 2. Read: before answering
answer = mesh.ask("Which branch am I in?")
print(answer.text)        # "You are in AI&ML [1]."
print(answer.facts)       # the facts it used, with source and dates
```

For a **campus assistant** the same engine would REPLACE a hostel change, keep exam roll number and library
ID side by side (COEXIST), REJECT a rumour that contradicts the college portal, and answer "which subjects did
I have last semester?" with time travel. Making the extractor prompt configurable per domain is on the roadmap.

---

## Scalability notes

- Constraints on entity names and fact ids, and an index on `(attribute, status)`, keep lookups fast as the
  graph grows.
- Rules handle ~90% of decisions without an LLM call, which keeps cost and latency low.
- Today the extractor prompt includes all known names; for large memories it should include only names
  similar to the message (e.g. via embeddings), keeping prompts small.
- The pipeline is stateless apart from Neo4j, so several workers can process messages in parallel.

---

## Tech stack

Python 3.12 · Pydantic · Groq API (`openai/gpt-oss-120b`) · Neo4j AuraDB (Cypher) · Streamlit · pyvis · pandas · pytest

## Project structure

```
src/
  schema.py              Fact, Decision, DecisionEvent, ConflictCase models
  llm.py                 shared Groq client + JSON helper
  ingestion/extractor.py LLM fact extraction (JSON mode + validation + retries)
  ingestion/resolver.py  entity / attribute / context name matching
  reasoning/rules.py     7 ordered decision rules
  reasoning/plausibility.py  sanity checks (ports, %, sizes, dates)
  reasoning/judge.py     LLM judge with fail-safe fallback
  reasoning/engine.py    rules first, judge if unsure
  storage/graph_store.py Neo4j: facts, history, time travel, dependencies, events
  pipeline.py            MemoryMesh: process_message() and ask()
  retrieval.py           context-aware, time-aware question answering
app/streamlit_app.py     UI: Teach, Ask, Memory graph, Time travel, Audit trail, Evaluation
data/                    demo seed + dev (20), test (30), stress (70) and fresh (50) cases
evaluation/              extraction, decision and end-to-end evaluation scripts + results
scripts/                 demo seeding and try-out scripts
tests/                   pytest regressions with opt-in Neo4j integration tests
```

## Run it locally

```bash
git clone https://github.com/ravicoder01/memorymesh.git
cd memorymesh
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # add your Groq key and Neo4j AuraDB credentials

python -m scripts.check_connections   # Groq + Neo4j OK?
streamlit run app/streamlit_app.py
```

### Concurrent ingestion

Pass a stable, globally unique `request_id` to `MemoryMesh.process_message` for
each logical delivery. Retries must reuse the message, source and explicit
timestamp (or consistently omit the timestamp). Without an ID, each call is
a new delivery. Replay responses are stored in the graph with no automatic expiry.
The first write runs `GraphStore.setup()` and needs permission to create missing
constraints and indexes. Run all writers on the same pipeline version.
Direct store methods are for setup and do not implement the pipeline's concurrency protocol.

### Tests and demo reset

`python -m pytest -q` skips real graph tests by default. To enable them, use
a dedicated empty disposable local Neo4j instance. Set the following variables
in the test process, using its own credentials and port.

```bash
export MEMORYMESH_TEST_URI=bolt://127.0.0.1:17687
export MEMORYMESH_TEST_USERNAME=neo4j
export MEMORYMESH_TEST_PASSWORD='<disposable password>'
export MEMORYMESH_TEST_DISPOSABLE=yes
python -m pytest -q
python -m evaluation.e2e_eval  # calls Groq and writes evaluation/results/e2e_v3.json
```

Use a separate local instance and the equivalent `MEMORYMESH_DEMO_*`
variables for `python -m scripts.seed_demo` and Streamlit demo mode.
The normal store refuses reset. Sandbox resets delete only owned nodes and
refuse graphs containing unrelated nodes. If a test process is killed, discard
its disposable instance before starting a new run.

---

## AI and third-party disclosure

- **AI assistance:** I used an AI coding assistant (Claude) while building this: for code, prompts, the UI,
  this README, and for drafting evaluation cases, which I reviewed by hand. I made the design decisions, ran
  every evaluation myself, and can explain every part of the implementation
  (see [`LEARNING.md`](LEARNING.md), my build log).
- **Models and APIs:** Groq API with `openai/gpt-oss-120b` for extraction, judging and answering.
- **Services:** Neo4j AuraDB Free (graph database), Streamlit (UI and hosting).
- **Libraries:** pydantic, groq, neo4j, python-dotenv, streamlit, pandas, pyvis, pytest.
- **Data:** All data is synthetic. ShopKart is a made-up company; no real company or personal data is used.
- **Prior work:** No code from earlier projects was reused; everything was written during the hackathon
  build phase, as the commit history shows.

## Author

**Ravi Raj** · B.Tech CSE (AI & ML), IILM University ·
[GitHub](https://github.com/ravicoder01) · [LinkedIn](https://linkedin.com/in/raviraj12)
