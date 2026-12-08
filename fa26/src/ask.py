"""Question-answering engine for the IATI graph: the notebook 06 hybrid router as an importable module.

    from ask import Engine
    eng = Engine()                                  # .env: Neo4j + one model (default anthropic/claude-sonnet-4-6)
    out = eng.ask("How many WFP activities target Yemen?")
    out["status"], out["facts"], out["tool"], out["args"], out["latency_ms"]
    eng.evidence_rows(out)                           # the cited snapshot rows, for display

Pipeline: plan (LLM) -> template | retrieval tool (adapter) | free Cypher -> output-contract validation -> format.
A failed check sends the error back to the planner (up to 2 retries), so one question can take up to 3 LLM calls.
Clarify / abstain reasons use the benchmark's global reason vocabulary (6 v1 codes + 11 v2 codes).

Relation to notebook 06: same templates, adapter, contract checks and graph shape, but the system prompt is
built here (build_system) and differs from notebook 06 cell 13. The benchmark scores reported for notebook 06
therefore do not automatically describe this engine; it has not been scored on the benchmark itself.
Files read: fa26/benchmark/snapshot (rows shown by evidence_rows; activity ids via tools.adapter) and, via tools.contract,
the pinned dataset's manifest.json (valid evidence ids; src/dataset.py), and fa26/.env (connection and API keys). No questions or answer keys are read.
"""
from __future__ import annotations

import copy
import csv
import json
import os
import re
import secrets
import threading
import time
from decimal import Decimal
from pathlib import Path
from typing import Optional, TypedDict

from dotenv import load_dotenv

FA26 = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
for p in (FA26, FA26 / "src", FA26 / "benchmark"):  # FA26: `from kb import tool`
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from config import SNAPSHOT_DIR                                                        # noqa: E402
from text2cypher_eval import guard_query                                               # noqa: E402
from tools.adapter import run_any, catalog_all, ToolClarification, ToolCoverage, is_coverage_error  # noqa: E402
from tools import spans, qframe, turns, say                                            # noqa: E402
from tools.contract import (evidence_error, clean_evidence, normalise_facts, single_v2_reason,  # noqa: E402
                            invalid_reasons, V1_REASONS, V2_REASON_GUIDE, GATE_REASONS)

REASON_CODES = V1_REASONS + ["funding_scope", "organisation_scope", "country_scope", "outcomes_unavailable",
                             "misuse_unavailable", "balances_unavailable", "identity_unavailable",
                             "forecast_unavailable", "coverage_unavailable", "exchange_rates_unavailable",
                             "personal_details_unavailable"]
# reasons an engine OUTPUT may carry: the planner's vocabulary plus the codes only deterministic gates emit
# (topic_scope from the question-frame gate, tools/qframe.py). The planner prompt keeps REASON_CODES only.
OUTPUT_REASON_CODES = REASON_CODES + GATE_REASONS
DEFAULT_MODEL = "anthropic/claude-sonnet-4-6"

SCHEMA_SHORT = '''Graph (loaded by fa26/retrieval/load_neo4j.py): (:Organisation {ref,name,publisher,source_id})-[:REPORTS]->(:Activity) and
(:Organisation)-[:PARTICIPATES_IN {role '1' funding|'2' accountable|'3' extending|'4' implementing, role_name, source_ids}]->(:Activity);
(:Activity {iati_identifier,publisher,title,status '2' implementation|'3' finalisation(completed),status_name,humanitarian '1'|'0'|null,default_currency,match_basis,
 start_actual,start_planned,end_actual,end_planned (Date or null), start_date,end_date (Date: actual else planned), last_updated (DateTime), hotspot_countries (list), source_id});
Activity-[:TARGETS {is_hotspot boolean, source_ids}]->(:Country {code,name}); Activity-[:CLASSIFIED_AS {source_ids}]->(:Sector {sector_key}); Activity-[:LOCATED_AT {source_ids}]->(:Location {location_id,name});
Activity-[:CONTRIBUTES_TO {source_ids}]->(:SDG {sdg_key}); Activity-[:HAS_TRANSACTION {source_ids}]->(:Transaction {tx_id,type '1'..'4',type_name,date (Date or null),value (float, signed),currency,source_id});
(:Organisation)-[:PROVIDES {source_ids}]->(:Transaction)-[:RECEIVED_BY {source_ids}]->(:Organisation); Activity-[:HAS_BUDGET {source_ids}]->(:Budget {type,status,value (float),currency,period_start,period_end,source_id}).
Publisher slugs: oxfamgb, oxfamus, wfp. Transaction type codes: 1 incoming funds, 2 outgoing commitment, 3 disbursement, 4 expenditure. Empty values are null (never ''); compare dates with date('YYYY-MM-DD'); t.date.year gives the year.
EVIDENCE in free_cypher: nodes have source_id, relationships have source_ids (a list); return collect(DISTINCT a.source_id) + reduce(acc=[], l IN collect(DISTINCT r.source_ids) | acc + coalesce(l, [])) AS evidence. Never cite iati_identifier, ref or location_id.
Negative transactions are their own category: 'amount' sums value > 0, 'adjustments' sums value < 0, 'net' sums both (use the measure parameter of money tools).'''


def build_system(reason_codes=REASON_CODES) -> str:
    return '''You route questions about one fixed snapshot of IATI humanitarian aid data to deterministic query tools.
Reply with ONE JSON object only:
{"status": "answer" | "abstain" | "clarify",
 "intent": "data" | "scope" | "greeting" | "help" | "off_topic",
 "reasons": [],                       // abstain/clarify only, from ''' + json.dumps(reason_codes) + '''
 "explanation": "one sentence",
 "tool": "<tool name>" | "free_cypher" | null,
 "args": {...},                       // the tool's parameters, exactly as declared; omit optional ones you do not need
 "cypher": ""}                        // only when tool == "free_cypher": one read-only query returning key, value, evidence

Prefer a tool whenever one matches the question exactly; use free_cypher only when no tool fits.
Questions about what this dataset covers (its countries, publishers, years, total activities or transactions) use dataset_scope.
Greetings and small talk, questions about how to use this assistant, and requests unrelated to aid data: status abstain, tool null, intent greeting, help or off_topic.
For "how many activities ..." with any combination of conditions use count_activities (set only the filters the question states);
for counts of transactions, organisations or locations use count_transactions / count_organisations / count_locations; for earliest/latest dates use date_extreme.
Single-value answers must be keyed exactly: count (a count), total (a monetary amount), date (a date); per-currency amounts use currency codes as keys.
Abstain when the snapshot cannot support the answer (outcomes, forecasts, balances, identities, data outside the snapshot).
Clarify when the organisation or country is ambiguous or a money question does not fix the measure, currency and period. Country names must be converted to ISO-2 codes (Somalia = SO).

TOOLS:
''' + catalog_all() + "\n\n" + SCHEMA_SHORT + "\n\n" + V2_REASON_GUIDE


