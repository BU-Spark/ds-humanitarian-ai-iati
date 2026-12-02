"""
kb/search.py -- keyword search over the knowledge base, with filters,
citations (IATI identifiers) and CSV export.

    python -m kb.search "cash vouchers for food" --country YE
    python -m kb.search "school meals" --publisher wfp --limit 20 --export out.csv
    python -m kb.search "malnutrition" --min-confidence medium --json

A question is split into concepts: a phrase in "double quotes", a group of
words that mean the same thing (kb/synonyms.py: English, French and
abbreviations, so "school meals" also finds "repas scolaires"), or a single
content word. count() counts the activities that mention EVERY concept,
which is what "N activities mention X" should mean. search() lists those
first (bm25 order), then activities matching only some concepts, so a list
of n rows always starts with min(n, count) counted activities.
"""
import argparse
import csv
import json
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

from config import HOTSPOTS, KB_PATH

from kb.synonyms import GROUPS

# bm25() weights, in activities_fts column order:
# iati_identifier (unindexed), title, description, organisations, sectors, places
WEIGHTS = (0.0, 5.0, 1.0, 1.5, 1.5, 2.0)
CONFIDENCE_ORDER = {"low": 0, "medium": 1, "high": 2}
# question words and words that describe every row, so they carry no signal
STOPWORDS = set("""
a an and are as at be by did do does for from has have how in into is it its
of on or that the their them there these this those to was were what when where
which who whom why will with about any all also show list find give me tell
help helping helps project projects activity activities programme programmes program programs
""".split())

EXPORT_FIELDS = ["rank", "iati_identifier", "title", "publisher_name",
                 "country_names", "status", "start_date", "end_date",
                 "confidence", "match_basis", "funders", "implementers",
                 "sectors", "score", "snippet", "description"]


def _plain(text):
    """Lower case, accents removed: how the KB's tokenizer sees text."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower())
                   if not unicodedata.combining(c))


# each member as a pattern over plain text; longest first, so "food
# assistance for assets" wins over "food assistance"
_MEMBERS = sorted(((re.compile(r"(?<!\w)" + re.escape(_plain(m)) + r"s?(?!\w)"), i)
                   for i, g in enumerate(GROUPS) for m in g),
                  key=lambda x: -len(x[0].pattern))


def _quote(term):
    return '"' + term.replace('"', " ").strip() + '"'


def concepts(text, expand=True):
    """The question's concepts, each a list of alternative terms (any one of
    them counts as a mention). Without expand, every concept is one term."""
    out = [[p.strip()] for p in re.findall(r'"([^"]+)"', text) if p.strip()]
    rest = re.sub(r'"[^"]*"', " ", text).lower()
    if expand:
        rest = _plain(rest)  # the patterns are accent-free, like the KB's tokenizer
        found = []
        for pat, gi in _MEMBERS:
            for m in pat.finditer(rest):
                if gi not in found:
                    found.append(gi)
                rest = rest[:m.start()] + " " * (m.end() - m.start()) + rest[m.end():]
        out += [list(GROUPS[gi]) for gi in found]
    seen = set()
    for w in re.findall(r"\w+", rest):
        if len(w) > 1 and w not in STOPWORDS and w not in seen:
            seen.add(w)
            out.append([w])
    return out


def to_fts_query(text, expand=False):
    """Free text -> FTS5 query that matches ANY concept (for ranking), or ""
    if nothing searchable is left. Every term is quoted, so punctuation and
    FTS5 keywords (AND, NOT, NEAR) in a question can't cause syntax errors."""
    terms, seen = [], set()
    for alts in concepts(text, expand):
        for t in alts:
            q = _quote(t)
            if q != '""' and q not in seen:
                seen.add(q)
                terms.append(q)
    return " OR ".join(terms)


def to_fts_query_all(text, expand=True):
    """Free text -> FTS5 query that needs EVERY concept (for counting)."""
    parts = []
    for alts in concepts(text, expand):
        qs = [q for q in dict.fromkeys(_quote(t) for t in alts) if q != '""']
        if qs:
            parts.append("(" + " OR ".join(qs) + ")")
    return " AND ".join(parts)


def _country_code(value):
    if not value:
        return None
    v = value.strip()
    if v.upper() in HOTSPOTS:
        return v.upper()
    for code, info in HOTSPOTS.items():
        if info["name"].lower() == v.lower():
            return code
    raise ValueError(f"unknown hotspot country {value!r}; use a code such as YE")


