"""Conversation threads for the web service: follow-up questions, rewritten into one standalone question.

A thread belongs to one browser session (an httpOnly cookie holding an opaque random id). URLs carry only the
thread id, which is also random; a thread is returned only to the session that created it (constraint NAV-4).

Every turn is still answered by the unchanged engine on ONE standalone question:
  turn 1  "How much did Oxfam America spend in USD?"            -> asked as is
  turn 2  "and for WFP?"                                         -> rewritten to "How much did WFP spend in USD?"
The rewrite is a single extra model call, made only from turn 2 on. Its output is shown to the user
("Understood as ..."), so a wrong rewrite is visible instead of silently changing the answer.

Storage: in memory, written through to Postgres when DATABASE_URL is set (table atlas_threads), so a redeploy keeps
threads; without it a restart forgets them. Run ONE instance either way (Railway: one replica): the memory copy is the
working copy. Expired or evicted threads are deleted from both, and on_expire callbacks (the host's stored messages)
run for each.
"""
from __future__ import annotations

import os
import json
import re
import secrets
import threading
import time
from collections import OrderedDict

MAX_THREADS = 500          # least recently used threads are dropped beyond this
MAX_TURNS = 12             # turns kept per thread; older ones are dropped
THREAD_TTL_S = 24 * 3600   # a thread unused for this long expires (NAV: "Earlier turns expired")
MAX_THREADS_PER_SESSION = 20   # one browser session cannot evict everyone else's threads
RATE_WINDOW_S, RATE_MAX = 600, 60   # at most RATE_MAX questions per session per window (each may cost model calls)
# the whole site (George, 2026-12-03, option A): a new cookie per request cannot get past this one
GLOBAL_WINDOW_S, GLOBAL_MAX = 3600, int(os.environ.get("IATI_GLOBAL_HOURLY", "300"))
HISTORY_FOR_REWRITE = 3    # standalone questions passed to the rewrite

REWRITE_SYSTEM = """You rewrite an elliptical follow-up into ONE standalone question about IATI humanitarian aid data.
Fill in ONLY what the follow-up leaves out through a pronoun or ellipsis ("they", "and for WFP?", "what about 2021?",
"I mean expenditure"), taking it from the most recent earlier question. Keep every detail the follow-up states.
Never resolve an ambiguous name (for example "Oxfam" stays "Oxfam"), never add a money measure, currency or period that
the follow-up does not imply, never answer. If the follow-up names its own subject, return it EXACTLY unchanged.
If the follow-up answers a clarifying question (for example "I mean Oxfam GB" or "expenditure"), merge it into the
earlier question it answers. Reply with JSON only: {"standalone": "..."}"""

# Only follow-ups that lean on an earlier turn are rewritten; a question that stands on its own is asked as typed.
# This is a fixed rule, not a model judgement: the rewrite must never remove an ambiguity the engine should ask about.
_LEAD = re.compile(r"^\s*(and|but|also|what about|how about|same|only|just|i mean|in|for|from|during|by|compare|vs\.?|versus|then)\b", re.I)
_PRON = re.compile(r"\b(they|them|their|theirs|it|its|that one|those|these|the same|this one)\b|"
                   r"(?:^|\b(?:of|for|in|about|from|to|with|on)\s+)that\b(?!\s+\w+ed\b)", re.I)
_LEAD_SHORT = re.compile(r"^\s*(in|for|from|during|by)\b", re.I)


def needs_rewrite(follow_up: str) -> bool:
    """Only follow-ups that lean on an earlier turn. 'that' counts as a pronoun only after a preposition or at the
    start ('for that', 'that one'), never as a relative ('activities that started'); a leading 'in' / 'for' counts only
    in a short follow-up ('in 2021?', 'for WFP'), not in a question with its own subject (review W10)."""
    q = follow_up.strip()
    n = len(q.split())
    lead = _LEAD.match(q)
    if lead and _LEAD_SHORT.match(q) and n > 6:
        lead = None
    return bool(lead or _PRON.search(q) or n <= 3)