# ------------------------------------------------------------------------------------------ helpers --
def fmt_value(v, kind="auto"):
    if kind == "integer": return str(int(round(float(v))))
    if kind == "decimal": return str(Decimal(str(v)).quantize(Decimal("0.01")))
    if kind == "date": return str(v)[:10]
    if isinstance(v, float) and not v.is_integer(): return str(Decimal(str(v)).quantize(Decimal("0.01")))
    if isinstance(v, (int, float)): return str(int(v))
    return str(v)


def rows_to_facts(rows, kind="auto"):
    return {str(r["key"]): {"value": fmt_value(r["value"], kind),
                            "evidence": sorted({str(e) for e in (r.get("evidence") or []) if e})} for r in rows}


def _plan_objects(text):
    """Top-level JSON objects in a model reply, in order, that look like a whole plan. Used only
    when the whole reply is not one object, e.g. a plan, a 'Wait, ...' self-correction, then a second plan."""
    dec, out, i = json.JSONDecoder(), [], 0
    while (j := text.find("{", i)) >= 0:
        try:
            obj, end = dec.raw_decode(text, j)
        except ValueError:
            i = j + 1
            continue
        # a whole plan, not a quoted fragment such as {"status": "abstain"} in prose: status, explanation, and a
        # tool or reasons key (the reply format of build_system asks for all of them)
        if isinstance(obj, dict) and {"status", "explanation"} <= obj.keys() and ("tool" in obj or "reasons" in obj):
            out.append(obj)
        i = end
    return out


INTENTS = ("data", "scope", "greeting", "help", "off_topic")


def unevidenced(rows) -> list:
    """Keys of rows that state a value but cite nothing (QF-21): such a fact cannot be checked, so it is not an answer.
    A zero with no evidence is handled by zero_without_evidence (W2)."""
    return [str(r.get("key")) for r in rows or [] if r.get("value") not in (None, "") and not (r.get("evidence") or [])]


def parse_plan(text, reason_codes=REASON_CODES, info=None):
    """The plan in a model reply. First the original rule (the span from the first '{' to the last '}' is one JSON
    object), so a reply holding one object parses exactly as before. Only when that fails: the LAST top-level plan
    object in the reply (the model's own correction); info['plans_in_reply'] records how many there were. The chosen
    plan still goes through every check (G1, Q4, coverage, evidence)."""
    m = re.search(r"\{.*\}", text, re.S)
    try:
        obj = json.loads(m.group(0)) if m else {}
    except ValueError:
        plans = _plan_objects(text)
        if not plans:
            raise
        obj = plans[-1]
        if info is not None:
            info["plans_in_reply"] = len(plans)
    status = obj.get("status", "answer"); status = status if status in ("answer", "abstain", "clarify") else "answer"
    if info is not None and obj.get("intent") in INTENTS:
        info["intent"] = obj["intent"]
    return (status, [r for r in obj.get("reasons", []) if r in reason_codes], obj.get("explanation", ""), obj.get("tool"),
            obj.get("args") or {}, (obj.get("cypher") or "").strip().strip("`").rstrip(";"))


class S(TypedDict, total=False):
    qid: str; question: str; contract: str; value_type: str
    raw: str; status: str; reasons: list; explanation: str; tool: Optional[str]; args: dict; cypher: str
    error: Optional[str]; retries: int; rows: list; facts: dict; model_calls: int; timings: dict
    tokens: dict; cache: dict; plan_out: dict; checks: list; coverage_error: Optional[str]
    frame_text: str; prior_texts: list; frame: dict; options: list; q4_retried: bool; kb_no_match: bool; no_match: bool
    exec_params: Optional[dict]; coverage_note: Optional[str]; list_truncated: bool
    list_total: Optional[int]; db_unavailable: bool; unavailable_kind: str; chat: str; after_clarify: bool
    intent: Optional[str]; chat_detail: Optional[str]


ROUTES = ("auto",)  # routes open to callers; "template_only" and "free_cypher_only" are reserved for the comparison view


def _timed(stage, fn):
    """Wrap a router node so its wall time is added to state['timings'][stage] (milliseconds, summed over retries)."""
    def node(st):
        t = time.perf_counter()
        out = fn(st) or {}
        tm = dict(st.get("timings") or {})
        tm[stage] = round(tm.get(stage, 0.0) + (time.perf_counter() - t) * 1000, 1)
        out["timings"] = tm
        return out
    return node


def g1_span_check(st, out):
    """G1 (tools/spans.py): an entity argument the question does not support, next to an ambiguous mention,
    turns the plan into a clarify before any tool runs. Other unsupported values only add a note."""
    if out.get("status") != "answer" or not out.get("tool") or out.get("error"):
        return out
    res = spans.check(st["question"], out["tool"], out.get("args") or {})
    if res["notes"]:
        out["checks"] = list(dict.fromkeys(list(st.get("checks") or []) + res["notes"]))
    if res["clarify"]:
        out.update(status="clarify", reasons=res["clarify"]["reasons"], explanation=res["clarify"]["explanation"],
                   options=res["clarify"].get("options") or [], error=None)
    return out


# counts and money never come from kb_search (one place; matched on the original question)
COUNT_MONEY = re.compile(r"\b(how\s+many|number\s+of|count\s+of|how\s+much|totals?|sum\s+of|budgets?|spend(?:s|ing)?|spent|"
                         r"amounts?|value\s+of|funding\s+amount|funded\s+amount)\b", re.I)
KB_COUNT_MONEY_ERROR = ("kb_search lists activities by keyword; it cannot answer counts or money. "
                        "Use a count or money tool, or clarify.")


def kb_count_money_check(st, out):
    """Rule 2: a planned kb_search for a count or money question is not run; the error sends it back to the planner."""
    if out.get("status") != "answer" or out.get("tool") != "kb_search" or out.get("error"):
        return out
    m = COUNT_MONEY.search(st["question"])
    if m:
        out["error"] = KB_COUNT_MONEY_ERROR
        out["checks"] = list(out.get("checks") or st.get("checks") or []) + [
            f"kb_search blocked: question asks for a count or amount ({m.group(0)!r})"]
    return out


