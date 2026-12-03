"""QF-21 (2026-12-03): the planner names the intent, fixed replies answer chat, dataset_scope answers questions about the
dataset from the pinned files, and no fact without evidence is an answer. Written from the live findings ("What
countries do you have?" listed 13 names with no evidence; "Wasup" got the off-topic reply), not from the frozen exam."""
import csv
import json
import sys
import unittest
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
for p in (FA26 / "web", FA26 / "src"):
    sys.path.insert(0, str(p))
from tools import adapter, qframe  # noqa: E402

try:
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    import langgraph  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False
SNAP = FA26 / "benchmark" / "snapshot"


def plan(tool, args, intent="data", status="answer", cypher="", reasons=None):
    return json.dumps({"status": status, "intent": intent, "reasons": reasons or [], "tool": tool, "args": args,
                       "cypher": cypher, "explanation": "x"})


class Scope(unittest.TestCase):
    def test_countries_cite_their_rows(self):
        res = adapter.run_any(None, "dataset_scope", {"what": "countries"})
        with (SNAP / "nodes_countries.csv").open(encoding="utf-8") as fh:
            want = {r["code"]: r["name"] for r in csv.DictReader(fh)}
        self.assertEqual({r["key"]: r["value"] for r in res["rows"]}, want)
        self.assertTrue(all(r["evidence"] for r in res["rows"]))

    def test_totals_and_years(self):
        import dataset
        m = dataset.manifest(SNAP)
        n = adapter.run_any(None, "dataset_scope", {"what": "activities"})["rows"]
        self.assertEqual((n[0]["key"], n[0]["value"]), ("count", m["files"]["nodes_activities.csv"]["rows"]))
        yrs = {r["key"]: r["value"] for r in adapter.run_any(None, "dataset_scope", {"what": "years"})["rows"]}
        self.assertEqual(set(yrs), {"earliest_start", "latest_end"})
        self.assertLess(yrs["earliest_start"], yrs["latest_end"])
        with self.assertRaises(ValueError):
            adapter.run_any(None, "dataset_scope", {"what": "weather"})

    def test_sectors_and_organisation_types(self):
        sec = adapter.run_any(None, "dataset_scope", {"what": "sectors"})["rows"]
        with (SNAP / "nodes_sectors.csv").open(encoding="utf-8") as fh:
            self.assertEqual(len(sec), sum(1 for _ in csv.DictReader(fh)))
        org = adapter.run_any(None, "dataset_scope", {"what": "organisations"})["rows"]
        with (SNAP / "nodes_organisations.csv").open(encoding="utf-8") as fh:
            self.assertEqual(sum(r["value"] for r in org), sum(1 for _ in csv.DictReader(fh)))
        self.assertTrue(all(len(r["evidence"]) == r["value"] for r in org))
        self.assertNotIn("Private Sector", {r["key"] for r in org})          # none in this dataset: the answer says so

    def test_in_catalogue(self):
        self.assertIn("dataset_scope(", adapter.catalog_all())

    def test_coverage_wording_is_a_location(self):
        self.assertTrue(qframe.located("kenya", "Do you have any data on Kenya?"))
        self.assertTrue(qframe.located("ethiopia", "Is Ethiopia included?"))
        self.assertFalse(qframe.located("netherlands", "How much did the Netherlands give?"))


