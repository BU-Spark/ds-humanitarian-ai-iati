"""Step 1 (2026-12-01): a reply holding several plans, misspelled verbs, 'I mean ...', vague period words.
Fake LLM, stub run_cypher; no API, no DB. All question texts are written for these tests (none from the benchmark)."""
import json
import sys
import unittest
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FA26 / "src"))
try:
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    import langgraph  # noqa: F401
    HAVE_LANGGRAPH = True
except ImportError:
    HAVE_LANGGRAPH = False
from ask import parse_plan  # noqa: E402
from tools import qframe  # noqa: E402

FIRST = {"status": "answer", "explanation": "a", "tool": "transaction_total",
         "args": {"publisher": "wfp", "type_code": "4", "currency": "USD"}, "cypher": ""}
SECOND = {"status": "answer", "explanation": "b", "tool": "rt_transaction_totals",
          "args": {"publisher": "wfp", "country": "AF", "transaction_type": "Expenditure", "currency": "USD"}, "cypher": ""}
TWO_PLANS = json.dumps(FIRST) + "\n\nWait, that tool has no country filter. Let me use another one.\n\n" + json.dumps(SECOND)


class ParseTests(unittest.TestCase):
    def test_one_object_parses_as_before(self):
        info = {}
        out = parse_plan('Plan: {"status":"clarify","reasons":["funding_scope"],"explanation":"x","tool":null} done', info=info)
        self.assertEqual(out[:4], ("clarify", ["funding_scope"], "x", None))
        self.assertEqual(info, {})

    def test_two_plans_take_the_last(self):
        info = {}
        st, reasons, expl, tool, args, cy = parse_plan(TWO_PLANS, info=info)
        self.assertEqual((st, tool, args["country"], expl), ("answer", "rt_transaction_totals", "AF", "b"))
        self.assertEqual(info, {"plans_in_reply": 2})

    def test_inner_args_dict_is_never_taken_as_a_plan(self):
        with self.assertRaises(ValueError):
            parse_plan('{"status":"answer","tool":"x","args":{"publisher":"wfp"} broken {"publisher":"wfp"} end')

    def test_quoted_fragment_is_not_a_plan(self):
        # a status-only fragment in prose never replaces the plan: the one whole plan is used
        info = {}
        out = parse_plan('{"status":"answer","tool":"t","args":{"a":1},"explanation":"x"} Note: {"status": "abstain"}', info=info)
        self.assertEqual((out[0], out[3], info), ("answer", "t", {"plans_in_reply": 1}))
        with self.assertRaises(ValueError):       # fragments only: still unparseable, so the router retries
            parse_plan('Thinking {"status": "abstain"} and {"status": "answer"} {bad')

    def test_no_object_at_all_behaves_as_before(self):
        self.assertEqual(parse_plan("no plan here {not json")[3], None)   # no closing brace: empty plan, as before
        with self.assertRaises(ValueError):
            parse_plan("no plan here {not json}")                         # an unparseable object still raises


