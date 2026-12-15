# Ablation 2026-11-19_2029

Source: log.jsonl and scores/ in this folder.

| config | model | repeat | split | n | overall_pct | correctness_pct | evidence_f1_pct | latency_mean_ms | latency_p95_ms | model_calls | tokens_in | tokens_out | plan_cache_hits | errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | anthropic/claude-sonnet-4-6 | 1 | regression | 3 | None | None | None | 2903.0 | 5038.2 | 3 | 11284 | 138 | 0 | 0 |
| baseline | anthropic/claude-sonnet-4-6 | 1 | development | 3 | None | None | None | 3770.3 | 4072.3 | 3 | 11235 | 152 | 0 | 0 |
| cache | anthropic/claude-sonnet-4-6 | 1 | regression | 3 | None | None | None | 2055.9 | 2936.5 | 3 | 11284 | 138 | 0 | 0 |
| cache | anthropic/claude-sonnet-4-6 | 1 | development | 3 | None | None | None | 3903.3 | 4441.3 | 3 | 11235 | 152 | 0 | 0 |
