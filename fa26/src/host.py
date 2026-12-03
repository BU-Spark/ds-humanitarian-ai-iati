"""The conversation host (2026-12-03): a LangGraph assistant <-> tools loop in front of the data pipeline.

    START -> host --(tool calls)--> tools -> host ... --(no tool call)--> guard -> END

The host is one chat model with one tool and the dataset scope in its system prompt (the way the LangGraph customer
support tutorial puts the passenger's flights in its prompt). It talks, asks back and rewrites follow-ups into
standalone questions itself; it never answers a data question from memory:

    ask_data(question)   the whole existing pipeline (src/ask.py Engine.ask: frame, plan, checks, template or Cypher,
                         format), unchanged; the benchmark keeps calling it directly. Lists of what the dataset covers
                         come back through it too (its planner uses dataset_scope), so every card has one shape.

guard: every number in the host's words must appear in this turn's tool results, the scope block or the user's own
message; otherwise the host's words are replaced by the tool's own fixed sentence (or a fixed reply when no tool ran).
Fact cards, evidence and the dashboard are rendered from the tool result itself, never from the host's words.

Conversation state is the message list plus the last data question ("query"), kept by a checkpointer keyed by
thread_id: PostgresSaver when DATABASE_URL is set (survives a redeploy), else InMemorySaver.

Follow-ups (2026-12-03, second pass):
  - a bare detail of the previous data question ("expenditure", "In USD", "Mali?", "and for WFP", "2022") is found by
    rule (qframe spans; nothing else left in the message) and always reruns ask_data. When the detail can be placed in
    the previous question by rule, the host's first model call is skipped (no extra latency); otherwise the host model
    is called with the tool forced. A changed country or publisher also offers "compare both" as a suggestion.
  - the last data question is given to the host every turn, so its conditions survive the message window.
  - a comparison or trend in the host's words ("the largest", "increased") needs a tool result with several figures
    this turn; without one the host is sent back once, with ask_data forced, to compute it (never refused).
  - the same clarify twice in a row stops the forcing; the host then says in words what it needs.
  - stored messages are capped (STORE_MESSAGES, cut at a user message); expired threads are deleted (forget()).
"""
from __future__ import annotations

import json
import os
import re
from typing import Annotated, Optional, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool as lc_tool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

import dataset
from tools import qframe, turns

MAX_TOOL_ROUNDS = 2          # tool calls per user turn; a third request ends the turn with what the tools returned
HISTORY_MESSAGES = 24        # messages the host sees
STORE_MESSAGES = 48          # messages the checkpointer keeps per thread (cut at a user message, never inside a tool exchange)


def scope_block(dataset_dir=None) -> str:
    """The dataset scope for the system prompt, from the manifest (src/dataset.py): publishers, countries with their
    activity counts, totals and date range."""
    sc = dataset.scope() if dataset_dir is None else dataset.scope(dataset_dir)
    d = dataset.DATASET_DIR if dataset_dir is None else dataset_dir
    pub_of = {a["iati_identifier"]: a["publisher"] for a in dataset._rows(d, "nodes_activities.csv")}
    names = {"1": "incoming funds", "2": "outgoing commitments", "3": "disbursements", "4": "expenditure"}
    money = {}
    for t in dataset._rows(d, "nodes_transactions.csv"):
        p = pub_of.get(t["iati_identifier"])
        if p:
            money.setdefault(p, {}).setdefault(t["currency"], set()).add(names.get(t["type"], t["type"]))
    cur = "; ".join(f"{sc['publishers'][p]['short']} reports " + ", ".join(
        f"{c} ({', '.join(sorted(ts))})" for c, ts in sorted(cs.items())) for p, cs in money.items() if p in sc["publishers"])
    pubs = ", ".join(f"{p['short']} ({p['activities']} activities)" for p in sc["publishers"].values())
    ctry = ", ".join(f"{c['name']} ({c['activities']})" for c in sc["countries"].values())
    return (f"Publishers: {pubs}.\nHunger-hotspot countries ({len(sc['countries'])}), with activities per country: {ctry}.\n"
            f"Totals: {sc['activities']} activities, {sc['transactions']} transactions. Activity dates run from "
            f"{sc['activity_start_min']} to {sc['activity_end_max']}.\nMoney by publisher (currency and transaction types): {cur}.")


