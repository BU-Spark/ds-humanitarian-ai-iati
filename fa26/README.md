---
title: IATI Hunger Hotspots Knowledge Graph
emoji: 🕸️
colorFrom: purple
colorTo: green
sdk: gradio
sdk_version: 6.20.0
app_file: spaces/app.py
pinned: false
license: mit
---

# IATI Hunger Hotspots Knowledge Graph — Feasibility Prototype

Builds a knowledge graph from IATI activity data (graph-database-ready CSV nodes/edges), scoped to:

- **Orgs:** Oxfam GB vs Oxfam America, with WFP as comparison
- **Theme:** hunger-related activities (DAC purpose codes, humanitarian
  Food Security/Nutrition clusters, keyword fallback)
- **Geography:** the 13 FAO–WFP Hunger Hotspots from the June–November 2026
  outlook (CE0155EN): Sudan, South Sudan, Yemen, Palestine, Nigeria, Somalia
  (highest concern); Afghanistan, DRC, Haiti (very high concern); Lebanon,
  Madagascar, Myanmar, Mali (hotspots)

## Setup

Python 3.10+, standard library only (no pip installs needed for the pipeline).
`pytest` is a development dependency for the tests. Run everything from `fa26/`:

```bash
cd fa26
python -m pytest -q          # all tests, offline
```

## Workflow

One command runs everything:

```bash
python src/pipeline.py all        # download -> parse -> resolve -> sync to app
python src/pipeline.py refresh    # re-parse + resolve + sync (no download)
```

Or stage by stage (each also runs standalone with its own flags):

```bash
python src/pipeline.py download -- --find-publisher oxfam   # slug lookup
python src/pipeline.py download -- --dry-run                # preview selection
python src/download.py --publisher wfp                      # one publisher
python src/parse_filter.py --no-theme                       # coverage scan
python src/resolve_orgs.py --dry-run                        # resolution preview
```

## Scheduled refresh (live updates + verified snapshots)

One process keeps the raw XML and graph CSVs current **and** keeps every
earlier version. `src/live_updates.py` decides when to refresh;
`src/snapshot_download.py` stores what was downloaded. Design, failure
behaviour and the decisions for the team to confirm: [docs/refresh.md](docs/refresh.md).

```bash
python src/live_updates.py                     # refresh if 7+ days since last success
python src/live_updates.py --interval-days 14  # biweekly
python src/live_updates.py --force --sync      # now, and copy CSVs to spaces/data
python src/live_updates.py --status            # last run, next due, pin, failures
python src/live_updates.py --dry-run           # what would change; writes nothing
python src/pipeline.py update                  # same as the first line
```

What a refresh does: capture a verified snapshot of the selected files
(unchanged files reuse the stored copy, so they take no extra space) ->
compare with the files the current graph was built from -> if anything
changed, rebuild parse -> resolve in a staging folder, validate it, then
replace `data/graph/` and mirror the snapshot into `data/raw/`.

If anything fails, `data/graph/` and `data/raw/` stay as they were, the run
exits non-zero, and the next scheduled run retries. Schedule it **daily**; it
only does real work when due.

Restore an older version (pins the graph until you unpin):

```bash
python src/live_updates.py --list               # snapshot run ids, built/pinned marks
python src/live_updates.py --restore RUN_ID     # rebuild graph + data/raw from that snapshot
python src/live_updates.py --unpin              # resume normal refreshes
```

Local state (all gitignored): `data/snapshots/` (stored XML + run manifests;
**back this up**, it is the version history) and `data/live_updates/` (state,
`update_log.jsonl`, failed build folders). `data/raw/` is now a working copy
of the snapshot the graph was built from. A daily GitHub Actions workflow is
in `.github/workflows/iati-live-update.yml`.

Upgrading from the old `iati-live-updates` state: just run it. The previous
`state.json` file hashes are read as "what the graph was built from", so an
unchanged upstream does not trigger a rebuild. Old copies in
`data/raw_archive/<timestamp>/` can be imported into the store with
`python src/snapshot_download.py capture --local-dir data/raw_archive/<timestamp> --publisher <slug>`.