# Options shown as buttons when the engine asks back. Tapping one sends it as the next turn,
# and the rewrite merges it into the earlier question.
CLARIFY_OPTIONS = {
    "funding_scope": ["I mean expenditure", "I mean disbursements", "I mean commitments", "I mean incoming funds"],
    "FUNDING_DEFINITION_REQUIRED": ["I mean expenditure", "I mean disbursements", "I mean commitments", "I mean incoming funds"],
    "CURRENCY_BASIS_REQUIRED": ["In USD", "In GBP"],
    "organisation_scope": [],          # resolver candidates are used instead; a fixed list could name the wrong organisation
    "country_scope": [],
    "topic_scope": [],                 # options come from the engine (answer.options)
    "PERIOD_REQUIRED": ["Across all dates", "In 2020", "In 2021"],
}


def _publisher_names():
    try:
        import dataset
        return tuple(dataset.publisher_names().values())
    except Exception:
        return ("Oxfam GB", "Oxfam America", "WFP")


PUBLISHER_NAMES = _publisher_names()
_SCOPE_REASONS = ("organisation_scope", "country_scope")


def clarify_options(answer: dict) -> list[str]:
    """Buttons for a clarify: the engine's structured options first (topic actions; the names an ambiguous
    organisation or country could mean, sent as "I mean <name>"), then the fixed options for the reason codes.
    Nothing is parsed out of the explanation text."""
    if answer.get("status") != "clarify":
        return []
    reasons = answer.get("reasons") or []
    scope = any(r in _SCOPE_REASONS for r in reasons)
    out = []
    for o in (answer.get("options") or [])[:5]:
        if isinstance(o, str) and o.strip():
            o = o.strip()
            out.append(f"I mean {o}" if scope and not o.lower().startswith("i mean") else o)
    if "organisation_scope" in reasons and not out:
        expl = (answer.get("explanation") or "").lower()
        out += [f"I mean {n}" for n in PUBLISHER_NAMES if n.lower() in expl]
    first = next((r for r in reasons if CLARIFY_OPTIONS.get(r)), None)   # one detail at a time: the question asks about
    if first and not out:                                                 # the first reason, so only its buttons are shown
        out += list(CLARIFY_OPTIONS[first])
    return out[:6]


# The clarify shown to the user: why (one short statement) + one direct question. Reason codes never appear in it;
# the page shows them under "Details" together with the engine's own wording.
CLARIFY_QUESTIONS = {
    "funding_scope": "Which money measure do you mean: expenditure, disbursements, commitments or incoming funds?",
    "FUNDING_DEFINITION_REQUIRED": "Which money measure do you mean: expenditure, disbursements, commitments or incoming funds?",
    "CURRENCY_BASIS_REQUIRED": "Which currency should the total be in?",
    "PERIOD_REQUIRED": "Which period do you mean?",
    "organisation_scope": "Which organisation do you mean?",
    "country_scope": "Which country do you mean?",
}
def _code_pattern():
    """Only the engine's own reason codes are removed (never other tokens with underscores, such as FY_2021 or an IATI
    identifier), together with brackets, backticks or a 'code:' label around them."""
    try:
        from ask import OUTPUT_REASON_CODES as codes
    except Exception:
        codes = list(CLARIFY_QUESTIONS) + ["topic_scope", "coverage_unavailable", "NEEDS_DATA_MISSING", "HISTORY_UNAVAILABLE",
                                           "RAW_XML_UNAVAILABLE", "outcomes_unavailable", "misuse_unavailable"]
    alt = "|".join(sorted(map(re.escape, codes), key=len, reverse=True))
    return re.compile(rf"\s*[(\[`]*\s*(?:(?:reason\s+)?codes?\s*[:=]\s*)?`?(?<![A-Za-z0-9_])(?:{alt})(?![A-Za-z0-9_])`?\s*[)\]`]*", re.I)


_CODE = _code_pattern()


def _topic_question(options: list[str]) -> str:
    if any(o.startswith("List ") for o in options):
        return "Would you like the list of activities that mention it instead?"
    if options:
        return "Would you like the count for the closest classification instead?"
    return "Could you ask about a country, an organisation, a sector or a year instead?"


