# Knowledge base: Milestone 1

A searchable knowledge base (KB) over the activities the pipeline keeps,
with citations and CSV export. It is the first step of the RAG system, and
it works without any LLM.

Code: [`kb/`](../kb/). Tests: [`tests/test_kb.py`](../tests/test_kb.py).

## Why it is built this way

From the client meeting:
- **Brent:** keep the KB to IATI for now. IATI and the ONE Data Observatory want to query *and export* data, and he liked the idea of querying IATI's related documents.
- **Sylvan:** start with a small proof of concept and grow it, measuring how more data affects performance.
- **Amy:** build the RAG before the graph is final, so it shows what the graph needs, and work in milestones.

So Milestone 1 uses **keyword search in SQLite (FTS5, BM25 ranking)**:
- It needs no model and no server, and gives the same results every run.
- The whole KB is one file that can be copied, queried with any SQLite tool, or exported.
- It is the baseline that later steps (embeddings, more data) are measured against.

| Milestone | Adds | Status |
|---|---|---|
| 1 | Keyword search over the 439 kept activities, citations, export, evaluation | done |
| 1b | English / French / abbreviation synonyms; an honest "N activities mention X" count; wired into the website | **this** |
| 2 | IATI's linked documents: about 38 useful WFP pages (Country Strategic Plans, Annual Country Reports). Oxfam publishes none. | next |
| 3 | Grow the data and measure: all hotspot activities before the hunger filter, WFP results and indicators, embedding search | planned |
| 4 | Connect to the Neo4j graph once its schema settles | planned |

## Use

From `fa26/`, after the pipeline has produced `data/graph/`:

```bash
python -m kb.build                                   # -> data/kb/kb.sqlite (not in git)
python -m kb.search "cash vouchers for food" --country YE
python -m kb.search "school meals" --publisher wfp --limit 20 --export hits.csv
python -m kb.search "malnutrition" --min-confidence medium --json
python -m kb.search "school meals" --no-expand          # the question's own words only
python -m kb.evaluate --show-misses
python -m kb.evaluate --questions kb/eval_questions_test.json
```

- Every hit cites its **IATI identifier**, with publisher, country, status, dates, funders, implementers, the hunger filter's `confidence`, and a snippet with the matched words in `[brackets]`.
- `--country` takes a hotspot code or name. `--min-confidence medium` leaves out the filter's low-confidence activities.
- A question is split into concepts: a phrase in `"double quotes"`, a group of words that mean the same thing (below), or a single content word. Question words such as "which" or "projects" are dropped. Punctuation can't break the query.
- **Ranking** matches activities that mention ANY concept; ones that mention more of them, and rarer ones, rank higher.
- **Counting** (`kb.search.count`, printed above the hits) counts the activities that mention EVERY concept. Use it for "N activities mention X", never the number of ranked hits.

### Synonyms

[`kb/synonyms.py`](../kb/synonyms.py) lists groups of words that mean the same thing: English, French and the sector's abbreviations. When a question uses one member, search also looks for the others:

| The question says | Search also finds |
|---|---|
| school meals | school feeding, repas scolaires, alimentation scolaire, cantines scolaires |
| food assistance for assets | FFA, food for work, cash for work, public works, asset creation, ACL, création d'actifs |
| pregnant and lactating women | PLW, PLW/G, nursing mothers, femmes enceintes et allaitantes |
| safety nets | social protection, protection sociale, filets de sécurité |

It is a plain list so anyone can check or extend it. A word that also means something unrelated (French "bons", "genre") is left out. Change it, then rerun both evaluations.

## What is searched

One entry per activity, with these fields searched (weight in brackets):

| Field | Source | Weight |
|---|---|---|
| Title | `nodes_activities.csv` | 5 |
| Countries and publisher | hotspot countries | 2 |
| Organisations | participating organisations, without the "Oxfam Partner(s)" / "Oxfam Donor(s)" placeholders | 1.5 |
| Sectors | standard sector names only (DAC, clusters, SDG). Oxfam's own categories are left out, for the same reason the hunger filter ignores them | 1.5 |
| Description | `nodes_activities.csv`, cut at 2,000 characters (12 of 439 are cut) | 1 |

Words are matched by stem ("vouchers" finds "voucher") and without accents ("securite" finds "sécurité").

## Evaluation

[`kb/eval_questions.json`](../kb/eval_questions.json) has 12 questions about what projects *do*, which Deniz's benchmark doesn't cover. Each one lists the activities that should be found.

- **How the answers were judged:** candidates came from broad patterns over the text and organisations, independent of the search engine, plus WFP's activity-type codes. Each candidate was then read and judged against the question's notes.
- **Who judged them:** drafts by Claude, to be checked by Devansh, as with the held-out hunger sample.
- **Patterns alone weren't enough:** they missed several relevant WFP nutrition records, which is why the codes were also used.

