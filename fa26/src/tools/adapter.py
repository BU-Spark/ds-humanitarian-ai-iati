"""Adapter: Alex's retrieval tools (fa26/retrieval/tools.py) -> (key, value, evidence) rows for the router.

The router in notebook 06 knows one calling convention: ``run_tool(run_cypher, name, args)`` returning
``{"rows": [{"key", "value", "evidence"}, ...], ...}``. The retrieval tools are Python callables with
free-text arguments ("Somalia", "WFP") and their own column names. This module

* registers the five retrieval tools in the same catalogue format as src/tools/templates.py,
* maps each result row to one fact ``{key, value, evidence}`` in the benchmark's key style
  (``total`` / currency code / ``<ref> [<CUR>]`` / period / iati_identifier),
* maps the retrieval status vocabulary (ok, no_results, error+candidates) to the router's
  (rows, manifest-cited zero, ToolClarification / ToolError),
* exposes ``run_any`` and ``catalog_all`` so the router can mix both tool families.

Money tools take a ``measure`` argument: ``amount`` (positive transactions only, the client's headline
figure since 2026-10-23), ``adjustments`` (negative transactions) or ``net`` (amount + adjustments).
Exactly one measure becomes the fact value; its ``evidence_<measure>`` list becomes the evidence.

Evidence for ``activities`` and ``shared_partners`` is the ``evidence`` list the retrieval tool returns
on each row (complete, read from the graph's source ids). When a row has none (an older tools.py), it is
reconstructed from the pinned snapshot (iati_identifier -> ``nodes_activities.csv:row:<n>``); for
``shared_partners`` that fallback only covers the 20 activity ids shown per organisation (retrieval
MAX_IDS_PER_ROW), and the result says so in ``coverage``.

No Neo4j connection is made here. The retrieval callables are imported lazily on first use, or injected
through ``impl=`` for offline tests.
"""
from __future__ import annotations

import csv
import importlib.util
import os
import re
import sqlite3
import sys
from pathlib import Path

from .templates import TOOLS as TEMPLATE_TOOLS, run_tool as run_template, tool_catalog as template_catalog

FA26 = Path(__file__).resolve().parents[2]
RETRIEVAL_DIR = FA26 / "retrieval"
from config import SNAPSHOT_DIR  # noqa: E402  (shared with src/ask.py)

MEASURES = ("amount", "adjustments", "net")
TX_TYPES = ("Incoming Funds", "Outgoing Commitment", "Disbursement", "Expenditure")  # exact names in Alex's TRANSACTION_TYPE_NAMES
MATCH_TYPES = ("sector", "sdg", "keyword", "keyword_over_sector", "keyword_weak")


class ToolError(ValueError):
    """The retrieval tool rejected the call or the query failed."""


class ToolClarification(ToolError):
    """An entity was ambiguous; ``candidates`` lists what the user could mean."""

    def __init__(self, message, candidates):
        super().__init__(message)
        self.candidates = candidates or []


class ToolCoverage(ToolError):
    """The request names something outside the snapshot's coverage (a country that is not one of the 13
    hotspots, an organisation that is not one of the three publishers or not in the graph)."""


# the one place where tool messages are classified as out-of-coverage
_COVERAGE_PATTERNS = [re.compile(p, re.I) for p in (
    r"unknown hotspot country",                       # kb/search.py
    r"is not one of the \d+ hotspot countries",       # retrieval resolve_entity (country), templates.validate_args
    r"does not appear in this graph",                 # retrieval resolve_entity (organisation)
    r"which is not one of\s+the three publishers",     # retrieval tools._publisher
)]
# kb_search / template publisher enum: coverage only when the value is not a spelling of a snapshot publisher
_PUBLISHER_ENUM = re.compile(r"\bpublisher(?:_[ab])?=(['\"])(.*?)\1 not in \['oxfamgb'")
_KNOWN_PUBLISHER_SPELLINGS = {"oxfamgb", "oxfamus", "wfp", "oxfam gb", "oxfam america", "oxfam great britain",
                              "oxfam uk", "oxfam us", "oxfam usa", "world food programme", "world food program",
                              "oxfam", "oxfam gb (great britain)"}