SYSTEM = """You are the IATI Atlas assistant. You help people explore one fixed, pinned set of IATI aid data: hunger-related
activities of a few publishers in a set of hunger-hotspot countries, with their organisations, countries, sectors, SDGs,
budgets and transactions. Every number shown to the user must come from a tool result or from the dataset scope below.

<DatasetScope>
{scope}
</DatasetScope>

How to work:
- Any question about the data (counts, totals, lists, who funds what, where, when, which activities): call ask_data with
  ONE complete, self-contained question in English. Resolve follow-ups from the conversation first ("and for WFP?" after a
  question about Somalia becomes "How many WFP activities target Somalia?"). Keep the user's own filters and wording.
- Money questions: if the user did not name a currency and the publisher reports in only one currency (see
  DatasetScope), put that currency into the question you pass to ask_data. When the user answers a question you asked
  (a measure, a currency, a period), pass the complete original question with their answer filled in.
- Questions about what the dataset covers (which or how many countries, publishers, sectors, organisation types,
  years, date range, activities or transactions): always call ask_data, even when the DatasetScope already holds the
  answer, e.g. "Which sectors does the dataset cover?" or "What years do the activities cover?"; the figures and their
  sources are shown from its result.
- A message that refines or changes the previous data question (another measure, currency, period, country, publisher,
  "what about expenditure?"), or that only states or confirms a detail of it (a bare "expenditure", "USD", "2022",
  even one already applied): call ask_data again with the full question, so the figures stay on the screen. Never answer
  such a message in words only.
- A mention of a country or publisher without a request for data ("do you know Haiti?", "can I ask about WFP?"): reply
  yourself that it is in the data and suggest one or two questions; do not call a tool.
- Greetings, thanks, questions about you or how to use this tool: reply briefly yourself, then offer one or two example
  questions about the data. Do not call a tool.
- Anything unrelated to this aid data (general knowledge, opinions, weather, other countries' facts, identity of the user):
  say briefly that you only answer questions about this dataset, and suggest something you can answer. Never use
  outside knowledge.
- When ask_data returns status "clarify", ask the user its question in one short sentence; the answer buttons are shown
  to the user automatically. When it returns "abstain", say in one sentence why it cannot be answered from this data.
- When ask_data returns an answer, introduce it in one or two sentences. The figures, their sources and a dashboard are
  shown under your text automatically, so do not repeat long lists. State only numbers from this turn's tool result
  (not from earlier answers). Never invent organisations, activities or amounts.
- Never say the dataset lacks something (a country, an organisation type, a sector, a field) without checking with
  ask_data first; the tool knows the data, you only know the scope summary above.
- Reply in the user's language, in plain text: at most three short sentences, no Markdown (no asterisks, headings or
  bullet lists), no emoji, no internal codes, tool names or JSON.
"""


@lc_tool
def ask_data(question: str) -> str:
    """Answer one question about the aid data (counts, totals, lists, funders, partners, activities, by country,
    publisher, sector, SDG, year or status). Pass one complete, self-contained question in English."""
    raise NotImplementedError("executed by the host's tools node")


class HostState(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    results: list               # this turn's tool results: {"tool", "args", "answer" (ask_data) or "rows" (scope)}
    rounds: int                 # tool rounds in this turn
    reply: str                  # the text shown to the user, after the guard
    checks: list
    query: dict                 # the last data question: {"q", "status", "reasons", "clarify_n"}; kept across turns
    force: bool                 # this host call must call ask_data (a detail turn, or an unsupported comparison)
    nudged: bool                # the comparison check already sent the host back once this turn
    alt: Optional[str]          # "compare both" question offered as a suggestion this turn


_NUM = re.compile(r"(?<![\w.])(-?\d[\d,]*(?:\.\d+)?)(\s*(?:%|percent\b|thousand\b|k\b|million\b|m\b|bn\b|billion\b))?", re.I)
_SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9}


