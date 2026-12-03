# Learning Log – MemoryMesh

Simple notes on what I learned while building this project.

---

## Day 1 – Setup and foundation

### Project setup
- **venv** – Each project gets its own Python, so libraries from different projects don't clash.
- **requirements.txt** – A list of libraries. Anyone can set up the project with one command: `pip install -r requirements.txt`.
- **Git commit** – A save point. If something breaks, I can go back.
- **.gitignore** – Tells Git which files never go to GitHub (`.env`, `.venv`, `__pycache__`).
- **.env vs .env.example** – `.env` holds my real keys and stays on my laptop. `.env.example` is an empty template that goes to GitHub.
- **Never share keys** – Not in code, not in chat, not on GitHub. If a key leaks, delete it and make a new one.

### LLM lessons
- **Models get retired** – Keep the model name in `.env`, so switching is a one-line change.
- **404 model_not_found** – The key works. Only the model name is wrong.
- **Reasoning models** (like gpt-oss) think before answering, and the thinking uses `max_tokens`. Empty answer? Give more tokens and check `finish_reason`.

### Reading errors
- Read a traceback **from the bottom up**: error type → file → line number.
- `NameError` – a variable was used before it was created, or it is misspelled.
- `ImportError: cannot import name` – the class or function doesn't exist in that file yet.
- Python is **case-sensitive**: `startswith`, not `StartsWith`.
- `python -m folder.file` uses dots, not slashes.

