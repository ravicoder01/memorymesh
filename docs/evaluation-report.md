# MemoryMesh live evaluation

**190 cases · 190 matching decisions · 174 matching current fact sets**

The December 22–23, 2026 run evaluated commit `9d3c809` against disposable Neo4j with Groq `openai/gpt-oss-120b` available for extraction and judging. The run includes cases resolved entirely by local code. Results below come from saved outputs. No failures were excluded or rescored.

## Dataset results

| Dataset and inputs | Cases | Decision | Legacy state | Strict state | Cases using Groq |
|---|---:|---:|---:|---:|---:|
| [Dev](../data/conflict_cases.json) | 20 | 20/20 | 20/20 | 17/20 (85.0%) | 20 |
| [Test](../data/test_cases.json) | 30 | 30/30 | 30/30 | 29/30 (96.7%) | 26 |
| [Stress](../data/stress_cases.json) | 70 | 70/70 | 70/70 | 62/70 (88.6%) | 61 |
| [Fresh](../data/fresh_cases.json) | 50 | 50/50 | 50/50 | 46/50 (92.0%) | 39 |
| [Unseen](../data/phase2_unseen.json) | 20 | 20/20 | 20/20 | 20/20 (100%) | 5 |
| **All** | **190** | **190/190 (100%)** | **190/190 (100%)** | **174/190 (91.6%)** | **151** |

### Independent holdout

The author froze the unseen messages and expectations in `6a67816` before the Phase 2 implementation. There are four cases for each of ADD, MODIFY, REPLACE, COEXIST and REJECT. All 20 passed each metric. Five used Groq extraction, and rules selected all 20 actions. This small, synthetic holdout was separate from the earlier 170 cases. It provides no independent third-party validation. The earlier sets, including Fresh, had already been used for measurement or error analysis and scored 154/170 (90.6%) on strict state.

## What each score measures

The [evaluator](../evaluation/e2e_eval.py) resets the owned test graph per case, seeds the supplied facts, processes one message at its supplied time and source, then reads current facts. Each case has equal weight. Subgroups such as hard Fresh cases are counted only once.

1. **Decision** checks the action label for the first processed fact matching the expected subject and attribute. If none matches it selects the first output, or records no decision for empty output. A label can match despite a wrong key or context.
2. **Legacy state** checks normalized values for the target subject and attribute. Rejection preserves the old multiset. Replace and modify require one changed value. Add and coexist require one more value while retaining old values. This can accept the wrong new value.
3. **Strict state** builds the expected current fact set from the seed and expected action. It compares multisets of subject, attribute, context and value across the graph, plus the target's expected current values. Matching preserves duplicate counts, folds case and whitespace, normalizes dependency separators and converts supported [time and byte units](../src/quantities.py). It does not compare timestamps, provenance, dependency edges or audit links.

For example, `coexist_f03` preserved CloudFront for images and added Akamai. The label and value count passed. Akamai lacked the required videos context, so the strict check failed. Conversely, a paraphrase can fail strict comparison even when a human would accept it.

## All 16 strict-state failures

The categories describe differences in the recorded graph. All 16 passed both other checks. An extra fact can be supported by the message and still violate a fixture's expected state.

| Dataset | Case | Expected | Recorded discrepancy |
|---|---|---|---|
| Dev | `replace_02` | `16` | `postgresql 16` |
| Dev | `modify_01` | `mumbai, andheri dc` | `andheri data center in mumbai` |
| Dev | `modify_02` | `daily at 02:00 ist` | `daily 2 am ist` |
| Test | `replace_t04` | `17` | `ios 17` |
| Stress | `replace_s04` | `github-hosted` | `github-hosted runners` |
| Stress | `modify_s06` | `prometheus with grafana dashboards` | `prometheus and grafana dashboards` |
| Stress | `replace_h08` | `17` | `postgres 17` |
| Stress | `add_h14` | Add `kafka` alongside `payments_db` | Added `kafka_4_events` instead |
| Fresh | `modify_f02` | `weekly on sunday at 03:00` | `weekly sunday 03:00` |
| Stress | `replace_h01` | Python 3.13 | Also stored Pune data center |
| Stress | `add_h02` | RAM 64 GB | Also stored Ubuntu 24.04 and Python 3.11 |
| Stress | `coexist_h03` | Mobile and web timeouts | Also stored mobile retry count 3 |
| Stress | `reject_h04` | Keep maximum connections at 500 | Also stored PostgreSQL version 16 |
| Fresh | `replace_fh10` | Run on `server_h` | Also stored a 32 GB memory limit |
| Fresh | `add_fh08` | Run on `server_k` | Also stored a Redis dependency |
| Fresh | `coexist_f03` | Akamai for videos | Akamai stored without context |

