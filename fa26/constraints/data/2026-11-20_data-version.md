# One data version everywhere (agreed 2026-11-19)

| Id | Rule | Status | Enforced by |
|---|---|---|---|
| DATA-1 | The CSVs the app reads for evidence rows (`IATI_GRAPH_DIR`) are the same version as the data loaded in Neo4j. A refresh reloads both together. | agreed | `web/README.md`, manual |
| DATA-2 | Benchmark and experiments use the pinned snapshot (`benchmark/snapshot`, snapshot id `430caabd…`); it is never edited by data refreshes or merges. | enforced | `verify_snapshot()` |
| DATA-3 | 505 activities (pinned summer snapshot) and 439 or 449 (pipeline output with the new hunger filter on later downloads) are different data definitions, not a conflict. Check definitions before calling a difference a problem. | manual | review |
| DATA-4 | Caches are keyed by data version and cleared when the data changes. | agreed | planned |
| DATA-5 | Every answer shows the data version it was computed on. | agreed | planned |