def frame_gate(st):
    """Q1 + Q3 (tools/qframe.py): frame the user's own text; an aggregate over a topic with no structured field
    is answered with a topic_scope clarify before any planner call. Pass-through decisions go to frame['decisions'],
    decisions that change or annotate the flow go to checks. Fail safe: any exception passes the question on unchanged."""
    try:
        kind = turns.classify(st.get("frame_text") or st["question"])
    except Exception:
        kind = None
    if kind == "thanks" and st.get("after_clarify"):
        kind = None      # "ok" / "sure" right after a clarify confirms it: the planner sees the merged question
    if kind:     # greeting, thanks, goodbye or a question about the assistant: a fixed reply, no planner call
        r = turns.reply(kind)
        return {"frame": None, "status": "abstain", "reasons": [], "explanation": r["explanation"], "chat": kind,
                "options": r["options"], "tool": None, "args": {}, "error": None, "rows": [],
                "checks": list(st.get("checks") or []) + [f"T: non-data turn ({kind}) -> fixed reply"]}
    try:
        fr = qframe.frame(st.get("frame_text") or st["question"], st.get("prior_texts"))
        cl, note = qframe.gate(fr)
    except Exception as e:
        return {"frame": None, "checks": list(st.get("checks") or []) + [f"Q1/Q3 skipped (fail safe): {type(e).__name__}: {str(e)[:120]}"]}
    fr["decisions"] = [f"Q1: intent={fr['intent']} topic={fr['topic']!r} spans={len(fr['_spans'])}",
                       note or "Q3: pass (no aggregate over a topic)"]
    out = {"frame": fr}
    if note:
        out["checks"] = list(st.get("checks") or []) + [note]
    text = st.get("frame_text") or st["question"]
    outside = [s for s in fr["_spans"] if s["kind"] == "country_outside" and qframe.located(s["text"], text)]
    if not cl and outside and not any(s["kind"] in ("country", "country_ambiguous") for s in fr["_spans"]):
        # activities placed only in countries outside the dataset: a coverage abstain before any planner call, ahead
        # of any other ambiguity (QF-17)
        name = outside[0]["text"].strip().title()
        cov = coverage_abstain({"checks": out.get("checks") or st.get("checks") or []},
                               f"country {name!r} is not one of the {len(spans.HOTSPOTS)} hotspot countries")
        cov.pop("rows")
        fr["decisions"].append(f"Q3: activities placed in {name!r} only, outside the dataset -> coverage abstain")
        return {**out, **cov, "tool": None, "args": {}}
    if cl:
        out.update(status="clarify", reasons=cl["reasons"], explanation=cl["explanation"], options=cl["options"],
                   tool=None, args={}, error=None, rows=[])
    return out


def q4_check(st, out):
    """Q4 (tools/qframe.py): every structured span of the question bound by the plan; ambiguous organisation or
    country left unbound -> clarify; aggregate by CONTAINS over free text -> topic_scope clarify; list question
    answered by a scalar count -> retry; other unbound spans -> one retry naming them."""
    fr = st.get("frame")
    if not fr or out.get("status") != "answer" or not out.get("tool") or out.get("error"):
        return out
    try:
        res = qframe.check_plan(fr, out["tool"], out.get("args") or {}, out.get("cypher") or "", retried=bool(st.get("q4_retried")))
    except Exception as e:   # fail safe: the plan goes on unchanged
        out["checks"] = list(out.get("checks") or st.get("checks") or []) + [f"Q4 skipped (fail safe): {type(e).__name__}: {str(e)[:120]}"]
        return out
    fr = dict(fr, decisions=list(fr.get("decisions") or []) + (res["notes"] or [f"Q4: pass ({len(fr['_spans'])} spans bound)"]))
    out["frame"] = fr
    if res["notes"]:
        out["checks"] = list(dict.fromkeys(list(out.get("checks") or st.get("checks") or []) + res["notes"]))
    if res["action"] == "retry":
        out["error"] = res["error"]
        if "unbound" in res["notes"][-1]:
            out["q4_retried"] = True
    elif res["action"] in ("clarify", "topic_clarify"):
        out.update(status="clarify", reasons=res["clarify"]["reasons"], explanation=res["clarify"]["explanation"],
                   options=res["clarify"].get("options") or [], error=None)
    elif res["action"] == "coverage":
        cov = coverage_abstain(st, res["error"])
        cov.pop("rows")
        out.update(cov, checks=list(out.get("checks") or []) + cov["checks"][-1:])
    return out


def kb_no_match_text(st, args):
    fr = st.get("frame") or {}
    c = (args or {}).get("country")
    where = f" in {spans.HOTSPOTS.get(str(c).upper(), {}).get('name', c)}" if c else ""
    return (f"No activities matching '{fr.get('topic') or (args or {}).get('query')}' were found{where}. Keyword search "
            f"covers activity titles, descriptions, organisation and sector names and may miss records in other languages (many WFP records are "
            f"in French), so this does not show that no such activities exist.")


_COVERAGE_PLAIN = [
    (re.compile(r"unknown hotspot country (['\"])(.+?)\1"), "{} is not one of the hotspot countries in this dataset."),
    (re.compile(r"(['\"])(.+?)\1 is not one of the \d+ hotspot countries"), "{} is not one of the hotspot countries in this dataset."),
    (re.compile(r"(['\"])(.+?)\1 is a known organisation but it does not appear"), "{} does not appear in this snapshot."),
    (re.compile(r"resolved to ()(.+?) \([^)]*\), which is not one of\s+the three publishers"),
     "{} is not one of the three publishers in this snapshot."),
    (re.compile(r"publisher(?:_[ab])?=(['\"])(.*?)\1 not in"), "{} is not one of the three publishers in this snapshot."),
]


def _scope_phrase() -> str:
    """'Oxfam GB, WFP and Oxfam America in 13 hunger-hotspot countries', from the dataset manifest (DATA-6)."""
    try:
        import dataset
        return f"{dataset.publishers_phrase()} in {dataset.countries_phrase()}"
    except Exception:
        return "Oxfam GB, Oxfam America and WFP in the hunger-hotspot countries"


def coverage_abstain(st, raw):
    """User-facing abstain for an out-of-coverage tool error: a plain sentence (no parameter names, codes or enum
    lists) plus what the snapshot holds. The raw tool error goes to checks for debugging."""
    first = next((t.format(m.group(2)) for rx, t in _COVERAGE_PLAIN for m in [rx.search(raw)] if m),
                 "This request falls outside what the snapshot covers.")
    return {"rows": [], "facts": {}, "status": "abstain", "reasons": ["coverage_unavailable"], "error": None,
            "explanation": first + f" The dataset holds only hunger-related activities of {_scope_phrase()}.",
            "checks": list(st.get("checks") or []) + [f"coverage: {raw[:300]}"]}


