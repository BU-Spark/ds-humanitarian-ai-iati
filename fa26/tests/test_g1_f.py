"""G1 span rule (tools/spans.py) and F coverage fallback (ask.format_). Fake LLM, stub run_cypher; no API, no DB."""
import json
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
from tools import spans  # noqa: E402
from tools.adapter import is_coverage_error  # noqa: E402

ROWS = [{"key": "count", "value": 4, "evidence": ["nodes_activities.csv:row:2"]}]


def plan(tool, args, status="answer", **kw):
    return json.dumps({"status": status, "tool": tool, "args": args, "explanation": "x", **kw})


class SpanCheckTests(unittest.TestCase):
    def test_bare_oxfam_with_affiliate_chosen_clarifies(self):
        r = spans.check("Which Oxfam projects do school meals?", "kb_search", {"query": "school meals", "publisher": "oxfamgb"})
        self.assertEqual(r["clarify"]["reasons"], ["organisation_scope"])
        self.assertEqual(r["clarify"]["options"], ["Oxfam GB", "Oxfam America"])
        self.assertNotIn("candidates:", r["clarify"]["explanation"])

    def test_named_affiliates_and_wfp_pass(self):
        for q, a in (("How many Oxfam GB activities?", {"publisher": "oxfamgb"}),
                     ("How many Oxfam America activities?", {"publisher": "oxfamus"}),
                     ("How many World Food Programme activities?", {"publisher": "wfp"}),
                     ("Partners shared by Oxfam GB and WFP?", {"publishers": ["Oxfam GB", "WFP"]})):
            self.assertIsNone(spans.check(q, "count_activities", a)["clarify"], q)
            self.assertEqual(spans.check(q, "count_activities", a)["notes"], [], q)

    def test_south_sudan_does_not_support_sudan(self):
        r = spans.check("How many WFP activities in South Sudan?", "count_activities", {"publisher": "wfp", "country_code": "SD"})
        self.assertIsNone(r["clarify"])
        self.assertEqual(len(r["notes"]), 1)

    def test_lower_case_words_are_not_codes(self):
        r = spans.check("so how many activities are there?", "count_activities", {"country_code": "SO"})
        self.assertEqual(len(r["notes"]), 1)
        self.assertEqual(spans.check("How many activities target SO?", "count_activities", {"country_code": "SO"})["notes"], [])

    def test_unsupported_without_mention_only_notes(self):
        r = spans.check("How many activities are there?", "count_activities", {"publisher": "wfp"})
        self.assertIsNone(r["clarify"])
        self.assertIn("unchanged", r["notes"][0])

    def test_coverage_classifier(self):
        self.assertTrue(is_coverage_error("unknown hotspot country 'Niger'; use a code such as YE"))
        self.assertTrue(is_coverage_error("'Niger' is not one of the 13 hotspot countries in this graph"))
        self.assertTrue(is_coverage_error("kb_search: publisher='savethechildren' not in ['oxfamgb', 'oxfamus', 'wfp']"))
        self.assertFalse(is_coverage_error("count_activities: publisher='Oxfam GB' not in ['oxfamgb', 'oxfamus', 'wfp']"))
        self.assertFalse(is_coverage_error("tool returned no rows"))


