"""Question frame (Q1), pre-planner topic gate (Q3) and post-plan coverage check (Q4).

Design: scratchpad/design/2026-12-01_question_frame.md (v2 after review). Deterministic, no model call, no database.

Q1  frame(text, prior_texts) -> {intent, structured_spans, residual_terms, topic, names, defer, money_word, inherited}
    intent: 'aggregate' | 'list' | 'lookup' from one regex table (English, French, Spanish).
    structured_spans: longest match over a lexicon BUILT FROM THE SNAPSHOT (countries, sectors, SDGs, organisations
    from nodes_organisations.csv, publishers and aliases) plus the IATI code tables (activity status, transaction
    type, participation role), years, dates, currencies and the schema attributes.
    residual_terms: what is left after spans, stopwords, intent words, abstain-family cues and the generic nouns.
    names: capitalised (not sentence-initial) residual words that are a word of a lexicon name (e.g. "America" of
    "Oxfam America"): partial names, left to the planner. Every other residual word is a topic word, whatever its case.
    defer: cue phrases of the planner's own abstain families (DEFER_FAMILIES, keyed by its *_unavailable codes).
    Follow-ups: an elliptical turn (no intent of its own) inherits the intent and the topic of the user's earlier turns.
Q3  gate(frame) -> topic_scope clarify for aggregate + topic (unless an abstain family is cued), else None.
Q4  check_plan(frame, tool, args, cypher) -> {"action": None|"retry"|"clarify"|"topic_clarify", ...}; binding is
    structural: template/retrieval tools by their arguments, free Cypher by its filter literals (comments, RETURN
    tail and aliases removed).

All word lists live in this file (STOPWORDS, GENERIC, DEFER_FAMILIES, the intent table and the code tables).
"""
from __future__ import annotations

import csv
import difflib
import re
import unicodedata

from config import HOTSPOTS, PUBLISHERS, SNAPSHOT_DIR
from iati_codelists import SECTOR_VOCAB, TRANSACTION_TYPE
from tools import spans as g1spans
from tools import world_countries

GATE_REASON = "topic_scope"
PUBLISHER_NAMES = {s: v.get("short", v["label"]) for s, v in PUBLISHERS.items()}      # slug -> short label


