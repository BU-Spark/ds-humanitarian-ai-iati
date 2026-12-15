# Dataset documentation: Fall 2026

Local documentation reviewed on 7 December 2026 against the archived implementation at commit `62da80ce80e1b2345a91481332733bc847e69b3e`. Counts below describe the pinned December 2 dataset, not a new download or a verified current production state.

## Project information

| Item | Description |
| --- | --- |
| Project | Humanitarian AI: Knowledge Graphs with IATI / IATI Atlas |
| Repository | <https://github.com/BU-Spark/ds-humanitarian-ai-iati> |
| Client / contact | Humanitarian AI Today / Brent Phillips |
| Course | Boston University DS 701, Fall 2026, BU Spark! |
| Goal | Prepare selected hunger-related IATI data, connect records in Neo4j, and support natural-language exploration with inspectable source evidence. |
| Project Google Drive | [Project folder](https://drive.google.com/drive/folders/1qmYjn_Lpsc1PwC87DisfRR1l2CT2jtE4). Link supplied by Deniz; Spark ownership and access permissions still need confirmation. |
| Website | <https://ds-humanitarian-ai-iati-production.up.railway.app/>; deployed state must be checked separately. |

## Dataset information and locations

The input is publisher-reported IATI 2.x XML for Oxfam GB (`oxfamgb`), Oxfam America (`oxfamus`) and WFP (`wfp`). The collection code uses the [IATI Bulk Data Service](https://bulk-data.iatistandard.org/) dataset index and its listed XML URLs. The pinned output is [22 CSV files and a manifest](../fa26/benchmark/snapshot/), not a complete raw XML archive.

The [field dictionary](DATASETDOC.md#field-dictionary) describes each table and column. The [project data-location table](../README.md#data-locations) identifies raw working copies, historical objects, generated candidate CSVs, review files, derived indexes and benchmark resources.

Tags: humanitarian aid, hunger, food security, transparency, international development, knowledge graphs, NLP, information retrieval, entity resolution, data quality, financial reporting, sustainability.

## Motivation

The summer prototype demonstrated that selected IATI records could be connected in a graph. Fall work addresses unreliable keyword filtering, inconsistent organisation identifiers, financial ambiguity, reproducible updates and traceability. The resulting slice supports activity exploration, financial calculations within explicit scope, graph queries and evaluation. It is not designed to establish programme outcomes, complete aid flows or unmet humanitarian need.

## Composition

The exported instances are activities, organisations, transactions, budgets, countries and other classification/location entities, plus relationship records. Formats are raw XML, UTF-8 CSV, JSON manifests/evaluation material and a generated SQLite FTS5 index. Neo4j is a derived serving representation, not the authoritative raw archive.

### Pinned dataset snapshot

| Property | Value |
| --- | --- |
| Dataset version / label | 3 / `pipeline 2026-12-02` |
| Pinned on | 2026-12-02; this is not the original date of every publisher record or XML download |
| Snapshot identity | `1ce500a67c53ac944d8092bce9d21d2628e99bea9eaf0b947b21f1f60535c338` |
| Size | 4,908,834 bytes of CSV content, excluding manifest and derived indexes |
| Files | 22 CSV tables; table row counts and column counts are in the dictionary |
| Activity instances | 449: Oxfam GB 316; WFP 122; Oxfam America 11 |
| Other principal instances | 24,937 transactions; 3,863 budgets; 235 organisations; 13 countries |
| Activity table fields | 25; other table schemas vary |
| Filter match labels | `sector` 84; `sdg` 11; `keyword` 203; `keyword_over_sector` 27; `keyword_weak` 124 |
| Confidence labels | `high` 95; `medium` 203; `low` 151 |
| Meaning of labels | Rule-derived inclusion/confidence metadata, not independently verified ground truth |
| Activity date coverage | Earliest start 2007-11-01; latest end 2031-12-31, as described by the manifest; planned future end dates are possible |

Counts are parsed CSV records excluding headers. They are not necessarily identical to loaded Neo4j counts: duplicate relationships can merge while retaining multiple source IDs, some links are generated from node columns, and administrative load metadata adds nodes.

This is a deterministic, filtered slice, not a random or representative sample of all IATI records. Geography comes from 13 countries in the configured FAO–WFP June–November 2026 hotspot scope: Afghanistan, DRC, Haiti, Lebanon, Madagascar, Mali, Myanmar, Nigeria, Palestine, Sudan, Somalia, South Sudan and Yemen. The snapshot is not a continuously updated hotspot assessment.

Activities contain titles/descriptions, publisher identity, dates, classifications and filter metadata. Transactions contain publisher-reported values, currencies, dates and types. Relationship tables carry connection keys and sometimes percentages/roles. Empty fields reflect unavailable or unexported information; they must not be silently interpreted as zero. Descriptions are truncated to 2,000 characters in the activity export after filtering the full text.

### Other datasets and labels

| Resource | Instances / format | Purpose and limits |
| --- | --- | --- |
| [First hunger sample](../fa26/data/hunger_filter_sample_50.csv) | 50 activity examples, CSV with embedded record JSON | Manual binary hunger-relevance evaluation; small selected sample. |
| [Second hunger sample](../fa26/data/hunger_filter_sample_devansh_50.csv) | 50 activity examples, CSV plus [record JSON](../fa26/data/hunger_filter_sample_devansh_50_records.json) | Additional filter evaluation; use its schema and review notes rather than treating samples as a random global survey. |
| [Benchmark questions](../fa26/benchmark/v2/questions.json) | 100 questions with split metadata and reference answers | 20 regression, 40 development, 40 held-out; not a training dataset or population sample. |
| [KB development questions](../fa26/kb/eval_questions.json) | 12 search questions, JSON | Search relevance development; draft judgements and tuning exposure are documented. |
| [KB test questions](../fa26/kb/eval_questions_test.json) | 5 search questions, JSON | Not fully blind after synonym choices used its results; require independent review for stronger claims. |
| Raw snapshots | Variable number/size; XML objects + JSON run manifests | Created by capture/refresh; no complete committed historical archive or verified external archive location is claimed. |
| Search index / Neo4j | Generated from the pinned CSVs | Derived representations, not separate independently collected data. |

### Splits, missing information and noise

Keep regression/development/held-out benchmark splits distinct. Model-facing exports exclude keys; evaluator files in Git are not secret, and prior exposure limits independence. The pinned version 3 answer keys are recomputed for the new files. Old live scores remain historical.

Known noise includes missing identifiers, aliases, anonymised partners, ambiguous locations, repeated relationships, negative adjustments and mirrored transaction categories. Keyword matches can be false positives or miss relevant descriptions. The small Oxfam America slice and uneven reporting mean publisher comparisons are not like-for-like coverage comparisons.

The pinned CSV files are self-contained for documented offline calculations. Recollection and enrichment depend on mutable publisher XML, IATI indexes/codelists and externally linked documents. Availability and immutability are not guaranteed. Raw object hashes preserve locally captured versions, but do not archive every external document or certify publisher truth. Neo4j hosting and model services may carry fees/quotas; their terms are separate from source-data licensing.

### Interpretation and cross-publisher matching

Evidence checks establish consistency with the published records; they do not independently verify locations, sector assignments, actual delivery or programme outcomes. A missing record means no matching information was found in this dataset, not that an activity or payment never occurred.

Activities are keyed by IATI activity identifier. Organisation alias resolution does not establish that two different activity IDs represent the same programme. The related-activity table is empty in this snapshot, so it supplies no explicit links between programme and sub-activity records. Before combining publishers, distinguish separate contributions from repeated reporting of the same funds. Country or sector associations alone do not establish how much money reached a particular intervention.

### Confidentiality and sensitive content

Inputs are public publisher records; the project is not intended to collect private communications or confidential beneficiary records. Public titles, narratives, partner names or locations may nevertheless identify people or sensitive operations. Conflict, emergencies and humanitarian descriptions may be distressing. No exhaustive personal-data or harmful-content audit is asserted. Review raw text, exports and linked material before wider redistribution; do not include private credentials or website conversations in the public dataset.

## Collection process

The downloader fetches the Bulk Data index, selects the three publishers and uses configured country/file heuristics, including forced selections and monolithic-file fallback. This is deterministic selection, not probabilistic sampling. `--all-files` changes the file-selection scope; it does not mean the resulting filtered dataset is all IATI.

The snapshot capture streams files to staging, checks allowed IATI XML structure and size, hashes and verifies objects, then writes run manifests. This is structural validation, not full IATI XSD compliance or verification of humanitarian facts. The parser and resolver apply further checks and transformations.

The pinned export date is 2026-12-02. Exact per-file download times and selection scope belong in raw capture manifests. The committed graph manifest alone does not establish all download timestamps. Activities and transactions can describe earlier periods or future planned dates. Do not substitute pin time for transaction date or publisher update time.

## Preprocessing, cleaning and labelling

Code: [parser/filter](../fa26/src/parse_filter.py), [configuration](../fa26/src/config.py), [organisation resolver](../fa26/src/resolve_orgs.py), [snapshot capture](../fa26/src/snapshot_download.py), [refresh](../fa26/src/live_updates.py).

1. Keep activities targeting configured hotspots through activity or transaction country codes.
2. Apply standard sector/humanitarian cluster matches, SDG 2, strong/contextual keywords and reviewable weak matches. Strong text can retain a low-confidence case despite non-hunger sector coding. Ignore organisation-name triggers and publisher-specific sector names in text matching. See [the full rule order](../fa26/docs/hunger-filter.md).
3. Record match basis, terms, confidence and reviewer decisions. These labels reflect rules/review, not a measured outcome.
4. Normalize/export organisation references and graph tables. Curated alias/duplicate rules are also applied by retrieval tools; not every raw reference is physically rewritten into one node.
5. Load typed dates and monetary values into Neo4j. The loader also stores integer cents for money totals. CSV values remain source export strings; this is not currency conversion.
6. Build the search index from the same serving snapshot. Keyword synonyms/ranking can change search results and need separate evaluation.

Raw data is retained by the snapshot store when that workflow is used. `data/raw/` is a working mirror; keep `objects/` and run manifests in a durable backed-up store. The external storage location is an outstanding handoff item. There is no deletion/retention policy implemented by default. Exporting old XML does not automatically restore a live website.

## Uses

Completed uses include hunger-filter assessment, organisation/graph analysis, activity search, financial queries, evidence validation and model/workflow evaluation. Potential uses include additional publishers, IATI-linked document search and version comparison, provided coverage and performance are measured.

Do not use this slice as a complete global aid ledger, a beneficiary database, a causal evaluation of programmes, or proof that an unreported organisation/country has no activity. Do not add different currencies or transaction types, sum overlapping publisher totals without analysis, or treat missing data/search hits as ground-truth negatives. Financial quantities can summarize periods rather than individual bank payments.

## Distribution

The source records and GitHub repository are publicly accessible, but a final client-approved access classification for all derived exports and archives is not recorded here. Confirm it with the client/PM before final delivery. Keep secrets and conversations restricted. Use the project Drive folder linked above for agreed final data delivery once Spark ownership and access permissions are confirmed.

The repository root [LICENSE](../LICENSE) is GPL-3.0 for code; this is not a blanket license for publisher data, external documents or third-party libraries. Legacy app metadata claiming MIT conflicts with the root license and needs maintainer resolution. Check publisher/data-service and linked-document terms before redistribution; no complete source-license audit is claimed.

## Maintenance

Future contributors should use a feature branch from the agreed `dev` branch, update data/code/documentation together and request review. A changed pinned dataset needs a higher version and a new snapshot identity; recompute keys and derived indexes, load the matching graph, run checks and retain the prior release. See [refresh and release](../fa26/README.md#refresh-and-release).

The scheduled workflow checks daily and defaults to refreshing when seven days have elapsed since success. On the default branch, with Actions enabled and permissions available, it can open a data re-pin PR to `dev`. Release currently uses a local script with credentials, graph reset/load and Railway deployment; no successful production schedule is certified by this datasheet.

Agree a named maintainer, hosting/API budget, durable archive, retention and restore policy, and client contact for future questions. These responsibilities are not settled merely by code existing in Git.

## Other information

A source-row identifier is positional within one snapshot. Keep the full snapshot hash with exported answers. A zero-result manifest citation documents the searched tables, not real-world absence. See [the client-facing explanation and reproducible example](../README.md#worked-example-a-citation-belongs-to-a-snapshot).

## Field dictionary

Source: `fa26/benchmark/snapshot`, pinned 2026-12-02. This lists every header in the 22 committed CSVs. Counts describe this version only.

### Conventions

CSV columns are serialized text; blank means unavailable/unset, not zero. Dates are ISO-style strings when supplied. Numeric and boolean conversion occurs in the loader. Codes must be interpreted with their IATI vocabulary. `value_cents`, `source_id` and `source_ids` are derived Neo4j properties, not columns in these CSV files.

Entity keys join tables, while evidence identifiers (`filename.csv:row:N`) locate parsed data records, counted from one after the header. A source-row ID is meaningful only with its snapshot hash. Duplicate relationship rows can merge to one graph relationship with all source IDs retained.

The loader derives HAS_TRANSACTION and HAS_BUDGET from each node row’s `iati_identifier`; those links do not have standalone relationship CSVs. See [schema implementation](../fa26/retrieval/schema_prototype.py).

### Table inventory

| File | Rows | Fields | Bytes |
| --- | ---: | ---: | ---: |
| `nodes_activities.csv` | 449 | 25 | 367,720 |
| `nodes_budgets.csv` | 3,863 | 8 | 390,832 |
| `nodes_countries.csv` | 13 | 3 | 221 |
| `nodes_emergencies.csv` | 0 | 5 | 40 |
| `nodes_locations.csv` | 122 | 8 | 7,617 |
| `nodes_organisations.csv` | 235 | 3 | 10,277 |
| `nodes_policy_markers.csv` | 0 | 2 | 10 |
| `nodes_regions.csv` | 0 | 4 | 32 |
| `nodes_sdgs.csv` | 2 | 4 | 87 |
| `nodes_sectors.csv` | 22 | 5 | 2,608 |
| `nodes_transactions.csv` | 24,937 | 12 | 2,541,436 |
| `rel_classified_as.csv` | 1,051 | 3 | 35,613 |
| `rel_contributes_to.csv` | 123 | 2 | 4,201 |
| `rel_located_at.csv` | 122 | 2 | 7,942 |
| `rel_marked_with.csv` | 0 | 3 | 41 |
| `rel_participates.csv` | 3,443 | 3 | 149,251 |
| `rel_related_activity.csv` | 0 | 3 | 33 |
| `rel_reports.csv` | 449 | 2 | 17,006 |
| `rel_responds_to.csv` | 0 | 2 | 30 |
| `rel_targets_country.csv` | 449 | 4 | 14,899 |
| `rel_targets_region.csv` | 0 | 3 | 38 |
| `rel_transaction_edges.csv` | 24,100 | 3 | 1,358,900 |

### nodes_activities.csv

| Field | Meaning |
| --- | --- |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |
| `title` | Publisher-reported activity title. |
| `description` | Activity narrative exported up to 2,000 characters; filtering examines the full input text. |
| `status` | IATI activity status code; not current operational verification. |
| `humanitarian` | Publisher-reported humanitarian flag; blank is not false. |
| `start_planned` | Planned start date; ISO date text when provided. |
| `start_actual` | Actual start date; ISO date text when provided. |
| `end_planned` | Planned end date; may be in the future. |
| `end_actual` | Actual end date when reported. |
| `default_currency` | Activity default currency code; not a converted monetary value. |
| `publisher` | Collection publisher slug: oxfamgb, oxfamus or wfp. |
| `hierarchy` | Publisher activity hierarchy code. |
| `last_updated` | Publisher last-updated timestamp, not download or pin time. |
| `aid_type` | Reported aid-type classification code. |
| `finance_type` | Reported finance-type classification code. |
| `flow_type` | Reported flow-type classification code. |
| `tied_status` | Reported tied-status classification code. |
| `collaboration_type` | Reported collaboration classification code. |
| `scope` | Reported activity-scope code. |
| `capital_spend` | Reported capital-spend percentage, if available. |
| `hotspot_countries` | Delimited hotspot country codes associated with the activity; use relationship tables for queries. |
| `match_basis` | Filtering rule responsible for inclusion: sector, sdg, keyword, keyword_over_sector or keyword_weak in this snapshot. |
| `confidence` | Rule-derived high/medium/low confidence; not a model probability. |
| `review_status` | Manual-review state recorded by the pipeline. |
| `match_terms` | Matched keyword/context terms recorded by the filter. |

### nodes_budgets.csv

| Field | Meaning |
| --- | --- |
| `budget_id` | Generated budget key within this export. |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |
| `type` | IATI budget type: original/revised code; do not assume revisions are distinct funding. |
| `status` | Reported budget status code. |
| `period_start` | Budget period start date. |
| `period_end` | Budget period end date. |
| `value` | Signed exported monetary amount; interpret with currency and transaction/budget type. Blank is not zero. |
| `currency` | Reported currency code; totals must remain per currency. |

### nodes_countries.csv

| Field | Meaning |
| --- | --- |
| `code` | Country ISO2 code. |
| `name` | Reported or code-list display name; not necessarily unique. |
| `hotspot_tier` | Configured country concern tier (1, 2 or 3) for the selected outlook. |

### nodes_emergencies.csv

| Field | Meaning |
| --- | --- |
| `emergency_key` | Composite emergency key used by relationship joins. |
| `code` | Classification code; interpret with the table’s vocabulary where present. |
| `vocabulary` | IATI vocabulary identifier qualifying the code; codes are not globally unique. |
| `type` | Reported humanitarian emergency type code. |
| `name` | Reported or code-list display name; not necessarily unique. |

### nodes_locations.csv

| Field | Meaning |
| --- | --- |
| `location_id` | Generated location key. |
| `name` | Reported or code-list display name; not necessarily unique. |
| `ref` | Reported location reference, distinct from generated location_id. |
| `lat` | Latitude as reported, when present. |
| `lon` | Longitude as reported, when present. |
| `adm_code` | Reported administrative area code. |
| `adm_vocab` | Vocabulary qualifying the administrative area code. |
| `feature` | Location feature designation/code. |

### nodes_organisations.csv

| Field | Meaning |
| --- | --- |
| `ref` | Organisation reference or pipeline key; identifier availability and duplicates vary. |
| `name` | Reported or code-list display name; not necessarily unique. |
| `type` | Reported organisation type code. |

### nodes_policy_markers.csv

| Field | Meaning |
| --- | --- |
| `code` | Classification code; interpret with the table’s vocabulary where present. |
| `name` | Reported or code-list display name; not necessarily unique. |

### nodes_regions.csv

| Field | Meaning |
| --- | --- |
| `region_key` | Composite region key. |
| `code` | Classification code; interpret with the table’s vocabulary where present. |
| `vocabulary` | IATI vocabulary identifier qualifying the code; codes are not globally unique. |
| `name` | Reported or code-list display name; not necessarily unique. |

### nodes_sdgs.csv

| Field | Meaning |
| --- | --- |
| `sdg_key` | Composite SDG goal/target key. |
| `code` | Classification code; interpret with the table’s vocabulary where present. |
| `level` | SDG goal or target level. |
| `name` | Reported or code-list display name; not necessarily unique. |

### nodes_sectors.csv

| Field | Meaning |
| --- | --- |
| `sector_key` | Composite sector key qualifying vocabulary and code. |
| `code` | Classification code; interpret with the table’s vocabulary where present. |
| `vocabulary` | IATI vocabulary identifier qualifying the code; codes are not globally unique. |
| `name` | Reported or code-list display name; not necessarily unique. |
| `is_hunger` | Pipeline flag identifying a configured hunger-sector code. |

### nodes_transactions.csv

| Field | Meaning |
| --- | --- |
| `tx_id` | Generated transaction key within the activity/export; not a bank-payment identifier. |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |
| `type` | IATI transaction type code: 1 Incoming Funds, 2 Outgoing Commitment, 3 Disbursement, 4 Expenditure; other codes follow IATI. |
| `date` | Reported transaction date. |
| `value` | Signed exported monetary amount; interpret with currency and transaction/budget type. Blank is not zero. |
| `currency` | Reported currency code; totals must remain per currency. |
| `value_date` | Reported date associated with valuation of the amount. |
| `recipient_country` | Transaction-level recipient country code, if supplied. |
| `sector_code` | Transaction-level sector code, distinct from activity-level sectors. |
| `sector_vocab` | Vocabulary qualifying transaction sector_code. |
| `aid_type` | Reported aid-type classification code. |
| `humanitarian` | Publisher-reported humanitarian flag; blank is not false. |

### rel_classified_as.csv

| Field | Meaning |
| --- | --- |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |
| `sector_key` | Composite sector key qualifying vocabulary and code. |
| `percentage` | Publisher-reported allocation percentage, when available. Absence is not equal allocation; query totals may not apportion by it. |

### rel_contributes_to.csv

| Field | Meaning |
| --- | --- |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |
| `sdg_key` | Composite SDG goal/target key. |

### rel_located_at.csv

| Field | Meaning |
| --- | --- |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |
| `location_id` | Generated location key. |

### rel_marked_with.csv

| Field | Meaning |
| --- | --- |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |
| `marker_code` | Foreign key to policy marker code. |
| `significance` | Reported policy-marker significance code. |

### rel_participates.csv

| Field | Meaning |
| --- | --- |
| `org_ref` | Organisation key/reference; joins nodes_organisations.ref; may be synthetic/name-derived. |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |
| `role` | IATI participation role code (1 funding, 2 accountable, 3 extending, 4 implementing). |

### rel_related_activity.csv

| Field | Meaning |
| --- | --- |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |
| `related_ref` | Identifier of the related activity; may be outside this filtered slice. |
| `type` | IATI related-activity relationship type. |

### rel_reports.csv

| Field | Meaning |
| --- | --- |
| `org_ref` | Organisation key/reference; joins nodes_organisations.ref; may be synthetic/name-derived. |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |

### rel_responds_to.csv

| Field | Meaning |
| --- | --- |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |
| `emergency_key` | Composite emergency key used by relationship joins. |

### rel_targets_country.csv

| Field | Meaning |
| --- | --- |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |
| `country_code` | Country code joining nodes_countries.code. |
| `percentage` | Publisher-reported allocation percentage, when available. Absence is not equal allocation; query totals may not apportion by it. |
| `is_hotspot` | Pipeline flag marking the country link as in the configured hotspot set. |

### rel_targets_region.csv

| Field | Meaning |
| --- | --- |
| `iati_identifier` | IATI activity identifier; joins activity-linked records to nodes_activities. |
| `region_key` | Composite region key. |
| `percentage` | Publisher-reported allocation percentage, when available. Absence is not equal allocation; query totals may not apportion by it. |

### rel_transaction_edges.csv

| Field | Meaning |
| --- | --- |
| `tx_id` | Generated transaction key within the activity/export; not a bank-payment identifier. |
| `org_ref` | Organisation key/reference; joins nodes_organisations.ref; may be synthetic/name-derived. |
| `edge` | Transaction-organisation direction code: PROVIDED_BY or RECEIVED_BY; loader maps to directed graph links. |

### Non-graph datasets

The [Fall 2026 datasheet](DATASETDOC.md#other-datasets-and-labels) lists filter samples and search/evaluation sets. They are not graph tables.

#### Hunger-filter sample CSVs

`hunger_filter_sample_50.csv`: 50 rows, 12 fields, 1,138,472 bytes. Binary labels: 20 `yes`, 30 `no`. This sample was used during filter tuning.

| Field | Meaning |
| --- | --- |
| `activity_id` | IATI activity identifier for the labelled example. |
| `publisher` | Collection publisher slug: oxfamgb, oxfamus or wfp. |
| `title` | Publisher-reported activity title. |
| `description` | Narrative excerpt used for sample review; use the corresponding record JSON for the parsed activity input. |
| `old_filter` | Recorded original-filter inclusion result. |
| `match_basis` | Filtering rule responsible for inclusion: sector, sdg, keyword, keyword_over_sector or keyword_weak in this snapshot. |
| `manual_label` | Reviewed hunger-relevance label: `yes` or `no`; see the sample-specific labelling process above. |
| `improved_filter` | Recorded improved-filter inclusion result. |
| `record_json` | Serialized activity input for reproducible filter evaluation. |
| `sector_codes` | Reported sector codes used to inspect the example. |
| `sector_names` | Reported sector display names; not independent relevance labels. |
| `hotspot_countries` | Delimited hotspot country codes associated with the activity; use relationship tables for queries. |

`hunger_filter_sample_devansh_50.csv`: 50 rows, 11 fields, 41,368 bytes. Binary labels: 15 `yes`, 35 `no`. The collection used publisher-stratified random selection (25 Oxfam GB, 15 WFP, 10 Oxfam America; seed 2026), excluding the first sample. Per the filter review notes, Claude drafted labels and rationales from titles and descriptions, and Devansh reviewed every row. These are relevance judgements, not independent verification of programme outcomes.

| Field | Meaning |
| --- | --- |
| `activity_id` | IATI activity identifier for the labelled example. |
| `publisher` | Collection publisher slug: oxfamgb, oxfamus or wfp. |
| `hotspot_countries` | Delimited hotspot country codes associated with the activity; use relationship tables for queries. |
| `title` | Publisher-reported activity title. |
| `description` | Narrative excerpt used for sample review; use the corresponding record JSON for the parsed activity input. |
| `sector_codes` | Reported sector codes used to inspect the example. |
| `sector_names` | Reported sector display names; not independent relevance labels. |
| `manual_label` | Reviewed hunger-relevance label: `yes` or `no`; see the sample-specific labelling process above. |
| `notes` | Reviewer notes / rationale. |
| `draft_label` | AI-drafted hunger-relevance label retained for comparison with the reviewed label. |
| `draft_note` | AI-drafted rationale based on the activity title and description. |

#### Benchmark JSON

Public questions have `id` and `question`; original regression questions also expose their original `value_type` and `contract`. Submission metadata includes `benchmark_id`, `snapshot_id`, `split` and `run_name`. Answers include `id`, `status`, `facts` (keyed `value` and `evidence`) and `reasons`; latency and measured run cost are optional. Split membership is in `splits.json`. See [the scorer contract](../fa26/benchmark/v2/README.md).

#### Search evaluation JSON

Development and test question files define queries, scope filters and expected relevant activities. These are small relevance judgements, not measured beneficiary outcomes. The generated SQLite schema and field weights are documented in [the search guide](../fa26/docs/knowledge-base.md) and implemented in [the builder](../fa26/kb/build.py).