`src/snapshot_download.py` also works on its own (capture, verify, list,
export a snapshot to a folder); see [docs/raw-snapshots.md](docs/raw-snapshots.md).

Then run the demo locally:

```bash
pip install -r spaces/requirements.txt
cd spaces && python app.py        # http://localhost:7860
```

Standalone shareable HTML graphs: `python src/visualize_html.py --country YE`.

## Graph model

```
(Organisation)-[:REPORTS]->(Activity)
(Organisation)-[:PARTICIPATES_IN {role}]->(Activity)
(Activity)-[:TARGETS {percentage, is_hotspot}]->(Country {hotspot_tier})
(Activity)-[:LOCATED_AT]->(Location {lat, lon, adm_code})
(Activity)-[:CLASSIFIED_AS {percentage}]->(Sector {is_hunger})
(Activity)-[:HAS_TRANSACTION]->(Transaction {type, value, date})
(Organisation)-[:PROVIDES]->(Transaction)-[:RECEIVED_BY]->(Organisation)
(Activity)-[:HAS_BUDGET]->(Budget {period, value, status})
(Activity)-[:RESPONDS_TO]->(Emergency {GLIDE or HRP code})
(Activity)-[:CONTRIBUTES_TO]->(SDG {goal or target})
(Activity)-[:MARKED_WITH {significance}]->(PolicyMarker)
(Activity)-[:TARGETS_REGION {percentage}]->(Region)
(Activity)-[:PARENT_OF|CHILD_OF|SIBLING_OF]->(Activity)
```

Transactions are nodes (not edge properties) so funding flows are traversable:
funder → transaction → activity → country. That is the query pattern the
Oxfam GB vs Oxfam America vs WFP comparison needs.

## Filtering logic

An activity is kept iff:

1. **Geography:** any `recipient-country` or transaction-level
   `recipient-country` is a hotspot ISO2 code (`config.HOTSPOTS`).
   Location-only matching (no country code) is not attempted in v0.
2. **Theme:** any sector matches hunger DAC codes / DAC 311·313·520
   categories / cluster codes 6 (Food Security) or 9 (Nutrition). If the
   activity carries no sector coding at all, a keyword scan of
   title+description is used as fallback, and the match basis is recorded on
   the Activity node (`match_basis: sector|keyword`) so keyword-matched
   activities can be reviewed or excluded later.

Toggles in `src/config.py`: `INCLUDE_GENERAL_EMERGENCY` (DAC 72010 is broad —
off by default), keyword list, hotspot tiers.

## Known limitations (v0, by design)

- Publisher attribution comes from the download folder, so keep each
  publisher's XML in its own directory under `data/raw/`.
- No currency conversion; transaction values are summed per currency.
- IATI 2.0x only (all three target publishers are on 2.03).
- Sub-national hotspot areas from the report (e.g. Borno State, Jonglei) are
  not matched yet; `Location.adm_code` (GeoNames/G1) is captured so this can
  be layered on next.
- The registry heuristic that picks per-country files falls back to
  downloading monolithic files whole; use `--all-files` to disable it.

## Prior art

DFID's [dcm-graph](https://github.com/DFID/dcm-graph) (2019) built an
IATI-to-Neo4j delivery chain map -- good validation of the concept to cite,
but it ingests all of IATI (~2.5 GB) on a 32 GB Azure VM and models only
Organisations/Activities. This prototype instead filters at ingest to a
theme + geography slice and adds Country, Location, Sector and Transaction
nodes, so it runs on a laptop and loads into AuraDB Free.

## Suggested demo path

1. Run the `--no-theme` coverage scan; screenshot
   `coverage_report.json` tables (activities per publisher × hotspot ×
   start year) for the geography/time-period recommendation.
2. Pick 1–2 hotspot countries with good coverage from all three publishers
   (Somalia, South Sudan or DRC are likely candidates), re-run the full
   filter, load into AuraDB Free.