def norm(text: str) -> str:
    """Lower case, accents stripped, hyphens/underscores/apostrophes as spaces, whitespace collapsed."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[’'`_\-]", " ", t)
    return re.sub(r"\s+", " ", t)


# ------------------------------------------------------------------------------------------- intent --
# strong aggregate cues first; list cues next; money nouns make an aggregate only when no list cue is present.
_AGG_STRONG = re.compile(r"\b(how many|number of|count|counts|counting|total|totals|totale?s?|sum|sums|somme|suma|"
                         r"how much|average|(?<!\bi )(?<!\byou )(?<!\bwe )(?<!\bthey )(?<!\bdo )(?<!\bdoes )mean|median|share|percentage|percent|proportion|ratio|fraction|"
                         r"most|least|fewest|best|worst|meilleure?s?|mejor(?:es)?|peor(?:es)?|top|rank|ranks|ranked|ranking|largest|biggest|highest|lowest|smallest|"
                         r"combien|nombre d[e ]|nombre des|montant|le plus|la plus|les plus|le moins|la moins|"
                         r"moyenne|pourcentage|quelle part|la part|"
                         r"cuantos|cuantas|cuanto|cuanta|numero de|monto|importe|mas|menos|promedio|porcentaje|proporcion)\b")
_AGG_MONEY = re.compile(r"\b(budgets?|spend|spends|spent|spending|value of|amounts?|net|funding|depense[sz]?|presupuestos?|"
                        r"gasto|gastos|gastaron?)\b")
_LIST = re.compile(r"^[\W_]*(which|list|show|name|give me|enumerate|what (projects|activities|programmes|organisations|organizations)|"
                   r"quel|quels|quelle|quelles|liste[rz]?|montre[rz]?|cual|cuales|que proyectos|que actividades|lista[r]?|muestra[r]?)\b"
                   r"|\b(list|show me|which)\b")
_AT_LEAST = re.compile(r"\b(at least|at most|au moins|al menos)\b")
# vague time words: not a topic; an aggregate with one of them and no year or date asks for the period (Q3).
# Kept narrow on purpose: "latest", "currently" and "(the) most recent" name a date extreme or a status, not a vague
# period, and are not matched here.
_VAGUE_PERIOD = re.compile(r"\b((?<!\bmost )recent|recently|lately|nowadays|these days|"
                           r"recemment|dernierement|ces derniers mois|recientemente|ultimamente|"
                           r"(?:in |over )?(?:the )?(?:last|past) (?:few|couple of|several) (?:days|weeks|months|years))\b")


def intent_of(text: str) -> str:
    t = _AT_LEAST.sub(" ", norm(text))
    if _AGG_STRONG.search(t):
        return "aggregate"
    if _LIST.search(t):
        return "list"
    if _AGG_MONEY.search(t):
        return "aggregate"
    return "lookup"


def money_word(text: str) -> bool:
    t = _AT_LEAST.sub(" ", norm(text))
    return bool(_AGG_STRONG.search(t) or _AGG_MONEY.search(t))


# ------------------------------------------------------------------------------------- word lists --
STOPWORDS = set("""
a an the of in on at to for from by with without and or but not no nor is are was were be been being am do does did done
have has had having this that these those there here it its they them their we our us you your i me my he she his her
which what who whom whose when where why how each every all any some both either per across among between into over under
than then so as if also only just very more many much few one two three four five least most currently current
before after since until during out within
le la les l un une des de du d et ou en au aux dans sur pour par avec sans que qui quoi est sont a ont ce cette ces il ils
elle elles leur leurs se sa son ses y qu quel quelle quels quelles ou comment pourquoi quand t existe existent fait font
ete etait sera combien ceux celles
el los las unos unas del al con sin para por es son ha han hay este esta estos estas su sus lo le les cual cuales que
donde como cuando tiene tienen existe existen fue fueron sera puede pueden hubo tuvo tuvieron tenia tenian
eu avait avaient
""".split())
# domain nouns and verbs that never narrow the question (the snapshot is a set of hunger-related activities)
GENERIC = set("""
still currently now already yet
hey hi hello hiya yo sup hola bonjour please pls thanks thank ok okay well so oh hmm
project projects programme programmes program programs activity activities organisation organisations organization
organizations org orgs publisher publishers data dataset snapshot record records recorded report reports reported
reporting entry entries row rows item items total number count amount amounts sum value values money funding funds fund
funded aid hunger target targets targeted targeting retained distinct reference references key keys node nodes country
countries calendar date dates period periods year years month months linked link links listed list include included
includes occur occurs mark marked use uses used using level classification classified fall falls fell belong belongs
belonging
give gave given provide provided provides contribute contributed came come receive received support supported run runs
running work works working denominated dated signed latest earliest among inclusive exclusive through
receives receiving recieve recieves recieved recieving recive recived get gets got getting obtain obtained
mean means meant recent
show name tell about concern concerns concerning regarding mention mentions mentioning involve involves involving related
projet projets activite activites organisation donnees financement aide pays annee annees
proyecto proyectos actividad actividades organizacion organizaciones datos financiacion financiamiento ayuda pais paises
""".split())
# the planner's own abstain families (its *_unavailable / legacy codes): cue phrases -> the gate passes the question on
DEFER_FAMILIES = {
    "outcomes_unavailable": ["outcome", "outcomes", "impact", "impacts", "result", "results", "effect", "effects",
                             "effectiveness", "people", "persons", "beneficiaries", "lives",
                             "lifted", "reduced", "saved", "improved", "achieved", "reached", "helped", "mortality",
                             "beneficiaires", "personnes", "resultats", "beneficiarios", "personas", "resultados", "impacto",
                             # effectiveness / performance wording
                             "effective", "impactful", "success", "successful", "worked", "works best", "work best",
                             "results achieved", "performance", "best performing", "efficient", "efficiency",
                             "value for money", "lives saved", "people reached",
                             "efficace", "efficaces", "efficacite", "reussi", "reussie", "reussis", "reussies", "succes",
                             "eficaz", "eficaces", "eficacia", "exito", "exitoso", "exitosa", "exitosos", "exitosas",
                             "rendimiento"],
    "misuse_unavailable": ["corruption", "fraud", "fraude", "misuse", "misused", "stolen", "theft", "diverted", "diversion",
                           "embezzled", "embezzlement", "wasted", "lost", "detourne", "detournes", "corrupcion", "desviado",
                           "robado"],
    "balances_unavailable": ["balance", "balances", "bank", "bank account", "reserves", "cash on hand", "solde", "soldes",
                             "banque", "saldo", "saldos", "banco"],
    "identity_unavailable": ["real name", "real names", "identity", "identities", "who is behind", "who are behind"],
    "personal_details_unavailable": ["staff", "employee", "employees", "salary", "salaries", "wage", "wages", "email",
                                     "phone number", "home address", "personal", "personnel", "salaire", "salaires", "employes",
                                     "salario", "salarios", "empleados", "sueldo", "sueldos"],
    "forecast_unavailable": ["will", "next year", "future", "forecast", "predict", "predicted", "projected", "expected",
                             "prevision", "previsions", "annee prochaine", "prochaine", "pronostico", "proximo ano"],
    "exchange_rates_unavailable": ["exchange rate", "exchange rates", "convert", "converted", "conversion",
                                   "taux de change", "tipo de cambio"],
    "NEEDS_DATA_MISSING": ["need", "needs", "needed", "needy", "severity", "besoin", "besoins", "necesita", "necesidad",
                           "necesidades"],
    "HISTORY_UNAVAILABLE": ["history", "historical", "corrections", "corrected", "previous version", "earlier version"],
}
# organisation-name segments that are ordinary words, never names (nodes_organisations.csv segments)
ORG_GENERIC = {"procurement", "cofinancing", "multilateral", "food security", "care"}
# single-word cues that are verbs or forecasts: they defer even next to a topic word ("reduced child mortality")
VERB_CUES = {"effective", "impactful", "successful", "efficient", "worked", "efficace", "efficaces", "reussi", "reussie",
             "reussis", "reussies", "eficaz", "eficaces", "exitoso", "exitosa", "exitosos", "exitosas",   # evaluative
             "lifted", "reduced", "saved", "improved", "achieved", "reached", "helped", "stolen", "diverted", "embezzled",
             "wasted", "lost", "misused", "will", "predict", "predicted", "projected", "expected", "need", "needs",
             "needed", "convert", "converted", "corrected", "detourne", "detournes", "desviado", "robado", "necesita"}
# words that carry no content in a follow-up turn ("thanks", "ok", "overall")
CONTENTLESS = set("""thanks thank you please ok okay great cool nice perfect fine sure yes yeah yep good overall altogether
merci parfait super bien accord gracias vale genial perfecto bueno""".split())
_MONTHS = set("january february march april may june july august september october november december".split())

# ----------------------------------------------------------------------------------- code tables --
def _fr_forms(stems):   # French past participles: -e, -ee, -es, -ees (accents already stripped by norm)
    return [st + suf for st in stems for suf in ("", "e", "s", "es")]


def _es_forms(stems):   # Spanish participles: -o, -a, -os, -as
    return [st + suf for st in stems for suf in ("o", "a", "os", "as")]


STATUS_WORDS = {  # IATI ActivityStatus codelist (schema: '2' implementation, '3' finalisation = completed)
    "1": ["pipeline", "identification"],
    "2": ["implementation", "ongoing", "on going", "in progress", "being implemented", "under implementation",
          "still running", "currently running", "still active", "currently active", "en cours", "en curso", "en ejecucion"],
    "3": ["completed", "complete", "finished", "finalisation", "finalization", "finalised", "finalized"]
         + _fr_forms(["termine", "acheve", "finalise"]) + _es_forms(["completad", "terminad", "finalizad"]),
    "4": ["closed"] + _fr_forms(["cloture", "ferme"]) + _es_forms(["cerrad"]),
    "5": ["cancelled", "canceled"] + _fr_forms(["annule"]) + _es_forms(["cancelad", "anulad"]),
    "6": ["suspended"] + _fr_forms(["suspendu"]) + _es_forms(["suspendid"]),
}
_TX_EXTRA = {"1": ["incoming fund", "incoming funding"], "2": ["commitment", "commitments", "engagement", "engagements",
                                                                  "compromiso", "compromisos"],
             "3": ["disbursements", "decaissement", "decaissements", "desembolso", "desembolsos"],
             "4": ["expenditures", "depenses", "gasto", "gastos"]}
ROLE_WORDS = {"1": ["funding organisation", "funding organization", "funding partner", "funding agency", "funder", "funders"],
              "2": ["accountable organisation", "accountable organization"],
              "3": ["extending organisation", "extending organization"],
              "4": ["implementing organisation", "implementing organization", "implementing partner", "implementing agency",
                    "implementer", "implementers"]}
WFP_EXTRA = ["programme alimentaire mondial", "programa mundial de alimentos"]
WFP_ACRONYMS = ["PAM", "PMA"]
# schema attributes (SCHEMA_SHORT in src/ask.py): phrase list -> regex over the plan's structure (args or Cypher)
# classification schemes and codelists (sector / SDG vocabularies): qualifiers of a structured value, never a topic.
# Built from the vocabularies in nodes_sectors.csv and iati_codelists.SECTOR_VOCAB, plus the common scheme names.
SCHEME_COMMON = ["dac", "oecd dac", "oecd", "crs", "crs purpose code", "iati", "iati sector vocabulary", "un cluster",
                 "global cluster", "cluster", "purpose code", "sector code", "sector vocabulary", "vocabulary", "codelist",
                 "code list", "classification", "sdg target", "sdg goal", "sdg indicator", "cad", "ocde", "codigo",
                 "vocabulaire", "vocabulario", "groupe sectoriel", "grupo sectorial", "code", "clasificacion"]
_SCHEME_DIGITS = re.compile(r"(?<![\d.])(\d{3}|\d{5,6}|\d{1,2}\.\d{1,2})(?![\d.])")   # DAC 3/5-digit, SDG target n.n

ATTRIBUTES = [
    (["actual start date", "actual start"], r"actual_start|start_actual"),
    (["actual end date", "actual end"], r"actual_end|end_actual"),
    (["planned start date", "planned start"], r"planned_start|start_planned"),
    (["planned end date", "planned end"], r"planned_end|end_planned"),
    (["start date", "started", "start", "starting"], r"start"),
    (["end date", "ended", "ending"], r"end"),
    (["default currency"], r"default_currency"),
    (["humanitarian", "humanitaire", "humanitario"], r"humanitarian"),
    (["named location", "location node", "location", "lieu", "ubicacion"], r"location"),
    (["sector classification", "activity level sector", "sector", "secteur", "sector key"], r"sector"),
    (["sustainable development goal", "sdg key", "sdg link", "sdg"], r"sdg"),
    (["budget row", "budget", "presupuesto"], r"budget"),
    (["transaction", "transaccion"], r"transaction"),
    (["hotspot country", "hotspot"], r"hotspot"),
    (["match basis"], r"match_basis|match basis|match_type"),
    (["participation role", "role"], r"role"),
    (["participant", "participants", "participate", "participates", "participating", "participation"], r"role|particip"),
    (["project status", "activity status", "pipeline status", "status", "statut", "estado"], r"status"),
    (["last updated", "update", "updated"], r"update"),
    (["negative"], r"negative|adjust|<\s*0"),
    (["positive"], r"positive|amount|>\s*0"),
    (["zero value"], r"zero|=\s*0(\.0+)?\b"),
    (["net"], r"\bnet\b"),
    (["adjustments", "adjustment"], r"adjust"),
    (["original"], r"budget|original|type_code=1"),
    (["revised"], r"budget|revis|type_code=2"),
    (["indicative"], r"budget|indicative|status_code=1"),
    (["committed"], r"budget|commit|type_code=2|transaction_type=2|status_code=2"),
]
_FR_ES_COUNTRY = {"SO": ["somalie"], "SD": ["soudan"], "SS": ["soudan du sud", "sudan del sur"], "YE": ["yemen"],
                  "HT": ["haiti"], "LB": ["liban", "libano"], "NG": ["nigeria"], "MM": ["birmanie", "birmania"],
                  "PS": ["palestina"], "AF": ["afganistan"], "CD": ["rd congo", "republique democratique du congo"],
                  "MG": ["madagascar"], "ML": ["mali"]}
CURRENCY_NAMES = {"USD": ["us dollars", "us dollar", "dollars", "dollar", "dolares"], "GBP": ["pounds sterling", "sterling",
                  "pounds", "pound", "livres sterling"], "EUR": ["euros", "euro"]}
_ISO_CURRENCIES = {"USD", "GBP", "EUR", "CHF", "CAD", "AUD", "JPY", "SEK", "NOK", "DKK"}
_PUB_REFS = {"oxfamgb": ["gb-chc-202918"], "oxfamus": ["us-ein-237069110", "us-ein-23-7069110"], "wfp": ["xm-dac-41140"]}


def _plurals(words):
    out = []
    for w in words:
        out.append(w)
        if not w.endswith("s") and not re.search(r"\d$", w):
            out.append(w + "s")
    return out


def _read_csv(name):
    csv.field_size_limit(10_000_000)
    try:
        with (SNAPSHOT_DIR / name).open(encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))
    except OSError:
        return []


def _org_aliases(name: str):
    """(lower-case phrases, case-sensitive acronyms) for one organisation name: the full name without parentheses,
    each ' - ' / ' / ' segment, the parenthesised short name, a leading or trailing acronym."""
    phrases, acr = set(), set()
    base = re.sub(r"\s*\([^)]*\)", "", name).strip()
    for part in [base] + re.split(r"\s+[-/]\s+", base):
        part = part.strip()
        if part:
            phrases.add(part)
    for inner in re.findall(r"\(([^)]{2,20})\)", name):
        phrases.add(inner)
    toks = base.split()
    if len(toks) > 1 and not base.isupper():
        for t in (toks[0], toks[-1]):
            if t.isupper() and 2 <= len(t) <= 6 and t.isalpha():
                acr.add(t)
    out_p = set()
    for p in phrases:
        if p.isupper() and len(p) <= 6 and p.isalpha():
            acr.add(p)
        elif len(norm(p)) >= 4 and norm(p) not in GENERIC and norm(p) not in STOPWORDS and norm(p) not in ORG_GENERIC:
            out_p.add(norm(p))
    return out_p, acr


def scheme_phrases():
    present = {r["vocabulary"] for r in _read_csv("nodes_sectors.csv")}
    names = [SECTOR_VOCAB[v] for v in sorted(set(SECTOR_VOCAB) | present) if v in SECTOR_VOCAB]
    out = [norm(n) for n in names] + [norm(n) for n in SCHEME_COMMON]
    out += [f"vocabulary {v}" for v in sorted(set(SECTOR_VOCAB) | present)]
    return sorted(set(out), key=len, reverse=True)


def build_lexicon():
    """(phrases [(phrase, kind, value)], acronyms {TOKEN: (kind, value)}) built from the snapshot and the code tables.
    Earlier entries win a phrase: publishers, then countries, then organisations."""
    lex, acr = [], {}
    pub_alias = {s: k for k, v in g1spans.PUBLISHER_SPANS.items() for s in v}
    for k, v in PUBLISHERS.items():
        pub_alias[norm(v["label"])] = k
        pub_alias[k] = k
    for p in WFP_EXTRA:
        pub_alias[p] = "wfp"
    for phrase, slug in pub_alias.items():
        lex.append((norm(phrase), "publisher", slug))
    for a in WFP_ACRONYMS:
        acr[a] = ("publisher", "wfp")
    lex.append(("oxfam", "publisher_ambiguous", "oxfam"))
    countries = {r["code"]: r["name"] for r in _read_csv("nodes_countries.csv")} or {c: v["name"] for c, v in HOTSPOTS.items()}
    names = {c: set(v) for c, v in g1spans.COUNTRY_SPANS.items()}
    for c, n in countries.items():
        names.setdefault(c, set()).add(n.lower())
    for c, extra in _FR_ES_COUNTRY.items():
        names.setdefault(c, set()).update(extra)
    for c, ns in names.items():
        for n in ns:
            lex.append((norm(n), "country", c))
    lex.append(("congo", "country_ambiguous", "congo"))
    for r in _read_csv("nodes_organisations.csv"):
        if not (r.get("name") or "").strip():
            continue
        ps, acs = _org_aliases(r["name"].strip())
        for p in ps:
            lex.append((p, "organisation", r["ref"]))
        for a in acs:
            acr.setdefault(a, ("organisation", r["ref"]))
    for a, (k, v) in list(acr.items()):   # an organisation acronym of 4+ letters also counts in lower case ("unicef")
        if k == "organisation" and len(a) >= 4 and a.lower() not in ORG_GENERIC | GENERIC | STOPWORDS:
            lex.append((a.lower(), k, v))
    hot = set(countries)
    for iso2, iso3, wnames in world_countries.rows():   # countries outside the snapshot: never a topic
        if iso2 in hot:
            continue
        for n in wnames:
            lex.append((norm(n), "country_outside", iso2))
        if iso3 not in world_countries.CODE_WORDS:
            acr.setdefault(iso3, ("country_outside", iso2))
        if iso2 not in world_countries.CODE_WORDS:
            acr.setdefault(iso2, ("country_outside", iso2))
    for r in _read_csv("nodes_sectors.csv"):
        key, code, name = r["sector_key"], r["code"], (r.get("name") or "").strip()
        if name:
            lex.append((norm(name), "sector", key))
        lex.append((key, "sector", key))
        if r["vocabulary"] in ("1", "2"):
            lex.append((code, "sector", key))
    for r in _read_csv("nodes_sdgs.csv"):
        for p in (r["name"], f"sdg {r['code']}", f"sdg{r['code']}", f"goal {r['code']}", r["sdg_key"]):
            lex.append((norm(p), "sdg", r["sdg_key"]))
    for code, words in STATUS_WORDS.items():
        for w in words:
            lex.append((w, "status", code))
    for code, name in TRANSACTION_TYPE.items():
        for w in _plurals([name.lower()]) + _TX_EXTRA.get(code, []):
            lex.append((norm(w), "transaction_type", code))
    for code, words in ROLE_WORDS.items():
        for w in _plurals(words):
            lex.append((w, "role", code))
    for i, (words, _bind) in enumerate(ATTRIBUTES):
        for w in _plurals(words):
            lex.append((norm(w), "attribute", i))
    for cur, words in CURRENCY_NAMES.items():
        for w in words:
            lex.append((w, "currency", cur))
    for w in _plurals(scheme_phrases()):
        lex.append((w, "scheme", w))
    uniq = {}
    for p, kind, val in lex:
        if p and p not in uniq:
            uniq[p] = (p, kind, val)
    return sorted(uniq.values(), key=lambda x: -len(x[0])), acr


LEXICON, ACRONYMS = build_lexicon()
_LEX_PATTERNS = [(re.compile(rf"(?<![a-z0-9:.]){re.escape(p)}(?![a-z0-9:])"), p, k, v) for p, k, v in LEXICON]
# words of lexicon names (organisations, publishers, countries): a capitalised one on its own is a partial name
NAME_WORDS = {w for p, k, v in LEXICON if k in ("organisation", "publisher", "publisher_ambiguous", "country")
              for w in p.split() if len(w) >= 3 and w not in STOPWORDS and w not in GENERIC}
ORG_NAMES = {}
for _r in _read_csv("nodes_organisations.csv"):
    ORG_NAMES.setdefault(_r["ref"], set()).update({norm(_r["name"]), _r["ref"].lower()})
for _p, _k, _v in LEXICON:
    if _k == "organisation":
        ORG_NAMES.setdefault(_v, set()).add(_p)
for _a, (_k, _v) in ACRONYMS.items():
    if _k == "organisation":
        ORG_NAMES.setdefault(_v, set()).add(_a.lower())
COUNTRY_NAMES = {}
for _p, _k, _v in LEXICON:
    if _k in ("country", "country_outside"):
        COUNTRY_NAMES.setdefault(_v, set()).add(_p)
_YEAR = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def _mask(s, start, end):
    return s[:start] + "#" * (end - start) + s[end:]   # '#' keeps a span boundary visible to the defer-cue rule


def _sentence_initial(text, start):
    before = re.split(r"[.?!;]\s", text[:start])[-1]
    return not re.sub(r"[\W_]", "", before)


def extract_spans(text: str):
    """(structured spans, masked normalised text). Lexicon phrases on norm(text); ISO codes, currency codes and
    organisation acronyms only as upper-case tokens of the original text (ISO-2 not when sentence-initial)."""
    low = norm(text)
    found = []
    for m in _ISO_DATE.finditer(low):
        found.append({"text": m.group(0), "kind": "date", "value": m.group(0)})
        low = _mask(low, m.start(), m.end())
    for pat, phrase, kind, val in _LEX_PATTERNS:
        if phrase not in low:
            continue
        for m in pat.finditer(low):
            found.append({"text": phrase, "kind": kind, "value": val})
            low = _mask(low, m.start(), m.end())
    # a bare code next to a classification scheme or sector/SDG word is a value ("purpose code 12220", "target 2.1")
    if any(f["kind"] in ("scheme", "sector", "sdg") or (f["kind"] == "attribute" and ATTRIBUTES[f["value"]][1] in ("sector", "sdg"))
           for f in found):
        for m in _SCHEME_DIGITS.finditer(low):
            if not _YEAR.fullmatch(m.group(1)):
                found.append({"text": m.group(1), "kind": "code_value", "value": m.group(1)})
                low = _mask(low, m.start(), m.end())
    for m in _YEAR.finditer(low):
        found.append({"text": m.group(1), "kind": "year", "value": int(m.group(1))})
        low = _mask(low, m.start(), m.end())
    iso3 = {v: k for k, v in g1spans._ISO3.items()}
    for m in re.finditer(r"(?<![A-Za-z0-9])([A-Z]{2,6})(?![A-Za-z0-9])", text or ""):
        tok = m.group(1)
        if len(tok) == 2 and tok in g1spans.COUNTRY_SPANS:
            if _sentence_initial(text, m.start()):
                continue
            span = {"text": tok, "kind": "country", "value": tok}
        elif len(tok) == 3 and tok in iso3:
            span = {"text": tok, "kind": "country", "value": iso3[tok]}
        elif tok in _ISO_CURRENCIES:
            span = {"text": tok, "kind": "currency", "value": tok}
        elif tok in ACRONYMS:
            k, v = ACRONYMS[tok]
            if k == "country_outside" and len(tok) == 2 and _sentence_initial(text, m.start()):
                continue
            span = {"text": tok, "kind": k, "value": v}
        else:
            continue
        before = len(re.findall(rf"(?<![a-z0-9]){tok.lower()}(?![a-z0-9])", low))
        low = re.sub(rf"(?<![a-z0-9]){tok.lower()}(?![a-z0-9])", "#" * len(tok), low, count=1)
        if before:
            found.append(span)
    # an organisation named exactly like a country outside the dataset ("Bangladesh", "Ukraine": donor governments)
    # is that country when the question places activities there ("activities in Bangladesh", "target Ukraine")
    whole = norm(text)
    for f in found:
        iso2 = _OUTSIDE_NAMES.get(f["text"]) if f["kind"] == "organisation" else None
        if iso2 and located(f["text"], whole):
            f.update(kind="country_outside", value=iso2)
    return found, low


_LOCATED = r"(in|inside|within|across|target|targets|targeting|targeted|to|into|for activities in|based in|operating in)"


def located(name: str, text: str) -> bool:
    """The country is where activities are ('in Kenya', 'target Ukraine'), not a donor ('the Netherlands give')."""
    n, t = re.escape(norm(name)), norm(text)
    if re.search(rf"\b{_LOCATED}\s+(?:the\s+)?{n}\b", t):
        return True
    # coverage wording (QF-21): "do you have (data on) Kenya", "anything about Kenya", "is Kenya included / covered"
    return (re.search(rf"\b(?:have|has|got|cover|covers|include|includes)\s+(?:any\s+)?(?:(?:data|information|activities|projects|anything)\s+)?(?:on|about|for|from)?\s*(?:the\s+)?{n}\b", t)
            or re.search(rf"\b(?:data|information|activities|projects|anything)\s+(?:on|about)\s+(?:the\s+)?{n}\b", t)
            or re.search(rf"\b{n}\s+(?:is\s+|are\s+)?(?:included|covered|in\s+(?:the|your|this)\s+(?:data|dataset))\b", t)) is not None


_OUTSIDE_NAMES = {norm(n): iso2 for iso2, _iso3, names in world_countries.rows() if iso2 not in HOTSPOTS for n in names}


def _capitalised(text: str) -> set[str]:
    """Normalised Title Case words that are not sentence-initial (ALL CAPS words are not names here)."""
    out = set()
    for sent in re.split(r"(?<=[.?!;:])\s+", (text or "").strip()):
        toks = re.findall(r"[^\W\d_][\w'’\-]*", sent)
        for i, t in enumerate(toks):
            if i > 0 and t[0].isupper() and not t.isupper():   # Title Case only; ALL CAPS words stay topic words
                out.update(norm(t).split())
    return out


def _frame_one(text: str) -> dict:
    found, rest = extract_spans(text)
    defer = []
    for code, cues in DEFER_FAMILIES.items():          # multi-word cues ("bank account", "works best") always defer;
        for cue in sorted((c for c in cues if " " in c), key=len, reverse=True):   # matched before intent words go
            pat = re.compile(rf"(?<![a-z]){re.escape(cue)}(?![a-z])")
            if pat.search(rest):
                defer.append((code, cue))
                rest = pat.sub("#", rest)
    vague = [m.group(0) for m in _VAGUE_PERIOD.finditer(rest)]
    rest = _VAGUE_PERIOD.sub(" ", rest)
    rest = _AT_LEAST.sub(" ", rest)
    rest = _AGG_STRONG.sub(" ", rest)
    rest = _AGG_MONEY.sub(" ", rest)
    cue_code = {c: code for code, cues in DEFER_FAMILIES.items() for c in cues if " " not in c}
    caps = _capitalised(text)

    def plain(tok):
        return not (tok in STOPWORDS or tok in GENERIC or tok in _MONTHS or tok in CONTENTLESS or len(tok) < 3
                    or tok in ("list", "show", "liste", "lista", "muestra"))
    toks = re.findall(r"[a-z]+|[^a-z\s]+", rest)       # non-letters (masked spans '#', punctuation) are boundaries
    content = [t.isalpha() and plain(t) and t not in cue_code for t in toks]
    residual, names = [], []
    for i, tok in enumerate(toks):
        if not (tok.isalpha() and plain(tok)):
            continue
        if tok in cue_code:
            # a nominal cue directly joined to a topic word is part of that topic ("personal hygiene", "results based")
            joined = (i > 0 and content[i - 1]) or (i + 1 < len(toks) and content[i + 1])
            if tok in VERB_CUES or not joined:
                defer.append((cue_code[tok], tok))
                continue
        if tok in caps and tok in NAME_WORDS:
            names.append(tok)
            continue
        residual.append(tok)
    return {"intent": intent_of(text), "money_word": money_word(text), "_spans": found, "residual_terms": residual,
            "topic": " ".join(residual) or None, "names": names, "defer": defer,
            "vague_period": vague}


def frame(text: str, prior_texts=None) -> dict:
    """Q1. text = the user's own latest words; prior_texts = the user's earlier turns. An elliptical latest turn
    (no intent of its own, e.g. 'and in Somalia?') inherits the intent and the topic of the earlier user turns."""
    fr = _frame_one(text)
    fr["_text"] = text
    fr["inherited"] = {}
    # only a turn with content of its own (a structured span or a topic word) leans on earlier turns
    has_content = bool(fr["topic"] or fr["_spans"])
    if fr["intent"] == "lookup" and prior_texts and has_content:
        priors = [_frame_one(p) for p in prior_texts]
        # the turn leaned on is the latest earlier turn with an intent; the topic comes from that turn only
        src = next((p for p in reversed(priors) if p["intent"] != "lookup"), None)
        if src:
            fr["intent"] = fr["inherited"]["intent"] = src["intent"]
            fr["money_word"] = fr["money_word"] or src["money_word"]
            if src["topic"] and not fr["topic"] and not any(s["kind"] in ("sector", "sdg") for s in fr["_spans"]):
                fr["topic"] = fr["inherited"]["topic"] = src["topic"]
                fr["residual_terms"] = src["residual_terms"]
                fr["defer"] = fr["defer"] or src["defer"]
    fr["structured_spans"] = [dict(s) for s in fr["_spans"]]
    return fr


def public(fr: dict) -> dict:
    return {k: v for k, v in fr.items() if not k.startswith("_")}


# -------------------------------------------------------------------------------------- Q3 gate --
def _close_name(topic: str):
    """Sector or SDG name from the snapshot close to the topic (token containment, else string similarity)."""
    cands = [(r["name"].strip(), "sector") for r in _read_csv("nodes_sectors.csv")
             if (r.get("name") or "").strip() and len(r["name"]) <= 60 and r["sector_key"] != "1:99810"]
    cands += [(r["name"].strip(), "SDG") for r in _read_csv("nodes_sdgs.csv")]
    ttoks = [t for t in norm(topic).split() if len(t) >= 4]
    best, score = None, 0.0
    for name, kind in dict.fromkeys(cands):
        ntoks = [t for t in norm(name).split() if len(t) >= 4 and t not in STOPWORDS]
        overlap = sum(1 for n in ntoks for t in ttoks if n in t or t in n)
        ratio = difflib.SequenceMatcher(None, norm(topic), norm(name)).ratio()
        s = overlap + ratio if overlap else (ratio if ratio >= 0.75 else 0)
        if s > score:
            best, score = (name, kind), s
    return best


def _first(fr, kind):
    return next((s for s in fr["_spans"] if s["kind"] == kind), None)


def kb_count(query, country=None, publisher=None):
    """Number of activities that mention every part of the query (kb.search.count: each part may match through its
    synonyms, e.g. 'repas scolaires' for 'school meals') under (country, publisher), or None when the KB is not
    available. Not len(kb_search hits): search ranks activities matching ANY word, so 'food assistance for assets'
    would count most of the snapshot. The topic clarify and the list answer use this same count, so their numbers
    agree."""
    try:
        from tools.adapter import kb_path
        from kb.search import count
        return count(query, country or None, publisher or None, None, kb_path())
    except Exception:
        return None


def _kb_filters(fr):
    c, p = _first(fr, "country"), _first(fr, "publisher")
    return (c["value"] if c else None), (p["value"] if p else None)


def kb_hits(topic, fr):
    """Q2: how many activities mention the topic under the question's country / publisher (kb_search), or None.
    Used only in the clarify text and to decide whether a list option can return anything."""
    return kb_count(topic, *_kb_filters(fr))


def kb_any(topic, fr) -> bool:
    """Whether keyword search would list anything at all for the topic (a partial match counts), so a list option
    is still offered when no activity mentions every part of the topic but the closest matches exist."""
    try:
        from tools.adapter import kb_path
        from kb.search import search
        c, p = _kb_filters(fr)
        return bool(search(topic, c or None, p or None, None, 1, kb_path()))
    except Exception:
        return False


def _clean(s):
    return re.sub(r"[,;]", " ", s).strip()


def _activities(n):
    return f"{n} activity" if n == 1 else f"{n} activities"


def topic_clarify(topic: str, fr: dict, hits=None) -> dict:
    """Options use exactly the filters the hit count used: 'List [<publisher>] activities that mention <topic>[ in
    <country>]' (left out when keyword search finds none), then the closest sector / SDG count if any."""
    inherited = fr.get("inherited", {}).get("topic") == topic
    c, p = _kb_filters(fr)
    where = f" in {HOTSPOTS.get(c, {}).get('name', c)}" if c else ""
    pub = f"{PUBLISHER_NAMES.get(p, p)} " if p else ""
    options = []
    if hits != 0 or kb_any(topic, fr):
        options.append(_clean(f"List {pub}activities that mention {topic}{where}"))
    close = _close_name(topic)
    if close:
        options.append(_clean(f"Count {pub}activities{where} classified under {close[0]}"))
    expl = (f"The topic '{topic}' comes from your earlier question. " if inherited else "")
    expl += (f"The data has no field for '{topic}', so a count or amount restricted to it cannot be computed from "
             f"structured fields. ")
    caveat = "may miss records in other languages (many WFP records are in French)"
    fields = "Keyword search over titles, descriptions, organisation and sector names"
    if hits is None:
        expl += f"{fields} {caveat}."
    elif hits == 0:
        expl += (f"{fields} finds no {pub}activities that mention every part of it{where}"
                 + ("; the closest matches can still be listed. " if options and options[0].startswith("List") else "; ")
                 + f"it {caveat}.")
    else:
        n_txt = f"{hits} {pub}activity" if hits == 1 else f"{hits} {pub}activities"
        expl += (f"{fields} finds {n_txt} that mention it{where}; it {caveat}.")
    return {"reasons": [GATE_REASON], "explanation": expl, "options": options}