def db_down(st, e):
    """Execution stopped by a database outage: no facts, no retry, a plain explanation (the raw error goes to checks)."""
    return {"rows": [], "facts": {}, "error": f"DatabaseUnavailable: {type(e).__name__}", "db_unavailable": True,
            "explanation": DB_CONFIG_TEXT if is_db_config_error(e) else DB_UNAVAILABLE_TEXT,
            "checks": list(st.get("checks") or []) + [f"database unavailable: {type(e).__name__}: {str(e)[:200]}"]}


# ------------------------------------------------------------------------------ deterministic plan rules --
CANONICAL_NOTE = "plan: shared_partners rewritten to rt_shared_partners (one definition of shared partners: SAME_AS-merged refs, participants, funders and recipients, the publishers themselves excluded)"


def canonical_plan(p: dict) -> tuple[dict, list]:
    """Two tools answer 'shared partners' with different definitions (template: raw refs, participation only, the
    publishers themselves included; rt_shared_partners: refs merged, funders and recipients too, self excluded). The
    answer must not depend on which one the planner picks (QF-18): the template is rewritten to the retrieval tool.
    The planner prompt is unchanged."""
    if p.get("status") == "answer" and p.get("tool") == "shared_partners":
        a = dict(p.get("args") or {})
        pubs = [x for x in (a.get("publisher_a"), a.get("publisher_b")) if x]
        return {**p, "tool": "rt_shared_partners", "args": {"publishers": pubs}}, [CANONICAL_NOTE]
    return p, []


DETERMINISTIC_EMPTY_OK = True     # a template / rt_* / kb_search returning no rows is a result, not a failure (QF-19)
FAILED_TEXT = ("I could not build a query for this question that passed the checks, so no number is shown. "
               "Asking it in a simpler or more specific form may help.")


def no_match_text(tool, args) -> str:
    line = qframe.render_plan(tool, args)
    what = (line[0].lower() + line[1:]) if line else "this question"
    return f"Nothing in the data matches {what}. The query ran and found no rows."


def zero_without_evidence(rows) -> bool:
    """Every value is a number equal to 0 and no row cites anything: such a zero cannot be told apart from a filter
    that matched nothing (W2). A true zero cites the tables searched ('manifest:<table>.csv')."""
    def zero(v):
        try:
            return float(v) == 0
        except (TypeError, ValueError):
            return False
    return bool(rows) and all(zero(r.get("value")) and not (r.get("evidence") or []) for r in rows)