def phrase_clarify(answer: dict, options: list[str]) -> str:
    """Plain text for a clarify, ending with a question mark: the engine's explanation without reason codes or a
    'candidates:' tail, then one question for the reason (unless the explanation already is a question)."""
    why = re.sub(r"[;.]?\s*candidates\s*:.*$", ".", (answer.get("explanation") or "").strip(), flags=re.S | re.I)
    why = _CODE.sub(" ", why)
    why = re.sub(r"\s*\(\s*\)|\s*\[\s*\]|``", "", why)
    why = re.sub(r"\s+([,.;:?!])", r"\1", re.sub(r"\s{2,}", " ", why)).strip()
    why = re.sub(r"[\s:;,]+$", "", why).strip(" .") if not re.search(r"[A-Za-z0-9]", why) else re.sub(r"[\s:;,]+$", "", why)
    if why.endswith("?"):
        return why
    if re.match(r"(which|what|who|how|do|does|did|is|are|would|could|should)\b", why, re.I):
        return why.rstrip(".!") + "?"              # the engine already asked; only the question mark was missing
    reasons = answer.get("reasons") or []
    q = next((CLARIFY_QUESTIONS[r] for r in reasons if r in CLARIFY_QUESTIONS), None)
    if q is None:
        q = _topic_question(options) if "topic_scope" in reasons else "Could you say a little more about what you mean?"
    if why and not why.endswith((".", "!")):
        why += "."
    return f"{why} {q}".strip()


def rewrite(llm, history: list[str], follow_up: str) -> tuple[str, dict]:
    """(standalone question, usage). Falls back to the follow-up itself if the model reply is unusable."""
    from langchain_core.messages import HumanMessage, SystemMessage
    prior = "\n".join(f"{i + 1}. {q}" for i, q in enumerate(history[-HISTORY_FOR_REWRITE:]))
    out = llm.invoke([SystemMessage(content=REWRITE_SYSTEM),
                      HumanMessage(content=f"Earlier questions:\n{prior}\n\nFollow-up: {follow_up}")])
    text = out.content if isinstance(out.content, str) else "".join(b.get("text", "") for b in out.content if isinstance(b, dict))
    um = getattr(out, "usage_metadata", None) or {}
    usage = {"in": int(um.get("input_tokens") or 0), "out": int(um.get("output_tokens") or 0)}
    try:
        q = json.loads(re.search(r"\{.*\}", text, re.S).group(0)).get("standalone", "").strip()
    except Exception:
        q = ""
    return (q if 3 <= len(q) <= 500 else follow_up), usage


# ---------------------------------------------------------------------------------------- clarification slots --
# Step 6 (2026-12-01): an answer to a clarify is merged by rule, not by the model. Each answer fills one slot of the
# question being clarified; a later answer to the same slot overwrites it; a turn that is not only a slot answer starts
# a new subject and clears the slots. The standalone question is rebuilt from the clarified question and the slots, so a
# detail given two turns ago is never lost.
MEASURES = {"expenditure": "expenditure", "expenditures": "expenditure", "disbursement": "disbursements",
            "disbursements": "disbursements", "commitment": "commitments", "commitments": "commitments",
            "incoming funds": "incoming funds", "incoming fund": "incoming funds"}
_MEASURE_RX = re.compile(r"\b(" + "|".join(sorted(map(re.escape, MEASURES), key=len, reverse=True)) + r")\b", re.I)
_ALL_DATES = re.compile(r"\b(across all dates|all dates|all years|all time|any date|any year|every year|no date limit)\b", re.I)
_YEAR = re.compile(r"\b(19[89]\d|20[0-4]\d)\b")
_CUR = re.compile(r"\b(USD|GBP|EUR|CAD|CHF|SEK|NOK|DKK|AUD|JPY)\b", re.I)
_NAMES = {"oxfam gb": ("organisation", "Oxfam GB"), "oxfam america": ("organisation", "Oxfam America"),
          "wfp": ("organisation", "WFP"), "democratic republic of the congo": ("country", "Democratic Republic of the Congo")}
