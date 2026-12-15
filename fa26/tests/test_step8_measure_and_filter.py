"""QF-12 and QF-13 (2026-12-03). QF-12: a money question about one resolvable organisation with no transaction measure
asks for the measure (funding_scope) before any planner call. QF-13: a keyword list (kb_search) planned for a question
that also states a structured filter the keyword search cannot apply (status, year ...) asks which the user wants
instead of dropping the filter. No model, no database."""
import sys
import unittest
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
for p in (FA26 / "web", FA26 / "src"):
    sys.path.insert(0, str(p))
from tools import qframe  # noqa: E402


def gate(q):
    fr = qframe.frame(q)
    cl, note = qframe.gate(fr)
    return fr, cl, note


class MeasureClarify(unittest.TestCase):
    def test_resolvable_organisation_without_measure_asks_for_it(self):
        for q in ("How much did the UK give?", "How much did USAID provide to Somalia in 2020?", "How much did the EU give?",
                  "How much did Germany contribute in USD?"):
            fr, cl, note = gate(q)
            self.assertEqual((cl or {}).get("reasons"), ["funding_scope"], q)
            self.assertIn("which money measure", cl["explanation"])
            self.assertEqual(cl["options"], [])            # the web layer offers the fixed measure buttons

    def test_measure_named_or_unknown_organisation_goes_to_the_planner(self):
        for q in ("How much did the EU give in commitments?",      # measure named
                  "How much funding came from the UN?",            # 'UN' is not one resolver group: organisation_scope is the planner's call
                  "How many activities did the UK fund?",          # a count, not a money total
                  "What did ECHO contribute to Somalia?",          # no money word
                  "How much did the UK give to school meals?"):    # topic first (topic_scope)
            fr, cl, note = gate(q)
            self.assertNotEqual((cl or {}).get("reasons"), ["funding_scope"], q)

    def test_publishers_are_not_organisation_mentions(self):
        fr, cl, note = gate("How much did WFP spend in Somalia in USD?")
        self.assertIsNone(cl)


class KeywordListFilter(unittest.TestCase):
    def test_status_phrase_is_a_status_span(self):
        fr = qframe.frame("Which of WFP's asset creation activities are still being implemented?")
        self.assertEqual([(s["kind"], s["value"]) for s in fr["_spans"] if s["kind"] == "status"], [("status", "2")])
        self.assertEqual(fr["topic"], "asset creation")      # 'still' carries no topic

    def test_kb_search_with_an_unapplied_filter_asks(self):
        fr = qframe.frame("Which of WFP's asset creation activities are still being implemented?")
        r = qframe.check_plan(fr, "kb_search", {"query": "asset creation", "publisher": "wfp", "limit": 10})
        self.assertEqual(r["action"], "topic_clarify")
        self.assertEqual(r["clarify"]["reasons"], ["topic_scope"])
        self.assertEqual(r["clarify"]["options"], ["List WFP activities that mention asset creation",
                                                  "Count WFP activities with status implementation"])
        self.assertIn("cannot filter by 'being implemented' (status)", r["clarify"]["explanation"])
        fr = qframe.frame("List WFP activities that mention asset creation that started in 2021")
        r = qframe.check_plan(fr, "kb_search", {"query": "asset creation", "publisher": "wfp", "limit": 10}, retried=True)
        self.assertEqual(r["clarify"]["options"][1], "Count WFP activities that started in 2021")

    def test_sector_words_in_the_query_are_searched_and_otherwise_retried_once(self):
        fr = qframe.frame("Which WFP projects in Sudan are about food assistance for assets?")
        self.assertEqual([s["kind"] for s in fr["_spans"] if s["kind"] == "sector"], ["sector"])
        ok = qframe.check_plan(fr, "kb_search", {"query": "food assistance for assets", "country": "SD", "publisher": "wfp"})
        self.assertIsNone(ok["action"])
        r = qframe.check_plan(fr, "kb_search", {"query": "assets", "country": "SD", "publisher": "wfp"})
        self.assertEqual(r["action"], "retry")
        self.assertIn("Put those words in the query", r["error"])
        r2 = qframe.check_plan(fr, "kb_search", {"query": "assets", "country": "SD", "publisher": "wfp"}, retried=True)
        self.assertEqual(r2["action"], "topic_clarify")

    def test_kb_search_binding_every_span_passes(self):
        fr = qframe.frame("List WFP activities that mention asset creation in Myanmar")
        r = qframe.check_plan(fr, "kb_search", {"query": "asset creation", "publisher": "wfp", "country": "MM", "limit": 10})
        self.assertIsNone(r["action"])

    def test_other_tools_keep_the_retry(self):
        fr = qframe.frame("How many WFP activities in Yemen are in implementation?")
        r = qframe.check_plan(fr, "count_activities", {"publisher": "wfp", "country_code": "YE"})
        self.assertEqual(r["action"], "retry")
        self.assertIn("status", r["error"])