def build_router(llm, run_cypher, system=None, reason_codes=REASON_CODES, max_retries=2, cache=None, prompt_cache=False):
    """LangGraph: plan -> template | free -> format, with retry on a failed check (same graph shape as notebook 06).

    cache (ablation experiment 1, off by default): {"plan": {}, "result": {}}. A plan is stored only after it ran
    without error, keyed by the exact (question, contract, value_type); a result is stored per (tool, args) or Cypher
    text. A hit skips the model call or the database call; retries never read the plan cache."""
    from langgraph.graph import StateGraph, END
    from langchain_core.messages import SystemMessage, HumanMessage
    system = system or build_system(reason_codes)
    # speed experiment P: the provider keeps the (unchanged) system prompt cached between calls. Same text, sent as one
    # content block marked cache_control; only Anthropic models take the mark.
    sys_msg = (SystemMessage(content=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}])
               if prompt_cache else SystemMessage(content=system))

    def plan_key(st): return (st["question"].strip(), st.get("contract", ""), st.get("value_type", "auto"))

    def plan(st):
        hits = dict(st.get("cache") or {})
        if cache is not None and not st.get("error") and plan_key(st) in cache["plan"]:
            p = cache["plan"][plan_key(st)]
            hits["plan"] = True
            cp, notes = canonical_plan(copy.deepcopy(p))
            res = q4_check(st, kb_count_money_check(st, g1_span_check(st, {**cp, "error": None, "rows": [], "plan_out": p, "cache": hits})))
            if notes:
                res["checks"] = list(res.get("checks") or st.get("checks") or []) + notes
            return res
        human = f"Question {st['qid']}: {st['question']}\nContract: {st.get('contract', '')}\nValue type: {st.get('value_type', 'auto')}"
        if st.get("error"):
            if str(st["error"]).startswith("unparseable JSON"):
                human += (f"\n\nYour previous reply could not be parsed: {st['error']}. It began:\n{(st.get('raw') or '')[:600]}\n"
                          "Decide first, then return exactly one JSON object and nothing else (no text before or after it).")
            else:
                human += f"\n\nYour previous attempt failed: {st['error']}\nPrevious choice: tool={st.get('tool')} args={json.dumps(st.get('args'))}\nReturn a corrected JSON object."
        out = llm.invoke([sys_msg, HumanMessage(content=human)])
        um = getattr(out, "usage_metadata", None) or {}
        tok = dict(st.get("tokens") or {"in": 0, "out": 0})
        tok["in"] += int(um.get("input_tokens") or 0); tok["out"] += int(um.get("output_tokens") or 0)
        det = um.get("input_token_details") or {}
        for k, src in (("cache_read", "cache_read"), ("cache_write", "cache_creation")):   # only when the provider reports it
            if det.get(src):
                tok[k] = tok.get(k, 0) + int(det[src])
        text = out.content if isinstance(out.content, str) else "\n".join(b.get("text", "") for b in out.content if isinstance(b, dict))
        try:
            info = {}
            status, reasons, expl, tool, args, cypher = parse_plan(text, reason_codes, info)
            if not st["qid"].startswith("Q"): reasons = single_v2_reason(reasons, status)
            err = None if status != "answer" or tool else "no tool chosen"
            p = {"raw": text, "status": status, "reasons": reasons, "explanation": expl, "tool": tool, "args": args, "cypher": cypher,
                 "intent": info.get("intent")}
            cp, notes = canonical_plan(copy.deepcopy(p))
            res = q4_check(st, kb_count_money_check(st, g1_span_check(st, {**cp, "args": copy.deepcopy(cp["args"]), "error": err, "rows": [],
                                      "model_calls": st.get("model_calls", 0) + 1, "tokens": tok, "plan_out": copy.deepcopy(p)})))
            if notes:
                res["checks"] = list(res.get("checks") or st.get("checks") or []) + notes
            if info.get("plans_in_reply"):
                res["checks"] = list(res.get("checks") or st.get("checks") or []) + [
                    f"plan: parsed from a reply with extra text ({info['plans_in_reply']} plan object(s) found); the last one was used"]
            return res
        except Exception as e:
            return {"raw": text, "status": "answer", "tool": None, "error": f"unparseable JSON: {type(e).__name__}", "rows": [],
                    "model_calls": st.get("model_calls", 0) + 1, "tokens": tok, "plan_out": None}

    def cached_result(key, compute):
        if cache is None: return compute(), False
        if key in cache["result"]: return copy.deepcopy(cache["result"][key]), True
        res = compute(); cache["result"][key] = copy.deepcopy(res); return res, False

    def run_template(st):
        try:
            key = ("tool", st["tool"], json.dumps(st["args"], sort_keys=True, default=str))
            res, hit = cached_result(key, lambda: run_any(run_cypher, st["tool"], st["args"]))
            if hit: st_cache = dict(st.get("cache") or {}); st_cache["result"] = True
            else: st_cache = st.get("cache") or {}
            if st["tool"] == "kb_search" and not res["rows"]:
                # zero keyword hits: an answer with no facts and the language caveat (no retry, no raw error)
                return {"rows": [], "cypher": res["cypher"], "args": res["params"], "cache": st_cache, "error": None,
                        "kb_no_match": True, "explanation": kb_no_match_text(st, res["params"]),
                        "checks": list(st.get("checks") or []) + ["kb_search found 0 rows -> no-match answer (no retry)"]}
            if zero_without_evidence(res["rows"]):
                # a zero that cites nothing cannot be told apart from a filter that matched nothing (W2): not an
                # answer. The planner may pick a tool that cites the tables searched; if not, it ends as checks_failed
                return {"rows": [], "cypher": res["cypher"], "args": res["params"], "cache": st_cache,
                        "error": f"{st['tool']} returned 0 with no evidence (no source row and no searched table cited)"}
            bare = unevidenced(res["rows"])
            if bare:
                return {"rows": [], "cypher": res["cypher"], "args": res["params"], "cache": st_cache,
                        "error": f"{st['tool']} returned facts with no evidence ({', '.join(bare[:3])}); every fact must cite its source rows"}
            if not res["rows"]:
                # a deterministic tool ran and matched nothing: that is the result. No retry (a retry only pushes the
                # planner to another definition) (QF-19); the tool's own coverage note says why when it knows (E9)
                cov = (res.get("coverage") or "").strip() if str(st["tool"]).startswith("rt_") else ""
                return {"rows": [], "cypher": res["cypher"], "args": st.get("args") if str(st["tool"]).startswith("rt_") else res["params"],
                        "cache": st_cache, "error": None, "coverage_note": cov or None,
                        "no_match": True, "explanation": no_match_text(st["tool"], st.get("args")) + (f" Note: {cov}" if cov else ""),
                        "checks": list(st.get("checks") or []) + [f"{st['tool']} returned no rows -> no-match answer (no retry)"]}
            list_total = None
            if st["tool"] == "kb_search" and res["rows"]:
                prm = res["params"]       # how many match in all, with the same query and filters (kb.search.count)
                # activities that mention every part of the query; the tool counted them once (raw.mention_all) and
                # lists them first, so the first min(n, total) rows shown are the counted ones (say.py words the rest)
                raw_total = (res.get("raw") or {}).get("mention_all")
                list_total = raw_total if isinstance(raw_total, int) else qframe.kb_count(
                    prm.get("query"), prm.get("country"), prm.get("publisher"))
            # the plan in the user's terms stays the args (render_plan, sentence); the retrieval tool's internal Cypher
            # parameters (SAME_AS maps, exclusions) go to exec_params and never to the page (review E6)
            shown_args = res["params"] if not str(st["tool"]).startswith("rt_") else {**(st.get("args") or {}), **(
                {"measure": res["measure"]} if res.get("measure") else {})}
            # a retrieval tool's coverage note is computed for this call (e.g. "the reporting publisher is excluded");
            # a template's coverage text is static documentation and stays out of the answer
            cov = (res.get("coverage") or "").strip() if str(st["tool"]).startswith("rt_") else ""
            return {"list_total": list_total, "list_truncated": bool(res.get("truncated")), "rows": res["rows"], "cypher": res["cypher"], "args": shown_args,
                    "exec_params": res["params"] if str(st["tool"]).startswith("rt_") else None, "cache": st_cache,
                    "coverage_note": cov or None, "error": None,
                    "checks": list(st.get("checks") or []) + ([f"tool coverage note: {cov[:300]}"] if cov else [])}
        except ToolClarification as e:
            ids = [str(c.get("id") or c.get("code") or c.get("ref") or "") if isinstance(c, dict) else str(c) for c in e.candidates]
            scope = "country_scope" if ids and all(len(i) == 2 and i.isupper() for i in ids) else "organisation_scope"
            names = [str(c.get("name") or c.get("id") or c) if isinstance(c, dict) else str(c) for c in e.candidates]
            return {"rows": [], "status": "clarify", "reasons": [scope], "error": None,
                    "explanation": str(e).rstrip(".") + ".", "options": names[:5]}
        except ToolCoverage as e:  # short-circuit: abstain now, no retry and no free_cypher fallback
            return {**coverage_abstain(st, str(e)), "coverage_error": str(e)[:300]}
        except Exception as e:
            if is_db_unavailable(e):
                return db_down(st, e)
            if is_coverage_error(e):
                return {**coverage_abstain(st, str(e)), "coverage_error": str(e)[:300]}
            return {"rows": [], "error": f"{type(e).__name__}: {str(e)[:300]}"}

    def run_free(st):
        try:
            guard_query(st["cypher"])
            rows, hit = cached_result(("cypher", st["cypher"]), lambda: run_cypher(st["cypher"]))
            st_cache = dict(st.get("cache") or {}, **({"result": True} if hit else {}))
        except Exception as e:
            if is_db_unavailable(e):
                return db_down(st, e)
            return {"rows": [], "error": f"free_cypher failed {type(e).__name__}: {str(e)[:300]}"}
        for r in rows:
            if set(r) != {"key", "value", "evidence"}:
                return {"rows": [], "error": f"free_cypher must return key, value, evidence; got {sorted(r)}"}
        ev_err = evidence_error(rows)
        if ev_err: return {"rows": [], "error": ev_err}
        bare = unevidenced(rows)
        if bare:
            return {"rows": [], "cache": st_cache,
                    "error": (f"free_cypher returned facts with no evidence ({', '.join(bare[:3])}). Every row must cite the "
                              "source_id of the nodes it reads (for example collect(DISTINCT c.source_id) AS evidence); "
                              "for what the dataset covers use dataset_scope.")}
        if not rows or zero_without_evidence(rows):
            return {"rows": [], "cache": st_cache,
                    "error": ("free_cypher returned no rows or a zero with no evidence. For a true zero return one row "
                              "{key: 'total' or 'count', value: 0, evidence: ['manifest:<table>.csv', ...]} naming every "
                              "table searched; otherwise fix the query.")}
        return {"rows": rows, "cache": st_cache, "error": None}

    def format_(st):
        # only a plan that ended as an answer is reused: a wrong abstain or clarify must not repeat for every visitor
        # (live 2026-12-03: "What sector do you have?" abstained once and was then served from the cache)
        if cache is not None and not st.get("error") and st.get("plan_out") and st.get("status") == "answer":
            cache["plan"][plan_key(st)] = copy.deepcopy(st["plan_out"])
        if st["status"] == "answer" and st.get("error") and st.get("coverage_error"):  # sticky fallback (short-circuit missed)
            out = coverage_abstain(st, st["coverage_error"]); out.pop("rows")
            out["checks"].append(f"F: retries ended on an out-of-coverage error ({st['error'][:200]})")
            return out
        if st["status"] == "answer" and st.get("error") and not st.get("db_unavailable"):
            # checks still failing after every retry: not an answer (ANS-4). The reason is in checks; no facts
            return {"facts": {}, "status": "abstain", "reasons": ["checks_failed"], "explanation": FAILED_TEXT,
                    "checks": list(st.get("checks") or []) + [f"F: retries exhausted ({str(st['error'])[:200]}) -> abstain checks_failed"]}
        if st["status"] != "answer" or st.get("error"): return {"facts": {}}
        if st.get("kb_no_match") or st.get("no_match"): return {"facts": {}}
        rows = st.get("rows") or []
        for r in rows: r["evidence"] = clean_evidence(r.get("evidence"))[0]
        facts = rows_to_facts(rows, st.get("value_type", "auto")) if rows else {}
        return {"facts": normalise_facts(facts, st["question"], legacy=st["qid"].startswith("Q"), tool=st.get("tool"))}

    def reply(st):
        """One place for what a non-answer turn says (QF-21, 2026-12-03). The planner read the intent; the words shown
        are fixed text, never model-written. greeting / help / off_topic: the fixed reply of that kind; if the user
        named a country or publisher of this dataset, the reply says it is in the data and offers questions about it.
        A turn whose words carry another data value (a year, a sector, an amount) keeps the planner's own abstain."""
        if st.get("status") != "abstain" or st.get("chat") or st.get("intent") not in ("greeting", "help", "off_topic"):
            return {}
        if (st.get("frame") or {}).get("intent", "lookup") != "lookup":
            return {}                     # a count, total or list question is never answered with small talk
        spans_ = [s for s in ((st.get("frame") or {}).get("_spans") or [])]
        named = [s for s in spans_ if s.get("kind") in ("country", "publisher")]
        r = turns.mention_reply(named) if named else None
        if r is None and len(named) != len(spans_):
            return {}
        r = r or turns.reply(st["intent"])
        return {"chat": r["chat"], "explanation": r["explanation"], "options": r["options"], "chat_detail": st.get("explanation"),
                "checks": list(st.get("checks") or []) + [f"R: intent {st['intent']} (planner) -> fixed reply ({r['chat']})"]}

    def after_plan(st):
        if st["status"] != "answer": return "reply" if st["status"] == "abstain" else "format"
        if st.get("error"): return "retry" if st.get("retries", 0) < max_retries else "format"
        return "free" if st["tool"] == "free_cypher" else "template"

    def after_exec(st):
        if st.get("db_unavailable"): return "format"          # a database outage is not fixed by another plan
        return ("retry" if st.get("retries", 0) < max_retries else "format") if st.get("error") else "format"

    g = StateGraph(S)
    for n, f in [("plan", _timed("plan_ms", plan)), ("template", _timed("query_ms", run_template)),
                 ("free", _timed("query_ms", run_free)), ("format", _timed("format_ms", format_)),
                 ("retry", lambda st: {"retries": st.get("retries", 0) + 1})]:
        g.add_node(n, f)
    g.add_node("frame", _timed("frame_ms", frame_gate))
    g.set_entry_point("frame")
    g.add_conditional_edges("frame", lambda st: "format" if st.get("status") in ("clarify", "abstain") or st.get("chat") else "plan",
                            {"format": "format", "plan": "plan"})
    g.add_node("reply", reply)
    g.add_edge("reply", "format")
    g.add_conditional_edges("plan", after_plan, {"format": "format", "reply": "reply", "retry": "retry", "free": "free",
                                                 "template": "template"})
    g.add_conditional_edges("template", after_exec, {"retry": "retry", "format": "format"})
    g.add_conditional_edges("free", after_exec, {"retry": "retry", "format": "format"})
    g.add_edge("retry", "plan"); g.add_edge("format", END)
    return g.compile()


