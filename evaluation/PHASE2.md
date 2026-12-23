# Phase 2 offline verification

The original v3 live run scored 168/170 decisions and 160/170 legacy states.
The two offline runs below use the same 147 cases that could finish without a
model judge. Neither run measures fresh Groq performance.

| Metric | 0df0856 | Phase 2 |
|---|---:|---:|
| Decision | 145/147 (98.6%) | 147/147 (100%) |
| Legacy state | Unavailable | 147/147 (100%) |
| Strict state | 113/147 (76.9%) | 139/147 (94.6%) |

The paired comparison records only decision and strict-state outcomes. The baseline legacy score cannot be verified from it.

Strict state compares the multiset of current subject, attribute, context and
value tuples against the seeded facts and expected change. It also verifies
the supplied expected current values. It preserves multiplicity and checks
unrelated current facts. Time and byte quantities use explicit conversions.
The legacy score remains available for comparison.

## Method and coverage

Run `python -m evaluation.offline_semantics` with the README's disposable
Neo4j settings. No model requests are made. The configured Groq client still
needs a placeholder key at import time. The harness uses the v3 recorded
picked extraction when the local parser abstains. No historical judge
answers are supplied. The original replay used the src tree from 0df0856,
the new scorer and quantity helper, with local extraction disabled and
the new holdout omitted. The comparison JSON lists [decision, strict state]
booleans per paired case for each version.

Of the 147 completed Phase 2 cases, 24 used local extraction and 123 relied
on the single recorded fact. Replay cannot detect extra facts omitted by
the original log or measure the revised model prompt. Counting 23 missing
judgments as misses gives 147/170 decisions and 139/170 strict states.
The full offline JSON includes all unavailable cases and their reasons.

The 20 new messages were authored and frozen in 6a67816 before implementation.
They cover four cases per decision and use no replay. The initial and final
offline scores were 15/20 for both decision and strict state. Five messages
needed extraction by a model. No holdout answers were changed. These are
author-created examples, not an independent external benchmark.

## Remaining mismatches

- add_h14 stores a purpose phrase in the dependency identifier.
- coexist_f03 loses the scope of a media provider.
- modify_01, modify_02, replace_t04, replace_s04, modify_s06 and modify_f02
  differ in wording, normalization or schedule formatting. All remain scored
  as failures, including plausible paraphrases.

The device RAM rule is a conservative heuristic for very large relative
increases on constrained devices. It requires both an explicit hardware
description and a prior quantity. It is not a catalog of device specifications.