def is_coverage_error(message) -> bool:
    msg = str(message or "")
    if any(p.search(msg) for p in _COVERAGE_PATTERNS):
        return True
    m = _PUBLISHER_ENUM.search(msg)
    return bool(m) and m.group(2).strip().lower() not in _KNOWN_PUBLISHER_SPELLINGS


# --------------------------------------------------------------------------------------- catalogue --
def _p(type_, required=False, values=None, default=None, doc=""):
    s = {"type": type_, "required": required}
    if values:
        s["values"] = list(values)
    if default is not None:
        s["default"] = default
    if doc:
        s["doc"] = doc
    return s


RETRIEVAL_TOOLS = {
    "rt_activities": {
        "fn": "activities",
        "description": "List hunger-related activities (one fact per activity: key=iati_identifier, "
                       "value=publisher). Free-text country/publisher; year range = active in range; "
                       "match_type = why the hunger filter kept it.",
        "params": {"country": _p("text"), "publisher": _p("text"), "year_from": _p("int"), "year_to": _p("int"),
                   "match_type": _p("enum", values=MATCH_TYPES), "limit": _p("int", default=50)},
    },
    "rt_shared_partners": {
        "fn": "shared_partners",
        "description": "Organisations that work with EVERY listed publisher (participation, funder or "
                       "recipient), optionally within a country. key=organisation ref, value=n_activities.",
        "params": {"publishers": _p("list", required=True, doc="e.g. ['Oxfam GB','WFP']"),
                   "country": _p("text"), "limit": _p("int", default=50)},
    },
    "rt_top_funders": {
        "fn": "top_funders",
        "description": "Top provider organisations of money INTO a hotspot country, per currency "
                       "(never converted). key='<funder ref> [<CUR>]', value=measure. Excludes the "
                       "reporting publisher itself unless exclude_self=false.",
        "params": {"country": _p("text", required=True), "measure": _p("enum", values=MEASURES, default="amount"),
                   "transaction_types": _p("list", default=["Incoming Funds"]), "year_from": _p("int"),
                   "year_to": _p("int"), "limit": _p("int", default=10), "publisher": _p("text"),
                   "exclude_self": _p("bool", default=True)},
    },
    "rt_funding_over_time": {
        "fn": "funding_over_time",
        "description": "Money per period (year|quarter|month) for ONE transaction type, by publisher and "
                       "currency. key=period (plus ' [<CUR>]' when several currencies), value=measure.",
        "params": {"publisher": _p("text"), "country": _p("text"), "measure": _p("enum", values=MEASURES, default="amount"),
                   "transaction_type": _p("enum", values=TX_TYPES, default="Incoming Funds"),
                   "by": _p("enum", values=("year", "quarter", "month"), default="year"),
                   "year_from": _p("int"), "year_to": _p("int"), "limit": _p("int", default=200)},
    },
    "rt_transaction_totals": {
        "fn": "transaction_totals",
        "description": "Total of ONE transaction type, one fact per currency (key=currency code, or "
                       "'total' when a single currency; key=publisher when by_publisher). value=measure. "
                       "Mixing types is refused (WFP mirrors commitments as expenditure).",
        "params": {"transaction_type": _p("enum", values=TX_TYPES, default="Incoming Funds"),
                   "measure": _p("enum", values=MEASURES, default="amount"), "publisher": _p("text"),
                   "currency": _p("text"), "country": _p("text"), "year_from": _p("int"), "year_to": _p("int"),
                   "by_publisher": _p("bool", default=False)},
    },
}
MONEY_TOOLS = {"rt_top_funders", "rt_funding_over_time", "rt_transaction_totals"}


def retrieval_catalog() -> str:
    lines = []
    for name, t in RETRIEVAL_TOOLS.items():
        ps = ", ".join(f"{p}{'' if s['required'] else '?'}: {s['type']}"
                       f"{'=' + '|'.join(s['values']) if s['type'] == 'enum' else ''}"
                       for p, s in t["params"].items())
        lines.append(f"- {name}({ps}): {t['description']}")
    return "\n".join(lines)