3. Demo queries 2 (Oxfam GB/US overlap), 3 (shared partners) and 6 (funding

## Optional verified raw snapshots

To preserve raw XML versions without overwriting the previous successful
snapshot, see [the snapshot workflow](docs/raw-snapshots.md). It supports local
imports, verified downloads, duplicate-content reuse and restoration. The
existing download command remains unchanged.

## Knowledge base (RAG)

Keyword search over the kept activities, with English / French synonyms, citations and CSV export. The website's
`kb_search` tool uses it:
`python -m kb.build`, then `python -m kb.search "school meals" --country YE`.
See [the knowledge base doc](docs/knowledge-base.md).

## IATI Humanitarian AI: start here

A pipeline turns IATI data from three publishers (Oxfam GB, Oxfam America, WFP) into a graph of hunger-related activities in hotspot countries. A website answers questions about it, and every answer is checked against the rows it cites. This section is the map. The linked docs hold the detail.

Client guidance (Brent, Sylvan, Amy): IATI data only for the knowledge base, queryable and exportable; start small and measure each step; build in milestones.

### Current state (December 2026)

- **Activities:** 449 hunger-related activities from the pipeline output pinned on 2 December 2026 (Oxfam GB 316, WFP 122, Oxfam America 11).
- **Website, graph, knowledge base and benchmark** all run on this pinned dataset (snapshot `1ce500a6`, benchmark v3). It replaced the older 505-activity benchmark snapshot, which had no WFP asset-creation records.
- **Live site:** https://ds-humanitarian-ai-iati-production.up.railway.app

### Who built what

| Area | Owner | Main files | Status |
|---|---|---|---|
| Pipeline, hunger filter, review layer, labelled samples | Devansh | `fa26/src/parse_filter.py`, `review.py`, `data/review/`, `docs/hunger-filter.md` | Done; see open items |
| ETL, organisation resolution, live IATI updates | John | `fa26/src/resolve_orgs.py`, `live_updates.py`, `.github/workflows/iati-live-update.yml` | Merged to `dev` via PR #12 |
| Query templates, answer engine, website (Atlas), conversation layer | George | `fa26/src/ask.py`, `src/host.py`, `src/tools/`, `fa26/web/` | Merged to `dev` (PR #8, PR #12) |
| Retrieval tools, Neo4j loader, entity resolver, schema | Alex | `fa26/retrieval/`, `src/tools/` | Merged via PR #8 |
| Benchmark, pinned snapshots | Deniz | `fa26/benchmark/`, `benchmark/snapshot/` | Snapshots merged (PR #7) |
| Knowledge base (keyword search, synonyms, count) | Devansh | `fa26/kb/`, `docs/knowledge-base.md` | Milestone 1 done; merged to `dev` via PR #12 |

Management: Varuni (Project Manager), Naky (Technical Project Manager), Justin (Program Lead)

### Documentation

**Architecture**
- Architecture, tests and next phase (report): [reports/IATI_Atlas_architecture_tests_next_phase_2026-11-20.pdf](reports/IATI_Atlas_architecture_tests_next_phase_2026-11-20.pdf)
- Web app, API, data and deployment: [web/README.md](web/README.md)
- Data pipeline and graph model: [README.md](README.md)
- Retrieval layer and graph schema: [retrieval/README.md](retrieval/README.md)
- Engine design rules: [constraints/engine/](constraints/engine/)
- Dataset guide: [../dataset-documentation/README.md](../dataset-documentation/README.md)

**Major changes**
- Final PR with a summary of all components: [PR #12](https://github.com/BU-Spark/ds-humanitarian-ai-iati/pull/12)
- Benchmark changes ("What changed"): [benchmark/v2/README.md](benchmark/v2/README.md)

**Dependencies**
- Pipeline: [requirements.txt](requirements.txt)
- Retrieval: [retrieval/requirements.txt](retrieval/requirements.txt)
- Web app (deployed): [web/requirements-deploy.txt](web/requirements-deploy.txt)

**Testing**
- Unit and integration tests (pytest): [tests/](tests/)
- Benchmark (how to run, verification): [benchmark/v2/README.md](benchmark/v2/README.md)
- Experiment and evaluation reports: [reports/](reports/)

**Known limitations**
- Pipeline: "Known limitations" in [README.md](README.md)
- Retrieval: "Known limitations" in [retrieval/README.md](retrieval/README.md)
- Benchmark: "Verification and limitations" in [benchmark/v2/README.md](benchmark/v2/README.md)
- Project level: [Known limits](#known-limits) below

### Run it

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
  python -m pytest -q             # tests (466 pass, 2 skipped at commit 62da80c)
```

Website: `python web/build_site.py`, then `python web/server.py`. It needs Neo4j and model keys in `fa26/.env` (see `fa26/web/README.md`). Without them the page loads with the benchmark example.

### Set up your own deployment

The demo runs on BU Spark accounts until the end of January 2027. To run it on your own accounts you need three: a
[Neo4j Aura](https://neo4j.com/cloud/aura/) database, an [Anthropic API key](https://console.anthropic.com/), and a
hosting account ([Railway](https://railway.com/) is what the live site uses; Fly.io also works, see
[web/README.md](web/README.md)). No data has to be copied from our accounts: the pinned dataset is in this repository.

**1. Install and configure.** From the repository root:

```bash
pip install -r fa26/requirements.txt -r fa26/retrieval/requirements.txt -r fa26/web/requirements.txt
cp fa26/.env.example fa26/.env
```

In `fa26/.env`, set `NEO4J_URI`, `NEO4J_USERNAME` and `NEO4J_PASSWORD` (from the Aura console when the database is
created) and `ANTHROPIC_API_KEY`. The other providers in `.env.example` are only for model experiments. Never commit
`.env`.

**2. Load the database.** The pinned dataset (`fa26/benchmark/snapshot`, 449 activities) goes into an empty Aura
database, then the knowledge base and suggestions are built and checked against it:

```bash
python fa26/retrieval/load_neo4j.py --graph-dir fa26/benchmark/snapshot
python fa26/scripts/build_dataset.py build
python fa26/scripts/build_dataset.py check
```

The loader prints CSV rows against database counts. To use newer IATI data instead, run the pipeline
(`python fa26/src/pipeline.py all`), pin the output as a new version (`build_dataset.py pin`, see the script's help),
load that folder with `--reset`, and rebuild.

**3. Run locally.**

```bash
python fa26/web/build_site.py
python fa26/web/server.py
```

Open http://127.0.0.1:8080 and ask a question. `http://127.0.0.1:8080/api/meta` should report `"graph": {"ok": true}`.

**4. Deploy on Railway.** Create a project, add a Postgres service (conversation memory), and set these variables on
the app service:

| Variable | Value |
|---|---|
| `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` | from Aura |
| `ANTHROPIC_API_KEY` | your key |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` |
| `IATI_BASIC_AUTH` (optional) | `user:password` to put the site behind a login |

Then deploy from `fa26/` (the Dockerfile builds the knowledge base and refuses to deploy if the dataset does not
verify):

```bash
cd fa26
python web/build_site.py
npx -y @railway/cli login
npx -y @railway/cli link
npx -y @railway/cli up
```

Check `/api/health` (`{"ok": true}`) and `/api/meta` (`graph.ok` true) on the new URL. Point a custom domain at it
in the Railway service settings.

**Rough monthly cost** (list prices checked 10 December 2026; usage figures are estimates):

| Item | Option | Cost per month |
|---|---|---|
| Hosting | Railway Hobby: $5 fee, which includes $5 of usage; a small app plus Postgres may use a little more | about $5 to $10 |
| Graph database | Aura Free: $0, up to 200,000 nodes and 400,000 relationships (the graph has about 30,000 nodes and 58,000 relationships); pauses when idle | $0 |
| Graph database | Aura Professional, if it must never pause: from $0.09 per GB per hour, minimum 1 GB | about $65 |
| Model | Claude Sonnet 4.6: about $13 per 1,000 questions at list price, about $3 with prompt caching (on by default) | about $3 to $13 per 1,000 questions |

At around 1,000 questions a month, the total is about $8 to $25 with Aura Free, or about $75 to $90 with Aura
Professional. The site also caps traffic at 300 questions per hour.

### Key results and how far to trust them

- **Hunger filter.** On the sample used for tuning (20 of 50 hunger-related), the pipeline catches all 20 at 84% accuracy. That sample shaped the filter, so the score is optimistic. On the held-out sample (15 of 50, unseen during tuning): **87% recall, 68% precision, 84% accuracy**. Recall is deliberate: missing a hunger activity costs more than keeping a borderline one. About 6 of the 19 kept on the held-out sample are false positives.
- **Knowledge base.** Keyword search over the pinned activities (449 on the site; the scores below were measured on the earlier 439-activity output), with English, French and acronym synonyms (`kb/synonyms.py`). On 5 new test questions: top-10 precision 0.70, top-20 recall 0.74. On 12 development questions, scores went up, but those guided the synonym list. The question sets were drafted by an AI assistant and still need checking by a person.
- **Benchmark (v2, re-pinned as v3 on 2 December).** 100 questions: 40 development, 40 held-out, 20 regression. On the 60 regression and development questions (3 December engine), Sonnet 4.6 scores 97.0, Opus 4.6 96.2 and GLM-5.3 96.2. At list prices, 1,000 questions cost about $13 (Sonnet), $23 (Opus) and $2.7 (GLM); with prompt caching, which the site uses, Sonnet is estimated at about $2.7 (cache-write cost excluded). The site runs on Sonnet.

### Known limits

- **Activities are not projects.** A project split across funders with different IATI codes counts as several. Nothing links activities across publishers.
- **Years mean "active during".** An activity counts in a year range if its dates overlap it. "Spend in 2021" is a different question and is not what the system answers.
- **Money is per activity.** When a total spans publishers, the Atlas states how much one publisher reports as received from another, but nothing is subtracted and activities are not merged.
- **Narrative is used only for the hunger filter.** Geography and sector codes are taken as published, with the hunger filter as the one exception.
- **The knowledge base is keyword-only.** It misses jargon and some French records. Embedding search is not built yet.
- **Linked documents:** only WFP publishes useful ones (country plans and annual reports). Oxfam publishes none.

### Decisions already made

- Recall over precision in the hunger filter (team and client).
- The knowledge base holds IATI data only (Brent).
- Every number in an answer comes from the result it cites. The conversation layer writes the reply, but a guard blocks any number that is not in the verified result of that turn.
- Held-out sets stay unseen. If you tune against one, it stops being held-out: draw a new sample and say so.
- Generated graph CSVs are not in git.

### Open items

1. **Website data:** done on 2 December. The website, graph, knowledge base and benchmark run on the pinned pipeline output (449 activities); benchmark answers were recomputed (v3).
2. **Check the knowledge base questions:** Devansh to check the judgments in `kb/eval_questions.json` and `kb/eval_questions_test.json`. Someone other than the drafter should write new questions.
3. **Six review excludes:** John's excludes have no reviewer recorded, and one conflicts with held-out label #31. Devansh and John to resolve.
4. **Milestone 2:** add WFP's linked country plans and annual reports to the knowledge base.
5. **Cost:** measured for Sonnet, Opus and GLM-5.3 (see Key results). A fine-tuned synthesis model has not been tried.
6. **Cross-publisher grouping:** decide how to group activities that describe the same project (see Known limits).
7. **Year wording:** confirm with users whether "active during" is what they mean.

### Client questions and answers

Add each question with its source and the answer as it stands. Point each answer at the doc or result it rests on, and update it when the answer changes. Answers marked _draft_ were written from the repository after the meeting and have not been sent to the person who asked.

#### From the project description

The seven base questions in the project description.

1. **How can IATI data from Oxfam GB, Oxfam America and WFP be cleaned and normalised into a reliable knowledge graph?**
   The pipeline parses the XML, keeps hunger-related activities in the 13 hotspot countries, resolves organisations and exports graph tables. The tables are pinned as one snapshot and loaded into Neo4j, and every node and relationship keeps its source rows. The hunger filter is measured on two hand-labelled samples (see Key results). Duplicate organisations are merged by a hand-checked table applied in the queries, not rewritten in the data. See [README.md](README.md), [docs/hunger-filter.md](docs/hunger-filter.md) and [docs/neo4j-and-cypher.md](docs/neo4j-and-cypher.md).
2. **How can ingestion and cleaning be automated so updated data is loaded each day?**
   Built and tested, but not running on a schedule yet. The refresh workflow starts daily and does real work when the last good refresh is 7 or more days old. It stores verified raw snapshots, never replaces good data with a failed download, and opens a pull request for review instead of changing the site's data directly. GitHub runs scheduled workflows only from the default branch, and the workflow file is not on `main`. See [docs/refresh.md](docs/refresh.md) and [docs/raw-snapshots.md](docs/raw-snapshots.md).
3. **Which data-quality issues most affect relationships between organisations, activities, locations, sectors and funding?**
   - **Organisation identity.** 87 of 235 organisations have no IATI identifier, and the same funder can carry different identifiers under different publishers (WFP, FCDO, ECHO, UNICEF). Shared-partner and top-funder answers depend on the duplicate table.
   - **Sector codes.** Oxfam GB uses its own vocabulary and Oxfam America only "unallocated", so for Oxfam, whether an activity is about hunger rests on text alone.
   - **Money.** The transaction type, negative transactions (about 23% of all transactions) and money WFP passes to Oxfam GB each change a total.
   - **Gaps.** Oxfam America publishes no funders or partners.

   See [retrieval/findings.md](retrieval/findings.md), [retrieval/funding_definition.md](retrieval/funding_definition.md) and [reports/2026-10-15_baseline_and_schema_findings.md](reports/2026-10-15_baseline_and_schema_findings.md).
4. **What Neo4j schema best represents these entities while staying extensible to future publishers?**
   Organisations, activities, countries, regions, sectors, transactions, budgets and their links, as listed in the [field dictionary](../dataset-documentation/DATASETDOC.md#field-dictionary). Each relationship keeps a list of source rows, and money is also stored in whole cents so totals are exact. Results and indicators are not loaded. Adding a fourth publisher has not been tried. It would at least need its organisations added to the duplicate table and a new hunger-filter sample. See [docs/neo4j-and-cypher.md](docs/neo4j-and-cypher.md) and [retrieval/README.md](retrieval/README.md).
5. **Can Graph RAG give reliable natural-language access to funding and activity information while preserving source traceability?**
   Partly. Every number shown is checked against the rows it cites, so answers are traceable. Sonnet 4.6 scores 97.0 on the 60 regression and development questions, but the development questions were used for tuning. The only held-out run (5 November, older engine and 505-activity snapshot) scored Sonnet 72.59 and GLM-5.3 88.94. There is no held-out score for the current engine and dataset. The engine is a planner that picks tested query templates and retrieval tools, plus keyword search for topics. Free Cypher is used only when no template or tool fits, and there is no vector search. See Key results, [reports/figures/README.md](reports/figures/README.md), [benchmark/v2/README.md](benchmark/v2/README.md) and [web/README.md](web/README.md).
6. **What challenges appear when cleaned data is compared with a broader, minimally processed part of the IATI corpus?**
   Not done. No broader part of the corpus was loaded, and there is no raw-versus-cleaned comparison in this repository. The nearest material is the summer graph against the pinned dataset (505 and 449 activities) and the hunger-filter scores before and after the redesign. This is deliverable 5 in the project description and is left for a next team.
7. **What publishing practices would make IATI data more consistent and easier to use?**
   No recommendations document has been written yet (deliverable 4). _Draft_, from the findings under question 3:
   - Use registered organisation identifiers instead of names, and the same identifier for a partner across reports.
   - Publish standard (DAC) sector codes alongside any internal categories.
   - Say why a transaction is negative.
   - When passing money to another publisher, name the provider's activity, so the money can be matched and not counted twice.

#### Final client meeting (4 December): guest questions

- **Olivier: Did we check data accuracy and relevance against narrative text (actual spend by activity area, attribution vs contribution)?**
  A: Partly. The hunger filter reads titles and descriptions and can override sector codes. Country codes were not checked against the narrative, transactions were not linked to it, and attribution versus contribution was not studied.
- **Olivier: Did we merge publishers that describe the same programme as implementer vs funder?**
  A: No. Organisations are merged by name and identifier. Activities are not merged across publishers, and funder and implementer roles stay separate. Flagged for a next team.
- **Ahmed: Would the system catch one project split across funders with different IATI codes?**
  A: No. Each IATI activity identifier is its own record. Linking records across publishers is left for future work. See Known limits.
- **Yassine: How do you handle two publishers reporting conflicting information about the same activity?**
  A: Each publisher's record stays separate under its own identifier, and nothing reconciles them. When a money total spans publishers, the money one reports as received from the other is stated next to it and not subtracted (rule QF-22 in [constraints/engine/2026-12-01_question_frame.md](constraints/engine/2026-12-01_question_frame.md)).
- **Yassine: How does the system tell missing data in IATI from something that genuinely hasn't happened?** (not answered at the meeting)
  A, _draft_: It separates three cases:
  - Questions outside the dataset, such as another country or publisher, get a coverage message (QF-2, QF-17).
  - A search that matches nothing gives an explicit "no matching data" and is never reported as 0 (QF-19, and ANS-5 for templates).
  - A real zero cites the tables it searched (see [constraints/engine/2026-11-20_answer-safety.md](constraints/engine/2026-11-20_answer-safety.md)).

  It cannot tell whether something absent from IATI did not happen or was not published. For example, Oxfam America publishes no Incoming Funds at all, and no publisher here reports planned disbursements. Coverage notes say so where the gap is known.
- **Kenny: How were the evaluation questions chosen?**
  A: For the benchmark, Deniz began with realistic analyst questions and then made them harder with combined filters, ambiguous organisation names, financial edge cases and missing information. Answers are graded on the value, the cited rows, and whether the system asks for clarification when it should. See [benchmark/v2/README.md](benchmark/v2/README.md). The knowledge base questions were drafted by an AI assistant from text-pattern search and WFP activity codes, then judged by reading each candidate. They are not independent, and a person still needs to check the judgments.
- **Olivier: Why one model for planning and for synthesis? Would a cheaper planner or a fine-tuned synthesis model work?**
  A: Sonnet 4.6 plans because on the regression and development questions it matched Opus and GLM-5.3 in accuracy and was faster (on the older held-out run, GLM scored higher; see question 5 above). GLM ran longer and less consistently, and Opus cost more for similar accuracy. The numbers in an answer are never model-written. The conversation model words the reply, and a guard replaces it if it states a number that is not in the verified result, the dataset scope or the user's message. Fact cards and evidence come from the result itself. Cost is in Key results. GLM Flash and a fine-tuned synthesis model have not been run on the benchmark.
- **Olivier: Have you considered a synthetic set of 2,000+ questions for wider coverage?**
  A: Not yet. Each of the 100 expected answers was checked by a second, independent calculation, with some reviewed by hand. A larger generated set would cover more variations, but its answers would need the same checking, or the tests would score against another model's mistakes.
- **Lindsey: How are interpretation errors caught, such as double counting or the wrong year?**
  A: Values are checked against the rows they cite. Interpretation is checked only by the benchmark's reference answers. They are computed from the pinned data independently of the answering engine, but they encode one interpretation of each question, and questions outside the benchmark are not covered. Paired questions that change only the year or the counting rule would strengthen this. Not built yet.
- **Omar: What was the trickiest data or graph-modelling problem, and how was it handled?** (not answered at the meeting)
  A, _draft_: Deciding what a money total means. It changes with the transaction type, negative transactions, and money that one publisher passes to another. We fixed one definition of funding (Incoming Funds), show positive amounts, adjustments and net separately, and state cross-publisher overlap without subtracting it. The second problem was organisation identity (see question 3 above). See [retrieval/funding_definition.md](retrieval/funding_definition.md) and [docs/neo4j-and-cypher.md](docs/neo4j-and-cypher.md).
- **Omar: Was there a finding that genuinely surprised you?** (not answered at the meeting)
  A, _draft_: Two findings stand out, and neither shows in one publisher's table:
  - 37% of Oxfam GB's Incoming Funds (GBP 199.5 million, 225 rows) names WFP as the provider, so adding the two publishers can count that money twice. This is an upper bound: no Oxfam GB row can be matched to a specific WFP row.
  - Negative transactions almost always cancel earlier money from the same donor and activity. For WFP, 0.2% of negative money is left uncancelled.

  See [retrieval/funding_definition.md](retrieval/funding_definition.md) and [retrieval/findings_negatives.md](retrieval/findings_negatives.md).

#### Earlier client meetings

- **Brent (9 October): Should indirect support (infrastructure, staffing) count as hunger-related?**
  A: Brent leaned towards including indirect support that is tied to a hunger goal and kept identifiable. Andrew added that this means actual secondary activities, not assumed benefits. [docs/hunger-filter.md](docs/hunger-filter.md) still lists this as "waiting on the client" and should be updated.
- **Sylvan (23 October): Is the hunger filter applied at retrieval or before the graph? Could it weight matches instead of yes/no?**
  A: It runs in the pipeline before the graph is built, so the graph holds only kept activities. Each kept activity now carries a `confidence` (high, medium, low) and the terms that matched. See [docs/hunger-filter.md](docs/hunger-filter.md).
- **Amy (6 November): Are negative transactions returned money, promised money not given, or something else?**
  A: The data does not say. Most cancel earlier money from the same donor and activity, and over a third of WFP's negative rows (mostly small, about 5% of the money) are same-day moves to a sibling activity in the same country plan. They are shown as a separate "adjustments" figure. See [retrieval/findings_negatives.md](retrieval/findings_negatives.md).
- **Brent (6 November): IATI separates planned and actual transactions. Does that change the totals?**
  A: Not in this data. No publisher here reports planned disbursements, and the value date equals the transaction date on every row. See [retrieval/findings_negatives.md](retrieval/findings_negatives.md).
- **Emmanuel (6 November): Why use WFP data to represent hunger? Could other organisations' and research groups' data be included?**
  A: The three publishers and the FAO-WFP hotspot countries were inherited from the summer prototype. Which activities count as hunger is set by the team's filter, not by WFP's definitions. Other sources would go through the same pipeline but were not added. His suggestion to separate undernutrition from food insecurity was not built.
- **Brent (20 November): Should the system keep a history of funding changes, or only the latest values?**
  A: Brent called version comparison a nice-to-have. The site shows the pinned dataset only. The refresh process stores verified raw snapshots, but it is not running yet and no durable store has been set up, so there is no history to compare yet (see [dataset documentation](../dataset-documentation/DATASETDOC.md)).
- **Brent (20 November): What should the final documentation include beyond setup and usage?**
  A: A short plain-language summary (what the project is, why it matters, future directions) to share with guests and podcast contacts, and the team's experience with Neo4j, graphs and Cypher. The second is [docs/neo4j-and-cypher.md](docs/neo4j-and-cypher.md). There is no plain-language summary in this repository yet.
- **Brent (20 November): Should a next team take on the whole IATI corpus, a larger segment, or the foundations?**
  A: George said it depends on IATI's needs: large-scale work needs data engineering (layered storage feeding the graph), while analysis work needs more UI and explanation. Brent suggested a country case study with many organisations, such as Ukraine.
