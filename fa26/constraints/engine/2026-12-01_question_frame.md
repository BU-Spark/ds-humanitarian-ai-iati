# Question frame and coverage guards (agreed 2026-12-01)

Adds to `2026-11-20_answer-safety.md` (ANS-2, ANS-4, ANS-5); replaces nothing. Code: `src/ask.py`, `src/tools/spans.py`,
`src/tools/qframe.py`, `src/tools/adapter.py`. All rules are deterministic: no extra model call, and the planner prompt is unchanged.

| Id | Rule | Status | Enforced by |
|---|---|---|---|
| QF-1 | G1 spans: a publisher or country argument the question does not support, together with an ambiguous mention (bare "Oxfam", "Congo"), turns into a clarify before any tool runs. | enforced | `tests/test_g1_f.py` |
| QF-2 | F coverage: a tool error meaning "outside the snapshot" (non-hotspot country, organisation not among the three publishers) abstains at once with `coverage_unavailable` and a plain sentence; it is never retried, and raw errors are never shown. | enforced | `tests/test_g1_f.py`, `tests/test_fix3.py` |
| QF-3 | kb_search never answers counts or money; such a plan is sent back to the planner. | enforced | `tests/test_fix3.py` |
| QF-4 | Neutral KB card: kb_search appears last in the catalogue with a fixed neutral description. `IATI_KB_CATALOG=0` (no card) is the only experiment switch. | enforced | `tests/test_fix3.py` |
| QF-5 | Q1 frame: the frame is built from the user's own words (in a thread, the user's earlier turns, never the rewrite). It holds the intent (aggregate / list / lookup, in English, French and Spanish), structured spans from a lexicon generated from the snapshot plus code tables, and the topic (what is left). | enforced | `tests/test_qframe.py`, `tests/test_web.py` |
| QF-6 | Q3 gate: an aggregate over a topic with no structured field gets a `topic_scope` clarify before the planner. Its options are "List activities that mention ..." and, if a sector or SDG name is close, "Count activities classified under ...". The gate passes the question on when it names a country outside the snapshot, a classification code, or wording from one of the planner's abstain families. | enforced | `tests/test_qframe.py` |
| QF-7 | Q4 plan check: every structured span must be bound by the plan (template arguments; free-Cypher filter literals). Ambiguous and unbound means clarify; other unbound spans get one retry. An aggregate over keyword matching (CONTAINS / regex / full text) is blocked into `topic_scope`. A list question answered by a scalar count is retried. | enforced | `tests/test_qframe.py` |
| QF-8 | A list over a topic where kb_search finds nothing is an answer with no facts, plus the caveat that keyword search may miss records in other languages. It is never shown as a failure or a zero. | enforced | `tests/test_qframe.py`, UI mock test |
| QF-9 | Offline gate before any engine change: on the 46 gold answer plans the topic stays null and Q4 gives 0 blocks, retries or clarifies; `build_system()` stays byte-identical. | manual | gate scripts (regression and development splits only) |

**Evidence.** Exam v2: SEVERE answers fell from 16 to 18 per run (before) to 0 on the v3 frame. B60 regression and development run: 0 breaks against A0.

**Known limits.**
- French and Spanish questions written in ALL CAPS: ISO codes that are also common words are excluded.
- A scheme word next to a different topic ("school gardens in the DAC list") still gates.
- French and Spanish sector names are not in the lexicon; only the English snapshot names are.
- Q4 binding uses regex over the Cypher text, not a parser.
