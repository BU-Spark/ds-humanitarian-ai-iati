"""Tier 1 of the 2026-12-03 review: answers that state the right number for a different question (QF-14..QF-19).
Written from the review findings, not from the frozen exam. Fake model, fake database."""
import json
import sys
import unittest
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
for p in (FA26 / "web", FA26 / "src"):
    sys.path.insert(0, str(p))
from tools import qframe, contract  # noqa: E402

try:
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    import langgraph  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False
SNAP = FA26 / "benchmark" / "snapshot"


def plan(tool, args, cypher=""):
    return json.dumps({"status": "answer", "tool": tool, "args": args, "cypher": cypher, "explanation": "x"})


class YearBinding(unittest.TestCase):          # QF-14
    def span(self, q):
        return [s for s in qframe.frame(q)["_spans"] if s["kind"] == "year"][0]

    def test_in_a_year_needs_both_bounds(self):
        q = "How much did WFP spend in USD in 2022?"
        y = self.span(q)
        v = lambda a: qframe.plan_view("transaction_total", a)                      # noqa: E731
        self.assertFalse(qframe.is_bound(y, v({"date_from": "2022-01-01"}), q))
        self.assertTrue(qframe.is_bound(y, v({"date_from": "2022-01-01", "date_to": "2023-01-01"}), q))
        r = lambda a: qframe.plan_view("rt_transaction_totals", a)                  # noqa: E731
        self.assertFalse(qframe.is_bound(y, r({"year_from": 2022}), q))
        self.assertTrue(qframe.is_bound(y, r({"year_from": 2022, "year_to": 2022}), q))
        fv = lambda c: qframe.plan_view("free_cypher", {}, c)                       # noqa: E731
        self.assertFalse(qframe.is_bound(y, fv("MATCH (t:Transaction) WHERE t.date.year >= 2022 RETURN 1"), q))
        self.assertTrue(qframe.is_bound(y, fv("MATCH (t:Transaction) WHERE t.date.year = 2022 RETURN 1"), q))

    def test_year_range_ends_bind_one_side_each(self):
        q = "How many activities per publisher started in 2020 through 2025 inclusive?"
        v = qframe.plan_view("activities_per_publisher", {"start_from": "2020-01-01", "start_to": "2026-01-01"})
        for y in [s for s in qframe.frame(q)["_spans"] if s["kind"] == "year"]:
            self.assertTrue(qframe.is_bound(y, v, q), y)

    def test_sector_full_name_match_in_free_cypher_is_bound(self):
        q = "How many activities are classified under Food assistance?"
        sec = [x for x in qframe.frame(q)["_spans"] if x["kind"] == "sector"][0]
        fv = lambda c: qframe.plan_view("free_cypher", {}, c)                       # noqa: E731
        self.assertTrue(qframe.is_bound(sec, fv("MATCH (a)-[:CLASSIFIED_AS]->(s:Sector) WHERE toLower(s.name) CONTAINS 'food assistance' RETURN 1"), q))
        self.assertFalse(qframe.is_bound(sec, fv("MATCH (a)-[:CLASSIFIED_AS]->(s:Sector) WHERE toLower(s.name) CONTAINS 'food' RETURN 1"), q))

    def test_sdg_coded_as_sector_is_bound_through_the_sdg_node(self):
        q = "How many activities contribute to Zero hunger?"
        sp = [x for x in qframe.frame(q)["_spans"] if x["kind"] in ("sector", "sdg")][0]
        v = qframe.plan_view("free_cypher", {}, "MATCH (a:Activity)-[:CONTRIBUTES_TO]->(g:SDG {sdg_key: '2:2'}) RETURN 1")
        self.assertTrue(qframe.is_bound(sp, v, q))
        v2 = qframe.plan_view("free_cypher", {}, "MATCH (a:Activity)-[:CONTRIBUTES_TO]->(g:SDG {sdg_key: '2:17'}) RETURN 1")
        self.assertFalse(qframe.is_bound(sp, v2, q))

    def test_open_range_wording_allows_one_side(self):
        for q, a in (("How much did WFP spend in USD since 2022?", {"date_from": "2022-01-01"}),
                     ("How many WFP transactions were dated before 2022?", {"date_to": "2022-01-01"})):
            self.assertTrue(qframe.is_bound(self.span(q), qframe.plan_view("transaction_total", a), q), q)


class ScalarRename(unittest.TestCase):         # QF-16
    def test_only_scalar_tools_are_renamed(self):
        one = {"US-EIN-23-7069110": {"value": 41, "evidence": []}}
        self.assertEqual(contract.normalise_facts(one, "How many organisations work with both?", tool="shared_partners"), one)
        self.assertEqual(list(contract.normalise_facts({"n": {"value": 3}}, "How many activities?", tool="count_activities")), ["count"])
        cur = {"XM-DAC-302 [USD]": {"value": 5}}
        self.assertEqual(contract.normalise_facts(cur, "What is the largest total?", tool="free_cypher"), cur)


class Coverage(unittest.TestCase):             # QF-17
    def test_template_rejects_non_hotspot_country(self):
        from tools import templates
        from tools.adapter import is_coverage_error
        with self.assertRaises(ValueError) as e:
            templates.validate_args("count_activities", {"country_code": "KE"})
        self.assertTrue(is_coverage_error(e.exception))
        templates.validate_args("count_activities", {"country_code": "SO"})


