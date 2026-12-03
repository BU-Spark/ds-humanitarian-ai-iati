# Working with Neo4j, graphs and Cypher: what we learned

Draft for the final documentation, written 2026-12-02 from the retrieval layer
(`fa26/retrieval/`). It covers loading the graph and the query tools. The
text-to-Cypher experiments, the router and the benchmark are George's and
Deniz's to add.

Figures are from dataset version 3 (`fa26/benchmark/snapshot`, 449 activities,
pinned 2026-12-02) unless a line says otherwise.

## The setup in one paragraph

The pipeline writes the IATI data as CSV files, one per kind of node and
relationship. `retrieval/load_neo4j.py` loads them into Neo4j: 29,643 nodes
and 58,314 relationships in about six seconds on a laptop. Questions are
answered by a small set of fixed, parameterised Cypher queries
(`retrieval/tools.py`), not by Cypher written on the fly. We ran Neo4j
Community Edition 2026.10 locally and Aura Free in the cloud.

## What the graph made easy

- **Following money and partnerships across organisations.** "Which
  organisations work with both Oxfam GB and WFP" joins three different kinds
  of link (listed as a participant, provided a transaction, received a
  transaction). In Cypher that is three short patterns joined with
  `UNION ALL`. The same question over the CSV files takes several merges.
- **Seeing double counting as a path.** A transaction is its own node, with a
  provider on one side and the reporting activity on the other. Money that one
  publisher reports receiving from another publisher is then a visible path,
  which is how we measured that GBP 199.5 million of Oxfam GB's Incoming Funds
  (37.4%) names WFP as the provider.
- **Tracing every answer to its source.** Every node stores the CSV row it
  came from, and every relationship stores a list of rows. Each tool returns
  those row ids with its answer, so a number on the dashboard can be followed
  back to the IATI records behind it.

## What was harder than expected

- **The same organisation appears under several identifiers.** 87 of the 235
  organisations have no IATI identifier at all, only a name. WFP appears both
  as `XM-DAC-41140` and as a name-only entry. A graph does not fix this by
  itself: two identifiers are two nodes. We keep a hand-checked table of 24
  groups of duplicate identifiers (`retrieval/entities.py`) and apply it
  inside the queries.
- **Loading merges duplicate rows.** `MERGE` creates a relationship only once.
  The participation file has 3,443 rows but only 3,220 distinct combinations
  of organisation, activity and role, so 223 rows collapse on load. That is
  correct for counting, but it is the reason a relationship keeps a list of
  source rows and not one.
- **Money has to be exact.** 18,022 of the 24,937 transaction values have
  decimals, and the benchmark allows an error of one cent. A sum of decimal
  fractions over thousands of rows is not guaranteed to be exact, so the
  loader also stores each value as a whole number of cents, and every total
  is summed in cents and divided once at the end.
- **A read-only database user is not available on the free tiers.** Neither
  Aura Free nor Community Edition lets you create a user who can only read.
  Our substitute: every tool runs inside a read transaction, which the server
  refuses to write from, with a 30-second timeout, parameters only, and a
  required `LIMIT`.
- **Dates and numbers arrive as text.** The loader converts dates to real
  date values and amounts to numbers. Before that, "transactions in 2023"
  meant comparing strings.

## Cypher details worth knowing

- An `EXISTS { ... }` filter cannot hand back the relationship it matched. To
  cite the row that links an activity to a country, the filter has to be an
  `OPTIONAL MATCH` followed by `WHERE $country IS NULL OR tr IS NOT NULL`.
- Adding `null` to a list gives `null`, not the list. Wrap optional values:
  `coalesce(r.source_ids, [])`.
- A pattern with `{code: null}` matches nothing. That is useful for optional
  filters, but easy to forget.

## How we know the queries are right

Every tool is tested against the same answer recomputed from the CSV files
with pandas, written independently of the Cypher (70 tests). When the two
disagree, either the query or the definition has drifted.

## Advice for a next team

1. Fix the definitions before the queries. "Funding", how negative
   transactions are treated, and which organisations count as the same one
   changed our numbers far more than any query did
   (`retrieval/funding_definition.md`, `retrieval/findings_negatives.md`).
2. Keep source row ids on everything from the first load. Adding them later
   meant a reload and changes to every tool.
3. Generate the schema description from the loaded graph
   (`retrieval/schema_export.py`) and regenerate it when the data changes.
   A hand-written one goes stale.
4. For the whole IATI corpus, expect organisation matching to be the main
   cost. Our table of duplicates was checked by hand for three publishers.