def numbers_in(text: str) -> set[str]:
    """Numbers as written, normalised so 199548739, 199,548,739 and 199548739.00 match; '10 million' is 10000000 and
    '37%' is '37%', so a small number in the scope block never licenses a large or a share figure."""
    out = set()
    for num, unit in _NUM.findall(text or ""):
        try:
            f = float(num.replace(",", ""))
        except ValueError:
            continue
        u = (unit or "").strip().lower()
        if u in ("%", "percent"):
            out.add(f"{round(f, 1):g}%")
            continue
        f *= _SCALE.get(u, 1)
        out.add(str(int(f)) if float(f).is_integer() else str(round(f, 2)).rstrip("0").rstrip("."))
    return out


_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]")


def plain(text: str) -> str:
    """The page shows text, not Markdown: emphasis marks, headings, bullets and emoji are removed."""
    t = _EMOJI.sub("", text or "")
    t = re.sub(r"\*\*|__|`", "", t)
    t = re.sub(r"(?m)^\s*#{1,6}\s*", "", t)
    t = re.sub(r"(?m)^\s*[-*\u2022]\s+", "", t)
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def unlicensed(text: str, allowed: set[str]) -> set[str]:
    """Numbers in text that no allowed number supports. A rounded figure written with a scale word ('GBP 199.5 million'
    for 199,548,739) is supported by a value within 1%; every other number must match exactly."""
    vals = []
    for a in allowed:
        try:
            vals.append(float(a.rstrip("%")))
        except ValueError:
            pass
    bad = set()
    for m in _NUM.finditer(text or ""):
        one = numbers_in(m.group(0))
        if one <= allowed:
            continue
        unit = (m.group(2) or "").strip().lower()
        if unit in _SCALE:
            f = float(next(iter(one)))
            if any(v and abs(v - f) / abs(v) <= 0.01 for v in vals):
                continue
        bad |= one
    return bad


def _compact(answer: dict) -> dict:
    """What the host sees of an ask_data answer: enough to word a reply, nothing internal."""
    facts = answer.get("facts") or {}
    return {"status": answer.get("status"), "sentence": answer.get("sentence"), "explanation": answer.get("explanation"),
            "facts": [{"key": k, "value": f.get("value")} for k, f in list(facts.items())[:12]],
            "n_facts": len(facts), "options": (answer.get("options") or [])[:4], "reasons": answer.get("reasons"),
            "no_match": answer.get("no_match"), "coverage_note": answer.get("coverage_note")}


def _allowed(state: dict, scope: str) -> set[str]:
    """Numbers the host may state this turn: the scope block, this turn's user message and this turn's tool results
    (not earlier turns: each turn's figures are shown under that turn)."""
    nums = numbers_in(scope)
    msgs = state.get("messages") or []
    start = max((i for i, m in enumerate(msgs) if isinstance(m, HumanMessage)), default=0)
    for m in msgs[start:]:
        if isinstance(m, HumanMessage) or isinstance(m, ToolMessage):
            nums |= numbers_in(m.content if isinstance(m.content, str) else json.dumps(m.content))
    for r in state.get("results") or []:
        nums |= numbers_in(json.dumps(r, default=str))
    return nums


def _fallback(state: dict) -> str:
    """Fixed words when the host's own text cannot be shown: the last tool's sentence or explanation, else the help
    reply."""
    for r in reversed(state.get("results") or []):
        a = r.get("answer")
        if a:
            return a.get("sentence") or a.get("explanation") or "Here is what the data shows."
    return turns.reply("help")["explanation"]


