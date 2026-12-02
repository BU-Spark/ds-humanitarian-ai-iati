"""Follow-up suggestions after an answer (step 7): picked only from web/suggestions.json, whose questions were pre-run
by scripts/build_suggestions.py (they pass the question checks and return rows). Nothing is generated at request time."""
from __future__ import annotations

import json
from pathlib import Path

PATH = Path(__file__).resolve().parent / "suggestions.json"
_CACHE: list | None = None


def fingerprint() -> str:
    """The dataset the suggestions must have been checked against (src/dataset.py: first 16 digits of the snapshot id)."""
    try:
        import sys
        src = str(Path(__file__).resolve().parents[1] / "src")
        if src not in sys.path:
            sys.path.insert(0, src)
        import dataset
        return dataset.fingerprint()
    except Exception:
        return ""


def _all() -> list:
    """The stored suggestions, or none when they were checked against a different snapshot (stale file)."""
    global _CACHE
    if _CACHE is None:
        try:
            d = json.loads(PATH.read_text())
            _CACHE = d["suggestions"] if d.get("snapshot") and d["snapshot"] == fingerprint() else []
        except Exception:
            _CACHE = []
    return _CACHE


def _codes(args: dict, spans: list):
    """Country codes and publisher slugs from the plan arguments (codes or names) and the question's spans."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from tools import spans as g1
    cs = {s["value"] for s in spans if s.get("kind") == "country"}
    ps = {s["value"] for s in spans if s.get("kind") == "publisher"}
    for k in ("country_code", "country"):
        v = str(args.get(k) or "").strip()
        if v:
            cs.add(g1.COUNTRY_VALUES.get(v.lower(), v.upper()))
    v = str(args.get("publisher") or "").strip()
    if v:
        ps.add(g1.PUBLISHER_VALUES.get(v.lower(), v.lower()))
    return cs, ps


def _norm(q: str) -> str:
    return " ".join((q or "").lower().replace("?", "").split())


def pick(answer: dict, asked: str, limit: int = 3) -> list[str]:
    """Up to `limit` follow-ups about the same country or publisher as the answer, never the question just asked."""
    if answer.get("status") != "answer" or not answer.get("facts") or answer.get("unavailable"):
        return []
    args = answer.get("args") or {}
    countries, pubs = _codes(args, (answer.get("frame") or {}).get("structured_spans") or [])
    seen, out = {_norm(asked)}, []
    same_tool = answer.get("tool")
    for s in _all():
        if _norm(s["q"]) in seen:
            continue
        hit = (s["country"] in countries and s["country"]) or (s["publisher"] in pubs and s["publisher"] and not s["country"])
        if not hit or (s["tool"] == same_tool and s["args"] == args):
            continue
        out.append(s["q"]); seen.add(_norm(s["q"]))
        if len(out) == limit:
            break
    return out