PERIOD_REASON = "PERIOD_REQUIRED"
MEASURE_REASON = "funding_scope"
_MONEY_VERB = re.compile(r"\b(how much|give|gave|given|giving|contribute[sd]?|contribution[s]?|provide[sd]?|donate[sd]?|donation[s]?|"
                         r"fund|funds|funded|funding|spend|spent|spending|pay|paid|receive[sd]?|received|got|get|"
                         r"combien|donne|donnee?s?|verse|finance|cuanto|dio|aporto)\b")


def _group_alias(text: str):
    """The resolver alias group (tools/resolver.py ALIAS_GROUPS) an organisation mention names exactly, e.g. 'UK' ->
    UK_GOV, 'USAID' -> US_GOV; None when the mention is not a known alias (then the planner decides, e.g. 'UN')."""
    from tools.resolver import ALIAS_GROUPS
    t = norm(text)
    t = re.sub(r"^(the|le|la|les|el|los) ", "", t)
    for g, (aliases, _rx) in ALIAS_GROUPS.items():
        if t in aliases and not g.startswith(("WFP", "OXFAM")):      # publishers are publisher spans, handled elsewhere
            return g
    return None


def measure_clarify(fr: dict, span: dict) -> dict:
    """Q3: 'How much did the UK give?': one resolvable organisation, a money question, and no transaction measure. The
    options are the fixed funding_scope buttons of the web layer (expenditure / disbursements / commitments / incoming
    funds); none is offered here."""
    return {"reasons": [MEASURE_REASON], "options": [],
            "explanation": (f"'{span['text']}' names an organisation, but the question does not say which money measure "
                            f"to total: expenditure, disbursements, commitments or incoming funds. Which do you mean?")}