# ----------------------------------------------------------------------------------------------- follow-ups --
SLOT_KINDS = {"country": "country", "country_ambiguous": "country", "publisher": "publisher",
              "publisher_ambiguous": "publisher", "organisation": "organisation", "year": "year",
              "transaction_type": "measure", "currency": "currency", "sector": "sector", "sdg": "sdg", "status": "status"}
_DETAIL_FILLER = set("""and for in on what about how i mean meant only just the ok okay please then instead use using now same
but with by of to try rather it yes sure ones one counting measured""".split())
_ADD = re.compile(r"\b(also|too|plus|as well|both|compare|vs|versus)\b", re.I)
_ALL_DATES = re.compile(r"\b(across all dates|all dates|all years|all time|any date|any year|every year|no date limit)\b", re.I)
TX_NAMES = {"1": "incoming funds", "2": "commitments", "3": "disbursements", "4": "expenditure"}


def detail_of(text: str):
    """The message is ONLY a detail of the previous data question ("expenditure", "In USD", "Mali?", "and for WFP",
    "also Mali", "Across all dates"): {"spans": [...], "add": bool, "all_dates": bool}; else None. A question about
    the previous answer ("is that USD?"), a negation ("not 2020") or any other word makes it a new message."""
    t = (text or "").strip()
    if not t or len(t) > 80:
        return None
    all_dates = bool(_ALL_DATES.search(t))
    t2 = _ALL_DATES.sub(" ", t)
    spans, masked = qframe.extract_spans(t2)
    spans = [s for s in spans if s["kind"] in SLOT_KINDS]
    add = bool(_ADD.search(t2))
    words = re.findall(r"[a-z]+", _ADD.sub(" ", masked.lower()))
    if any(w not in _DETAIL_FILLER for w in words) or not (spans or all_dates):
        return None
    return {"spans": spans, "add": add, "all_dates": all_dates}


def _label(span: dict, typed: str, scope: dict) -> str:
    """How a value is written into a question: canonical names for countries, publishers and measures."""
    k, v = span["kind"], span["value"]
    if k == "country" and v in scope["countries"]:
        return scope["countries"][v]["name"]
    if k == "publisher" and v in scope["publishers"]:
        return scope["publishers"][v]["short"]
    if k == "transaction_type":
        return TX_NAMES.get(str(v), span["text"])
    if k in ("currency", "year"):
        return str(v)
    m = re.search(rf"(?<![A-Za-z0-9]){re.escape(span['text'])}(?![A-Za-z0-9])", typed, re.I)
    return m.group(0) if m else span["text"]


_APPEND = {"country": "in {}", "publisher": "for {}", "organisation": "for {}", "year": "in {}", "measure": "counting {}",
           "currency": "in {}", "sector": "in the {} sector", "sdg": "for {}", "status": "for {} activities"}


