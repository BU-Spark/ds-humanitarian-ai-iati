# Retrieval experiment 2026-11-29

Embeddings BAAI/bge-small-en-v1.5, reranker BAAI/bge-reranker-base. 60 regression + development questions (46 answer, 14 should-ask); heldout not read.

| corpus | method | n_answer | recall@1 | recall@3 | MRR | ask_AUROC_margin | latency_ms_mean |
|---|---|---|---|---|---|---|---|
| cards | bm25 | 46 | 0.413 | 0.674 | 0.576 | 0.787 | 0.1 |
| cards | faiss | 46 | 0.5 | 0.891 | 0.701 | 0.686 | 19.1 |
| cards | hybrid | 46 | 0.543 | 0.739 | 0.68 | 0.697 | 42.0 |
| cards | hybrid+rr | 46 | 0.783 | 1.0 | 0.877 | 0.952 | 8942.8 |
| cards+ex loo-id | bm25 | 46 | 0.739 | 0.891 | 0.829 | 0.877 | 0.1 |
| cards+ex loo-id | faiss | 46 | 0.761 | 0.935 | 0.851 | 0.747 | 21.3 |
| cards+ex loo-id | hybrid | 46 | 0.848 | 0.891 | 0.891 | 0.506 | 44.4 |
| cards+ex loo-id | hybrid+rr | 46 | 0.543 | 0.848 | 0.701 | 0.669 | 6370.3 |
| cards+ex loo-shape | bm25 | 46 | 0.609 | 0.848 | 0.742 | 0.832 | 0.1 |
| cards+ex loo-shape | faiss | 46 | 0.739 | 0.935 | 0.84 | 0.738 | 22.3 |
| cards+ex loo-shape | hybrid | 46 | 0.804 | 0.891 | 0.866 | 0.46 | 41.1 |
| cards+ex loo-shape | hybrid+rr | 46 | 0.543 | 0.848 | 0.701 | 0.665 | 6752.8 |