_FILLER = re.compile(r"\b(i mean|i meant|we mean|mean|meant|please|pls|the|in|only|use|using|just|ok|okay|yes|sure|for|"
                     r"of|amounts?|currency|period|dates?|years?|measure|transactions?|across|all|time|any|every)\b", re.I)
_NEGATION = re.compile(r"\b(no|not|without|except|instead|rather)\b", re.I)
SLOT_REASON = {"measure": "funding_scope", "currency": "CURRENCY_BASIS_REQUIRED", "period": "PERIOD_REQUIRED"}


def next_missing_slot(reasons, filled: dict):
    """The engine asked for a slot the user already gave (review W4): the next money detail still missing, as a
    reason code, or None. Order: measure, currency, period."""
    asked = [REASON_SLOT.get(r) for r in reasons or []]
    if not any(a and a in filled for a in asked):
        return None
    return next((SLOT_REASON[s] for s in ("measure", "currency", "period") if s not in filled), None)


REASON_SLOT = {"funding_scope": "measure", "FUNDING_DEFINITION_REQUIRED": "measure", "CURRENCY_BASIS_REQUIRED": "currency",
               "PERIOD_REQUIRED": "period", "organisation_scope": "organisation", "country_scope": "country"}


def parse_slots(text: str, asked=None):
    """{slot: value} when the turn is ONLY an answer to a clarify ("I mean expenditure", "In USD", "Across all dates",
    "In 2021", "I mean Oxfam GB"), else None. Nothing else may be left once slot words are removed; a negation
    ("no USD", "not 2020") or a second value for one slot is never a simple answer. asked: the slots the last clarify
    asked for; the answer must fill one of them."""
    t = (text or "").strip()
    if not t or len(t) > 80 or _NEGATION.search(t):
        return None
    slots, rest = {}, t
    for rx, slot, val in ((_MEASURE_RX, "measure", lambda m: MEASURES[m.group(1).lower()]),
                          (_ALL_DATES, "period", lambda m: "across all dates"),
                          (_YEAR, "period", lambda m: f"in {m.group(1)}"),
                          (_CUR, "currency", lambda m: m.group(1).upper())):
        m = rx.search(rest)
        if m:
            if slot in slots or rx.search(rest[:m.start()] + " " + rest[m.end():]):   # two values for one slot
                return None
            slots[slot] = val(m)
            rest = rest[:m.start()] + " " + rest[m.end():]
    low = rest.lower()
    for name, (slot, val) in sorted(_NAMES.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(name)}\b", low):
            slots[slot] = val
            low = re.sub(rf"\b{re.escape(name)}\b", " ", low)
    left = re.sub(r"[^a-z0-9]+", " ", _FILLER.sub(" ", low)).strip()
    if not slots or left:
        return None
    if asked is not None and not (set(slots) & set(asked)):
        return None
    return slots


_ORG_AMBIG = re.compile(r"\b[Oo]xfam\b(?!\s+(?:[A-Z]\w*|gb|america|us|usa|uk)\b)")
_CONGO_AMBIG = re.compile(r"(?<!republic of the )(?<!\bdr )\b[Cc]ongo\b(?!\s+[A-Z])")
_BASE_MEASURE = re.compile(r"\b(expenditures?|disbursements?|commitments?|incoming funds?)\b", re.I)
_BASE_PERIOD = re.compile(r"\b(?:in |during |for )?(?:19[89]\d|20[0-4]\d)\b|\b(?:recently|recent|lately|across all dates)\b", re.I)


def _put(q: str, rx, value: str, append: str) -> str:
    """Replace the base's own value for a slot (so the question never holds two), else append."""
    return rx.sub(value, q, count=1) if rx.search(q) else f"{q}, {append}"