def period_clarify(fr: dict) -> dict:
    """Q3: an aggregate that names its period only with a vague word ('recent', 'lately'). The options are the fixed
    PERIOD_REQUIRED buttons of the web layer (web/threads.py CLARIFY_OPTIONS); none is offered here."""
    word = fr["vague_period"][0]
    return {"reasons": [PERIOD_REASON], "options": [],
            "explanation": f"'{word}' does not name a period the data can filter on. Which period do you mean?"}


def gate(fr: dict):
    """Q3: aggregate + topic -> clarify (no planner call). Returns (clarify | None, note)."""
    if fr["intent"] != "aggregate":
        return None, None
    outside = [s["text"] for s in fr["_spans"] if s["kind"] == "country_outside"]
    codes = [s["text"] for s in fr["_spans"] if s["kind"] == "code_value"]
    if codes:
        return None, f"Q3: classification code value {codes} -> planner decides"
    kinds = {s["kind"] for s in fr["_spans"]}
    if "scheme" in kinds and kinds & {"sector", "sdg"}:
        return None, "Q3: classification scheme with a structured sector/SDG value -> planner decides"
    if outside:
        return None, f"Q3: country outside the snapshot coverage {outside} -> planner decides (coverage abstain expected)"
    if fr["defer"]:
        fams = sorted({c for c, _ in fr["defer"]})
        return None, f"Q3: abstain-family wording {[c for _, c in fr['defer']]} ({', '.join(fams)}) -> planner decides"
    if not fr["topic"]:
        if fr.get("vague_period") and not kinds & {"year", "date"}:
            return period_clarify(fr), f"Q3: aggregate with a vague period {fr['vague_period']} -> clarify {PERIOD_REASON}"
        orgs = [s for s in fr["_spans"] if s["kind"] == "organisation"]
        if (len(orgs) == 1 and not kinds - {"organisation", "country", "year", "date", "currency"}
                and fr.get("money_word") and _MONEY_VERB.search(norm(fr.get("_text") or ""))
                and not _AGG_STRONG.search(re.sub(r"\bhow much\b", " ", norm(fr.get("_text") or "")))
                and _group_alias(orgs[0]["text"]) and not fr.get("names") and not fr.get("residual_terms")):
            return measure_clarify(fr, orgs[0]), (f"Q3: money question about organisation {orgs[0]['text']!r} "
                                                  f"({_group_alias(orgs[0]['text'])}) with no transaction measure -> clarify {MEASURE_REASON}")
        return None, None
    note = f"Q3: aggregate over topic {fr['topic']!r}" + (" (inherited from an earlier turn)" if fr.get("inherited", {}).get("topic") else "")
    return topic_clarify(fr["topic"], fr, kb_hits(fr["topic"], fr)), note + " -> clarify topic_scope"