### Fact schema (Pydantic)
- A **Fact** = subject + attribute + value (+ context), e.g. `server_a | python_version | 3.12`.
- Extra fields come from the problem statement: when it was true (`valid_from`, `valid_to`), where it came from (`source`), how much I trust it (`confidence`), and whether it is true now (`status`).
- **Class** = blank form. **Object** = filled form.
- **Pydantic** checks every form and blocks bad data at the entry point.
- **Enum** = a dropdown with fixed options. No typos possible.
- **field_validator** cleans or checks one field (e.g. "Server A" → `server_a`).
- **model_validator** checks fields against each other (e.g. end date can't be before start date).
- **Fact key** = `(subject, attribute, context)`. Same key + different value = possible conflict.

### Test cases
- **pytest tests** check that the code works (pass/fail).
- **Conflict cases** are the answer key that measures accuracy (a percentage).
- **The four decisions:**
  - **Replace** – the old fact is no longer true (Python 3.10 → 3.12).
  - **Modify** – the new info makes the old fact more exact ("Mumbai" → "Andheri DC, Mumbai").
  - **Coexist** – both are true in different situations (staging vs production).
  - **Reject** – the new info can't be trusted (unknown source, impossible value, old date).

---

## Day 2 – Fact extraction

### Extractor
- The extractor turns a sentence into Facts using the Groq LLM.
- **The LLM gives the content, my code gives the trust.** The LLM only returns subject, attribute, value and context. Time, source and confidence are set by code, because LLMs can make things up.
- **Two layers of safety:** JSON mode makes the LLM return JSON, and Pydantic checks its shape. If it fails, retry.
- **temperature=0** gives the same answer every time, which makes testing reliable.

### Measuring accuracy
- Split accuracy by field (subject, attribute, context, value) to see exactly where it fails.
- **Key accuracy matters most.** A wrong key means a missed conflict.
- Save every version's result in its own file to show progress.

### Improving: v1 75% → v2 95%
- **Problem 1:** The LLM didn't know existing names, so it made up new ones (`ci` instead of `ci_pipeline`).
  **Fix:** Give it the list of existing subject and attribute names.
- **Problem 2:** The LLM confused the situation with the system ("mobile app" became the subject).
  **Fix:** A clear rule in the prompt ("for mobile", "in staging" = context) plus new examples.
- **Never put test cases in the prompt.** That is data leakage, which is like cheating on the exam.
- **Trade-off:** Accuracy went up, but latency went from 0.6s to 1.8s. Always note what an improvement costs.
- Some "failures" are only different wording ("2 am" vs "02:00"). Be honest about them; don't hide them.

### Entity resolver
- A code safety net after the LLM. It maps a new name to an existing name if they clearly mean the same thing.
- Rules: same words in a different order → match. One name inside the other (`ci` → `ci_pipeline`) → match. Small typo → match.
- **A wrong match is worse than a missed match.** So `server_a` and `server_b` are never merged, and if two names could fit, don't guess.
- Write tests for "should NOT match" cases too.
- I chose simple word matching instead of embeddings: fast, no heavy libraries, and enough for this size. Embeddings would make sense for millions of names.

---

## Day 3 – Memory graph (Neo4j)

### Graph basics
- A **graph** has **nodes** (things) and **relationships** (links between things).
- **Cypher** is Neo4j's query language. `CREATE` makes data, `MATCH` finds data, `SET` changes data, `DETACH DELETE` removes a node with its links.
- **My design:** `(:Entity)-[:HAS_FACT]->(:Fact)`. Entity and Fact are separate nodes because one entity has many facts, and dependencies connect entities, not facts.
- **Facts are never deleted.** An old fact becomes `historical` and gets a `valid_to` date. That is what makes history and time travel possible.

### Roles in the system
- **Neo4j remembers** (stores and finds data, makes no decisions).
- **The decision engine thinks** (decides replace / modify / coexist / reject).
- **The UI shows** (displays memory, history and reasons).
- Keeping these separate makes each part easy to test and easy to swap.

### GraphStore class
- All database code lives in one class (**separation of concerns**). The rest of the project calls `store.add_fact(...)` and never writes Cypher.
- **Always pass values as `$parameters`, never with f-strings.** f-strings allow injection attacks that could delete the whole database.
- **MERGE** = find it, or create it if missing (used for Entity, so `server_a` exists only once). **CREATE** = always make a new one (used for Fact).
- **Constraints** keep names and ids unique. **Indexes** make lookups fast as memory grows.
- **Fixture** (pytest) = setup before a test (clean database) and cleanup after it.

### Time travel and dependencies
- **Time travel rule:** a fact was true on a date if `valid_from <= date < valid_to` (or `valid_to` is empty), and it was never rejected.
- **Dependencies:** one relationship type `DEPENDS_ON`, with the kind (`runs_on`, `uses`) stored as a property, because Cypher can't take a relationship type as a parameter.
- **`*1..3`** finds chains of 1 to 3 steps in one query (`checkout_page → web_app → server_a`). This multi-hop search is the main reason to use a graph database.

### Event log (audit trail)
- Every decision is saved as an **Event** node: what came in, what was decided, why, and by which method (rule or LLM judge).
- Events link to facts with `CREATED` and `AFFECTED`, so any fact can be traced back to the decision that made it.
- **UNWIND** = loop over a list inside the query. **OPTIONAL MATCH** = return null instead of dropping the row. **collect()** = gather values into a list.

### Demo data
- `demo_seed.json` is the starting memory of **ShopKart**, a made-up online shop: 12 facts and 7 dependencies.
- Each seed fact is set up so a demo message can challenge it and show one of the four decisions.
- Seed dates are old on purpose, so demo messages are clearly newer.
- Running `pytest` wipes the database, so run `python -m scripts.seed_demo` again afterwards.

### Debugging lessons from Day 3
- **Indentation decides ownership.** A method at 8 spaces instead of 4 ends up inside another method and disappears from the class. `grep -n "def "` shows all indentation at once.
- **`missing 1 required positional argument: 'self'`** = I used the class (`GraphStore`) instead of an object (`GraphStore()`).
- **`KeyError: 'x'`** = the dictionary has no key `x`.
- **Where the error shows is not always where the bug is.** The error was on `dep["target"]`, but the bug was the loop above it (`data["facts"]` instead of `data["dependencies"]`). Rule out suspects one by one.