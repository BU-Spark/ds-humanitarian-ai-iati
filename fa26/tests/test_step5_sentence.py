"""Step 5 (2026-12-01): one plain sentence per answer, built from the plan line and the facts only. Every number in it
is a fact value, the number of facts, the list total, or a number already in the plan line. No API, no database."""
import sys
import unittest
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FA26 / "src"))
from tools import say  # noqa: E402

CASES = [
    ("count_activities", {"country_code": "HT"}, {"count": {"value": "65"}}, None, "The count of activities in Haiti is 65."),
    ("transaction_total", {"publisher": "oxfamus", "type_code": "4", "currency": "USD", "measure": "net"}, {"total": {"value": "3781832.44"}}, None,
     "The total net expenditure by Oxfam America in USD is 3,781,832.44."),
    ("transaction_total", {"publisher": "oxfamus", "type_code": "4", "currency": "USD"}, {"total": {"value": "3781832.44"}}, None,
     "The total positive expenditure by Oxfam America in USD is 3,781,832.44."),
    ("free_cypher", {}, {"total": {"value": "3130143643.75"}}, None, None),
    ("activities_per_publisher", {}, {"oxfamgb": {"value": "120"}, "oxfamus": {"value": "80"}, "wfp": {"value": "305"}}, None,
     "3 results for activities per publisher; the largest is WFP with 305."),
    ("kb_search", {"query": "cash", "country": "SO"}, {"a": {"value": "t1"}, "b": {"value": "t2"}}, 15,
     "15 activities match the keyword search for 'cash' in Somalia; the list below shows 2."),
    ("kb_search", {"query": "school meals", "country": "SO"}, {"a": {"value": "t1"}, "b": {"value": "t2"}, "c": {"value": "t3"}}, 1,
     "1 activity mentions every part of the keyword search for 'school meals' in Somalia; the list below shows the 3 closest matches."),
    ("rt_transaction_totals", {"publisher": "wfp", "country": "AF", "transaction_type": "Expenditure"},
     {"wfp [USD]": {"value": "10.5"}, "wfp [EUR]": {"value": "2"}}, None, None),
    ("date_extreme", {"which": "latest", "field": "last_updated", "publisher": "wfp"}, {"date": {"value": "2026-06-30"}}, None,
     "The latest update date by WFP is 2026-06-30."),
    ("count_transactions", {"sign": "negative"}, {"count": {"value": "-0"}}, None, None),
]


class Sentence(unittest.TestCase):
    def test_cases_and_number_lock(self):
        for tool, args, facts, lt, want in CASES:
            s = say.sentence(tool, args, facts, lt)
            if want:
                self.assertEqual(s, want)
            if s is None:
                continue
            self.assertTrue(s.endswith("."), s)
            self.assertTrue(say.lock_ok(s, tool, args, facts, lt), s)

    def test_amounts_in_different_currencies_are_never_compared(self):
        s = say.sentence("rt_transaction_totals", {"publisher": "wfp"}, {"wfp [USD]": {"value": "10"}, "wfp [EUR]": {"value": "20"}})
        self.assertIn("listed without comparison", s)
        self.assertNotIn("largest", s)

    def test_no_facts_no_sentence_and_digits_never_rounded(self):
        self.assertIsNone(say.sentence("count_activities", {}, {}))
        self.assertEqual(say.fmt("19149380438.35998"), "19,149,380,438.35998")
        self.assertEqual(say.fmt("-1234.5"), "-1,234.5")


class ReviewCases(unittest.TestCase):
    def test_no_sentence_when_it_could_mislead(self):
        self.assertIsNone(say.sentence("free_cypher", {}, {"AFG": {"value": "12"}}))                       # no plan line
        self.assertIsNone(say.sentence("date_extreme", {"which": "latest", "field": "end_actual", "publisher": "wfp"},
                                       {"date": {"value": None}}))                                          # missing date
        self.assertIsNone(say.sentence("top_funders", {"publisher": "wfp", "currency": "USD"}, {"GB-GOV-1 [USD]": {"value": "500"}}))
        self.assertIsNone(say.sentence("rt_transaction_totals", {"publisher": "wfp", "transaction_type": "Expenditure"},
                                       {"total": {"value": "10"}}))                                        # amount, no currency

    def test_count_never_gets_a_currency_and_ties_are_said(self):
        s = say.sentence("count_transactions", {"currency": "USD"}, {"count": {"value": "12"}})
        self.assertNotIn("12 USD", s)
        s = say.sentence("activities_per_publisher", {}, {"oxfamgb": {"value": "5"}, "wfp": {"value": "5"}})
        self.assertIn("shared by 2 results", s)

    def test_list_without_total_does_not_claim_a_match_count(self):
        s = say.sentence("rt_activities", {"country": "Mali"}, {f"a{i}": {"value": "t"} for i in range(50)})
        self.assertTrue(s.startswith("The list below shows 50 activities"), s)
        self.assertNotIn("match", s)


class IdentifierKeys(unittest.TestCase):
    def test_single_identifier_key_gets_no_sentence(self):
        self.assertIsNone(say.sentence("multi_publisher_participants", {"min_publishers": 2}, {"US-EIN-23-7069110": {"value": "49"}}))
        s = say.sentence("activities_with_location_per_publisher", {}, {"wfp": {"value": "82"}})
        self.assertEqual(s, "Activities with a location, per publisher: WFP with 82.")
        self.assertTrue(say.lock_ok("Organisations working with several publishers with at least 2 publishers: 49.",
                                    "multi_publisher_participants", {"min_publishers": 2}, {"count": {"value": "49"}}))