# ------------------------------------------------------------------------------------------- engine --
def make_llm(name: str):
    """'anthropic/<model>' or '<provider>/<model>' for an OpenAI-compatible provider configured in .env."""
    provider, _, model = name.partition("/")
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model=model, temperature=0, max_tokens=1200, timeout=120)
    from langchain_openai import ChatOpenAI
    key, url = os.environ.get(f"{provider.upper()}_API_KEY"), os.environ.get(f"{provider.upper()}_BASE_URL")
    if not (key and url):
        raise RuntimeError(f"{provider.upper()}_API_KEY / _BASE_URL not set in .env")
    return ChatOpenAI(model=model, api_key=key, base_url=url, temperature=0, max_tokens=1200, timeout=180)


class DatabaseUnavailable(RuntimeError):
    """The graph database cannot be reached (down, paused, wrong address or credentials). Never retried."""


_DB_ERROR_NAMES = {"ServiceUnavailable", "SessionExpired", "AuthError", "DatabaseUnavailable", "gaierror"}
_RT_DB_NOTE = re.compile(r"query failed: (ServiceUnavailable|SessionExpired|AuthError|DatabaseUnavailable)\b")
DB_CONFIG_TEXT = ("The database rejected the connection settings, so this question cannot be answered. The site's "
                  "database settings need to be checked; trying again will not help until then.")
