"""Build web/suggestions.json: follow-up questions the page may offer after an answer (step 7, 2026-12-01).

Every suggestion is pre-run here, never at request time:
  1. the question passes the turn rule (not chat), the question frame and the Q3 gate (no clarify), and its plan
     passes the Q4 binding check;
  2. its template runs against the graph and returns at least one row with a value above zero.
Only suggestions that pass both are written. Rerun after the graph or the templates change.

    python fa26/scripts/build_suggestions.py            # needs NEO4J_* in fa26/.env (the graph the site uses)
"""
import json
import sys
from datetime import date
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(FA26 / "src"), str(FA26)]
from dotenv import load_dotenv                       # noqa: E402
load_dotenv(FA26 / ".env", override=False)
from config import HOTSPOTS                          # noqa: E402
from tools import qframe, turns                      # noqa: E402
from tools.adapter import run_any                    # noqa: E402
from ask import lazy_neo4j                           # noqa: E402

PUBS = qframe.PUBLISHER_NAMES                        # slug -> name


def require_graph(run) -> None:
    """Suggestions are pre-run against the graph: it must hold the pinned dataset, or the stamp would lie (D3)."""
    import dataset
    chk = dataset.check_graph(run)
    if chk.get("ok") is not True:
        sys.exit(f"the graph does not verifiably hold the pinned dataset ({chk.get('detail')}); load it first")


def fingerprint() -> str:
    """The dataset the suggestions were checked against (web/suggest.py offers none when it differs)."""
    import dataset
    return dataset.fingerprint()


def candidates():
    for cc, c in HOTSPOTS.items():
        name = c["name"]
        yield {"q": f"How many activities target {name}?", "tool": "count_activities", "args": {"country_code": cc},
               "country": cc, "publisher": None}
        yield {"q": f"How many activities does each publisher have in {name}?", "tool": "activities_per_publisher_by_country",
               "args": {"country_code": cc}, "country": cc, "publisher": None}
        for slug, pname in PUBS.items():
            yield {"q": f"How many {pname} activities target {name}?", "tool": "count_activities",
                   "args": {"publisher": slug, "country_code": cc}, "country": cc, "publisher": slug}
    for slug, pname in PUBS.items():
        yield {"q": f"How many activities does {pname} have?", "tool": "count_activities", "args": {"publisher": slug},
               "country": None, "publisher": slug}


def gate_ok(s):
    if turns.classify(s["q"]):
        return False, "chat"
    fr = qframe.frame(s["q"])
    cl, _note = qframe.gate(fr)
    if cl:
        return False, f"gate {cl['reasons']}"
    chk = qframe.check_plan(fr, s["tool"], s["args"])
    if chk["action"]:
        return False, f"Q4 {chk['action']} {chk['notes']}"
    return True, ""


def main():
    _state, run_cypher = lazy_neo4j()
    require_graph(run_cypher)
    out, dropped = [], []
    for s in candidates():
        ok, why = gate_ok(s)
        if not ok:
            dropped.append((s["q"], why)); continue
        res = run_any(run_cypher, s["tool"], s["args"])
        vals = [r.get("value") for r in res["rows"]]
        if not vals or not any(float(v or 0) > 0 for v in vals):
            dropped.append((s["q"], "no rows above zero")); continue
        out.append({**s, "rows": len(vals), "value": vals[0] if len(vals) == 1 else None})
    path = FA26 / "web" / "suggestions.json"
    path.write_text(json.dumps({"built": date.today().isoformat(), "snapshot": fingerprint(), "count": len(out),
                                "suggestions": out}, indent=1) + "\n")
    print(f"kept {len(out)}, dropped {len(dropped)} -> {path}")
    for q, why in dropped:
        print("  dropped:", q, "|", why)


if __name__ == "__main__":
    main()