class WordListTests(unittest.TestCase):
    def frame(self, q, prior=None):
        fr = qframe.frame(q, prior)
        return fr, qframe.gate(fr)[0]

    def test_misspelled_receive_is_not_a_topic(self):
        for q in ("Afghanistan recieve how much in 2021?", "How much did Somalia recive in 2022?", "How much did Haiti get in 2020?"):
            fr, cl = self.frame(q)
            self.assertEqual((fr["intent"], fr["topic"], cl), ("aggregate", None, None), q)
        fr, _ = self.frame("Afghanistan recieve how much in 2021?")
        self.assertIn(2021, [s["value"] for s in fr["structured_spans"] if s["kind"] == "year"])

    def test_i_mean_is_not_an_aggregate_word(self):
        self.assertEqual(qframe.intent_of("I mean expenditure"), "lookup")
        self.assertEqual(qframe.intent_of("You mean disbursements?"), "lookup")
        self.assertEqual(qframe.intent_of("What is the mean transaction value for WFP?"), "aggregate")
        fr, cl = self.frame("I mean expenditure")
        self.assertEqual((fr["topic"], cl), (None, None))

    def test_vague_period_asks_for_the_period(self):
        for q in ("What is the sum of recent transactions?", "How much did WFP spend recently?",
                  "How much did Oxfam GB spend in the last few months?", "What is the total of the transactions within recent months"):
            fr, cl = self.frame(q)
            self.assertIsNone(fr["topic"], q)
            self.assertEqual(cl["reasons"], ["PERIOD_REQUIRED"], q)
            self.assertTrue(cl["explanation"].endswith("?"), q)

    def test_most_recent_is_a_date_extreme_not_a_vague_period(self):
        for q in ("What is the most recent transaction for WFP?", "When was the most recent Oxfam GB activity started?"):
            fr, cl = self.frame(q)
            self.assertEqual((fr["vague_period"], fr["topic"], cl), ([], None, None), q)
        fr, cl = self.frame("What is the sum of the recent transactions?")
        self.assertEqual(cl["reasons"], ["PERIOD_REQUIRED"])

    def test_vague_period_french_spanish_and_follow_up(self):
        for q in ("Combien WFP a-t-il dépensé récemment ?", "¿Cuánto gastó WFP recientemente?"):
            fr, cl = self.frame(q)
            self.assertEqual((fr["topic"], cl["reasons"]), (None, ["PERIOD_REQUIRED"]), q)
        fr, cl = self.frame("and recently in Mali?", ["How much did WFP spend in 2021?"])
        self.assertEqual((fr["intent"], cl["reasons"]), ("aggregate", ["PERIOD_REQUIRED"]))

    def test_vague_period_with_a_year_or_a_topic_or_a_list(self):
        fr, cl = self.frame("How much did WFP spend recently in 2021?")
        self.assertIsNone(cl)                                    # the year fixes the period
        fr, cl = self.frame("How many recent seed fair projects in Mali?")
        self.assertEqual(cl["reasons"], ["topic_scope"])         # the topic is asked about first
        fr, cl = self.frame("List recent WFP activities in Mali")
        self.assertIsNone(cl)                                    # lists go to the planner
        for q in ("What is the latest transaction date for WFP?", "Which activities are currently active in Mali?"):
            self.assertEqual(self.frame(q)[0]["vague_period"], [], q)   # latest / currently keep their fixed meaning


@unittest.skipUnless(HAVE_LANGGRAPH, "langgraph not installed")
class EngineTests(unittest.TestCase):
    def make(self, responses, rows):
        from ask import Engine
        calls = []

        def fake_cypher(q, params=None):
            calls.append((q, params)); return [dict(r) for r in rows]
        return Engine(llm=FakeListChatModel(responses=responses), run_cypher=fake_cypher,
                      snapshot_dir=FA26 / "benchmark" / "snapshot"), calls

    def test_two_plan_reply_runs_the_last_plan_with_checks(self):
        # rt_* tools open their own database session, so the engine test uses a template tool (stub run_cypher)
        a = {"status": "answer", "explanation": "a", "tool": "count_transactions", "args": {"publisher": "wfp"}, "cypher": ""}
        b = {"status": "answer", "explanation": "b", "tool": "count_transactions",
             "args": {"publisher": "wfp", "country_code": "AF"}, "cypher": ""}
        reply = json.dumps(a) + "\n\nWait, Afghanistan is missing.\n\n" + json.dumps(b)
        rows = [{"key": "count", "value": 7, "evidence": ["nodes_transactions.csv:row:2"]}]
        eng, calls = self.make([reply], rows)
        out = eng.ask("How many WFP transactions target Afghanistan?")
        self.assertEqual((out["status"], out["tool"], out["args"].get("country_code"), out["model_calls"], len(calls)),
                         ("answer", "count_transactions", "AF", 1, 1))
        self.assertEqual(out["facts"]["count"]["value"], "7")
        self.assertTrue(any("2 plan object(s) found" in c for c in out["checks"]))

    def test_unparseable_retry_names_the_problem(self):
        good = json.dumps({"status": "clarify", "reasons": ["funding_scope"], "explanation": "Which measure?", "tool": None})
        eng, _ = self.make(["not json at all {", good], [])
        out = eng.ask("How much did WFP spend in Mali in USD?")
        self.assertEqual((out["status"], out["model_calls"]), ("clarify", 2))

    def test_vague_period_clarify_needs_no_model_call(self):
        eng, calls = self.make([json.dumps(FIRST)], [])
        out = eng.ask("How much did WFP spend recently?")
        self.assertEqual((out["status"], out["reasons"], out["model_calls"], calls), ("clarify", ["PERIOD_REQUIRED"], 0, []))


if __name__ == "__main__":
    unittest.main()