# ------------------------------------------------------------------------------- Q4 plan check --
SCALAR_COUNT_TOOLS = {"count_activities", "count_transactions", "count_organisations", "count_locations",
                      "count_activities_by_sector"}
CODE_PROPS = {"code", "country_code", "sector_key", "sdg_key", "iati_identifier", "ref", "publisher", "currency",
              "default_currency", "type", "status", "role", "tx_id", "source_id", "location_id"}
_STR = r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\""
_LIT = rf"(?:{_STR}|(-?\d+(?:\.\d+)?)|(true|false)|(\$\w+))"
# properties a $parameter filter may stand for when its value is not given (accepted as bound)
PARAM_PROPS = {"publisher", "ref", "name", "code", "country_code", "country", "date", "year", "start_date", "end_date",
               "start_actual", "end_actual", "start_planned", "end_planned", "currency", "default_currency", "status",
               "type", "role", "sector_key", "sdg_key"}


def _lit(m, i):
    for g in (m.group(i), m.group(i + 1), m.group(i + 2), m.group(i + 3), m.group(i + 4)):
        if g is not None:
            return g.lower()
    return ""


def _resolve_params(cy: str, params: dict | None) -> str:
    """Substitute $name by the plan's own argument value (a quoted literal or a number); unknown names stay."""
    def sub(m):
        v = (params or {}).get(m.group(1))
        if v is None or isinstance(v, (dict, list, tuple)):
            return m.group(0)
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return str(v)
        return "'" + str(v).replace("'", "\\'") + "'"
    return re.sub(r"\$(\w+)", sub, cy or "")


_CLAUSE = r"(?i)\b(?:optional\s+match|match|where|with|return|unwind|call|order\s+by|limit|union)\b"


def _restricting_part(body: str) -> str:
    """Remove the parts of a Cypher body whose literals do not restrict the rows (review E11): CASE ... END
    expressions, OPTIONAL MATCH patterns (unless the query later requires the optional match with IS NOT NULL), and a
    WHERE clause that contains a tautological disjunct ('OR true', 'OR 1 = 1')."""
    b = re.sub(r"(?is)\bcase\b.*?\bend\b", " ", body)
    if not re.search(r"(?i)\bis\s+not\s+null\b", b):
        b = re.sub(rf"(?is)\boptional\s+match\b.*?(?={_CLAUSE[4:]}|$)", " ", b)
    parts = re.split(r"(?i)(\bwhere\b)", b)
    out = []
    for i, p in enumerate(parts):
        if i > 0 and parts[i - 1].lower() == "where":
            clause = re.split(_CLAUSE, p, maxsplit=1)
            if re.search(r"(?i)\bor\s+(?:true\b|1\s*=\s*1\b|'?x'?\s*=\s*'?x'?)", clause[0]):
                p = p[len(clause[0]):] if len(clause) > 1 else ""
        out.append(p)
    return "".join(out)


def parse_cypher(cy: str, params: dict | None = None) -> dict:
    """{filters: [(prop, op, literal)], struct: text, text_matches: [(operand, literal)], fulltext: bool}.
    Comments removed; filters and struct come from the part before the last RETURN; struct has string literals and
    'AS alias' removed."""
    s = re.sub(r"//[^\n]*|/\*.*?\*/", " ", _resolve_params(cy, params), flags=re.S)
    rets = list(re.finditer(r"(?i)\breturn\b", s))
    body = s[:rets[-1].start()] if rets else s
    body = _restricting_part(body)
    filters = []
    for m in re.finditer(rf"(\w+)\s*:\s*{_LIT}", body):
        filters.append((m.group(1).lower(), ":", _lit(m, 2)))
    for m in re.finditer(rf"(\w+)\s*\)?\s*(=|<>|<=|>=|<|>)\s*(?:date\s*\(\s*)?{_LIT}", body, re.I):
        filters.append((m.group(1).lower(), m.group(2), _lit(m, 3)))
    for m in re.finditer(r"(\w+)\s*\)?\s+in\s*\[([^\]]*)\]", body, re.I):
        for lm in re.finditer(_STR + r"|(-?\d+)|(\$\w+)", m.group(2)):
            filters.append((m.group(1).lower(), "in", next(g for g in lm.groups() if g is not None).lower()))
    struct = re.sub(_STR, "''", body)
    struct = re.sub(r"(?i)\bas\s+\w+", " ", struct).lower()
    text_matches = []
    list_lits = [x.lower() for lm in re.finditer(r"\[([^\]]*)\]", s) for x in re.findall(r"'([^']*)'|\"([^\"]*)\"", lm.group(1))
                 for x in [x[0] or x[1]] if x]
    for m in re.finditer(rf"([\w.]+)\s*\)?\s*(?:contains|starts\s+with|ends\s+with|=~)\s*(?:tolower\s*\(\s*)?"
                         rf"(?:{_STR}|(\$\w+)|([A-Za-z_]\w*))", s, re.I):
        op = m.group(1).split(".")[-1].lower()
        if m.group(5) is not None:   # a variable: any(w IN [...] WHERE x CONTAINS w), ALL/reduce/list comprehension forms
            text_matches += [(op, lit) for lit in list_lits] or [(op, "")]
            continue
        lit = next((g for g in (m.group(2), m.group(3), m.group(4)) if g is not None), "")
        text_matches.append((op, lit.lower()))
    for m in re.finditer(r"(?i)\bin\s+split\s*\(\s*(?:tolower\s*\(\s*)?([\w.]+)", s):
        text_matches.append((m.group(1).split(".")[-1].lower(), ""))
    fulltext = bool(re.search(r"(?i)db\.index\.fulltext|fulltext\.query|apoc\.text\.", s))
    return {"filters": filters, "struct": struct, "text_matches": text_matches, "fulltext": fulltext}


def _full_args(tool, args):
    """Arguments with defaults filled (validation only, nothing runs); raw args when validation fails."""
    try:
        from tools.templates import TOOLS, validate_args
        if tool in TOOLS:
            return validate_args(tool, args)
        from tools.adapter import RETRIEVAL_TOOLS, validate_retrieval_args
        if tool in RETRIEVAL_TOOLS:
            kw, measure = validate_retrieval_args(tool, args)
            return {**kw, "measure": measure}
    except Exception:
        pass
    return dict(args or {})


def _norm_value(name, v):
    s = str(v).strip()
    if name in g1spans.PUBLISHER_ARGS:
        alias = {p: k for p, kind, k in LEXICON if kind == "publisher"}
        return (g1spans.PUBLISHER_VALUES.get(s.lower()) or alias.get(norm(s)) or s).lower()
    if name in g1spans.COUNTRY_ARGS:
        return g1spans.COUNTRY_VALUES.get(s.lower(), s).lower()
    return s.lower()


def plan_view(tool, args, cypher=""):
    """Structural view of a plan: free Cypher -> parse_cypher; other tools -> {arg: [normalised values]}."""
    if tool == "free_cypher":
        return {"free": True, "tool": tool, **parse_cypher(cypher, args)}
    vals = {}
    for k, v in _full_args(tool, args).items():
        if v is None or v == [] or v == "":
            continue
        vals[k] = [_norm_value(k, x) for x in (v if isinstance(v, (list, tuple)) else [v])]
    text = "\n".join([tool or ""] + [f"{k}=" + ",".join(v) for k, v in vals.items()])
    return {"free": False, "tool": tool or "", "args": vals, "struct": text}


