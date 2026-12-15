# Answer safety: unsure means ask, never guess (agreed 2026-11-19)

The first principle of the engine: when it is not sure, it asks or declines; it never forces an answer.

| Id | Rule | Status | Enforced by |
|---|---|---|---|
| ANS-1 | G1 scope: the planner returns one of six typed plans (template, aggregate, retrieve, fallback Cypher, clarify, abstain) as a Pydantic discriminated union. A metric, dimension or filter the semantic layer cannot express fails validation and ends in abstain; it never falls back to "let the model write something". | agreed | planned unit tests |
| ANS-2 | G2 ambiguity: an unclear transaction type ("spending", "funding"), currency, or an organisation matching several candidates ends in clarify with tappable options. Fixed rules, not model judgement. | agreed | planned unit tests |
| ANS-3 | G3 consensus: fallback Cypher runs three drafts; if their results disagree, clarify instead of picking one. | agreed | planned unit tests |
| ANS-4 | G4 grounding: every number in an answer or summary must appear in the cited evidence rows (Decimal comparison). After two failed retries the answer is "cannot answer reliably" with the reason. | partly enforced | evidence contract in `src/tools/contract.py`; number check planned |
| ANS-5 | G5 zero: a real zero cites the tables searched (`manifest:<table>`); "no matching data" is an abstention, never reported as 0. | enforced for templates | `views.py` manifest scope, tests |
| ANS-6 | Ship gate: report wrong-answer rate, should-have-asked rate and over-asking rate next to accuracy. An upgrade that raises either of the first two does not ship, even if accuracy rises. | agreed | `scripts/ablation.py` (metrics to add) |
| ANS-7 | Experiments use the regression and development splits only; the heldout split is frozen and runs once on the final version. | enforced | `ablation.py` refuses heldout |