@unittest.skipUnless(HAVE_LANGGRAPH, "langgraph not installed")
class EngineG1FTests(unittest.TestCase):
    def make(self, responses, rows=ROWS):
        from ask import Engine
        calls = []

        def fake_cypher(q, params=None):
            calls.append((q, params)); return [dict(r) for r in rows]
        return Engine(llm=FakeListChatModel(responses=responses), run_cypher=fake_cypher,
                      snapshot_dir=FA26 / "benchmark" / "snapshot"), calls

    def test_bare_oxfam_planner_picks_gb_clarifies_without_running(self):
        eng, calls = self.make([plan("kb_search", {"query": "school meals", "publisher": "oxfamgb"})])
        out = eng.ask("Which Oxfam projects run school meals?", qid="V2Q900")
        self.assertEqual((out["status"], out["reasons"]), ("clarify", ["organisation_scope"]))
        self.assertEqual(out["options"], ["Oxfam GB", "Oxfam America"])
        self.assertEqual((calls, out["model_calls"], out["facts"]), ([], 1, {}))
        self.assertTrue(out["checks"])

    def test_bare_oxfam_in_template_clarifies(self):
        eng, calls = self.make([plan("count_activities", {"publisher": "oxfamus"})])
        out = eng.ask("How many Oxfam activities target Yemen?")
        self.assertEqual((out["status"], out["reasons"], calls), ("clarify", ["organisation_scope"], []))

    def test_named_publishers_unchanged(self):
        for q, args in (("How many Oxfam GB activities are there?", {"publisher": "oxfamgb"}),
                        ("How many Oxfam America activities are there?", {"publisher": "oxfamus"}),
                        # qframe Q4: the plan must also bind Yemen (an unbound country is retried once)
                        ("How many WFP activities target Yemen?", {"publisher": "wfp", "country_code": "YE"})):
            eng, calls = self.make([plan("count_activities", args)])
            out = eng.ask(q)
            self.assertEqual((out["status"], out["facts"]["count"]["value"], len(calls), out["checks"]), ("answer", "4", 1, []), q)

    def test_congo_with_cd_clarifies_country_scope(self):
        eng, calls = self.make([plan("count_activities", {"country_code": "CD"})])
        out = eng.ask("How many activities target Congo?", qid="V2Q901")
        self.assertEqual((out["status"], out["reasons"], calls), ("clarify", ["country_scope"], []))
        self.assertEqual(out["options"], ["Democratic Republic of the Congo"])

    def test_drc_unchanged(self):
        eng, calls = self.make([plan("count_activities", {"country_code": "CD"})])
        out = eng.ask("How many activities target the DRC?")
        self.assertEqual((out["status"], len(calls)), ("answer", 1))

    def test_niger_kb_search_abstains_coverage(self):
        kb = plan("kb_search", {"query": "school meals", "country": "Niger"})
        free = plan("free_cypher", {}, cypher="MATCH (a:Activity)-[r:TARGETS]->(c:Country {code:'NE'}) "
                                                "RETURN a.iati_identifier AS key, a.title AS value, [a.source_id] AS evidence")
        with mock.patch("tools.adapter.kb_path", return_value=Path(__file__)):
            eng, _ = self.make([kb, free, kb], rows=[])
            out = eng.ask("Which projects run school meals in Niger?", qid="V2Q902")
            self.assertEqual((out["status"], out["reasons"], out["facts"]), ("abstain", ["coverage_unavailable"], {}))
            self.assertIn("Niger", out["explanation"])
            self.assertIsNone(out["error"])
            eng, _ = self.make([kb, free, free], rows=[])     # last attempt is free_cypher: still abstains
            self.assertEqual(eng.ask("Which projects run school meals in Niger?")["status"], "abstain")

    def test_other_failures_keep_failed_answer_shape(self):
        # QF-19 (2026-12-03): a template that ran and matched nothing is a no-match answer, not a retry
        eng, _ = self.make([plan("count_activities", {"publisher": "wfp"})] * 3, rows=[])
        out = eng.ask("How many WFP activities are there?")
        self.assertEqual((out["status"], out["facts"], out["error"], out["no_match"], out["model_calls"]),
                         ("answer", {}, None, True, 1))
        self.assertIn("found no rows", out["explanation"])

    def test_question_without_entities_unchanged(self):
        eng, calls = self.make([plan("count_activities", {})])
        out = eng.ask("How many activities are in the snapshot?")
        self.assertEqual((out["status"], out["facts"]["count"]["value"], len(calls), out["checks"]), ("answer", "4", 1, []))


if __name__ == "__main__":
    unittest.main()