def _args_any(view, names, pred):
    return any(pred(k, x) for k, xs in view["args"].items() if names is None or k in names for x in xs)


def _filt_any(view, props, pred):
    """A filter whose value is an unresolved $parameter is accepted on a matching property (its value is the plan's)."""
    for p, op, lit in view["filters"]:
        if props is not None and p not in props:
            continue
        if op in ("<>", "!="):
            continue                     # "code <> 'SO'" excludes the value; it never applies it (review E11)
        if lit.startswith("$"):
            if p in (props or PARAM_PROPS):
                return True
            continue
        if pred(p, op, lit):
            return True
    return False


def _wb(term, s):
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", s or "") is not None


_LOWER_KEYS = ("date_from", "start_from", "year_from")
_UPPER_KEYS = ("date_to", "start_to", "year_to", "actual_start_before", "actual_end_before")


def _open_range(y: int, text: str) -> bool:
    """The question itself makes the period open on one side: 'since 2022', 'from 2020', 'after 2019', 'before 2020',
    'until 2023', '2021 onwards'. Then a one-sided bound is what was asked."""
    t = norm(text or "")
    Y = str(y)
    if re.search(rf"\b{Y}\s*(?:through|thru|to|until|till|and|-|\u2013)\s*(?:19|20)\d\d\b", t) or \
            re.search(rf"\b(?:19|20)\d\d\s*(?:through|thru|to|until|till|and|-|\u2013)\s*{Y}\b", t):
        return True                     # one end of a range ('2020 through 2025', 'between 2020 and 2025'): one side
    return bool(re.search(rf"\b(since|from|after|starting(?: in| from)?|beginning(?: in)?|before|until|till|up to|by|"
                          rf"through|prior to|no later than|depuis|apres|avant|jusqu'?a|desde|antes de|hasta)\s+"
                          rf"(?:the\s+)?(?:end of\s+|start of\s+|beginning of\s+)?(?:year\s+)?{Y}\b", t)
                or re.search(rf"\b{Y}\s+(?:onwards?|on|and later|or later|and earlier|or earlier)\b", t))


def _year_bound(y: int, view, text: str = "") -> bool:
    """A year span ('in 2022') is bound only by a plan that restricts to that whole year: equality, or a lower AND an
    upper bound that together cover exactly that year. A one-sided bound counts only when the question itself is open
    on that side (_open_range). Closes the gap where date_from=2022-01-01 alone answered 'in 2022' (QF-14)."""
    Y, lo_d, hi_d, end_d = str(y), f"{y}-01-01", f"{y + 1}-01-01", f"{y}-12-31"
    near = {Y, str(y - 1), str(y + 1), lo_d, hi_d, end_d, f"{y - 1}-12-31"}
    open_ = _open_range(y, text)
    if not view["free"]:
        items = [(k, x) for k, xs in view["args"].items() for x in xs]
        lower = any(k in _LOWER_KEYS and x in (Y, lo_d) for k, x in items)
        upper = any(k in _UPPER_KEYS and x in (Y, hi_d, end_d) for k, x in items)
        exact = any(k not in _LOWER_KEYS + _UPPER_KEYS and (x == Y or x.startswith(Y + "-")) for k, x in items)
        if exact or (lower and upper):
            return True
        return open_ and any(k in _LOWER_KEYS + _UPPER_KEYS and x in near for k, x in items)
    fl = [(p, op, l) for p, op, l in view["filters"] if p.endswith(("year", "date")) or p in ("date", "year")]
    if any(l.startswith("$") for _, _, l in fl):
        return True                                       # an unresolved parameter: its value is the plan's
    exact = any(op in ("=", "==") and l == Y for _, op, l in fl) or any(l == Y or l.startswith(Y + "-")
                                                                        for _, l in view.get("text_matches", []))
    lower = any((op == ">=" and l in (Y, lo_d)) or (op == ">" and l in (str(y - 1), f"{y - 1}-12-31")) for _, op, l in fl)
    upper = any((op == "<" and l in (str(y + 1), hi_d)) or (op == "<=" and l in (Y, end_d)) for _, op, l in fl)
    if exact or (lower and upper):
        return True
    return open_ and any(l in near for _, _, l in fl)


def _sdg_equivalent(code: str, name: str, view) -> bool:
    """'Zero hunger' is both sector 7:2 (SDG goal as a sector code) and SDG node 2:2: a plan on either applies it."""
    if not view["free"]:
        return "sdg" in view["tool"] or _args_any(view, None, lambda k, x: "sdg" in k and x.split(":")[-1] == code)
    return (_filt_any(view, ("sdg_key", "code", "name"), lambda p, op, l: l.split(":")[-1] == code or norm(l) == name)
            or _name_match(view, name))


def _name_match(view, name: str) -> bool:
    """A sector / SDG named in the question and matched in free Cypher by its full name on a name property
    (CONTAINS, STARTS WITH, or a case-insensitive regex around the whole name) is applied."""
    return any(p == "name" and re.sub(r"^\(\?i\)|\.\*", "", norm(l)).strip() == name for p, l in view.get("text_matches", []))


def is_bound(span, view, text: str = "") -> bool:
    kind, val = span["kind"], span["value"]
    free = view["free"]
    if kind == "code_value":
        if not free:
            return _args_any(view, None, lambda k, x: val in x)
        return _filt_any(view, None, lambda p, op, l: val in l)
    if kind == "attribute":
        if ATTRIBUTES[val][1] == r"humanitarian" and re.search(r"\b(not|non|no)[\s-]+(?:marked\s+(?:as\s+)?)?humanitarian", norm(text or "")):
            # "not humanitarian": a plan that keeps humanitarian=1 states the opposite (review E12)
            if not view["free"] and any(k == "humanitarian" and x in ("1", "true") for k, xs in view["args"].items() for x in xs):
                return False
        return re.search(ATTRIBUTES[val][1], view["struct"]) is not None
    if kind in ("publisher", "publisher_ambiguous"):
        slugs = {val} if kind == "publisher" else {"oxfamgb", "oxfamus"}
        refs = {r for s in slugs for r in _PUB_REFS[s]}
        labels = {norm(PUBLISHERS[s]["label"]) for s in slugs}
        if not free:
            return _args_any(view, g1spans.PUBLISHER_ARGS, lambda k, x: x in slugs)
        return _filt_any(view, None, lambda p, op, l: (p == "publisher" and l in slugs) or (p == "ref" and l in refs)
                         or (p == "name" and norm(l) in labels))
    if kind in ("country", "country_ambiguous", "country_outside"):
        codes = {val.lower()} if kind != "country_ambiguous" else {"cd", "cg"}
        names = {n for c in codes for n in COUNTRY_NAMES.get(c.upper(), ())}
        if not free:
            return _args_any(view, g1spans.COUNTRY_ARGS + ("countries",), lambda k, x: x in codes or norm(x) in names)
        return _filt_any(view, None, lambda p, op, l: (p in ("code", "country_code", "country") and l in codes)
                         or (p == "name" and norm(l) in names))
    if kind == "organisation":
        names = ORG_NAMES.get(val, set())
        hit = lambda s: any(s == n or _wb(n, s) for n in names if len(n) >= 2)  # noqa: E731
        part = lambda s: len(s) >= 3 and any(_wb(s, n) for n in names)  # noqa: E731  a distinctive word of the name
        if not free:
            return _args_any(view, None, lambda k, x: hit(norm(x)))
        return (_filt_any(view, None, lambda p, op, l: hit(norm(l)))
                or any(hit(norm(l)) or part(norm(l)) for _, l in view["text_matches"]))
    if kind == "year":
        return _year_bound(int(val), view, text)
    if kind == "date":
        if not free:
            return _args_any(view, None, lambda k, x: x == val)
        return _filt_any(view, None, lambda p, op, l: l == val)
    if kind == "currency":
        c = val.lower()
        if not free:
            return _args_any(view, ("currency", "default_currency"), lambda k, x: x == c)
        return _filt_any(view, ("currency", "default_currency"), lambda p, op, l: l == c)
    if kind == "status":
        if not free:
            return _args_any(view, ("status",), lambda k, x: x == val)
        return _filt_any(view, ("status", "status_name"), lambda p, op, l: l == val or (p == "status_name" and _wb(span["text"], norm(l))))
    if kind == "transaction_type":
        name = TRANSACTION_TYPE[val].lower()
        if not free:
            return _args_any(view, ("type_code", "transaction_type", "transaction_types"), lambda k, x: x in (val, name))
        return _filt_any(view, ("type", "type_name"), lambda p, op, l: l in (val, name))
    if kind == "role":
        if not free:
            return (_args_any(view, ("participant_role", "participant_role_2"), lambda k, x: x == val)
                    or (val == "1" and "funder" in view["tool"]))
        return _filt_any(view, ("role", "role_name"), lambda p, op, l: l == val or (p == "role_name" and _wb(span["text"].split()[0], l)))
    if kind == "sector":
        code = val.split(":", 1)[-1]
        if val.startswith(("7:", "8:")) and _sdg_equivalent(code, span["text"], view):
            return True       # an SDG goal or target coded as a sector (vocabulary 7 / 8) applied through the SDG node
        if not free:
            return _args_any(view, ("sector_key",), lambda k, x: x == val.lower())
        return (_filt_any(view, ("sector_key", "code", "name"), lambda p, op, l: l == val.lower() or (p == "code" and l == code)
                          or (p == "name" and norm(l) == span["text"]))
                or _name_match(view, span["text"]))
    if kind == "sdg":
        if not free:
            return "sdg" in view["tool"] or _args_any(view, None, lambda k, x: x == val)
        return (_filt_any(view, ("sdg_key", "code", "name"), lambda p, op, l: l in (val, val.split(":")[-1]) or norm(l) == span["text"])
                or _name_match(view, span["text"]))
    return True


