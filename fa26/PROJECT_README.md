# IATI Humanitarian AI: start here

A pipeline turns IATI data from three publishers (Oxfam GB, Oxfam America, WFP) into a graph of hunger-related activities in hotspot countries. A website answers questions about it, and every answer is checked against the rows it cites. This page is the map. The linked docs hold the detail.

Client guidance (Brent, Sylvan, Amy): IATI data only for the knowledge base, queryable and exportable; start small and measure each step; build in milestones.

## Current state (December 2026)

- **Activities:** 449 hunger-related activities from the pipeline output pinned on 2 December 2026 (Oxfam GB 316, WFP 122, Oxfam America 11).
- **Website, graph, knowledge base and benchmark** all run on this pinned dataset (snapshot `1ce500a6`, benchmark v3). It replaced the older 505-activity benchmark snapshot, which had no WFP asset-creation records.
- **Live site:** https://ds-humanitarian-ai-iati-production.up.railway.app

## Who built what

| Area | Owner | Main files | Status |
|---|---|---|---|
| Pipeline, hunger filter, review layer, labelled samples | Devansh | `fa26/src/parse_filter.py`, `review.py`, `data/review/`, `docs/hunger-filter.md` | Done; see open items |
| ETL, organisation resolution, live IATI updates | John | `fa26/src/resolve_orgs.py`, `live_updates.py`, `.github/workflows/iati-live-update.yml` | Merged to `dev` via PR #12 |
| Query templates, answer engine, website (Atlas), conversation layer | George | `fa26/src/ask.py`, `src/host.py`, `src/tools/`, `fa26/web/` | Merged to `dev` (PR #8, PR #12) |
| Retrieval tools, Neo4j loader, entity resolver, schema | Alex | `fa26/retrieval/`, `src/tools/` | Merged via PR #8 |
| Benchmark, pinned snapshots | Deniz | `fa26/benchmark/`, `benchmark/snapshot/` | Snapshots merged (PR #7) |
| Knowledge base (keyword search, synonyms, count) | Devansh | `fa26/kb/`, `docs/knowledge-base.md` | Milestone 1 done; merged to `dev` via PR #12 |
| Review and merges into `dev` | Naky | | |
| Project management | Varuni | | |

## Documentation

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
  python -m pytest -q             # tests (466 pass, 2 skipped at commit 62da80c)
```

Website: `python web/build_site.py`, then `python web/server.py`. It needs Neo4j and model keys in `fa26/.env` (see `fa26/web/README.md`). Without them the page loads with the benchmark example.

## Set up your own deployment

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

## Key results and how far to trust them

- **Hunger filter.** On the sample used for tuning (20 of 50 hunger-related), the pipeline catches all 20 at 84% accuracy. That sample shaped the filter, so the score is optimistic. On the held-out sample (15 of 50, unseen during tuning): **87% recall, 68% precision, 84% accuracy**. Recall is deliberate: missing a hunger activity costs more than keeping a borderline one. About 6 of the 19 kept on the held-out sample are false positives.
- **Knowledge base.** Keyword search over the pinned activities (449 on the site; the scores below were measured on the earlier 439-activity output), with English, French and acronym synonyms (`kb/synonyms.py`). On 5 new test questions: top-10 precision 0.70, top-20 recall 0.74. On 12 development questions, scores went up, but those guided the synonym list. The question sets were drafted by an AI assistant and still need checking by a person.
- **Benchmark (v2, re-pinned as v3 on 2 December).** 100 questions: 40 development, 40 held-out, 20 regression. On the 60 regression and development questions (3 December engine), Sonnet 4.6 scores 97.0, Opus 4.6 96.2 and GLM-5.3 96.2. At list prices, 1,000 questions cost about $13 (Sonnet), $23 (Opus) and $2.7 (GLM); with prompt caching, which the site uses, Sonnet is estimated at about $2.7 (cache-write cost excluded). The site runs on Sonnet.

## Known limits

- **Activities are not projects.** A project split across funders with different IATI codes counts as several. Nothing links activities across publishers.
- **Years mean "active during".** An activity counts in a year range if its dates overlap it. "Spend in 2021" is a different question and is not what the system answers.
- **Money is per activity.** When a total spans publishers, the Atlas states how much one publisher reports as received from another, but nothing is subtracted and activities are not merged.
- **Narrative is used only for the hunger filter.** Geography and sector codes are taken as published, with the hunger filter as the one exception.
- **The knowledge base is keyword-only.** It misses jargon and some French records. Embedding search is not built yet.
- **Linked documents:** only WFP publishes useful ones (country plans and annual reports). Oxfam publishes none.

## Decisions already made

- Recall over precision in the hunger filter (team and client).
- The knowledge base holds IATI data only (Brent).
- Every number in an answer comes from the result it cites. The conversation layer writes the reply, but a guard blocks any number that is not in the verified result of that turn.
- Held-out sets stay unseen. If you tune against one, it stops being held-out: draw a new sample and say so.
- Generated graph CSVs are not in git.

## Open items

1. **Website data:** done on 2 December. The website, graph, knowledge base and benchmark run on the pinned pipeline output (449 activities); benchmark answers were recomputed (v3).
2. **Check the knowledge base questions:** Devansh to check the judgments in `kb/eval_questions.json` and `kb/eval_questions_test.json`. Someone other than the drafter should write new questions.
3. **Six review excludes:** John's excludes have no reviewer recorded, and one conflicts with held-out label #31. Devansh and John to resolve.
4. **Milestone 2:** add WFP's linked country plans and annual reports to the knowledge base.
5. **Cost:** measured for Sonnet, Opus and GLM-5.3 (see Key results). A fine-tuned synthesis model has not been tried.
6. **Cross-publisher grouping:** decide how to group activities that describe the same project (see Known limits).
7. **Year wording:** confirm with users whether "active during" is what they mean.

## Client questions and answers

Add each question with its source and the answer as it stands. Point each answer at the doc or result it rests on, and update it when the answer changes.

### Data accuracy and attribution (30,000-activity analysis, five publishers)

- **Q: Did we check data accuracy and relevance against narrative text (actual spend by activity area, attribution vs contribution)?**
  A: Partly. The hunger filter reads narrative text and can override sector codes. Geography, sector codes outside the filter, spend by activity area, and attribution vs contribution were not checked.
- **Q: Did we merge publishers that describe the same programme as implementer vs funder?**
  A: No. Organisations are merged by name. Activities are not merged across publishers, and funder and implementer roles stay separate.
- **Q: Would the system catch one project split across funders with different IATI codes?**
  A: No. Each activity counts as its own project. See Known limits.

### Evaluation and models

- **Q: How were the knowledge base evaluation questions made?**
  A: Drafted by an AI assistant from text-pattern search and WFP activity codes, then judged by reading each candidate. Not independent. A person needs to check the judgments.
- **Q: Why one model for planning and for synthesis? Would a cheaper planner or a fine-tuned synthesis model work?**
  A: Sonnet 4.6 is the planner because the benchmark found it as accurate as Opus and the fastest. Synthesis is not a model: the answer sentence is built from verified facts. Cost per answer has not been measured. GLM flash and a fine-tuned model have not been tested on the benchmark.
- **Q: How are interpretation errors caught, such as double counting or the wrong year?**
  A: Values are checked against the rows they cite. Interpretation is checked only by the benchmark's reference answers, so questions outside it are not covered. Double counting across publishers and the year definition are open (see Known limits).

### From the project description

- _Placeholder: add the project-description questions and answers here._