SCOPE_TOOL = "dataset_scope"
SCOPE_WHAT = ("countries", "publishers", "sectors", "organisations", "years", "activities", "transactions")
SCOPE_LINE = (f"- {SCOPE_TOOL}(what: enum={'|'.join(SCOPE_WHAT)}): what this dataset covers, read from the pinned dataset "
              "itself: its countries (code -> name), its publishers (name -> activities), its sectors (sector key -> name), "
              "its organisations by IATI organisation type (type -> organisations), the years its activities span "
              "(earliest start, latest end), or its total activities or transactions (key count). Every row cites its source.")


def run_scope(args: dict, snapshot_dir: Path = SNAPSHOT_DIR) -> dict:
    """dataset_scope (2026-12-03): questions about the dataset itself are answered from the pinned CSVs and manifest,
    never from a model-written query (a free_cypher country list came back with no evidence)."""
    what = (args or {}).get("what")
    if what not in SCOPE_WHAT:
        raise ValueError(f"dataset_scope: what must be one of {list(SCOPE_WHAT)}")
    import dataset
    snapshot_dir = Path(snapshot_dir)
    csv.field_size_limit(10_000_000)

    def rows_of(name):
        with (snapshot_dir / name).open(encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))
    m = dataset.manifest(snapshot_dir)
    rows = []
    if what == "countries":
        rows = [{"key": c["code"], "value": c["name"], "evidence": [f"nodes_countries.csv:row:{i}"]}
                for i, c in enumerate(rows_of("nodes_countries.csv"), start=1)]
    elif what == "publishers":                  # each count cites its activity rows, as count_activities does
        acts = list(enumerate(rows_of("nodes_activities.csv"), start=1))
        for slug, p in dataset.scope(snapshot_dir)["publishers"].items():
            ev = [f"nodes_activities.csv:row:{i}" for i, a in acts if a["publisher"] == slug]
            rows.append({"key": p["short"], "value": len(ev), "evidence": ev})
    elif what == "sectors":
        rows = [{"key": s["sector_key"], "value": s["name"] or s["sector_key"], "evidence": [f"nodes_sectors.csv:row:{i}"]}
                for i, s in enumerate(rows_of("nodes_sectors.csv"), start=1)]
    elif what == "organisations":               # IATI OrganisationType codelist names; an empty type is "type not given"
        sys.path.insert(0, str(RETRIEVAL_DIR))
        from entities import ORG_TYPES
        by = {}
        for i, o in enumerate(rows_of("nodes_organisations.csv"), start=1):
            by.setdefault(ORG_TYPES.get(o.get("type") or "", "type not given") if o.get("type") else "type not given", []).append(
                f"nodes_organisations.csv:row:{i}")
        rows = [{"key": k, "value": len(v), "evidence": v} for k, v in sorted(by.items(), key=lambda kv: -len(kv[1]))]
    elif what == "years":
        acts = list(enumerate(rows_of("nodes_activities.csv"), start=1))
        starts = [(a.get("start_actual") or a.get("start_planned"), i) for i, a in acts if a.get("start_actual") or a.get("start_planned")]
        ends = [(a.get("end_actual") or a.get("end_planned"), i) for i, a in acts if a.get("end_actual") or a.get("end_planned")]
        if starts:
            d, i = min(starts)
            rows.append({"key": "earliest_start", "value": d[:10], "evidence": [f"nodes_activities.csv:row:{i}"]})
        if ends:
            d, i = max(ends)
            rows.append({"key": "latest_end", "value": d[:10], "evidence": [f"nodes_activities.csv:row:{i}"]})
    else:
        table = "nodes_activities.csv" if what == "activities" else "nodes_transactions.csv"
        n = m["files"][table]["rows"]               # every counted row is cited, as the count templates do
        rows = [{"key": "count", "value": n, "evidence": [f"{table}:row:{i}" for i in range(1, n + 1)]}]
    return {"tool": SCOPE_TOOL, "params": {"what": what}, "cypher": "", "rows": rows, "coverage": "", "raw": {}}