DB_UNAVAILABLE_TEXT = ("The database behind the graph is not reachable right now, so this question cannot be answered "
                       "at the moment. Please try again in a few minutes. Questions that only need the question check "
                       "or the keyword search still work.")


SERVICE_UNAVAILABLE_TEXT = ("The answer service could not finish this question (the language model or another service did "
                            "not respond). Nothing was answered from it. Please try again in a minute.")


INTERNAL_ERROR_TEXT = ("Something went wrong inside the answer service while handling this question; nothing was "
                       "answered from it. The error has been logged.")


def is_model_service_error(e) -> bool:
    """An error from the language model client (Anthropic / OpenAI-compatible SDK, or the HTTP layer under it)."""
    while e is not None:
        mods = {c.__module__.split(".")[0] for c in type(e).__mro__}
        if mods & {"anthropic", "openai", "httpx", "httpcore"}:
            return True
        e = e.__cause__ or e.__context__
    return False


def is_db_unavailable(e) -> bool:
    """True for a connection-level database failure (any exception in the cause chain), never for a query error."""
    seen = set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        if {c.__name__ for c in type(e).__mro__} & _DB_ERROR_NAMES:
            return True
        if isinstance(e, RuntimeError) and str(e).startswith("Neo4j connection"):   # retrieval/db.py: missing settings
            return True
        if _RT_DB_NOTE.search(str(e)):      # rt_* tools turn a driver error into a note ("query failed: ServiceUnavailable")
            return True
        e = e.__cause__                     # explicit causes only: an unrelated error raised in an except block is not an outage
    return False


def is_db_config_error(e) -> bool:
    """A database outage that is really a settings problem (wrong password): reported as such, not as 'try later'."""
    while e is not None:
        if "AuthError" in {c.__name__ for c in type(e).__mro__} or "query failed: AuthError" in str(e):
            return True
        e = e.__cause__
    return False


def lazy_neo4j(retry_after_s: float = 30.0):
    """(state, run_cypher): the driver is created on the first query, not when the engine starts, so a database that is
    down never stops the engine (the question frame, keyword search, clarify and abstain need no database). After a
    failed connection, queries fail at once with DatabaseUnavailable for retry_after_s, then the next one tries again."""
    import threading
    state = {"driver": None, "run": None, "down_until": 0.0, "lock": threading.Lock()}

    def connect():
        with state["lock"]:          # one connection attempt at a time (the web server shares one Engine across threads)
            if state["run"] is None:
                if time.time() < state["down_until"]:
                    raise DatabaseUnavailable("database unavailable (recent connection failure)")
                try:
                    state["driver"], state["run"] = connect_neo4j()
                except Exception as e:
                    state["down_until"] = time.time() + retry_after_s
                    raise DatabaseUnavailable(f"database unavailable: {type(e).__name__}") from e
        return state["run"]

    def run_cypher(q, params=None):
        guard_query(q)
        return (state["run"] or connect())(q, params)
    state["connect"] = connect
    return state, run_cypher


def connect_neo4j():
    from neo4j import GraphDatabase, Query, READ_ACCESS
    driver = GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USERNAME"], os.environ["NEO4J_PASSWORD"]),
                                  connection_timeout=10)
    driver.verify_connectivity()
    db = os.environ.get("NEO4J_DATABASE") or "neo4j"

    def run_cypher(q, params=None):
        guard_query(q)
        with driver.session(database=db, default_access_mode=READ_ACCESS) as s:
            return [dict(r) for r in s.run(Query(q, timeout=60), **(params or {}))]
    return driver, run_cypher


DATASET_CHECK_TTL_S = 300          # how long a graph check result is trusted (seconds)
CACHE_MAX = 2000                   # entries per cache (plans, results); the oldest is dropped first


class BoundedCache(dict):
    """A dict that keeps at most `maxlen` entries, dropping the oldest insert (the site runs for weeks)."""
    def __init__(self, maxlen: int = CACHE_MAX):
        super().__init__()
        self.maxlen = maxlen
        self._lock = threading.Lock()

    def __setitem__(self, key, value):
        with self._lock:
            if key not in self and len(self) >= self.maxlen:
                del self[next(iter(self))]
            super().__setitem__(key, value)