def _topic_bound(fr, view) -> bool:
    terms = list(fr["residual_terms"] if fr.get("topic") else []) + list(fr.get("names") or [])
    if not terms:
        return True
    if view["free"]:
        lits = [norm(l) for _, _, l in view["filters"]]
    else:
        lits = [norm(x) for xs in view["args"].values() for x in xs]
    return any(_wb(t, l) for t in terms for l in lits)


# ------------------------------------------------------------------------------ "Understood as" --
_MONTH_ABBR = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_HAS = {"has_actual_start": "an actual start date", "has_actual_end": "an actual end date",
        "has_planned_start": "a planned start date", "has_planned_end": "a planned end date", "has_location": "a location",
        "has_sdg": "an SDG link", "has_sector": "a sector", "has_budget": "a budget", "has_transaction": "a transaction",
        "has_negative_transaction": "a negative transaction"}
_ROLE_NAME = {"1": "funding", "2": "accountable", "3": "extending", "4": "implementing"}
_STATUS_NAME = {"1": "in the pipeline", "2": "in implementation", "3": "completed", "4": "closed", "5": "cancelled",
                "6": "suspended"}
_MEASURE = {"net": "net", "amount": "positive", "adjustments": "negative (adjustment)"}
_FIELD = {"start_actual": "actual start date", "end_actual": "actual end date", "start_planned": "planned start date",
          "end_planned": "planned end date", "last_updated": "update date"}
_HEAD = {
    "count_activities": "Count of activities", "count_transactions": "Count of transactions",
    "count_organisations": "Count of organisations", "count_locations": "Count of named locations",
    "count_activities_by_sector": "Count of activities", "activities_per_publisher": "Activities per publisher",
    "activities_per_publisher_by_country": "Activities per publisher", "hotspot_countries_per_publisher":
    "Hotspot countries per publisher", "activities_by_match_basis": "Activities by how the hunger filter kept them",
    "latest_update_per_publisher": "Latest update date per publisher", "activities_with_location_per_publisher":
    "Activities with a location, per publisher", "activities_per_sdg": "Activities per SDG",
    "participants_by_role": "Organisations per participation role", "multi_publisher_participants":
    "Organisations working with several publishers", "top_funders": "Top funders", "shared_partners":
    "Partners shared by two publishers", "negative_transactions_per_publisher": "Negative transactions per publisher",
    "rt_activities": "List of activities", "rt_shared_partners": "Shared partners", "rt_top_funders": "Top funders",
}
_IGNORE = {"limit", "exclude_self", "match_type"}
_CODE_NAME = {**{c: n[0] for c, _i3, n in world_countries.rows()}, **{c: v["name"] for c, v in HOTSPOTS.items()}}


def _a(word):
    return ("an " if word[:1].lower() in "aeiou" else "a ") + word


def _date(v):
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(v))
    return f"{int(m.group(3))} {_MONTH_ABBR[int(m.group(2)) - 1]} {m.group(1)}" if m else None


def _pub(v):
    slug = g1spans.PUBLISHER_VALUES.get(str(v).strip().lower()) or {norm(n): k for k, n in PUBLISHER_NAMES.items()}.get(norm(str(v)))
    return PUBLISHER_NAMES.get(slug or str(v).lower())


def _country(v):
    code = g1spans.COUNTRY_VALUES.get(str(v).strip().lower(), str(v).strip().upper())
    return _CODE_NAME.get(code)


def _tx_name(v):
    v = str(v)
    name = TRANSACTION_TYPE.get(v) or next((n for n in TRANSACTION_TYPE.values() if n.lower() == v.lower()), None)
    return name.lower() if name else None


def _arg_phrase(k, v):
    """One readable phrase per argument, or None when the argument is unknown (the line is then hidden)."""
    if k in ("publisher", "publisher_a", "publisher_b"):
        n = _pub(v)
        return n and f"by {n}"
    if k == "publishers":
        ns = [_pub(x) for x in (v if isinstance(v, (list, tuple)) else str(v).split(","))]
        return None if None in ns else "of " + " and ".join(ns)
    if k in ("country_code", "country"):
        n = _country(v)
        return n and f"in {n}"
    if k == "status":
        return _STATUS_NAME.get(str(v))
    if k == "humanitarian":
        return {"1": "marked humanitarian", "0": "not marked humanitarian"}.get(str(v))
    if k in _HAS:
        return ("with " if v in (True, "true", "1", 1) else "without ") + _HAS[k]
    if k == "transaction_type":
        n = _tx_name(v)
        return n and f"with {_a(n)} transaction"
    if k in ("participant_role", "participant_role_2"):
        n = _ROLE_NAME.get(str(v))
        return n and f"with {_a(n)} organisation"
    if k in ("currency", "default_currency"):
        c = str(v).upper()
        return re.fullmatch(r"[A-Z]{3}", c) and (f"in {c}" if k == "currency" else f"with default currency {c}")
    if k == "sign":
        return {"positive": "with positive values", "negative": "with negative values", "zero": "with zero values"}.get(str(v))
    if k == "type_code":
        n = _tx_name(v)
        return n and f"of type {n}"
    if k in ("start_from", "date_from", "year_from"):
        d = _date(v) or (str(v) if re.fullmatch(r"\d{4}", str(v)) else None)
        return d and ("starting " if k == "start_from" else "") + f"from {d}"
    if k in ("start_to", "date_to", "actual_start_before", "actual_end_before"):
        d = _date(v)
        pre = {"start_to": "starting before", "date_to": "before", "actual_start_before": "actually started before",
               "actual_end_before": "actually ended before"}[k]
        return d and f"{pre} {d}"
    if k == "year_to":
        return re.fullmatch(r"\d{4}", str(v)) and f"up to {v}"
    if k == "min_publishers":
        return f"with at least {int(v)} publishers"
    if k == "sector_key":
        name = next(((r.get("name") or "").strip() for r in _read_csv("nodes_sectors.csv") if r["sector_key"] == v), "")
        return f"classified under {name if name else v}"
    if k == "by_publisher":
        return "per publisher" if v in (True, "true") else ""
    if k == "by":
        return {"year": "per year", "quarter": "per quarter", "month": "per month"}.get(str(v))
    return None


def render_plan(tool, args) -> str | None:
    """'Understood as' line in plain language: one short phrase per tool plus one phrase per argument, built from the
    code tables. Unknown tools or arguments, and free Cypher, give None (the line is hidden)."""
    try:
        args = {k: v for k, v in (args or {}).items() if v not in (None, "", []) and k not in _IGNORE}
        if tool == "kb_search":
            q = str(args.pop("query", "")).strip()
            if not q:
                return None
            head = f"Keyword search for '{q}'"
        elif tool in ("transaction_total", "rt_transaction_totals", "funding_over_time", "rt_funding_over_time"):
            m = _MEASURE.get(str(args.pop("measure", "amount")))
            t = _tx_name(args.pop("type_code", args.pop("transaction_type", "1")))
            if not (m and t):
                return None
            head = f"Total {m} {t}" if "total" in tool else f"{m.capitalize()} {t} over time"
        elif tool == "budget_total":
            kind = {"1": "original", "2": "revised"}.get(str(args.pop("type_code", "")))
            st = {"1": "indicative", "2": "committed"}.get(str(args.pop("status_code", "")))
            if not (kind and st):
                return None
            head = f"Total of {kind} {st} budgets"
        elif tool == "date_extreme":
            which, field = str(args.pop("which", "")), _FIELD.get(str(args.pop("field", "")))
            if which not in ("earliest", "latest") or not field:
                return None
            head = f"{which.capitalize()} {field}"
        elif tool in ("top_funders", "rt_top_funders"):
            args.pop("type_code", None); args.pop("transaction_types", None); args.pop("measure", None)
            head = _HEAD[tool]
        elif tool in _HEAD:
            head = _HEAD[tool]
        else:
            return None
        phrases = []
        for k, v in args.items():
            if tool == "rt_activities" and k in ("year_from", "year_to") and re.fullmatch(r"\d{4}", str(v)):
                phrases.append(f"active {'from' if k == 'year_from' else 'up to'} {v}")     # active in, not started in
                continue
            ph = _arg_phrase(k, v)
            if ph is None or ph is False:
                return None
            if ph:
                phrases.append(ph)
        return head + (": " + ", ".join(phrases) if phrases else "")
    except Exception:
        return None


FILTER_REASON = "filter_unsupported"
SOFT_KINDS = {"attribute"}       # regex binding on field names is loose; a clarify there would over-ask


def unapplied_clarify(fr: dict, tool, unbound: list) -> dict:
    """The plan cannot apply a value the question states (after one retry). Say which, and ask; never answer a
    different question. Options: the same question with that value left out is not offered on purpose (it would be a
    different question the user did not ask); the user restates."""
    what = ", ".join(f"'{s['text']}' ({_KIND_WORD.get(s['kind'], s['kind'].replace('_', ' '))})" for s in unbound)
    expl = (f"The answer I could build does not apply {what} from your question, so it would answer a different "
            f"question. Could you rephrase it, or say whether you want the figure without that filter?")
    return {"reasons": [FILTER_REASON], "explanation": expl, "options": []}


KB_UNBINDABLE = {"status", "year", "date", "currency", "transaction_type", "role", "sector", "sdg", "attribute", "code_value"}
KB_NEVER = {"status", "year", "date", "currency", "transaction_type", "role"}
_KIND_WORD = {"country": "country", "country_outside": "country", "publisher": "organisation", "organisation": "organisation",
              "status": "status", "year": "year", "date": "date", "currency": "currency", "transaction_type": "transaction type",
              "role": "participation role", "sector": "sector", "sdg": "SDG", "attribute": "field", "code_value": "code"}


