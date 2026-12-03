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