def catalog_all() -> str:
    """Template catalogue first (deterministic Cypher), then the retrieval tools, the dataset scope tool, then KB search."""
    base = template_catalog() + "\n" + retrieval_catalog() + "\n" + SCOPE_LINE
    arm = os.environ.get("IATI_KB_CATALOG", "neutral")    # neutral (default): KB card last; 0: no KB card (experiments)
    if arm == "0":
        return base
    if arm != "neutral":
        raise ValueError(f"IATI_KB_CATALOG={arm!r}; use neutral (default) or 0")
    from kb import tool as kb_tool
    sig = kb_tool.catalog_line().split("): ", 1)[0]
    return base + "\n" + sig + "): " + NEUTRAL_DESCRIPTION


# The KB card keeps kb_search's signature with a neutral description: no examples, organisation names or assertive
# wording (a one-line catalogue change flipped a benchmark answer, so the wording is fixed here).
NEUTRAL_DESCRIPTION = ("Keyword search over activity titles and descriptions. Returns matching activities, one per row: "
                       "key=iati_identifier, value=title. Use only for questions about the content of activities; "
                       "not for counts or money.")


# ----------------------------------------------------------------------------------- arg handling --
def validate_retrieval_args(name: str, args: dict) -> tuple[dict, str]:
    """Return (kwargs for the retrieval callable, measure). Raises ToolError."""
    if name not in RETRIEVAL_TOOLS:
        raise ToolError(f"unknown retrieval tool {name!r}")
    spec = RETRIEVAL_TOOLS[name]["params"]
    args = dict(args or {})
    unknown = set(args) - set(spec)
    if unknown:
        raise ToolError(f"unknown parameters for {name}: {sorted(unknown)}")
    out, measure = {}, "amount"
    for p, s in spec.items():
        v = args.get(p, s.get("default"))
        if v in (None, ""):
            if s["required"]:
                raise ToolError(f"{name}: {p} is required")
            if p != "measure":
                out[p] = None if s["type"] != "list" else s.get("default")
            continue
        if s["type"] == "enum" and v not in s["values"]:
            raise ToolError(f"{name}: {p}={v!r} not in {s['values']}")
        if s["type"] == "int":
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise ToolError(f"{name}: {p} must be an integer, got {v!r}")
        if s["type"] == "bool" and isinstance(v, str):
            v = v.strip().lower() in ("true", "1", "yes")
        if s["type"] == "list" and isinstance(v, str):
            v = [x.strip() for x in v.split(",") if x.strip()]
        if p == "measure":
            measure = v
        else:
            out[p] = v
    return out, measure


# -------------------------------------------------------------------------------- evidence lookup --
_ACTIVITY_INDEX: dict[str, dict[str, str]] = {}      # per resolved dataset directory (review: one global served any dir)


def activity_index(snapshot_dir: Path = SNAPSHOT_DIR) -> dict[str, str]:
    """iati_identifier -> 'nodes_activities.csv:row:<n>' from the pinned snapshot (rows counted from 1)."""
    key = str(Path(snapshot_dir).resolve())
    if key not in _ACTIVITY_INDEX:
        csv.field_size_limit(10_000_000)
        with (Path(snapshot_dir) / "nodes_activities.csv").open(encoding="utf-8", newline="") as fh:
            _ACTIVITY_INDEX[key] = {r["iati_identifier"]: f"nodes_activities.csv:row:{i}"
                                    for i, r in enumerate(csv.DictReader(fh), start=1)}
    return _ACTIVITY_INDEX[key]


# ------------------------------------------------------------------------------------ row mapping --
def _suffix(rows, col="currency"):
    """Append ' [CUR]' to keys only when the result spans several currencies."""
    return len({r.get(col) for r in rows}) > 1