def compose(base: str, slots: dict):
    """The clarified question rebuilt with its slots, or None when a slot cannot be placed (the caller then falls back
    to the model rewrite). A value the base already states for a slot is replaced, never repeated."""
    q = (base or "").strip().rstrip("?").strip()
    if slots.get("organisation"):
        if not _ORG_AMBIG.search(q):
            return None
        q = _ORG_AMBIG.sub(slots["organisation"], q, count=1)
    if slots.get("country"):
        if not _CONGO_AMBIG.search(q):
            return None
        q = _CONGO_AMBIG.sub(slots["country"], q, count=1)
    if slots.get("measure"):
        q = _BASE_MEASURE.sub(slots["measure"], q, count=1) if _BASE_MEASURE.search(q) else f"{q}, counting {slots['measure']}"
    if slots.get("currency"):
        q = _put(q, _CUR, slots["currency"], f"in {slots['currency']}")
    if slots.get("period"):
        q = _put(q, _BASE_PERIOD, slots["period"], slots["period"])
    return q + "?"


# ------------------------------------------------------------------------------ answer confirmation (dashboard) --
# After an answer that has a dashboard, the page asks "Is this what you were looking for?". The buttons send ordinary
# turns ("Yes, open the dashboard" / "Not quite"), so a typed reply is recognised by the same rule as a click.
LIST_TOOLS = {"kb_search", "rt_activities"}
_YES_WORDS = (r"yes|yeah|yep|yup|yes please|sure|ok(?:ay)? yes|yes ok(?:ay)?|correct|exactly|exactly right|right|that'?s (?:it|right|correct|"
              r"what i (?:wanted|needed))|this is (?:it|what i (?:wanted|needed))|looks (?:right|good)|oui|si|claro|d'?accord|"
              r"(?:please\s+)?(?:open|show(?: me)?|go to|take me to)\s+(?:it|the\s+(?:full\s+)?(?:evidence\s+)?dashboard|dashboard)(?:\s+please)?")
_YES = re.compile(rf"^(?:{_YES_WORDS})(?:[\s,.!]+(?:{_YES_WORDS}))*[\s.!]*$", re.I)
_YES_BUT = re.compile(rf"^(?:{_YES_WORDS})[\s,]+(?:but|and|only|just)\s+(.+)$", re.I)
_DISMISS = re.compile(r"^(?:no|nah|nope)?[\s,.!]*(?:thanks|thank you|worries|problem|need|idea|it'?s fine|its fine|that'?s fine|that is fine|"
                      r"all good|i'?m good|im good|not now|maybe later|later|never ?mind|nevermind|it'?s ok(?:ay)?|that'?s ok(?:ay)?)[\s.!]*$", re.I)
_NO = re.compile(r"^(?:no|nope|nah|non|not quite|not really|not exactly|wrong|incorrect|that'?s not (?:it|right|what i (?:wanted|meant|needed))|"
                 r"not what i (?:wanted|meant|needed))\b[\s,.!:;-]*(?:(?:i\s+(?:meant|mean|want(?:ed)?|need(?:ed)?)|instead|rather|make it|use|try)\b[\s,:]*)?(.*)$", re.I)
_VAGUE_REST = re.compile(r"^(?:the\s+)?(?:wrong\s+)?(?:country|organisation|organization|org|publisher|year|period|measure|money measure|"
                         r"currency|number|answer|one|thing|data|result|it|that)s?(?:\s+(?:is|was))?(?:\s+wrong)?$", re.I)


def confirm_offered(answer: dict) -> bool:
    """The answer has a dashboard worth opening: facts, no failure or outage, not a list."""
    return (answer.get("status") == "answer" and bool(answer.get("facts")) and not answer.get("error")
            and not answer.get("unavailable") and not answer.get("chat") and answer.get("tool") not in LIST_TOOLS)