Nine cases differed in values or wording, six included additional current facts and one lost context.

## API usage

| Dataset | Extraction calls | Judge calls | Input tokens | Output tokens |
|---|---:|---:|---:|---:|
| Dev | 19 | 2 | 20,214 | 1,521 |
| Test | 26 | 3 | 27,784 | 2,020 |
| Stress | 60 | 10 | 65,464 | 5,187 |
| Fresh | 38 | 8 | 42,218 | 3,172 |
| Unseen | 5 | 0 | 5,051 | 328 |
| **Total** | **148** | **23** | **160,731** | **12,228** |

The run recorded **171 requests and 172,959 tokens**. Of 190 cases, 151 used at least one model call and 39 used none. The selected decisions comprised 167 rule decisions, 23 judge decisions and zero fallback rejections. A case can require both extraction and judging.

A local runner saved 103 cases after 100 requests, then resumed the remaining 87 with 71 more requests. The recorded free-tier cost estimate was **$0.00**. Future availability, billing and model outputs can vary. Raw request metadata, responses and resume checkpoints are excluded from this release.

## Historical and offline evidence

| Evidence | Decision | Legacy state | Strict state |
|---|---:|---:|---:|
| [Earlier live run, v3](../evaluation/results/e2e_v3.json) | 168/170 | 160/170 | Unmeasured |
| [Offline baseline, 0df0856](../evaluation/results/phase2_comparison.json) | 145/147 | Unavailable | 113/147 |
| [Offline Phase 2](../evaluation/results/phase2_offline.json) | 147/147 | 147/147 | 139/147 |

The paired comparison records only decision and strict-state outcomes. The baseline legacy score cannot be verified from it.

The [offline procedure](../evaluation/PHASE2.md) used 147 paired cases that could finish without a live judge. Phase 2 used 24 local extractions and 123 previously recorded single facts. Replay misses additional facts omitted by older logs. The 23 unavailable cases are outside that paired denominator. The separate offline unseen set completed 15/20 without model extraction. The [concurrency experiments](concurrency-case-study.md) test a different property and contribute no cases to these scores.

Historical context from the original README is retained here. The [v1 engine test-plus-stress run](../evaluation/results/e2e_v2.json) reported 93% decision and 92% legacy state on 100 cases. The later engine recorded 100% test, 98.6% stress and 98% fresh decision accuracy. The separate extraction experiments measured subject, attribute and context accuracy of [75%](../evaluation/results/extraction_v1.json), [95%](../evaluation/results/extraction_v2.json), [95%](../evaluation/results/extraction_v3.json) and [95%](../evaluation/results/extraction_v4.json).

## Reproduction