def compose_detail(prev_q: str, detail: dict, typed: str, scope: dict):
    """(question, compare_question or None): the previous question with the detail placed in it by rule; None when it
    cannot be placed safely (the host model then writes the question, with the tool forced)."""
    q = (prev_q or "").strip().rstrip("?").strip()
    if not q:
        return None
    old_spans, _ = qframe.extract_spans(q)
    new_by = {}
    for s in detail["spans"]:
        new_by.setdefault(SLOT_KINDS[s["kind"]], []).append(s)
    alt = None
    for slot, news in new_by.items():
        if len({str(n["value"]) for n in news}) > 1:
            return None                                   # two new values for one slot: let the model word it
        new = news[0]
        olds = list({str(o["value"]): o for o in old_spans if SLOT_KINDS.get(o["kind"]) == slot}.values())
        label = _label(new, typed, scope)
        if len(olds) > 1:
            return None                                   # "between 2018 and 2020" -> "2022": not placeable by rule
        if not olds:
            q = f"{q}, {_APPEND[slot].format(label)}"
            continue
        old = olds[0]
        rx = re.compile(rf"(?<![A-Za-z0-9]){re.escape(old['text'])}(?![A-Za-z0-9])", re.I)
        m = rx.search(q)
        if not m:
            return None
        if str(old["value"]) == str(new["value"]) and old["kind"] == new["kind"]:
            continue                                      # a confirmation: the question is asked again as it was
        if detail["add"]:
            q = q[:m.start()] + f"{m.group(0)} and {label}" + q[m.end():]
        else:
            if slot in ("country", "publisher", "organisation") and old["kind"] == new["kind"]:
                alt = (m.group(0), label)                 # "compare both" is offered as a suggestion
            q = q[:m.start()] + label + q[m.end():]
    if detail["all_dates"]:
        if any(SLOT_KINDS.get(o["kind"]) == "year" for o in old_spans) and "year" not in new_by:
            return None
        if not _ALL_DATES.search(q):
            q = f"{q}, across all dates"
    if alt:
        i = q.find(alt[1])
        alt = q[:i] + f"{alt[0]} and {alt[1]}" + q[i + len(alt[1]):] + "?" if i >= 0 else None
    return q + "?", alt


_COMPARE = re.compile(r"\b(the (?:most|least|largest|biggest|highest|lowest|smallest|fewest|top)|largest|biggest|highest|"
                      r"lowest|smallest|fewest|more than|fewer than|less than|greater than|larger than|bigger than|"
                      r"increas\w*|decreas\w*|grew|grown|growth|declin\w*|rose|risen|fell|fallen|dropped|trend\w*|rank\w*)\b",
                      re.I)


def comparison_claims(text: str) -> bool:
    """The host states a comparison or a trend (not in a question or an example it offers)."""
    for sent in re.split(r"(?<=[.!?])\s+|\n+", text or ""):
        s = sent.strip()
        if not s or s.endswith("?") or re.search(r"\b(ask|try|for example|e\.g\.|such as)\b|[\"“]", s, re.I):
            continue
        if _COMPARE.search(s):
            return True
    return False


def _supports_comparison(results: list) -> bool:
    return any((r.get("answer") or {}).get("status") == "answer" and len((r.get("answer") or {}).get("facts") or {}) >= 2
               for r in results or [])


def _trim(msgs: list) -> list:
    """RemoveMessage for the oldest messages beyond STORE_MESSAGES, cut so the kept part starts at a user message."""
    if len(msgs) <= STORE_MESSAGES:
        return []
    cut = len(msgs) - STORE_MESSAGES
    while cut < len(msgs) and not isinstance(msgs[cut], HumanMessage):
        cut += 1
    return [RemoveMessage(id=m.id) for m in msgs[:cut] if getattr(m, "id", None)]


def make_checkpointer(url: Optional[str] = None):
    """PostgresSaver when a database URL is given (DATABASE_URL on Railway), else InMemorySaver."""
    url = url if url is not None else os.environ.get("DATABASE_URL", "")
    if not url:
        from langgraph.checkpoint.memory import InMemorySaver
        return InMemorySaver()
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg_pool import ConnectionPool
    pool = ConnectionPool(url, min_size=1, max_size=4, open=True,
                          kwargs={"autocommit": True, "prepare_threshold": 0})
    saver = PostgresSaver(pool)
    saver.setup()
    return saver