def confirm_reply(text: str):
    """For a reply to "Is this what you were looking for?":
    ('yes', None) open the dashboard | ('no', None) ask what should change | ('dismiss', None) leave it |
    ('refine', rest) the rest is the follow-up ("not quite, for Mali", "yes but in GBP") | None (not a reply to it)."""
    t = re.sub(r"[\u2018\u2019`]", "'", (text or "").strip())
    t = re.sub(r"^s\u00ed\b", "si", t, flags=re.I)
    if not t or len(t) > 200:
        return None
    if _YES.match(t):
        return ("yes", None)
    m = _YES_BUT.match(t)
    if m and re.search(r"[a-z0-9]", m.group(1), re.I):
        return ("refine", m.group(1).strip(" ,.;:-"))
    if _DISMISS.match(t):
        return ("dismiss", None)
    if re.match(r"(?i)^no\.?\s*of\b", t):
        return None                           # "No. of WFP activities in Mali?" is a new question, not a refusal (W9)
    m = _NO.match(t)
    if m:
        rest = m.group(1).strip(" ,.;:-")
        if not re.search(r"[a-z0-9]", rest, re.I) or _VAGUE_REST.match(rest.rstrip("?!")):
            return ("no", None)               # "no", "wrong country": what should change is asked, not guessed
        return ("refine", rest)
    return None


CHANGE_FILLS = [{"label": "A different country", "fill": "and in "},
                {"label": "A different organisation", "fill": "and for "},
                {"label": "A different year", "fill": "and in 20"},
                {"label": "A different money measure", "fill": "I mean "},
                {"label": "A different currency", "fill": "in "}]


DB_SWEEP_S = 600           # expired rows in Postgres are deleted at most this often


class _PgThreads:
    """atlas_threads(id, session, used, data): one JSON document per thread, written after every turn."""

    def __init__(self, url: str):
        from psycopg_pool import ConnectionPool
        self.pool = ConnectionPool(url, min_size=1, max_size=2, open=True, kwargs={"autocommit": True})
        with self.pool.connection() as c:
            c.execute("CREATE TABLE IF NOT EXISTS atlas_threads (id text PRIMARY KEY, session text NOT NULL, "
                      "used double precision NOT NULL, data jsonb NOT NULL)")
            c.execute("CREATE INDEX IF NOT EXISTS atlas_threads_used ON atlas_threads (used)")

    def save(self, tid: str, t: dict):
        doc = json.dumps(t, default=str)
        with self.pool.connection() as c:
            c.execute("INSERT INTO atlas_threads (id, session, used, data) VALUES (%s, %s, %s, %s::jsonb) "
                      "ON CONFLICT (id) DO UPDATE SET used = EXCLUDED.used, data = EXCLUDED.data",
                      (tid, t["session"], t.get("used", t["created"]), doc))

    def load(self, tid: str):
        with self.pool.connection() as c:
            row = c.execute("SELECT data FROM atlas_threads WHERE id = %s", (tid,)).fetchone()
        if not row:
            return None
        return row[0] if isinstance(row[0], dict) else json.loads(row[0])

    def delete(self, ids):
        if ids:
            with self.pool.connection() as c:
                c.execute("DELETE FROM atlas_threads WHERE id = ANY(%s)", (list(ids),))

    def expired(self, before: float) -> list:
        with self.pool.connection() as c:
            return [r[0] for r in c.execute("DELETE FROM atlas_threads WHERE used < %s RETURNING id", (before,)).fetchall()]


