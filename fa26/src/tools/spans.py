"""G1 span rule: entity-valued tool arguments must be supported by a span of the ORIGINAL question.

Deterministic, no model call. Runs after the plan, before any tool executes (src/ask.py, plan node).
For each entity argument (publisher slugs/names, country codes/names) the chosen value must appear in
the question through the lexicon below. When a value is unsupported AND the question holds an
ambiguous mention (bare "Oxfam"; bare "Congo"), the engine asks back instead of running the tool.
When a value is unsupported and nothing in the question mentions such an entity, behaviour is left
unchanged and only a note is returned.
"""
from __future__ import annotations

import csv
import re
import unicodedata
from pathlib import Path

from config import HOTSPOTS, SNAPSHOT_DIR

# argument names that carry entities (templates.py TOOLS, adapter RETRIEVAL_TOOLS, kb/tool.py)
PUBLISHER_ARGS = ("publisher", "publisher_a", "publisher_b", "publishers")
COUNTRY_ARGS = ("country_code", "country")

PUBLISHER_SPANS = {
    "oxfamgb": ["oxfam gb", "oxfam great britain", "oxfam uk", "oxfamgb"],
    "oxfamus": ["oxfam america", "oxfam us", "oxfam usa", "oxfamus"],
    "wfp": ["wfp", "world food programme", "world food program", "pam", "pma", "programme alimentaire mondial",
            "programa mundial de alimentos"],
}
PUBLISHER_VALUES = {**{s: k for k, v in PUBLISHER_SPANS.items() for s in v},
                    "oxfam great britain": "oxfamgb", "world food programme": "wfp"}
# (pattern, reason, explanation, options): the options are shown as buttons, never written into the explanation
AMBIGUOUS_PUBLISHER = (r"\boxfam\b", "organisation_scope",
                       "'Oxfam' could mean Oxfam GB or Oxfam America.", ["Oxfam GB", "Oxfam America"])

# country lexicon: ISO-2 code (matched case-sensitively, upper case only), ISO-3, English name, aliases.
# Bare "congo" is deliberately NOT a CD span: it is the ambiguous mention.
_COUNTRY_EXTRA = {
    "CD": ["democratic republic of the congo", "democratic republic of congo", "dr congo", "drc",
           "congo kinshasa", "congo drc", "rdc"],
    "PS": ["palestine", "state of palestine", "gaza", "west bank", "occupied palestinian territory",
           "opt", "palestinian territories"],
    "MM": ["myanmar", "burma"],
}
_ISO3 = {"SD": "SDN", "SS": "SSD", "YE": "YEM", "PS": "PSE", "NG": "NGA", "SO": "SOM", "AF": "AFG",
         "CD": "COD", "HT": "HTI", "LB": "LBN", "MG": "MDG", "MM": "MMR", "ML": "MLI"}
AMBIGUOUS_COUNTRY = (r"\bcongo\b", "country_scope",
                     "'Congo' could mean the Democratic Republic of the Congo (CD, a hotspot in this snapshot) or the "
                     "Republic of the Congo (CG, not in this snapshot).",
                     ["Democratic Republic of the Congo"])   # CG is not in the snapshot: no button that would only loop


def _country_spans(snapshot_dir: Path = SNAPSHOT_DIR) -> dict[str, list[str]]:
    names = {c: [v["name"].lower()] for c, v in HOTSPOTS.items()}
    try:
        with (snapshot_dir / "nodes_countries.csv").open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                names.setdefault(r["code"], []).append(r["name"].lower())
    except OSError:
        pass
    for c, extra in _COUNTRY_EXTRA.items():
        names.setdefault(c, []).extend(extra)
    return {c: sorted(set(v)) for c, v in names.items()}


COUNTRY_SPANS = _country_spans()
COUNTRY_VALUES = {**{s: c for c, v in COUNTRY_SPANS.items() for s in v},
                  **{c.lower(): c for c in COUNTRY_SPANS}, **{i.lower(): c for c, i in _ISO3.items()}}


def _supported(question: str, spans: dict[str, list[str]], codes_upper: bool) -> tuple[set[str], str]:
    """(entity keys supported by a span, lower-cased question with those spans masked). Longest spans
    first, so 'south sudan' is consumed before 'sudan' and 'oxfam gb' before 'oxfam'."""
    low = "".join(c for c in unicodedata.normalize("NFKD", question) if not unicodedata.combining(c)).lower()  # Yémen = Yemen
    found = set()
    pairs = sorted(((s, k) for k, ss in spans.items() for s in ss), key=lambda p: -len(p[0]))
    for s, k in pairs:
        pat = re.compile(rf"(?<![a-z0-9]){re.escape(s)}(?![a-z0-9])")
        if pat.search(low):
            found.add(k)
            low = pat.sub(" " * len(s), low)
    if codes_upper:  # ISO codes only as upper-case tokens ("SO", "ML"), never the words "so" / "ml"
        for k in spans:
            for code in (k, _ISO3.get(k, "")):
                if code and re.search(rf"(?<![A-Za-z0-9]){code}(?![A-Za-z0-9])", question):
                    found.add(k)
    return found, low


def _values(args: dict, names) -> list[tuple[str, str]]:
    out = []
    for n in names:
        v = (args or {}).get(n)
        for x in (v if isinstance(v, (list, tuple)) else [v]):
            if x not in (None, "") and isinstance(x, str):
                out.append((n, x))
    return out


def check(question: str, tool: str | None, args: dict) -> dict:
    """-> {"clarify": None | {"reasons": [code], "explanation": str, "options": [str]}, "notes": [str]}."""
    res = {"clarify": None, "notes": []}
    if not tool or tool == "free_cypher" or not isinstance(args, dict):
        return res
    for names, spans, values, codes_upper, (amb, reason, expl, opts) in (
            (PUBLISHER_ARGS, PUBLISHER_SPANS, PUBLISHER_VALUES, False, AMBIGUOUS_PUBLISHER),
            (COUNTRY_ARGS, COUNTRY_SPANS, COUNTRY_VALUES, True, AMBIGUOUS_COUNTRY)):
        vals = _values(args, names)
        if not vals:
            continue
        supported, rest = _supported(question or "", spans, codes_upper)
        for arg, v in vals:
            key = values.get(v.strip().lower())
            if key in supported:
                continue
            if re.search(amb, rest):
                res["clarify"] = res["clarify"] or {"reasons": [reason], "explanation": expl, "options": list(opts)}
                res["notes"].append(f"G1: {arg}={v!r} not supported by the question; ambiguous mention -> clarify {reason}")
            else:
                res["notes"].append(f"G1: {arg}={v!r} not supported by a span of the question (no ambiguous mention; unchanged)")
    return res


__all__ = ["check", "PUBLISHER_ARGS", "COUNTRY_ARGS", "PUBLISHER_SPANS", "COUNTRY_SPANS"]