def rows_to_facts(name: str, result: dict, measure: str, index: dict[str, str] | None = None) -> list[dict]:
    rows = result.get("rows") or []
    index = activity_index() if index is None else index
    out = []
    if name == "rt_activities":
        for r in rows:
            ev = [e for e in (r.get("evidence") or []) if e]
            own = index.get(r["iati_identifier"])
            if own:   # the activity's row in the pinned CSV is the truth: a graph row id that differs is dropped (D2)
                ev = [own] + [e for e in ev if not e.startswith("nodes_activities.csv:")]
            out.append({"key": r["iati_identifier"], "value": r.get("publisher"), "evidence": sorted(set(ev))})
    elif name == "rt_shared_partners":
        for r in rows:
            ev = r.get("evidence") or [index[a] for a in (r.get("activity_ids") or []) if a in index]
            out.append({"key": r["organisation_id"], "value": r.get("n_activities"), "evidence": list(ev)})
    elif name == "rt_top_funders":
        for r in rows:
            out.append({"key": f"{r['funder_id']} [{r['currency']}]", "value": r[measure],
                        "evidence": list(r.get(f"evidence_{measure}") or [])})
    elif name == "rt_funding_over_time":
        multi = _suffix(rows)
        for r in rows:
            key = f"{r['period']} [{r['currency']}]" if multi else str(r["period"])
            if r.get("publisher") and len({x.get("publisher") for x in rows}) > 1:
                key = f"{r['publisher']}:{key}"
            out.append({"key": key, "value": r[measure], "evidence": list(r.get(f"evidence_{measure}") or [])})
    elif name == "rt_transaction_totals":
        multi = _suffix(rows)
        for r in rows:
            if r.get("publisher"):
                key = f"{r['publisher']} [{r['currency']}]" if multi else r["publisher"]
            else:
                key = r["currency"] if multi else "total"
            out.append({"key": key, "value": r[measure], "evidence": list(r.get(f"evidence_{measure}") or [])})
    else:
        raise ToolError(f"no row mapping for {name}")
    for f in out:
        f["evidence"] = sorted({e for e in f["evidence"] if e})
    return out


def for_model(result: dict) -> dict:
    """Result without evidence lists (they can reach 1 MB); keep the full result for citations."""
    def slim(r):
        return {kk: vv for kk, vv in r.items() if kk != "evidence" and not kk.startswith("evidence_")}
    return {k: ([slim(r) for r in v] if k == "rows" else v) for k, v in result.items() if k != "evidence"}


# ---------------------------------------------------------------------------------------- running --
_IMPL: dict | None = None