class ThreadStore:
    def __init__(self, max_threads: int = MAX_THREADS, db_url: str | None = None):
        self._t: OrderedDict[str, dict] = OrderedDict()
        self._hits: dict[str, list] = {}
        self._lock = threading.Lock()
        self.max_threads = max_threads
        self.on_expire: list = []          # callbacks(thread_id) for expired or evicted threads
        url = os.environ.get("DATABASE_URL", "") if db_url is None else db_url
        self.db = None
        if url:
            try:
                self.db = _PgThreads(url)
            except Exception as e:         # the site still works, threads are then in memory only
                print(f"[threads] database unavailable, threads kept in memory: {type(e).__name__}", flush=True)
        self._db_swept = 0.0

    @staticmethod
    def new_id() -> str:
        return secrets.token_urlsafe(9)

    def _drop(self, ids):
        """Forget threads everywhere: memory, the database and the callbacks (the host's stored messages)."""
        ids = [i for i in ids if i]
        for k in ids:
            self._t.pop(k, None)
        if not ids:
            return
        if self.db:
            try:
                self.db.delete(ids)
            except Exception as e:
                print(f"[threads] delete failed: {type(e).__name__}", flush=True)
        for k in ids:
            for cb in self.on_expire:
                cb(k)

    def _sweep(self, now):
        gone = [k for k, t in self._t.items() if now - t.get("used", t["created"]) > THREAD_TTL_S]
        self._drop(gone)
        if self.db and now - self._db_swept > DB_SWEEP_S:
            self._db_swept = now
            try:
                for k in self.db.expired(now - THREAD_TTL_S):
                    for cb in self.on_expire:
                        cb(k)
            except Exception as e:
                print(f"[threads] sweep failed: {type(e).__name__}", flush=True)

    def _save(self, tid: str, t: dict):
        if self.db:
            try:
                self.db.save(tid, t)
            except Exception as e:         # the turn is still answered; only the copy for a redeploy is missing
                print(f"[threads] save failed: {type(e).__name__}", flush=True)

    def get(self, thread_id: str | None, session: str) -> dict | None:
        with self._lock:
            now = time.time()
            self._sweep(now)
            t = self._t.get(thread_id or "")
            if t is None and self.db and thread_id:      # after a redeploy: the thread is read back from the database
                try:
                    t = self.db.load(thread_id)
                except Exception as e:
                    print(f"[threads] load failed: {type(e).__name__}", flush=True)
                    t = None
                if t is not None and now - t.get("used", t["created"]) > THREAD_TTL_S:
                    self._drop([thread_id])
                    t = None
                if t is not None:
                    t["id"] = thread_id
                    self._t[thread_id] = t
                    self._evict()
            if t is None or not secrets.compare_digest(t["session"], session):
                return None
            t["used"] = now
            self._t.move_to_end(thread_id)
            return t

    def _evict(self):
        drop = []
        while len(self._t) - len(drop) > self.max_threads:
            drop.append(list(self._t)[len(drop)])
        self._drop(drop)

    def create(self, session: str) -> tuple[str, dict]:
        tid = self.new_id()
        now = time.time()
        t = {"id": tid, "session": session, "created": now, "used": now, "turns": []}
        with self._lock:
            self._sweep(now)
            mine = [k for k, x in self._t.items() if x["session"] == session]
            self._drop(mine[:max(0, len(mine) - MAX_THREADS_PER_SESSION + 1)])     # this session's oldest first
            self._t[tid] = t
            self._evict()
        return tid, t

    def allow(self, session: str) -> bool:
        """Simple per-session rate limit on questions (review W6)."""
        return self.allow_detail(session) is None

    def allow_detail(self, session: str):
        """None when the question may go ahead, else 'session' or 'site' (which limit was reached)."""
        now = time.time()
        with self._lock:
            g = self.__dict__.setdefault("_global", [])
            g[:] = [x for x in g if now - x < GLOBAL_WINDOW_S]
            if len(g) >= GLOBAL_MAX:
                return "site"
            hits = [x for x in self._hits.get(session, []) if now - x < RATE_WINDOW_S]
            if len(hits) >= RATE_MAX:
                self._hits[session] = hits
                return "session"
            hits.append(now)
            g.append(now)
            self._hits[session] = hits
            if len(self._hits) > 5000:
                for k in list(self._hits)[:1000]:
                    del self._hits[k]
            return None

    def add_turn(self, t: dict, turn: dict) -> int:
        with self._lock:
            t["turns"].append(turn)
            del t["turns"][:-MAX_TURNS]
            t["used"] = time.time()
            n = len(t["turns"])
        if t.get("id"):
            self._save(t["id"], t)
        return n


__all__ = ["ThreadStore", "next_missing_slot", "rewrite", "needs_rewrite", "clarify_options", "REWRITE_SYSTEM", "CLARIFY_OPTIONS", "parse_slots", "compose", "confirm_offered", "confirm_reply", "CHANGE_FILLS"]
