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