def load_retrieval(retrieval_dir: Path = RETRIEVAL_DIR) -> dict:
    """Import fa26/retrieval/tools.py under a private module name (it is also called 'tools')."""
    global _IMPL
    if _IMPL is None:
        if str(retrieval_dir) not in sys.path:
            sys.path.insert(0, str(retrieval_dir))
        spec = importlib.util.spec_from_file_location("iati_retrieval_tools", retrieval_dir / "tools.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _IMPL = {t["fn"]: getattr(mod, t["fn"]) for t in RETRIEVAL_TOOLS.values()}
    return _IMPL


def run_retrieval(name: str, args: dict, impl: dict | None = None, index: dict | None = None) -> dict:
    """Call one retrieval tool and return the router's shape:
    {"tool", "params", "measure", "cypher", "rows": [{key, value, evidence}], "coverage", "raw"}."""
    kwargs, measure = validate_retrieval_args(name, args)
    fn = (impl or load_retrieval())[RETRIEVAL_TOOLS[name]["fn"]]
    res = fn(**kwargs)
    status = res.get("status")
    if status == "error":
        if res.get("candidates"):
            raise ToolClarification(res.get("coverage_note") or "ambiguous entity", res["candidates"])
        note = res.get("coverage_note") or "retrieval tool error"
        raise (ToolCoverage if is_coverage_error(note) else ToolError)(note)
    rows = rows_to_facts(name, res, measure, index)
    if status == "no_results":
        if name == "rt_transaction_totals":   # a true scalar zero cites the tables searched (benchmark convention)
            rows = [{"key": "total", "value": 0, "evidence": sorted(res.get("evidence") or [])}]
        # top funders / funding over time with no rows: no rows (an explicit no-match answer upstream), not "total 0"
    coverage = res.get("coverage_note") or ""
    if name == "rt_shared_partners" and not all(r.get("evidence") for r in res.get("rows") or []):
        coverage = (coverage + " | evidence limited to the first 20 activities per organisation").strip(" |")
    return {"tool": name, "params": res.get("params", kwargs), "measure": measure if name in MONEY_TOOLS else None,
            "cypher": res.get("cypher", ""), "rows": rows, "coverage": coverage, "raw": for_model(res),
            # a list that filled its limit may have been cut: say so instead of presenting it as complete (E10)
            "truncated": bool(name == "rt_activities" and kwargs.get("limit") and len(rows) >= int(kwargs["limit"]))}


def run_any(run_cypher, name: str, args: dict, **kw) -> dict:
    """Dispatch: retrieval tools by their 'rt_' name, otherwise a Cypher template. An argument error that
    means "outside the snapshot" is re-raised as ToolCoverage (other errors pass through unchanged)."""
    try:
        return _run_any(run_cypher, name, args, **kw)
    except ToolClarification:
        raise
    except ToolCoverage:
        raise
    except ValueError as e:
        if is_coverage_error(e):
            raise ToolCoverage(str(e)) from e
        raise


def _run_any(run_cypher, name: str, args: dict, **kw) -> dict:
    if name in RETRIEVAL_TOOLS:
        return run_retrieval(name, args, **kw)
    if name in TEMPLATE_TOOLS:
        return run_template(run_cypher, name, args)
    if name == SCOPE_TOOL:
        return run_scope(args)
    if name == "kb_search":
        from kb import tool as kb_tool
        if "min_confidence" in (args or {}):
            raise ToolError("kb_search: min_confidence is not supported (the snapshot has no confidence column)")
        try:
            return kb_tool.run(args, kb_path=kb_path())
        except ValueError as e:
            raise ToolError(str(e)) from e
    raise ToolError(f"unknown tool {name!r}")


# ------------------------------------------------------------------------------- kb_search guard --
_KB_CHECKED: set[str] = set()


def kb_path() -> Path:
    """IATI_KB_PATH, checked once per path: kb_meta source must be SNAPSHOT_DIR and its activity
    count must equal the rows of SNAPSHOT_DIR/nodes_activities.csv. Raises ToolError otherwise."""
    raw = os.environ.get("IATI_KB_PATH")
    if not raw:
        raise ToolError("kb_search needs IATI_KB_PATH (a KB built with "
                        "`python -m kb.build --graph-dir benchmark/snapshot --out FILE`)")
    path = Path(raw).resolve()
    if f"{path}|{SNAPSHOT_DIR.resolve()}" in _KB_CHECKED:     # keyed on the resolved KB and dataset (review)
        return path
    if not path.is_file():
        raise ToolError(f"kb_search: IATI_KB_PATH={raw} does not exist")
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        meta = dict(db.execute("SELECT key, value FROM kb_meta"))
    except sqlite3.Error as e:
        raise ToolError(f"kb_search: {raw} has no readable kb_meta ({e})") from e
    finally:
        db.close()
    csv.field_size_limit(10_000_000)
    with (SNAPSHOT_DIR / "nodes_activities.csv").open(encoding="utf-8", newline="") as fh:
        n_rows = sum(1 for _ in csv.DictReader(fh))
    # identity first: a KB built from a pinned dataset carries its snapshot_id and must match the dataset in use;
    # a KB without one (built from an unpinned directory) must come from this very directory
    sid = meta.get("snapshot_id") or ""
    if sid:
        from dataset import read_manifest
        try:
            want = read_manifest(SNAPSHOT_DIR).get("snapshot_id")
        except OSError:
            want = None
        if sid != want:
            raise ToolError(f"kb_search: KB was built from snapshot {sid[:12]}, the dataset in use is "
                            f"{(want or 'unpinned')[:12]}; rebuild the KB (scripts/build_dataset.py build)")
    else:
        src = meta.get("source", "")
        if not src or Path(src).resolve() != SNAPSHOT_DIR.resolve():
            raise ToolError(f"kb_search: KB source {src!r} is not the dataset dir {SNAPSHOT_DIR}; refusing")
    if str(meta.get("activities")) != str(n_rows):
        raise ToolError(f"kb_search: KB has {meta.get('activities')} activities, dataset has {n_rows}; refusing")
    _KB_CHECKED.add(f"{path}|{SNAPSHOT_DIR.resolve()}")
    return path


__all__ = ["RETRIEVAL_TOOLS", "MONEY_TOOLS", "MEASURES", "ToolError", "ToolClarification", "ToolCoverage", "is_coverage_error",
           "retrieval_catalog", "catalog_all", "validate_retrieval_args", "rows_to_facts", "for_model",
           "run_retrieval", "run_any", "activity_index", "load_retrieval"]
