# IATI Humanitarian AI: start here

A pipeline turns IATI data from three publishers (Oxfam GB, Oxfam America, WFP) into a graph of hunger-related activities in hotspot countries. A website answers questions about it, and every answer is checked against the rows it cites. This page is the map. The linked docs hold the detail.

Client guidance (Brent, Sylvan, Amy): IATI data only for the knowledge base, queryable and exportable; start small and measure each step; build in milestones.

## Current state (December 2026)

- **Activities:** 439 hunger-related activities from the current pipeline (Oxfam GB 316, WFP 112, Oxfam America 11).
- **Website, graph and knowledge base** still run on the older 505-activity benchmark snapshot, which has no WFP asset-creation records. Moving them to the 439 data is an open decision (see Open items).

## Who built what

| Area | Owner | Main files | Status |
|---|---|---|---|
| Pipeline, hunger filter, review layer, labelled samples | Devansh | `fa26/src/parse_filter.py`, `review.py`, `data/review/`, `docs/hunger-filter.md` | Done; see open items |
| ETL, organisation resolution, live IATI updates | John | `fa26/src/resolve_orgs.py`, `live_updates.py`, `.github/workflows/iati-live-update.yml` | Merged via `george-atlas-web` |
| Query templates, answer engine, website (Atlas), conversation layer | George | `fa26/src/ask.py`, `src/tools/`, `fa26/web/` | Router merged to `dev` (PR #8); website on `george-atlas-web` |
| Retrieval tools, Neo4j loader, entity resolver, schema | Alex | `fa26/retrieval/`, `src/tools/` | Merged via PR #8 |
| Benchmark, pinned snapshots | Deniz | `fa26/benchmark/`, `benchmark/snapshot/` | Snapshots merged (PR #7) |
| Knowledge base (keyword search, synonyms, count) | Devansh | `fa26/kb/`, `docs/knowledge-base.md` | Milestone 1 done; PR #9 open into `george-atlas-web` |
| Review and merges into `dev` | Naky | | |
| Project management | Varuni | | |

## Run it

From `fa26/`:

```bash
python src/pipeline.py all        # download -> parse -> resolve -> sync
python src/pipeline.py refresh    # the same without the download
python src/review.py status       # hunger-filter review queue
python -m kb.build                # knowledge base from data/graph
python -m kb.search "school meals" --country YE
python -m kb.evaluate             # development questions
python -m kb.evaluate --questions kb/eval_questions_test.json
uv run --quiet --with pytest --with-requirements requirements.txt \
  --with-requirements retrieval/requirements.txt --with-requirements web/requirements.txt \
  python -m pytest -q             # tests (348 pass, 2 skipped on kb-website)
```

Website: `python web/build_site.py`, then `python web/server.py`. It needs Neo4j and model keys in `fa26/.env` (see `fa26/web/README.md`). Without them the page loads with the benchmark example.

## Key results and how far to trust them

- **Hunger filter.** On the sample used for tuning (20 of 50 hunger-related), the pipeline catches all 20 at 84% accuracy. That sample shaped the filter, so the score is optimistic. On the held-out sample (15 of 50, unseen during tuning): **87% recall, 68% precision, 84% accuracy**. Recall is deliberate: missing a hunger activity costs more than keeping a borderline one. About 6 of the 19 kept on the held-out sample are false positives.
- **Knowledge base.** Keyword search over 439 activities, with English, French and acronym synonyms (`kb/synonyms.py`). On 5 new test questions: top-10 precision 0.70, top-20 recall 0.74. On 12 development questions, scores went up, but those guided the synonym list. The question sets were drafted by an AI assistant and still need checking by a person.
- **Benchmark (v2).** 100 questions: 40 development, 40 held-out, 20 regression. The default planner is Sonnet 4.6. GLM-5.3 was also scored. Cost per answer has not been measured.

## Known limits

- **Activities are not projects.** A project split across funders with different IATI codes counts as several. Nothing links activities across publishers.
- **Years mean "active during".** An activity counts in a year range if its dates overlap it. "Spend in 2021" is a different question and is not what the system answers.
- **Money is per activity.** The system doesn't check for the same money reported by two publishers.
- **Narrative is used only for the hunger filter.** Geography and sector codes are taken as published, with the hunger filter as the one exception.
- **The knowledge base is keyword-only.** It misses jargon and some French records. Embedding search is not built yet.
- **Linked documents:** only WFP publishes useful ones (country plans and annual reports). Oxfam publishes none.

## Decisions already made

- Recall over precision in the hunger filter (team and client).
- The knowledge base holds IATI data only (Brent).
- Every number in an answer comes from the result it cites. Sentences are built from verified facts, not written by a model.
- Held-out sets stay unseen. If you tune against one, it stops being held-out: draw a new sample and say so.
- Generated graph CSVs are not in git.

## Open items

1. **Website data:** decide whether to move the website, graph and knowledge base to the current 439 activities. This changes benchmark numbers. Owners: George, Alex, Devansh. Review PR #9 first.
2. **Check the knowledge base questions:** Devansh to check the judgments in `kb/eval_questions.json` and `kb/eval_questions_test.json`. Someone other than the drafter should write new questions.
3. **Six review excludes:** John's excludes have no reviewer recorded, and one conflicts with held-out label #31. Devansh and John to resolve.
4. **Milestone 2:** add WFP's linked country plans and annual reports to the knowledge base.
5. **Cost:** measure cost per answer. Then test a cheaper planner (GLM flash) against the benchmark. A fine-tuned synthesis model has not been tried.
6. **Cross-publisher grouping:** decide how to group activities that describe the same project (see Known limits).
7. **Year wording:** confirm with users whether "active during" is what they mean.
