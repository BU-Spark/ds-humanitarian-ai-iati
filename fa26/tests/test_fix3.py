"""fix3: neutral KB card by default, no counts/money from kb_search, coverage short-circuit with a plain explanation.
Fake LLM, stub run_cypher; no API, no DB."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

FA26 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FA26 / "src"))
try:
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    import langgraph  # noqa: F401
    HAVE_LANGGRAPH = True
except ImportError:
    HAVE_LANGGRAPH = False
from tools.adapter import catalog_all, NEUTRAL_DESCRIPTION  # noqa: E402

COUNT_ROWS = [{"key": "count", "value": 7, "evidence": ["nodes_activities.csv:row:2"]}]
KB_RESULT = {"tool": "kb_search", "params": {"query": "school meals", "country": "YE"}, "measure": None, "cypher": "",
             "rows": [{"key": "XM-1", "value": "School meals Yemen", "evidence": ["nodes_activities.csv:row:3"]}],
             "coverage": "", "raw": ""}


def plan(tool, args, status="answer", **kw):
    return json.dumps({"status": status, "tool": tool, "args": args, "explanation": "x", **kw})


class CatalogArmTests(unittest.TestCase):
    def test_default_is_neutral(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IATI_KB_CATALOG", None)
            cat = catalog_all()
        self.assertIn(NEUTRAL_DESCRIPTION, cat)
        self.assertEqual(cat.count("- kb_search("), 1)
        self.assertTrue(cat.rstrip().endswith(NEUTRAL_DESCRIPTION))

    def test_other_arms(self):
        with mock.patch.dict(os.environ, {"IATI_KB_CATALOG": "0"}):
            self.assertNotIn("kb_search", catalog_all())
        for arm in ("1", "placebo", "top"):
            with mock.patch.dict(os.environ, {"IATI_KB_CATALOG": arm}), self.assertRaises(ValueError):
                catalog_all()


@unittest.skipUnless(HAVE_LANGGRAPH, "langgraph not installed")
class EngineFix3Tests(unittest.TestCase):
    def make(self, responses, rows=COUNT_ROWS):
        from ask import Engine
        calls = []

        def fake_cypher(q, params=None):
            calls.append((q, params)); return [dict(r) for r in rows]
        return Engine(llm=FakeListChatModel(responses=responses), run_cypher=fake_cypher,
                      snapshot_dir=FA26 / "benchmark" / "snapshot"), calls

    Q_COUNT = "How many school meal projects are there in Haiti?"

    def test_count_kb_search_replanned_to_count_tool(self):
        kb = plan("kb_search", {"query": "school meals", "country": "HT"})
        cnt = plan("count_activities", {"country_code": "HT"})
        from tools import adapter
        real = adapter._run_any

        def only_templates(rc, name, args, **kw):   # count_activities runs on the stub; kb_search must never run
            if name == "kb_search":
                raise AssertionError("kb_search ran")
            return real(rc, name, args, **kw)
        # qframe: this question is now a topic_scope clarify before the planner (tests/test_qframe.py); the gate is
        # switched off here so Rule 2 (no counts from kb_search) is still tested on its own
        noop = {"action": None, "error": None, "clarify": None, "notes": []}
        with mock.patch("tools.adapter._run_any", side_effect=only_templates) as run_kb, \
                mock.patch("tools.qframe.gate", return_value=(None, None)), \
                mock.patch("tools.qframe.check_plan", return_value=noop):      # Q4 backstop off as well
            eng, calls = self.make([kb, cnt])
            out = eng.ask(self.Q_COUNT)
        self.assertEqual((out["status"], out["tool"], out["facts"]["count"]["value"]), ("answer", "count_activities", "7"))
        self.assertEqual((out["model_calls"], out["retries"], len(calls)), (2, 1, 1))
        self.assertTrue(any("kb_search blocked" in c for c in out["checks"]))
        self.assertEqual([c.args[1] for c in run_kb.call_args_list], ["count_activities"])

    def test_count_kb_search_always_fails_shape(self):
        kb = plan("kb_search", {"query": "school meals", "country": "HT"})
        with mock.patch("tools.adapter._run_any", side_effect=AssertionError("kb ran")) as run_kb, \
                mock.patch("tools.qframe.gate", return_value=(None, None)):     # gate off: Rule 2 alone (see above)
            eng, calls = self.make([kb] * 3)
            out = eng.ask(self.Q_COUNT)
        # QF-19 (2026-12-03): checks still failing after every retry is not an answer: abstain checks_failed
        self.assertEqual((out["status"], out["facts"], out["model_calls"], out["reasons"]), ("abstain", {}, 3, ["checks_failed"]))
        self.assertIn("cannot answer counts or money", out["error"])
        self.assertEqual((run_kb.call_count, calls), (0, []))
        self.assertTrue(out["checks"])

    def test_listing_question_not_blocked(self):
        kb = plan("kb_search", {"query": "school meals", "country": "YE"})
        with mock.patch("tools.adapter._run_any", return_value=KB_RESULT) as run_kb:
            eng, _ = self.make([kb])
            out = eng.ask("Which projects provide school meals in Yemen?")
        self.assertEqual((out["status"], out["model_calls"], run_kb.call_count), ("answer", 1, 1))
        self.assertEqual(out["facts"]["XM-1"]["value"], "School meals Yemen")
        self.assertFalse(any("kb_search blocked" in c for c in out["checks"]))

    def test_niger_short_circuits_with_plain_explanation(self):
        kb = plan("kb_search", {"query": "school meals", "country": "Niger"})
        free = plan("free_cypher", {}, cypher="MATCH (a:Activity) RETURN a.iati_identifier AS key, a.title AS value, [a.source_id] AS evidence")
        with mock.patch("tools.adapter.kb_path", return_value=Path(__file__)):
            eng, calls = self.make([kb, free, free], rows=[])
            out = eng.ask("Which projects run school meals in Niger?", qid="V2Q903")
        self.assertEqual((out["status"], out["reasons"], out["facts"]), ("abstain", ["coverage_unavailable"], {}))
        self.assertEqual((out["model_calls"], out["retries"], calls, out["error"]), (0, 0, [], None))   # gate (QF-17)
        self.assertTrue(out["explanation"].startswith("Niger is not one of the hotspot countries in this dataset."))
        self.assertNotIn("use a code", out["explanation"])
        self.assertNotIn("YE", out["explanation"])
        self.assertTrue(any(c.startswith("coverage: ") for c in out["checks"]))   # raw reason kept for debugging


class CoverageTextTests(unittest.TestCase):
    def test_plain_sentences(self):
        from ask import coverage_abstain
        for raw, want in (
                ("unknown hotspot country 'Niger'; use a code such as YE", "Niger is not one of the hotspot countries"),
                ("'Mali' is not one of the 13 hotspot countries in this graph (AF, CD, ...)", "Mali is not one of the hotspot countries"),
                ("kb_search: publisher='savethechildren' not in ['oxfamgb', 'oxfamus', 'wfp']",
                 "savethechildren is not one of the three publishers"),
                ("'UNICEF' is a known organisation but it does not appear in this graph", "UNICEF does not appear"),
                ("something else", "This request falls outside")):
            e = coverage_abstain({}, raw)["explanation"]
            self.assertTrue(e.startswith(want), e)
            for bad in ("use a code", "publisher=", "['oxfamgb'", "(AF,"):
                self.assertNotIn(bad, e)


if __name__ == "__main__":
    unittest.main()
