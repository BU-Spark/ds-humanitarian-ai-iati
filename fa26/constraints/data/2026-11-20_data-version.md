# One data version everywhere (agreed 2026-11-19)

| Id | Rule | Status | Enforced by |
|---|---|---|---|
| DATA-1 | The CSVs the app reads for evidence rows (`IATI_GRAPH_DIR`) are the same version as the data loaded in Neo4j. A refresh reloads both together. | agreed | `web/README.md`, manual |
| DATA-2 | Benchmark, website, KB and suggestions all use one pinned dataset: the directory `benchmark/snapshot` (or `IATI_DATASET_DIR`) with its `manifest.json` (`src/dataset.py`). It changes only through `scripts/build_dataset.py pin --version N+1`, never by a data refresh or a merge; since 2026-12-02 it is version 3 (snapshot `1ce500a6…`, 449 activities). | enforced | `dataset.verify()`, `pin` refuses same version |
| DATA-3 | 505 activities (summer snapshot, versions 1-2) and 449 (pipeline output with the new hunger filter, version 3) are different data definitions, not a conflict. Check definitions before calling a difference a problem. Scores are only comparable within one dataset version. | manual | review |
| DATA-4 | Caches are keyed by data version and cleared when the data changes. | agreed | planned |
| DATA-5 | Every answer shows the data version it was computed on. | agreed | planned |
| DATA-6 | Everything derived from the data carries the dataset's snapshot id and is refused when it differs: the KB (`kb_meta.snapshot_id`, checked by `adapter.kb_path()`), the suggestions (`web/suggestions.json` "snapshot"), the graph in Neo4j (`LoadMeta.snapshot_id`, written by `retrieval/load_neo4j.py`, compared by `Engine.dataset_check()` and shown in `/api/meta`). Scope text (greeting, help, publisher names, counts on the page) is computed from the manifest, never typed. | enforced | tests/test_kb.py, test_step7_suggestions.py, test_web.py |