class Engine:
    """One model, one graph, one router. ask() returns the answer contract plus provenance."""

    def __init__(self, model: str = DEFAULT_MODEL, env_path: Path = FA26 / ".env", run_cypher=None, llm=None,
                 snapshot_dir: Path = SNAPSHOT_DIR, cache: bool = False, eager_db: bool = False,
                 prompt_cache: bool | None = None):
        """eager_db: connect now and raise if the database is down (benchmark runs fail fast instead of recording
        every question as a failed answer); the web server leaves it False so the site works without the database."""
        load_dotenv(env_path, override=False)
        self.model = model
        self.llm = llm or make_llm(model)
        self._db = {"driver": None}
        if run_cypher is None:
            self._db, run_cypher = lazy_neo4j()     # connects on the first graph query (engine starts without the DB)
            if eager_db:
                self._db["connect"]()
        self.run_cypher = run_cypher
        self.cache = {"plan": BoundedCache(), "result": BoundedCache()} if cache else None
        if prompt_cache is None:                  # evaluations too: IATI_PROMPT_CACHE=1 unless set otherwise (2026-12-03)
            prompt_cache = os.environ.get("IATI_PROMPT_CACHE", "1") == "1"
        self.router = build_router(self.llm, run_cypher, cache=self.cache,
                                   prompt_cache=prompt_cache and model.startswith("anthropic/") and llm is None)
        self.snapshot_dir = Path(snapshot_dir)
        self._rows: dict[str, list[dict]] = {}
        self._n = 0
        self._n_lock = threading.Lock()
        self._dataset_check = None
        self._dataset_checked_at = 0.0

    def dataset_check(self, refresh: bool = False) -> dict:
        """Whether the graph holds the pinned dataset (src/dataset.py check_graph). Kept for DATASET_CHECK_TTL_S
        (a reload of the graph is noticed without a restart), 30 s when it could not be checked (ok None)."""
        import time
        age = time.monotonic() - self._dataset_checked_at
        ttl = 30 if self._dataset_check is not None and self._dataset_check.get("ok") is None else DATASET_CHECK_TTL_S
        if refresh or self._dataset_check is None or age > ttl:
            import dataset
            self._dataset_check = dataset.check_graph(self.run_cypher, self.snapshot_dir)
            self._dataset_checked_at = time.monotonic()
        return self._dataset_check

    def ask(self, question: str, qid: str | None = None, route: str = "auto", contract: str = "", value_type: str = "auto",
            frame_text: str | None = None, prior_texts: list | None = None, after_clarify: bool = False) -> dict:
        """route: only "auto" (the planner decides) is open; other values raise ValueError.
        contract / value_type: the public benchmark fields (Q01-Q20 carry them); empty for live questions.
        frame_text / prior_texts (follow-up threads): the user's own latest words and earlier turns. The question
        frame (tools/qframe.py) is built from them, never from a model rewrite; default: the question itself."""
        if route not in ROUTES:
            raise ValueError(f"route {route!r} is not enabled; open routes: {list(ROUTES)}")
        with self._n_lock:                 # concurrent requests never share an answer id (review W14)
            self._n += 1
            n = self._n
        qid = qid or f"ASK{n:04d}-{secrets.token_hex(2)}"
        t0 = time.time()
        try:
            st = self.router.invoke({"qid": qid, "question": question, "contract": contract or "", "value_type": value_type or "auto",
                                     "retries": 0, "model_calls": 0, "tokens": {"in": 0, "out": 0}, "cache": {},
                                     "frame_text": frame_text or question, "prior_texts": list(prior_texts or []),
                                     "after_clarify": bool(after_clarify)})
        except Exception as e:     # outside a checked step: database, model service, or a bug (logged with its traceback)
            kind = "database" if is_db_unavailable(e) else "service" if is_model_service_error(e) else "internal"
            if kind == "internal":
                import traceback
                print(f"[engine] {qid} internal error:\n{traceback.format_exc()}", flush=True)
            st = {"status": "answer", "facts": {}, "reasons": [], "error": f"{type(e).__name__}: {str(e)[:200]}", "retries": 0,
                  "unavailable_kind": kind,
                  "explanation": {"database": DB_CONFIG_TEXT if is_db_config_error(e) else DB_UNAVAILABLE_TEXT,
                                  "service": SERVICE_UNAVAILABLE_TEXT, "internal": INTERNAL_ERROR_TEXT}[kind]}
        total_ms = round((time.time() - t0) * 1000, 1)
        timings = dict(st.get("timings") or {})
        timings["total_ms"] = total_ms
        status = st.get("status", "answer")
        out = {"id": qid, "question": question, "status": status,
               "facts": st.get("facts", {}) if status == "answer" else {},
               "reasons": st.get("reasons", []) if status != "answer" else [],
               "explanation": st.get("explanation"), "tool": st.get("tool"), "args": st.get("args"),
               "plan_raw": st.get("raw"),
               "cypher": st.get("cypher"), "error": st.get("error"), "retries": st.get("retries", 0),
               "model": self.model, "route": route, "latency_ms": total_ms,
               "model_calls": st.get("model_calls", 0), "timings": timings,
               "tokens": st.get("tokens") or {"in": 0, "out": 0},
               "cache": {"plan": bool((st.get("cache") or {}).get("plan")), "result": bool((st.get("cache") or {}).get("result"))},
               "checks": st.get("checks") or [],
               "frame": qframe.public(st["frame"]) if st.get("frame") else None,
               "options": (st.get("options") or []) if status == "clarify" or st.get("chat") else [],
               "chat": st.get("chat"),
               "list_total": st.get("list_total") if status == "answer" else None,
               "no_match": bool(status == "answer" and (st.get("no_match") or st.get("kb_no_match"))),
               "coverage_note": st.get("coverage_note") if status == "answer" else None,
               "list_truncated": bool(status == "answer" and st.get("list_truncated")),
               "exec_params": st.get("exec_params"),         # internal: the retrieval tool's resolved parameters
               "unavailable": "database" if st.get("db_unavailable") else st.get("unavailable_kind"),
               "understood_as": qframe.render_plan(st.get("tool"), st.get("args"))
                                if status == "answer" and st.get("tool") and not st.get("db_unavailable") else None,
               "path": ("free_cypher" if st.get("tool") == "free_cypher" else "tool") if status == "answer" and st.get("tool") else status}
        if st.get("chat_detail"):                  # the planner's own words, shown under Details
            out["detail"] = st["chat_detail"]
        if (status == "abstain" and not out["chat"] and not prior_texts
                and turns.off_topic([question, frame_text or question], out["reasons"],
                                    [out["frame"], qframe.public(qframe.frame(question))])):
            # the planner abstained on words that carry nothing of the data: same friendly reply; its reason and
            # wording stay in the answer (shown under Details), status and reasons are unchanged
            r = turns.reply("off_topic")
            out.update(chat="off_topic", detail=out["explanation"], explanation=r["explanation"], options=r["options"])
        out["sentence"] = (say.sentence(out["tool"], out["args"], out["facts"], out["list_total"], out["list_truncated"])
                           if status == "answer" and out["facts"] and not out["error"] else None)
        out["evidence_count"] = sum(len(f["evidence"]) for f in out["facts"].values())
        bad = invalid_reasons(out["reasons"], OUTPUT_REASON_CODES)
        if bad:
            out["checks"] = list(out["checks"]) + [f"reasons outside the output vocabulary: {bad}"]
        return out

    def evidence_rows(self, answer: dict, limit: int | None = 50) -> list[dict]:
        """Snapshot rows behind the answer: [{id, table, row, **columns}], first `limit` ids (None = all)."""
        ids = sorted({e for f in answer.get("facts", {}).values() for e in f.get("evidence", []) if not e.startswith("manifest:")})
        out = []
        for e in (ids if limit is None else ids[:limit]):
            table, _, n = e.partition(":row:")
            rows = self._table(table)
            i = int(n) - 1
            if 0 <= i < len(rows):
                out.append({"id": e, "table": table, "row": int(n), **rows[i]})
        return out

    def _table(self, name):
        if name not in self._rows:
            csv.field_size_limit(10_000_000)
            with (self.snapshot_dir / name).open(encoding="utf-8", newline="") as fh:
                self._rows[name] = list(csv.DictReader(fh))
        return self._rows[name]

    @property
    def driver(self):
        return self._db.get("driver")

    def close(self):
        if self.driver: self.driver.close()


__all__ = ["Engine", "build_router", "build_system", "make_llm", "connect_neo4j", "lazy_neo4j", "DatabaseUnavailable", "REASON_CODES", "OUTPUT_REASON_CODES",
           "DEFAULT_MODEL", "ROUTES"]