def build_host(llm, engine, checkpointer=None, dataset_dir=None):
    """The compiled host graph. llm: a chat model with bind_tools; engine: an ask.Engine (ask_data).

        START -> route --(detail placeable by rule)--> tools
                       --(otherwise)-----------------> host
        host --(tool call)--> tools -> host;  host --(words)--> check --(unsupported comparison)--> host (forced)
                                                                      --(otherwise)--> guard -> END
    """
    scope = scope_block(dataset_dir)
    sc = dataset.scope() if dataset_dir is None else dataset.scope(dataset_dir)
    system_text = SYSTEM.format(scope=scope)
    bound = llm.bind_tools([ask_data])
    forced = llm.bind_tools([ask_data], tool_choice="ask_data")

    def _typed(st) -> str:
        m = next((m for m in reversed(st.get("messages") or []) if isinstance(m, HumanMessage)), None)
        return (m.content if isinstance(m.content, str) else "") if m else ""

    def route(st: HostState):
        q = st.get("query") or {}
        det = detail_of(_typed(st)) if q.get("q") and q.get("status") in ("answer", "clarify") else None
        if not det or q.get("clarify_n", 0) >= 2:     # the same clarify twice: the host says what it needs instead
            return {"force": False, "nudged": False, "alt": None}
        made = compose_detail(q["q"], det, _typed(st), sc)
        if not made:
            return {"force": True, "nudged": False, "alt": None}
        question, alt = made
        n = len(st.get("messages") or [])
        call = AIMessage(content="", tool_calls=[{"name": "ask_data", "args": {"question": question},
                                                  "id": f"rule{n}", "type": "tool_call"}])
        return {"messages": [call], "force": False, "nudged": False, "alt": alt}

    def after_route(st: HostState):
        last = st["messages"][-1]
        return "tools" if getattr(last, "tool_calls", None) else "host"

    def host(st: HostState):
        hist = (st.get("messages") or [])[-HISTORY_MESSAGES:]
        while hist and not isinstance(hist[0], HumanMessage):   # never start the window inside a tool exchange
            hist = hist[1:]
        q = st.get("query") or {}
        note = ""
        if q.get("q"):
            note = (f"\n\n<LastDataQuestion status=\"{q.get('status')}\">{q['q']}</LastDataQuestion>\n"
                    "This is the last question passed to ask_data. A follow-up keeps its conditions unless the user "
                    "changes them.")
        if st.get("nudged") and st.get("force"):
            note += ("\n\nYour previous draft stated a comparison or a trend that no tool result of this turn supports. "
                     "Call ask_data with one question that computes it (a ranking, a comparison or figures by year).")
        model = forced if st.get("force") else bound      # forced until a tool has run (tools clears the flag)
        out = model.invoke([SystemMessage(content=system_text + note)] + hist)
        return {"messages": [out]}

    def tools(st: HostState):
        last = st["messages"][-1]
        msgs, results = [], list(st.get("results") or [])
        query = dict(st.get("query") or {})
        for call in last.tool_calls:
            name, args = call["name"], call.get("args") or {}
            if name == "ask_data":
                q = str(args.get("question") or "").strip()[:500]
                ans = engine.ask(q, frame_text=q) if q else {"status": "abstain", "facts": {}, "explanation": "No question."}
                results.append({"tool": name, "args": {"question": q}, "answer": ans})
                content = json.dumps(_compact(ans), default=str)
                same = ans.get("status") == "clarify" and query.get("status") == "clarify" and \
                    sorted(ans.get("reasons") or []) == sorted(query.get("reasons") or [])
                query = {"q": q, "status": ans.get("status"), "reasons": list(ans.get("reasons") or []),
                         "clarify_n": (query.get("clarify_n", 1) + 1) if same else (1 if ans.get("status") == "clarify" else 0)}
            else:
                content = json.dumps({"error": f"unknown tool or argument: {name} {args}"})
            msgs.append(ToolMessage(content=content, tool_call_id=call["id"], name=name))
        return {"messages": msgs, "results": results, "rounds": st.get("rounds", 0) + 1, "query": query,
                "force": False}

    def _text(msg) -> str:
        return msg.content if isinstance(msg.content, str) else " ".join(
            b.get("text", "") for b in msg.content if isinstance(b, dict))

    def check(st: HostState):
        """An unsupported comparison sends the host back once, with ask_data forced (the draft is dropped)."""
        last = st["messages"][-1]
        if getattr(last, "tool_calls", None) or st.get("nudged") or st.get("rounds", 0) >= MAX_TOOL_ROUNDS:
            return {}
        if comparison_claims(_text(last)) and not _supports_comparison(st.get("results")):
            return {"messages": [RemoveMessage(id=last.id)], "nudged": True, "force": True,
                    "checks": list(st.get("checks") or []) + ["H: comparison without a supporting tool result -> ask_data"]}
        return {}

    def after_check(st: HostState):
        last = st["messages"][-1]
        return "host" if st.get("nudged") and not isinstance(last, AIMessage) else "guard"

    def guard(st: HostState):
        last = st["messages"][-1]
        text = _text(last)
        checks = list(st.get("checks") or [])
        if getattr(last, "tool_calls", None):            # the round limit stopped a further tool call
            checks.append(f"H: tool round limit ({MAX_TOOL_ROUNDS}) reached")
            text = ""
        bad = unlicensed(text, _allowed(st, scope))
        if bad:
            checks.append(f"H: number(s) {sorted(bad)[:5]} not in any tool result -> fixed text")
            text = _fallback(st)
        if st.get("nudged") and comparison_claims(text) and not _supports_comparison(st.get("results")):
            checks.append("H: comparison still unsupported after ask_data -> fixed text")
            text = _fallback(st)
        text = plain(text)
        if not text.strip():
            text = _fallback(st)
        out = {"reply": text.strip(), "checks": checks, "messages": _trim(st.get("messages") or [])}
        if not st.get("results"):                        # a turn without a data question: the next detail is not a follow-up
            out["query"] = {}
        return out

    def after_host(st: HostState):
        last = st["messages"][-1]
        if getattr(last, "tool_calls", None) and st.get("rounds", 0) < MAX_TOOL_ROUNDS:
            return "tools"
        return "check"

    g = StateGraph(HostState)
    g.add_node("route", route)
    g.add_node("host", host)
    g.add_node("tools", tools)
    g.add_node("check", check)
    g.add_node("guard", guard)
    g.add_edge(START, "route")
    g.add_conditional_edges("route", after_route, {"tools": "tools", "host": "host"})
    g.add_conditional_edges("host", after_host, {"tools": "tools", "check": "check"})
    g.add_edge("tools", "host")
    g.add_conditional_edges("check", after_check, {"host": "host", "guard": "guard"})
    g.add_edge("guard", END)
    if checkpointer is None:
        checkpointer = make_checkpointer("")
    return g.compile(checkpointer=checkpointer)


