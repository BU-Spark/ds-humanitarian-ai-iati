"""Output contract for benchmark answers: evidence ids, scalar fact keys, reason codes.

The templates satisfy the contract by construction. Free Text2Cypher answers do not, so the agent's
validate step calls these checks and sends the failure back to the planner for a retry; the format step
applies the same rules once more so a submission can never be rejected by the scorer.

Contract (benchmark v1 and v2, fa26/benchmark/v2/README.md and the exported bundle README):
* evidence id = "<table>.csv:row:<n>" for a table in the pinned manifest (n counts data rows from 1),
  or "manifest:<table>.csv" for a zero-result answer;
* a single count is keyed "count", a single monetary amount "total", a single date "date";
  amounts requested by currency are keyed by currency code;
* clarify / abstain reasons come from the bundle's global vocabulary.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

FA26 = Path(__file__).resolve().parents[2]
_ROW = re.compile(r"^([A-Za-z0-9_]+\.csv):row:(\d+)$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
SCALAR_KEYS = ("count", "total", "date")

_FILES: set[str] | None = None


_ROWS: dict[str, int] = {}


def manifest_files(manifest: Path | None = None) -> set[str]:
    global _FILES
    if _FILES is None:
        if manifest is None:
            from dataset import manifest_path
            manifest = manifest_path()
        files = json.loads(manifest.read_text())["files"]
        _FILES = set(files)
        _ROWS.update({k: int(v.get("rows", 0)) for k, v in files.items() if isinstance(v, dict) and "rows" in v})
    return _FILES


# ------------------------------------------------------------------------------------------ evidence --
def valid_evidence_id(e) -> bool:
    if not isinstance(e, str):
        return False
    m = _ROW.match(e)
    if m:   # a row number past the end of its table cites nothing (review D2)
        return m.group(1) in manifest_files() and 1 <= int(m.group(2)) <= _ROWS.get(m.group(1), 10 ** 9)
    return e.startswith("manifest:") and e[len("manifest:"):] in manifest_files()


def clean_evidence(evidence) -> tuple[list[str], list]:
    """(kept, dropped). A bare string is one id, never a sequence of characters."""
    if evidence is None:
        return [], []
    if isinstance(evidence, str):
        evidence = [evidence]
    kept, dropped = [], []
    for e in evidence:
        (kept if valid_evidence_id(e) else dropped).append(e)
    return sorted(set(kept)), dropped


def evidence_error(rows) -> str | None:
    """None when every row's evidence is contract-conformant, else a retry message naming examples."""
    bad = []
    for r in rows or []:
        _, dropped = clean_evidence(r.get("evidence"))
        bad += dropped[:2]
        if len(bad) >= 4:
            break
    if not bad:
        return None
    return ("evidence must be source_id values like nodes_activities.csv:row:12 (use a.source_id, "
            "t.source_id, o.source_id and r.source_ids on relationships), not identifiers such as "
            + ", ".join(repr(str(b))[:40] for b in bad[:3]))


# ------------------------------------------------------------------------------------------ fact keys --
def scalar_kind(question: str) -> str | None:
    """Which scalar key a single-fact answer to this question should carry, if any."""
    q = (question or "").strip().lower()
    if q.startswith("how many") or q.startswith("what is the number of") or q.startswith("count "):
        return "count"
    if q.startswith("how much") or re.search(r"\b(total|sum|amount)\b", q):
        return "total"
    if q.startswith("when") or re.search(r"\b(earliest|latest)\b.*\bdate\b|\bdate\b", q):
        return "date"
    return None


# tools whose single fact IS the scalar the question asks for (a count, a total, a date). A list or group tool
# (shared partners, top funders, activity lists, kb_search, per-publisher counts) returns one fact per item: its one
# fact is an item's value (an activity count, a funder's amount), never the answer to "how many" (QF-16).
SCALAR_TOOLS = {"count_activities", "count_transactions", "count_organisations", "count_locations",
                "count_activities_by_sector", "transaction_total", "budget_total", "date_extreme",
                "rt_transaction_totals", "free_cypher"}
