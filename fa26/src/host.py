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

Conversation state is the message list, kept by a checkpointer keyed by thread_id (InMemorySaver by default).
"""
from __future__ import annotations

import json
import re
from typing import Annotated, Optional, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool as lc_tool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

import dataset
from tools import turns

MAX_TOOL_ROUNDS = 2          # tool calls per user turn; a third request ends the turn with what the tools returned
HISTORY_MESSAGES = 24        # messages the host sees (the checkpointer keeps all of them)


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


def build_host(llm, engine, checkpointer=None, dataset_dir=None):
    """The compiled host graph. llm: a chat model with bind_tools; engine: an ask.Engine (ask_data)."""
    scope = scope_block(dataset_dir)
    system = SystemMessage(content=SYSTEM.format(scope=scope))
    bound = llm.bind_tools([ask_data])

    def host(st: HostState):
        hist = (st.get("messages") or [])[-HISTORY_MESSAGES:]
        while hist and isinstance(hist[0], ToolMessage):      # never start the window inside a tool exchange
            hist = hist[1:]
        out = bound.invoke([system] + hist)
        return {"messages": [out]}

    def tools(st: HostState):
        last = st["messages"][-1]
        msgs, results = [], list(st.get("results") or [])
        for call in last.tool_calls:
            name, args = call["name"], call.get("args") or {}
            if name == "ask_data":
                q = str(args.get("question") or "").strip()[:500]
                ans = engine.ask(q, frame_text=q) if q else {"status": "abstain", "facts": {}, "explanation": "No question."}
                results.append({"tool": name, "args": {"question": q}, "answer": ans})
                content = json.dumps(_compact(ans), default=str)
            else:
                content = json.dumps({"error": f"unknown tool or argument: {name} {args}"})
            msgs.append(ToolMessage(content=content, tool_call_id=call["id"], name=name))
        return {"messages": msgs, "results": results, "rounds": st.get("rounds", 0) + 1}

    def guard(st: HostState):
        last = st["messages"][-1]
        text = last.content if isinstance(last.content, str) else " ".join(
            b.get("text", "") for b in last.content if isinstance(b, dict))
        checks = list(st.get("checks") or [])
        if getattr(last, "tool_calls", None):            # the round limit stopped a further tool call
            checks.append(f"H: tool round limit ({MAX_TOOL_ROUNDS}) reached")
            text = ""
        bad = unlicensed(text, _allowed(st, scope))
        if bad:
            checks.append(f"H: number(s) {sorted(bad)[:5]} not in any tool result -> fixed text")
            text = _fallback(st)
        text = plain(text)
        if not text.strip():
            text = _fallback(st)
        return {"reply": text.strip(), "checks": checks}

    def after_host(st: HostState):
        last = st["messages"][-1]
        if getattr(last, "tool_calls", None) and st.get("rounds", 0) < MAX_TOOL_ROUNDS:
            return "tools"
        return "guard"

    g = StateGraph(HostState)
    g.add_node("host", host)
    g.add_node("tools", tools)
    g.add_node("guard", guard)
    g.add_edge(START, "host")
    g.add_conditional_edges("host", after_host, {"tools": "tools", "guard": "guard"})
    g.add_edge("tools", "host")
    g.add_edge("guard", END)
    if checkpointer is None:
        from langgraph.checkpoint.memory import InMemorySaver
        checkpointer = InMemorySaver()
    return g.compile(checkpointer=checkpointer)


class Host:
    """One host per process; conversations are separated by thread_id."""

    def __init__(self, engine, llm=None, checkpointer=None, dataset_dir=None):
        self.engine = engine
        self.graph = build_host(llm or engine.llm, engine, checkpointer, dataset_dir)

    def turn(self, thread_id: str, text: str) -> dict:
        """One user turn: {"reply": host text after the guard, "answer": the last ask_data answer or None,
        "tools": [(tool, args)], "checks": [...]}."""
        cfg = {"configurable": {"thread_id": thread_id}}
        st = self.graph.invoke({"messages": [HumanMessage(content=text)], "results": [], "rounds": 0, "checks": []}, cfg)
        res = st.get("results") or []
        answer = next((r["answer"] for r in reversed(res) if r.get("answer") is not None), None)
        return {"reply": st.get("reply") or "", "answer": answer,
                "tools": [(r["tool"], r["args"]) for r in res], "checks": st.get("checks") or []}