def filter_clarify(fr: dict, unbound: list) -> dict:
    """A keyword list (kb_search) was planned for a question that also states a structured filter the keyword search
    has no parameter for (status, year, currency ...). The filter is never dropped silently: ask which the user wants,
    the keyword list without the filter or the structured count with it (topic words left out)."""
    topic = fr.get("topic") or " ".join(fr.get("residual_terms") or []) or "the keyword"
    c, p = _kb_filters(fr)
    where = f" in {HOTSPOTS.get(c, {}).get('name', c)}" if c else ""
    pub = f"{PUBLISHER_NAMES.get(p, p)} " if p else ""
    what = ", ".join(f"'{s['text']}' ({_KIND_WORD.get(s['kind'], s['kind'])})" for s in unbound)
    options = [_clean(f"List {pub}activities that mention {topic}{where}")]
    sts = [s for s in unbound if s["kind"] == "status"]
    if sts:
        names = {"1": "pipeline", "2": "implementation", "3": "finalisation", "4": "closed", "5": "cancelled", "6": "suspended"}
        options.append(_clean(f"Count {pub}activities{where} with status {names.get(sts[0]['value'], sts[0]['text'])}"))
    yrs = [s for s in unbound if s["kind"] == "year"]
    if yrs and not sts:
        options.append(_clean(f"Count {pub}activities{where} that started in {yrs[0]['value']}"))
    expl = (f"Keyword search over activity text can find '{topic}', but it cannot filter by {what}; only counts and "
            f"lists over structured fields can. Would you like the keyword list without that filter, or the structured "
            f"count with it (which cannot see '{topic}')?")
    return {"reasons": [GATE_REASON], "explanation": expl, "options": options}


def check_plan(fr: dict, tool, args, cypher="", retried=False) -> dict:
    """Q4 on an answer plan. -> {"action": None|"retry"|"clarify"|"topic_clarify", "error", "clarify", "notes"}."""
    res = {"action": None, "error": None, "clarify": None, "notes": []}
    if not tool:
        return res
    view = plan_view(tool, args, cypher)
    aggregate_like = fr["intent"] == "aggregate" or (fr["intent"] == "list" and fr.get("money_word"))
    # keyword matching over free text in free Cypher, for an aggregate (or a list that asks for money/totals)
    if aggregate_like and view["free"]:
        span_texts = {norm(s["text"]) for s in fr["_spans"]} | {n for s in fr["_spans"] if s["kind"] == "organisation"
                                                               for n in ORG_NAMES.get(s["value"], ())}

        def named(lit):    # the literal is (a distinctive word of) a name the question itself states
            lt = norm(lit)
            return bool(lt) and (lt in span_texts or (len(lt) >= 3 and any(_wb(lt, n) for n in span_texts)))
        kw = [(op, lit) for op, lit in view["text_matches"] if op not in CODE_PROPS and not named(lit)]
        if kw or view["fulltext"]:
            topic = fr["topic"] or next((l for _, l in kw if l and not l.startswith("$")), "") or "the keyword"
            topic = re.sub(r"[()?*.^$|\\]", "", topic).strip() or "the keyword"
            res.update(action="topic_clarify", clarify=topic_clarify(topic, fr, kb_hits(topic, fr)))
            res["notes"].append(f"Q4: {fr['intent']} via keyword matching (CONTAINS/STARTS WITH/regex/split/full-text) "
                                f"in free_cypher -> blocked, clarify topic_scope ({topic!r})")
            return res
    # free Cypher that sums money: never add WFP's mirrored commitments and expenditure, never add currencies (E11)
    if view["free"] and re.search(r"(?i)\bsum\s*\(\s*[\w.]*value", cypher or ""):
        types = {l for p, op, l in view["filters"] if p in ("type", "type_name")}
        if {"2", "4"} <= types or {"outgoing commitment", "expenditure"} <= types:
            res.update(action="retry", error=("Commitments (type 2) and expenditure (type 4) must not be added: WFP reports "
                                              "the same money as both. Total one transaction type."))
            res["notes"].append("Q4: free_cypher sums transaction types 2 and 4 together -> retry")
            return res
        tail = re.split(r"(?i)\breturn\b", re.sub(r"//[^\n]*", " ", cypher or ""))[-1].lower()
        if not any(p in ("currency", "default_currency") for p, op, l in view["filters"]) and "currency" not in tail:
            res.update(action="retry", error=("A money total must be per currency (amounts are never converted): filter "
                                              "one currency or return the currency in the key, e.g. t.currency AS key."))
            res["notes"].append("Q4: free_cypher money total with no currency -> retry")
            return res
    # a list question answered by a scalar count
    if fr["intent"] == "list" and tool in SCALAR_COUNT_TOOLS:
        res.update(action="retry", error=(f"The question asks for a list, but {tool} returns a single count. Use a tool "
                                          f"that returns one row per item (rt_activities, kb_search) or free_cypher."))
        res["notes"].append(f"Q4: list question answered by count tool {tool} -> blocked, retry")
        return res
    # backstop: an aggregate with a topic or partial names, answered by a plan that binds none of them
    if fr["intent"] == "aggregate" and (fr.get("topic") or fr.get("names")) and tool != "kb_search" and not _topic_bound(fr, view):
        topic = fr.get("topic") or " ".join(fr["names"])
        res.update(action="topic_clarify", clarify=topic_clarify(topic, fr, kb_hits(topic, fr)))
        res["notes"].append(f"Q4: aggregate with topic/names {topic!r} answered by {tool} binding none of them -> clarify topic_scope")
        return res
    unbound = [s for s in fr["_spans"] if not is_bound(s, view, fr.get("_text") or "")]
    if tool == "kb_search":
        # the keyword search reads sector and organisation names as text: a span whose words are in the query is
        # searched for ("food assistance for assets" names the sector 'Food assistance' and is one topic phrase)
        q = norm(str((args or {}).get("query") or ""))
        unbound = [s for s in unbound if not (q and _wb(norm(s["text"]), q))]
    if tool == "kb_search" and unbound and all(s["kind"] in KB_UNBINDABLE for s in unbound):
        # a sector / SDG / attribute / code mention can still be put into the query words (one retry says so); a
        # status, year, date, currency, transaction type or role never can: ask at once
        if retried or all(s["kind"] in KB_NEVER for s in unbound):
            res.update(action="topic_clarify", clarify=filter_clarify(fr, unbound))
            res["notes"].append("Q4: kb_search cannot apply " + ", ".join(f"'{s['text']}' ({s['kind']})" for s in unbound)
                                + " -> clarify topic_scope (list without the filter, or the structured count)")
            return res
        desc = ", ".join(f"'{s['text']}' ({s['kind'].replace('_', ' ')})" for s in unbound)
        res.update(action="retry", error=(f"The question states {desc}, which kb_search cannot filter on. Put those words "
                                          f"in the query (the keyword search reads sector and organisation names), use a "
                                          f"structured tool, or clarify."))
        res["notes"].append(f"Q4: kb_search leaves {desc} out of the query -> retry")
        return res
    text = fr.get("_text") or ""
    outside = [s for s in unbound if s["kind"] == "country_outside" and located(s["text"], text)]
    # a country outside the dataset named as a donor ("How much did the Netherlands give?") is the planner's call
    # (an organisation): never a clarify or an abstain from here
    unbound = [s for s in unbound if not (s["kind"] == "country_outside" and not located(s["text"], text))]
    if outside:
        # the question names a country outside the dataset and the plan ignores it: answering would give a figure for
        # other countries. Coverage abstain at once (QF-17), no retry, no "filter not supported" clarify
        name = outside[0]["text"].strip().title()
        res.update(action="coverage", error=f"country {name!r} is not one of the {len(HOTSPOTS)} hotspot countries")
        res["notes"].append(f"Q4: country outside the dataset {outside[0]['text']!r} left unbound by the plan -> coverage abstain")
        return res
    for s in unbound:
        if s["kind"] == "publisher_ambiguous":
            res.update(action="clarify", clarify={"reasons": ["organisation_scope"], "explanation": g1spans.AMBIGUOUS_PUBLISHER[2],
                                                 "options": list(g1spans.AMBIGUOUS_PUBLISHER[3])})
            res["notes"].append("Q4: ambiguous organisation 'Oxfam' left unbound by the plan -> clarify organisation_scope")
            return res
        if s["kind"] == "country_ambiguous":
            res.update(action="clarify", clarify={"reasons": ["country_scope"], "explanation": g1spans.AMBIGUOUS_COUNTRY[2],
                                                 "options": list(g1spans.AMBIGUOUS_COUNTRY[3])})
            res["notes"].append("Q4: ambiguous country 'Congo' left unbound by the plan -> clarify country_scope")
            return res
    if unbound:
        desc = ", ".join(f"'{s['text']}' ({s['kind'].replace('_', ' ')})" for s in unbound)
        hard = [s for s in unbound if s["kind"] not in SOFT_KINDS]
        if retried and hard:
            # a stated value the plan still does not apply is never dropped silently (QF-15): ask instead
            res.update(action="clarify", clarify=unapplied_clarify(fr, tool, hard))
            res["notes"].append(f"Q4: still unbound after one retry: {desc} -> clarify {FILTER_REASON}")
        elif retried:
            res["notes"].append(f"Q4: still unbound after one retry: {desc} (loose binding kind, unchanged)")
        else:
            res.update(action="retry", error=f"The question states {desc}, but the plan does not apply it. Add it as a "
                                             f"tool argument or a filter, or clarify.")
            res["notes"].append(f"Q4: unbound structured span(s) {desc} -> retry")
    return res


__all__ = ["frame", "public", "gate", "check_plan", "topic_clarify", "intent_of", "extract_spans", "plan_view",
           "parse_cypher", "is_bound", "render_plan", "LEXICON", "STOPWORDS", "GENERIC", "DEFER_FAMILIES", "GATE_REASON",
           "SCALAR_COUNT_TOOLS"]