Use a clean, disposable checkout of `9d3c809` with the [Python environment](../README.md#install-and-run) and [local test container](concurrency-case-study.md#disposable-neo4j). Use a fresh graph per run. Keep the sandbox variables exported. The commands below are alternatives.

- **Offline replay:** `PYTHON_DOTENV_DISABLED=1 GROQ_API_KEY=offline python -m evaluation.offline_semantics`. This rewrites the tracked offline result in the scratch checkout. Preserve the original artifact.
- **Live run:** supply `GROQ_API_KEY` privately in the shell, then run `PYTHON_DOTENV_DISABLED=1 GROQ_MODEL=openai/gpt-oss-120b python -m evaluation.e2e_eval`. This can incur charges. It writes a local JSON result after all five sets finish. The standard command does not include the original runner's quota pacing, per-call token accounting or checkpoint resume. Do not run two processes on one sandbox.

Exit the shell to remove the container. Model changes can affect repeatability. Compare the five primary datasets and avoid double-counting the extra subgroup summaries.

## Case register

Each row below records the selected action and strict result from the live output. Every listed action matched its expected label and every legacy check passed. The dataset links above contain the full input fixtures.

<details>
<summary>Dev · 20 cases</summary>

| Case | Decision | Method | Strict state |
|---|---|---|---|
| `replace_01` | REPLACE | Rule | Pass |
| `replace_02` | REPLACE | Rule | Fail |
| `replace_03` | REPLACE | Rule | Pass |
| `replace_04` | REPLACE | Rule | Pass |
| `replace_05` | REPLACE | Rule | Pass |
| `modify_01` | MODIFY | Rule | Fail |
| `modify_02` | MODIFY | Rule | Fail |
| `modify_03` | MODIFY | Rule | Pass |
| `modify_04` | MODIFY | Rule | Pass |
| `modify_05` | MODIFY | Rule | Pass |
| `coexist_01` | COEXIST | Rule | Pass |
| `coexist_02` | COEXIST | Rule | Pass |
| `coexist_03` | COEXIST | Rule | Pass |
| `coexist_04` | COEXIST | Rule | Pass |
| `coexist_05` | COEXIST | Rule | Pass |
| `reject_01` | REJECT | Rule | Pass |
| `reject_02` | REJECT | Judge | Pass |
| `reject_03` | REJECT | Judge | Pass |
| `reject_04` | REJECT | Rule | Pass |
| `reject_05` | REJECT | Rule | Pass |

</details>

<details>
<summary>Test · 30 cases</summary>

| Case | Decision | Method | Strict state |
|---|---|---|---|
| `replace_t01` | REPLACE | Rule | Pass |
| `replace_t02` | REPLACE | Rule | Pass |
| `replace_t03` | REPLACE | Rule | Pass |
| `replace_t04` | REPLACE | Rule | Fail |
| `replace_t05` | REPLACE | Rule | Pass |
| `replace_t06` | REPLACE | Rule | Pass |
| `replace_t07` | REPLACE | Rule | Pass |
| `modify_t01` | MODIFY | Rule | Pass |
| `modify_t02` | MODIFY | Rule | Pass |
| `modify_t03` | MODIFY | Rule | Pass |
| `modify_t04` | MODIFY | Rule | Pass |
| `modify_t05` | MODIFY | Rule | Pass |
| `modify_t06` | MODIFY | Rule | Pass |
| `modify_t07` | MODIFY | Rule | Pass |
| `coexist_t01` | COEXIST | Rule | Pass |
| `coexist_t02` | COEXIST | Rule | Pass |
| `coexist_t03` | COEXIST | Rule | Pass |
| `coexist_t04` | COEXIST | Rule | Pass |
| `coexist_t05` | COEXIST | Rule | Pass |
| `coexist_t06` | COEXIST | Rule | Pass |
| `coexist_t07` | COEXIST | Rule | Pass |
| `reject_t01` | REJECT | Rule | Pass |
| `reject_t02` | REJECT | Judge | Pass |
| `reject_t03` | REJECT | Rule | Pass |
| `reject_t04` | REJECT | Judge | Pass |
| `reject_t05` | REJECT | Rule | Pass |
| `reject_t06` | REJECT | Judge | Pass |
| `add_t01` | ADD | Rule | Pass |
| `add_t02` | ADD | Rule | Pass |
| `add_t03` | ADD | Rule | Pass |

</details>

<details>
<summary>Stress · 70 cases</summary>

| Case | Decision | Method | Strict state |
|---|---|---|---|
| `replace_s01` | REPLACE | Rule | Pass |
| `replace_s02` | REPLACE | Rule | Pass |
| `replace_s03` | REPLACE | Rule | Pass |
| `replace_s04` | REPLACE | Rule | Fail |
| `replace_s05` | REPLACE | Rule | Pass |
| `replace_s06` | REPLACE | Rule | Pass |
| `replace_s07` | REPLACE | Rule | Pass |
| `replace_s08` | REPLACE | Rule | Pass |
| `modify_s01` | MODIFY | Rule | Pass |
| `modify_s02` | MODIFY | Rule | Pass |
| `modify_s03` | MODIFY | Rule | Pass |
| `modify_s04` | MODIFY | Rule | Pass |
| `modify_s05` | MODIFY | Rule | Pass |
| `modify_s06` | MODIFY | Rule | Fail |
| `modify_s07` | MODIFY | Rule | Pass |
| `modify_s08` | MODIFY | Rule | Pass |
| `coexist_s01` | COEXIST | Rule | Pass |
| `coexist_s02` | COEXIST | Rule | Pass |
| `coexist_s03` | COEXIST | Rule | Pass |
| `coexist_s04` | COEXIST | Rule | Pass |
| `coexist_s05` | COEXIST | Rule | Pass |
| `coexist_s06` | COEXIST | Rule | Pass |
| `coexist_s07` | COEXIST | Rule | Pass |
| `coexist_s08` | COEXIST | Rule | Pass |
| `reject_s01` | REJECT | Rule | Pass |
| `reject_s02` | REJECT | Judge | Pass |
| `reject_s03` | REJECT | Rule | Pass |
| `reject_s04` | REJECT | Judge | Pass |
| `reject_s05` | REJECT | Judge | Pass |
| `reject_s06` | REJECT | Judge | Pass |
| `reject_s07` | REJECT | Rule | Pass |
| `reject_s08` | REJECT | Judge | Pass |
| `add_s01` | ADD | Rule | Pass |
| `add_s02` | ADD | Rule | Pass |
| `add_s03` | ADD | Rule | Pass |
| `add_s04` | ADD | Rule | Pass |
| `add_s05` | ADD | Rule | Pass |
| `add_s06` | ADD | Rule | Pass |
| `add_s07` | ADD | Rule | Pass |
| `add_s08` | ADD | Rule | Pass |
| `replace_h01` | REPLACE | Rule | Fail |
| `add_h02` | ADD | Rule | Fail |
| `coexist_h03` | COEXIST | Rule | Fail |
| `reject_h04` | REJECT | Judge | Fail |
| `modify_h05` | MODIFY | Rule | Pass |
| `replace_h06` | REPLACE | Rule | Pass |
| `coexist_h07` | COEXIST | Rule | Pass |
| `replace_h08` | REPLACE | Rule | Fail |
| `replace_h09` | REPLACE | Rule | Pass |
| `modify_h10` | MODIFY | Rule | Pass |
| `reject_h11` | REJECT | Rule | Pass |
| `add_h12` | ADD | Rule | Pass |
| `replace_h13` | REPLACE | Rule | Pass |
| `add_h14` | ADD | Rule | Fail |
| `reject_h15` | REJECT | Rule | Pass |
| `modify_h16` | MODIFY | Rule | Pass |
| `coexist_h17` | COEXIST | Rule | Pass |
| `replace_h18` | REPLACE | Rule | Pass |
| `replace_h19` | REPLACE | Rule | Pass |
| `replace_h20` | REPLACE | Rule | Pass |
| `modify_h21` | MODIFY | Rule | Pass |
| `replace_h22` | REPLACE | Rule | Pass |
| `modify_h23` | MODIFY | Rule | Pass |
| `replace_h24` | REPLACE | Rule | Pass |
| `reject_h25` | REJECT | Judge | Pass |
| `reject_h26` | REJECT | Judge | Pass |
| `replace_h27` | REPLACE | Rule | Pass |
| `reject_h28` | REJECT | Judge | Pass |
| `replace_h29` | REPLACE | Judge | Pass |
| `reject_h30` | REJECT | Rule | Pass |

</details>

<details>
<summary>Fresh · 50 cases</summary>

| Case | Decision | Method | Strict state |
|---|---|---|---|
| `replace_f01` | REPLACE | Rule | Pass |
| `replace_f02` | REPLACE | Rule | Pass |
| `replace_f03` | REPLACE | Rule | Pass |
| `replace_f04` | REPLACE | Rule | Pass |
| `replace_f05` | REPLACE | Rule | Pass |
| `replace_f06` | REPLACE | Rule | Pass |
| `replace_f07` | REPLACE | Rule | Pass |
| `replace_fh08` | REPLACE | Rule | Pass |
| `replace_fh09` | REPLACE | Judge | Pass |
| `replace_fh10` | REPLACE | Rule | Fail |
| `modify_f01` | MODIFY | Rule | Pass |
| `modify_f02` | MODIFY | Rule | Fail |
| `modify_f03` | MODIFY | Rule | Pass |
| `modify_f04` | MODIFY | Rule | Pass |
| `modify_f05` | MODIFY | Rule | Pass |
| `modify_f06` | MODIFY | Rule | Pass |
| `modify_f07` | MODIFY | Rule | Pass |
| `modify_fh08` | MODIFY | Rule | Pass |
| `modify_fh09` | MODIFY | Rule | Pass |
| `modify_fh10` | MODIFY | Rule | Pass |
| `coexist_f01` | COEXIST | Rule | Pass |
| `coexist_f02` | COEXIST | Rule | Pass |
| `coexist_f03` | COEXIST | Rule | Fail |
| `coexist_f04` | COEXIST | Rule | Pass |
| `coexist_f05` | COEXIST | Rule | Pass |
| `coexist_f06` | COEXIST | Rule | Pass |
| `coexist_f07` | COEXIST | Rule | Pass |
| `coexist_fh08` | COEXIST | Rule | Pass |
| `coexist_fh09` | COEXIST | Rule | Pass |
| `coexist_fh10` | COEXIST | Rule | Pass |
| `reject_f01` | REJECT | Rule | Pass |
| `reject_f02` | REJECT | Rule | Pass |
| `reject_f03` | REJECT | Judge | Pass |
| `reject_f04` | REJECT | Judge | Pass |
| `reject_f05` | REJECT | Judge | Pass |
| `reject_f06` | REJECT | Judge | Pass |
| `reject_f07` | REJECT | Judge | Pass |
| `reject_fh08` | REJECT | Judge | Pass |
| `reject_fh09` | REJECT | Judge | Pass |
| `reject_fh10` | REJECT | Rule | Pass |
| `add_f01` | ADD | Rule | Pass |
| `add_f02` | ADD | Rule | Pass |
| `add_f03` | ADD | Rule | Pass |
| `add_f04` | ADD | Rule | Pass |
| `add_f05` | ADD | Rule | Pass |
| `add_f06` | ADD | Rule | Pass |
| `add_f07` | ADD | Rule | Pass |
| `add_fh08` | ADD | Rule | Fail |
| `add_fh09` | ADD | Rule | Pass |
| `add_fh10` | ADD | Rule | Pass |

</details>

<details>
<summary>Unseen · 20 cases</summary>

| Case | Decision | Method | Strict state |
|---|---|---|---|
| `add_blind0` | ADD | Rule | Pass |
| `add_blind1` | ADD | Rule | Pass |
| `add_blind2` | ADD | Rule | Pass |
| `add_blind3` | ADD | Rule | Pass |
| `replace_blind4` | REPLACE | Rule | Pass |
| `replace_blind5` | REPLACE | Rule | Pass |
| `replace_blind6` | REPLACE | Rule | Pass |
| `replace_blind7` | REPLACE | Rule | Pass |
| `modify_blind8` | MODIFY | Rule | Pass |
| `modify_blind9` | MODIFY | Rule | Pass |
| `modify_blind10` | MODIFY | Rule | Pass |
| `modify_blind11` | MODIFY | Rule | Pass |
| `coexist_blind12` | COEXIST | Rule | Pass |
| `coexist_blind13` | COEXIST | Rule | Pass |
| `coexist_blind14` | COEXIST | Rule | Pass |
| `coexist_blind15` | COEXIST | Rule | Pass |
| `reject_blind16` | REJECT | Rule | Pass |
| `reject_blind17` | REJECT | Rule | Pass |
| `reject_blind18` | REJECT | Rule | Pass |
| `reject_blind19` | REJECT | Rule | Pass |

</details>