@unittest.skipUnless(HAVE, "langgraph not installed")
class EngineRules(unittest.TestCase):
    def make(self, responses, rows):
        from ask import Engine
        calls = []

        def run(q, p=None):
            calls.append((q, p))
            return [dict(r) for r in rows]
        return Engine(llm=FakeListChatModel(responses=responses), run_cypher=run, snapshot_dir=SNAP), calls

    def test_still_unbound_value_is_asked_not_dropped(self):        # QF-15
        eng, _ = self.make([plan("transaction_total", {"publisher": "oxfamgb", "type_code": "4", "currency": "GBP"})] * 3,
                           [{"key": "total", "value": 524875177, "evidence": ["nodes_transactions.csv:row:1"]}])
        out = eng.ask("How much did Oxfam GB spend in Somalia in GBP?")
        self.assertEqual((out["status"], out["reasons"], out["facts"]), ("clarify", ["filter_unsupported"], {}))
        self.assertIn("'somalia' (country)", out["explanation"])

    def test_shared_partners_is_one_definition(self):               # QF-18
        from unittest import mock
        res = {"tool": "rt_shared_partners", "params": {}, "measure": None, "cypher": "", "coverage": "", "raw": {},
               "rows": [{"key": "XM-DAC-5", "value": 75, "evidence": ["nodes_activities.csv:row:1"]}]}
        with mock.patch("ask.run_any", return_value=res) as run:
            eng, _ = self.make([plan("shared_partners", {"publisher_a": "oxfamgb", "publisher_b": "wfp"})], [])
            out = eng.ask("Which organisations work with both Oxfam GB and WFP?")
        self.assertEqual(run.call_args[0][1:], ("rt_shared_partners", {"publishers": ["oxfamgb", "wfp"]}))
        self.assertEqual((out["status"], out["tool"], len(out["facts"])), ("answer", "rt_shared_partners", 1))
        self.assertTrue(any("rewritten to rt_shared_partners" in c for c in out["checks"]))

    def test_no_rows_is_a_no_match_answer_without_retry(self):       # QF-19
        eng, calls = self.make([plan("top_funders", {"publisher": "oxfamus"})] * 3, [])
        out = eng.ask("Who funds Oxfam America activities?")
        self.assertEqual((out["status"], out["facts"], out["no_match"], out["model_calls"], out["error"]),
                         ("answer", {}, True, 1, None))

    def test_exhausted_retries_abstain(self):                         # QF-19 / ANS-4
        eng, _ = self.make(["not json"] * 3, [])
        out = eng.ask("How many WFP activities are there?")
        self.assertEqual((out["status"], out["reasons"], out["facts"]), ("abstain", ["checks_failed"], {}))

    def test_ignored_non_hotspot_country_is_a_coverage_abstain(self):  # QF-17
        eng, calls = self.make([plan("count_activities", {"publisher": "wfp"})] * 3,
                               [{"key": "count", "value": 122, "evidence": ["nodes_activities.csv:row:1"]}])
        out = eng.ask("How many WFP activities target Kenya?")
        self.assertEqual((out["status"], out["reasons"], out["model_calls"], calls), ("abstain", ["coverage_unavailable"], 0, []))
        self.assertTrue(out["explanation"].startswith("Kenya is not one of the hotspot countries"))

    def test_donor_country_is_not_a_location(self):
        eng, _ = self.make([plan("count_activities", {})], [{"key": "count", "value": 3, "evidence": ["nodes_activities.csv:row:1"]}])
        self.assertNotIn("coverage_unavailable", eng.ask("How much did the Netherlands give?")["reasons"])
        eng, calls = self.make([plan("count_activities", {"publisher": "wfp", "country_code": "SO"})] * 3,
                               [{"key": "count", "value": 3, "evidence": ["nodes_activities.csv:row:1"]}])
        out = eng.ask("How many WFP activities target Kenya and Somalia?")        # Kenya ignored by the plan
        self.assertEqual((out["status"], out["reasons"]), ("abstain", ["coverage_unavailable"]))

    def test_zero_without_evidence_is_not_an_answer(self):            # W2
        eng, _ = self.make([plan("free_cypher", {}, "MATCH (a:Activity {publisher:'wfp'}) RETURN 'count' AS key, 0 AS value, [] AS evidence")] * 3,
                           [{"key": "count", "value": 0, "evidence": []}])
        out = eng.ask("How many WFP activities are there?")
        self.assertNotEqual(out["status"], "answer")


class Cache(unittest.TestCase):
    def test_bounded(self):
        from ask import BoundedCache
        c = BoundedCache(3)
        for i in range(5):
            c[i] = i
        self.assertEqual(list(c), [2, 3, 4])
        c[3] = 9
        self.assertEqual((list(c), c[3]), ([2, 3, 4], 9))

    @unittest.skipUnless(HAVE, "langgraph not installed")
    def test_second_ask_reuses_plan_and_rows(self):
        from ask import Engine
        calls = []

        def run(q, p=None):
            calls.append(q)
            return [{"key": "count", "value": 3, "evidence": ["nodes_activities.csv:row:1"]}]
        eng = Engine(llm=FakeListChatModel(responses=[plan("count_activities", {"publisher": "wfp"})]), run_cypher=run,
                     snapshot_dir=SNAP, cache=True)
        a, b = eng.ask("How many WFP activities are there?"), eng.ask("How many WFP activities are there?")
        self.assertEqual((a["facts"], a["model_calls"]), (b["facts"], 1))
        self.assertEqual((b["model_calls"], b["cache"]), (0, {"plan": True, "result": True}))