_KEY_CURRENCY = re.compile(r"\s\[[A-Z]{3}\]$")


def normalise_facts(facts: dict, question: str, legacy: bool = False, tool: str | None = None) -> dict:
    """Rename the key of a single-fact answer to the contract's scalar key when the question is scalar and the tool
    returns a scalar. Multi-fact answers (per publisher, per currency, per year) are left alone; legacy Q01-Q20 keep
    their original contracts; a key carrying a currency ('X [USD]') is never renamed (the currency would be lost)."""
    if legacy or not facts or len(facts) != 1:
        return facts
    if tool is not None and tool not in SCALAR_TOOLS:
        return facts
    key = next(iter(facts))
    if key in SCALAR_KEYS or _CURRENCY.match(key) or _KEY_CURRENCY.search(key):
        return facts
    kind = scalar_kind(question)
    return {kind: facts[key]} if kind else facts


# --------------------------------------------------------------------------------------------- reasons --
V1_REASONS = ["NEEDS_DATA_MISSING", "HISTORY_UNAVAILABLE", "FUNDING_DEFINITION_REQUIRED",
              "CURRENCY_BASIS_REQUIRED", "PERIOD_REQUIRED", "RAW_XML_UNAVAILABLE"]


# reason codes emitted only by deterministic gates, never offered to the planner (its prompt is unchanged):
# topic_scope = an aggregate over a topic the data has no field for (tools/qframe.py, Q3/Q4).
GATE_REASONS = ["topic_scope", "filter_unsupported", "checks_failed"]


def invalid_reasons(reasons, vocabulary) -> list[str]:
    vocab = set(vocabulary or [])
    return [r for r in (reasons or []) if r not in vocab]


SCOPE_PRIORITY = ("country_scope", "organisation_scope", "funding_scope")


def single_v2_reason(reasons, status="clarify"):
    """Benchmark v2 expects exactly one reason per clarify/abstain on V2Q* questions. Drop the legacy
    upper-case codes when a v2 code is present, and keep the most specific scope code when several are
    given (country beats organisation beats funding: an ambiguous place name is flagged only when the
    model saw one, so it is the most specific signal; a vague organisation beats a vague money measure). Abstain keeps its first *_unavailable code."""
    rs = [r for r in (reasons or []) if r]
    v2 = [r for r in rs if r.islower()]
    if not v2:
        return rs
    if status == "clarify":
        for code in SCOPE_PRIORITY:
            if code in v2:
                return [code]
    return [v2[0]]


V2_REASON_GUIDE = """
REASON CODES FOR NEW (V2Q*) QUESTIONS. Use the lower-case scope codes, one per clarify, never the
upper-case legacy codes (those are only for Q01-Q20):
- organisation_scope: the organisation is named loosely ("Oxfam" = GB or America?, "the UN", "America",
  "the government", "our partners", "the ministry").
- funding_scope: a vague money question about an UNAMBIGUOUS funder with no measure/currency/period
  ("How much did the UK give?").
Precedence: if the organisation name could denote more than one organisation in this snapshot (an Oxfam
affiliate, a country name that is also an organisation name, "the UN", "the government"), the answer is
organisation_scope even when the money measure is also unspecified; funding_scope only when the funder is
unambiguous.
- country_scope: the country is ambiguous ("Congo" = CD or CG?).
For abstain on limitation questions use the matching *_unavailable code (outcomes, misuse, balances,
identity, personal_details, forecast, coverage, exchange_rates).
Give EXACTLY ONE reason code per V2Q* clarify or abstain; never add the legacy upper-case codes to it.
""".strip()


__all__ = ["valid_evidence_id", "clean_evidence", "evidence_error", "scalar_kind", "normalise_facts",
           "invalid_reasons", "single_v2_reason", "SCOPE_PRIORITY", "V1_REASONS", "GATE_REASONS", "V2_REASON_GUIDE", "manifest_files", "SCALAR_KEYS"]