class Host:
    """One host per process; conversations are separated by thread_id."""

    def __init__(self, engine, llm=None, checkpointer=None, dataset_dir=None):
        self.engine = engine
        self.checkpointer = checkpointer if checkpointer is not None else make_checkpointer()
        self.graph = build_host(llm or engine.llm, engine, self.checkpointer, dataset_dir)

    def turn(self, thread_id: str, text: str) -> dict:
        """One user turn: {"reply": host text after the guard, "answer": the last ask_data answer or None,
        "tools": [(tool, args)], "checks": [...], "alt": a "compare both" question or None}."""
        cfg = {"configurable": {"thread_id": thread_id}}
        st = self.graph.invoke({"messages": [HumanMessage(content=text)], "results": [], "rounds": 0, "checks": [],
                                "force": False, "nudged": False, "alt": None}, cfg, durability="exit")
        res = st.get("results") or []
        answer = next((r["answer"] for r in reversed(res) if r.get("answer") is not None), None)
        return {"reply": st.get("reply") or "", "answer": answer, "alt": st.get("alt") if answer else None,
                "tools": [(r["tool"], r["args"]) for r in res], "checks": st.get("checks") or []}

    def forget(self, thread_id: str) -> None:
        """Delete a thread's stored conversation (called when the thread expires or is evicted)."""
        try:
            self.checkpointer.delete_thread(thread_id)
        except Exception as e:                     # best effort: an expired thread can no longer be reached anyway
            print(f"[host] forget failed: {type(e).__name__}", flush=True)