There are two question sets:
- **Development** ([`kb/eval_questions.json`](../kb/eval_questions.json), 12 questions): the weak spots found here guided the synonym list, so its scores are optimistic.
- **Test** ([`kb/eval_questions_test.json`](../kb/eval_questions_test.json), 5 questions, written 2 December 2026): written and judged before any change to search, on topics the development set doesn't cover (floods, savings groups, safety nets, displaced people in Yemen, farmers' market access). Synonyms were written after, by the same drafter, so the test is not fully blind. A teammate writing new questions would be a cleaner check.

Results on the 439 pipeline activities, each question's country filter applied:

| Set | Search | P@10 | R@20 | MRR |
|---|---|---|---|---|
| Development (12) | words only (Milestone 1) | 0.69 | 0.63 | 0.82 |
| Development (12) | strict synonym list | 0.77 | 0.70 | 1.00 |
| Development (12) | lenient synonym list (current) | 0.77 | 0.75 | 0.92 |
| **Test (5)** | words only | **0.70** | **0.67** | **1.00** |
| **Test (5)** | strict synonym list | **0.66** | **0.74** | **0.90** |
| **Test (5)** | lenient synonym list (current) | **0.70** | **0.74** | **1.00** |

P@10 is the share of the top 10 that is relevant. R@20 is the share of relevant activities found in the top 20. MRR is the average of 1 / rank of the first relevant hit.

What the numbers show:
- **On new questions, the current list finds more of the right activities (R@20 +7 points) with the same top-10 precision.** The first strict list lost precision. The team then chose a lenient list (false positives are better than false negatives), which recovered it. That choice was made after the test set had been scored once, so treat the test numbers as a good sign, not proof.
- **Cross-language improved.** "School meals" finds WFP's "repas scolaires" records, and the Haiti records ("repas … d'âge scolaire") through "âge scolaire".
- **Jargon is partly solved.** "Food assistance for assets" finds FFA, cash for work and "public works" records. A question in words no group covers ("communities building or repairing assets") is not expanded.

Embedding search (Milestone 3) should be measured on the same two sets.

To keep the evaluation honest:
- Change the search, then rerun both sets and report every number.
- Don't tune on the test set. When it has been used to choose a change, write a new one.

## How it fits the team's work

The KB is one tool of the query engine behind the website (George's `george-atlas-web` branch: `src/ask.py`, `src/tools/`, `web/`), not a separate system:

| Engine tools | Answer | Example |
|---|---|---|
| Cypher templates (George) | counts, dates | "How many WFP activities target Yemen?" |
| Retrieval tools (Alex) | lists, funders, money | "Top funders into Somalia" |
| **`kb_search` (this)** | **what projects do** | "Which projects provide school meals in Yemen?" |

How it is wired (on `george-atlas-web`):
- **The planner** sees `kb_search` last in its catalogue, with a fixed neutral description (`NEUTRAL_DESCRIPTION` in `src/tools/adapter.py`). Changing [`kb/tool.py`](../kb/tool.py) or the synonyms doesn't change the planner's prompt.
- **Results** are `{key, value, evidence}` rows: IATI identifier, title, and `nodes_activities.csv:row:N`, which `src/tools/contract.py` checks against the snapshot.
- **Guards:** the engine only reads a KB built from `benchmark/snapshot` (the 505-activity snapshot loaded into Neo4j), refuses `kb_search` for counts or money, and answers a topic list with no hits as "no match", not zero.
- **The website** shows the hits as a list, with one sentence built from `kb.search.count`: "N activities match the keyword search for X; the list below shows 10." When fewer activities mention every part than the list shows, it says "N activities mention every part of … ; the list below shows the 10 closest matches." The topic clarify ("Keyword search … finds N activities that mention it") uses the same count.
- **Docker** builds the KB from the snapshot at image build time (`fa26/Dockerfile`), so the deployed site needs no extra step.
- `raw.concepts` in each `kb_search` result lists what was searched, synonyms included, and `raw.mention_all` gives the count.

## Known limitations

- Many WFP donors are named in French ("Etats-Unis", "Allemagne"), so "United States" does not find them.
- WFP's EU funding appears only on transactions, which are not in the KB yet. The ECHO question covers Oxfam GB only.
- The KB is rebuilt from scratch each time (0.03 s for 505 activities). Search takes about 1 ms. It is not updated in place.
- The website's KB is built from the 505-activity benchmark snapshot, not from the current 439-activity pipeline output, so the two can list different activities. Rebuild both from the same CSVs as the graph.