def _where(fts, country, publisher, min_confidence):
    where, params = ["activities_fts MATCH ?"], [fts]
    code = _country_code(country)
    if code:
        where.append("('|' || a.countries || '|') LIKE ?")
        params.append(f"%|{code}|%")
    if publisher:
        where.append("a.publisher = ?")
        params.append(publisher)
    if min_confidence:
        allowed = [c for c, n in CONFIDENCE_ORDER.items()
                   if n >= CONFIDENCE_ORDER[min_confidence]]
        where.append(f"a.confidence IN ({', '.join('?' * len(allowed))})")
        params += allowed
    return " AND ".join(where), params


def _connect(kb_path):
    if not Path(kb_path).exists():
        raise FileNotFoundError(f"{kb_path} not found; run `python -m kb.build` first")
    db = sqlite3.connect(kb_path)
    db.row_factory = sqlite3.Row
    return db


def search(query, country=None, publisher=None, min_confidence=None,
           limit=10, kb_path=KB_PATH, expand=True):
    """Ranked hits as dicts: every activities column plus rank, score
    (higher is better) and snippet (matched words in [brackets]).
    expand=False searches the question's own words only."""
    fts = to_fts_query(query, expand)
    if not fts:
        return []
    where, params = _where(fts, country, publisher, min_confidence)
    # activities that mention EVERY concept come first (they are what count()
    # counts, so the first count() rows of a list are exactly the counted
    # ones), then the closest partial matches, both by bm25
    all_fts = to_fts_query_all(query, expand)
    sql = f"""
        SELECT a.*, bm25(activities_fts, {', '.join(map(str, WEIGHTS))}) AS bm25,
               snippet(activities_fts, -1, '[', ']', ' ... ', 24) AS snippet,
               (a.iati_identifier IN (SELECT iati_identifier FROM activities_fts
                                      WHERE activities_fts MATCH ?)) AS full_match
        FROM activities_fts JOIN activities a USING (iati_identifier)
        WHERE {where}
        ORDER BY full_match DESC, bm25 LIMIT ?"""
    db = _connect(kb_path)
    try:
        rows = db.execute(sql, [all_fts, *params, limit]).fetchall()
    finally:
        db.close()
    hits = []
    for i, r in enumerate(rows, 1):
        h = dict(r)
        h["rank"] = i
        h["full_match"] = bool(h["full_match"])
        h["score"] = round(-h.pop("bm25"), 3)  # SQLite's bm25 is lower-is-better
        hits.append(h)
    return hits


def count(query, country=None, publisher=None, min_confidence=None,
          kb_path=KB_PATH, expand=True):
    """How many activities mention EVERY concept of the question (any
    alternative of each), with the same filters as search(). Use this, not
    len(search(...)), for "N activities mention X": search() ranks
    activities that match any single word."""
    fts = to_fts_query_all(query, expand)
    if not fts:
        return 0
    where, params = _where(fts, country, publisher, min_confidence)
    db = _connect(kb_path)
    try:
        return db.execute(f"SELECT count(*) FROM activities_fts JOIN activities a "
                          f"USING (iati_identifier) WHERE {where}", params).fetchone()[0]
    finally:
        db.close()


def export_csv(hits, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=EXPORT_FIELDS, extrasaction="ignore",
                           lineterminator="\n")
        w.writeheader()
        w.writerows(hits)


def _print(hits):
    if not hits:
        print("no matches")
    for h in hits:
        print(f'{h["rank"]:>2}. {h["title"][:90]}')
        print(f'    {h["iati_identifier"]} | {h["publisher_name"]} | '
              f'{h["country_names"]} | confidence {h["confidence"] or "-"} | '
              f'score {h["score"]}')
        print(f'    {h["snippet"][:200]}')


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("query")
    ap.add_argument("--country", help="hotspot country code or name, e.g. YE")
    ap.add_argument("--publisher", choices=["oxfamgb", "oxfamus", "wfp"])
    ap.add_argument("--min-confidence", choices=list(CONFIDENCE_ORDER))
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--export", type=Path, help="write the hits to this CSV")
    ap.add_argument("--json", action="store_true", help="print hits as JSON")
    ap.add_argument("--kb", type=Path, default=KB_PATH)
    ap.add_argument("--no-expand", action="store_true",
                    help="search the question's own words only (no synonyms)")
    args = ap.parse_args()
    try:
        hits = search(args.query, args.country, args.publisher,
                      args.min_confidence, args.limit, args.kb, not args.no_expand)
        n = count(args.query, args.country, args.publisher, args.min_confidence,
                  args.kb, not args.no_expand)
    except (ValueError, FileNotFoundError) as e:
        sys.exit(str(e))
    print(f"{n} activities mention every part of the question\n")
    if args.json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
    else:
        _print(hits)
    if args.export:
        export_csv(hits, args.export)
        print(f"\n{len(hits)} hits -> {args.export}")
