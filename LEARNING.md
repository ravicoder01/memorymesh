# Learning Log – MemoryMesh

Notes I wrote while building this project, step by step.

## Day 1 – Setup and foundation

- **venv:** Gives every project its own Python environment, so dependencies don't clash.
- **.gitignore:** Keeps secrets (`.env`) and junk files (`.venv`, `__pycache__`) out of GitHub. A commit is a save point.
- **.env vs .env.example:** Secrets live in `.env` (gitignored). `.env.example` is a template that shows which keys are needed.
- **requirements.txt:** Lets anyone recreate the environment with one command. Test connections on day 1 to catch setup mistakes early.
- **Model deprecation:** LLM providers retire models. Keep the model name in `.env`, so switching is a one-line change. A 404 `model_not_found` means the key works and only the model name is wrong.
- **Reasoning models:** Models like gpt-oss "think" before answering, and that thinking counts towards `max_tokens`. If the output is empty, check `finish_reason`.
- **Reading errors:** Read a traceback from the bottom up: error type, then file and line number. `NameError` = a variable was used before it was created, or is misspelled.
- **Python is case-sensitive:** Built-in methods are lowercase (`startswith`, not `StartsWith`).
- **Pydantic:** Stops bad data at the entry point. Field validators clean one field. A model validator checks fields against each other after the object is built.
- **Fact key:** `(subject, attribute, context)`. Two facts with the same key are about the same thing, so a different value is a possible contradiction.
- **Two kinds of tests:** pytest tests check that the code works (pass/fail). Conflict cases are the answer key used to measure the system's accuracy.
- **The four decisions:** Replace = the old fact is no longer true. Modify = the new info makes the old fact more precise. Coexist = both are true in different contexts. Reject = the new info is not trustworthy.

## Day 2 – Fact extraction

- **LLM gives content, code gives trust:** The LLM only extracts subject, attribute, value and context. Time, source and confidence are set by code, because LLMs can hallucinate.
- **Two layers of safety:** JSON mode makes the LLM return valid JSON. Pydantic checks that the JSON has the right shape, and we retry if it doesn't.
- **temperature=0:** Makes the output repeatable, which matters for testing and evaluation.
- **Consistent naming:** The LLM can name the same thing differently (`os` vs `os_version`). Passing existing attribute names in the prompt keeps names consistent.