@unittest.skipUnless(HAVE, "langgraph not installed")
class Engine(unittest.TestCase):
    def make(self, responses, rows=()):
        from ask import Engine as E
        calls = []

        def run(q, p=None):
            calls.append(q)
            return [dict(r) for r in rows]
        return E(llm=FakeListChatModel(responses=responses), run_cypher=run, snapshot_dir=SNAP), calls

    def test_greeting_intent_gets_the_greeting_reply(self):
        eng, _ = self.make([plan(None, {}, intent="greeting", status="abstain")])
        out = eng.ask("Wasup")
        self.assertEqual((out["status"], out["chat"], out["facts"]), ("abstain", "greeting", {}))
        self.assertNotIn("outside what I can help", out["explanation"])

    def test_greeting_intent_with_a_data_span_is_not_chat(self):
        eng, _ = self.make([plan(None, {}, intent="greeting", status="abstain", reasons=["NEEDS_DATA_MISSING"])])
        out = eng.ask("hey, how many WFP activities are in Mali?")
        self.assertIsNone(out["chat"])

    def test_named_country_gets_a_reply_about_it(self):
        eng, _ = self.make([plan(None, {}, intent="greeting", status="abstain")])
        out = eng.ask("Can I ask something about Haiti?")
        self.assertEqual((out["status"], out["chat"], out["facts"]), ("abstain", "mention", {}))
        self.assertTrue(out["explanation"].startswith("Yes. Haiti is one of the"))
        self.assertIn("How many activities target Haiti?", out["options"])

    def test_interjection_is_not_a_topic(self):
        fr = qframe.frame("hey, how many WFP activities are in Mali?")
        self.assertIsNone(fr["topic"])

    def test_scope_question_uses_the_files(self):
        eng, calls = self.make([plan("dataset_scope", {"what": "countries"}, intent="scope")])
        out = eng.ask("What countries do you have?")
        self.assertEqual((out["status"], len(out["facts"]), calls), ("answer", 13, []))
        self.assertTrue(all(f["evidence"] for f in out["facts"].values()))

    def test_only_answered_plans_are_cached(self):
        from ask import Engine as E
        eng = E(llm=FakeListChatModel(responses=[plan(None, {}, intent="data", status="abstain", reasons=["NEEDS_DATA_MISSING"]),
                                                 plan("dataset_scope", {"what": "sectors"}, intent="scope")]),
                run_cypher=lambda q, p=None: [], snapshot_dir=SNAP, cache=True)
        a = eng.ask("What sector do you have?")
        b = eng.ask("What sector do you have?")
        self.assertEqual((a["status"], b["status"], b["model_calls"]), ("abstain", "answer", 1))

    def test_free_cypher_without_evidence_is_never_an_answer(self):
        q = "MATCH (c:Country) RETURN c.code AS key, c.name AS value, [] AS evidence"
        eng, _ = self.make([plan("free_cypher", {}, cypher=q)] * 3, rows=[{"key": "AF", "value": "Afghanistan", "evidence": []}])
        out = eng.ask("What countries do you have?")
        self.assertNotEqual(out["status"], "answer")
        self.assertEqual(out["facts"], {})

    def test_outside_country_coverage_question_abstains_without_a_model_call(self):
        eng, calls = self.make([plan("count_activities", {})] * 3)
        out = eng.ask("Do you have any data on Kenya?")
        self.assertEqual((out["status"], out["reasons"], out["model_calls"]), ("abstain", ["coverage_unavailable"], 0))


class Overlap(unittest.TestCase):           # 2026-12-03 decision on PR #10: state the pass-through, subtract nothing
    def setUp(self):
        import importlib.util
        sys.path.insert(0, str(FA26 / "retrieval"))
        spec = importlib.util.spec_from_file_location("iati_retrieval_tools_test", FA26 / "retrieval" / "tools.py")
        self.rt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.rt)

    def test_note_states_measured_overlap_only_across_publishers(self):
        from unittest import mock
        rows = [{"provider": "wfp", "reported_by": "oxfamgb", "currency": "GBP", "amount": 199548739.0, "n_transactions": 225}]
        with mock.patch.object(self.rt, "cross_publisher_funding", return_value={"rows": rows}):
            n = self.rt._overlap_note(None, ["Incoming Funds"])
            self.assertIn("GBP 199,548,739.00", n)
            self.assertIn("counts it twice", n)
            self.assertEqual(self.rt._overlap_note("oxfamgb", ["Incoming Funds"]), "")      # one publisher: no overlap
            self.assertEqual(self.rt._overlap_note(None, ["Expenditure"]), "")
            self.assertEqual(self.rt._overlap_note(None, ["Incoming Funds"], currency="USD"), "")
        with mock.patch.object(self.rt, "cross_publisher_funding", side_effect=ConnectionError("down")):
            self.assertEqual(self.rt._overlap_note(None, ["Incoming Funds"]), "")
