"""Step 6 (2026-12-01): answers to a clarify fill slots that accumulate across turns; the same slot is overwritten; a
turn that is not only a slot answer starts a new subject. Fake LLM, no API, no database."""
import json
import sys
import unittest
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
for p in (FA26 / "web", FA26 / "src"):
    sys.path.insert(0, str(p))
try:
    from fastapi.testclient import TestClient
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    import langgraph  # noqa: F401
    HAVE_DEPS = True
except ImportError:
    HAVE_DEPS = False
from threads import parse_slots, compose  # noqa: E402

SNAP = FA26 / "benchmark" / "snapshot"


class Slots(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_slots("I mean expenditure"), {"measure": "expenditure"})
        self.assertEqual(parse_slots("In USD"), {"currency": "USD"})
        self.assertEqual(parse_slots("Across all dates"), {"period": "across all dates"})
        self.assertEqual(parse_slots("expenditure in GBP"), {"measure": "expenditure", "currency": "GBP"})
        self.assertEqual(parse_slots("I mean Oxfam America"), {"organisation": "Oxfam America"})
        for t in ("and in Mali?", "How many in 2021?", "ok", "In 2020 and 2021", "expenditure for school meals",
                  "no USD", "not expenditure", "expenditure by year", "USD by year"):
            self.assertIsNone(parse_slots(t), t)

    def test_answer_must_fill_the_asked_slot(self):
        self.assertIsNone(parse_slots("In 2021", ["currency"]))
        self.assertEqual(parse_slots("In 2021", ["period"]), {"period": "in 2021"})

    def test_compose_replaces_never_repeats(self):
        self.assertEqual(compose("How much did WFP spend in Mali in 2020?", {"period": "in 2021"}), "How much did WFP spend in Mali in 2021?")
        self.assertEqual(compose("Total WFP expenditure in USD?", {"currency": "GBP"}), "Total WFP expenditure in GBP?")
        self.assertEqual(compose("How much did WFP spend recently?", {"period": "in 2021"}), "How much did WFP spend in 2021?")
        self.assertIsNone(compose("How much did Oxfam Novib spend?", {"organisation": "Oxfam GB"}))
        self.assertIsNone(compose("How many activities target DRC?", {"country": "Democratic Republic of the Congo"}))
        self.assertIsNone(compose("How much did WFP spend in Mali?", {"organisation": "Oxfam GB"}))

    def test_compose(self):
        self.assertEqual(compose("How much did WFP spend in Mali?", {"measure": "expenditure", "currency": "USD", "period": "in 2021"}),
                         "How much did WFP spend in Mali, counting expenditure, in USD, in 2021?")
        self.assertEqual(compose("How many Oxfam activities target Yemen?", {"organisation": "Oxfam GB"}),
                         "How many Oxfam GB activities target Yemen?")


@unittest.skipUnless(HAVE_DEPS, "fastapi / langgraph not installed")
class Dialogue(unittest.TestCase):
    def test_slots_accumulate_overwrite_and_clear(self):
        import server
        from ask import Engine
        cl = lambda r: json.dumps({"status": "clarify", "reasons": [r], "explanation": "x", "tool": None})
        server.THREADS = server.ThreadStore()
        server._engine = Engine(llm=FakeListChatModel(responses=[cl("FUNDING_DEFINITION_REQUIRED"), cl("CURRENCY_BASIS_REQUIRED"),
                                                                 cl("CURRENCY_BASIS_REQUIRED"), cl("PERIOD_REQUIRED"), cl("PERIOD_REQUIRED"),
                                                                 json.dumps({"status": "abstain", "reasons": ["NEEDS_DATA_MISSING"],
                                                                             "explanation": "x", "tool": None})]),
                                run_cypher=lambda c, p=None: [], snapshot_dir=SNAP)
        c = TestClient(server.app)
        try:
            r = c.post("/api/ask", json={"question": "How much did WFP spend in Mali?"}).json(); tid = r["thread"]["id"]
            say = lambda q: c.post("/api/ask", json={"question": q, "thread_id": tid}).json()["thread"]["standalone"]
            self.assertEqual(say("I mean expenditure"), "How much did WFP spend in Mali, counting expenditure?")
            self.assertEqual(say("In USD"), "How much did WFP spend in Mali, counting expenditure, in USD?")
            self.assertEqual(say("In GBP"), "How much did WFP spend in Mali, counting expenditure, in GBP?")     # overwrite
            self.assertEqual(say("In 2021"), "How much did WFP spend in Mali, counting expenditure, in GBP, in 2021?")
            st = say("How many activities target Haiti?")                                                     # new subject
            self.assertEqual(st, "How many activities target Haiti?")
            self.assertEqual(server.THREADS.get(tid, next(iter(c.cookies.values())))["slots"], {})
        finally:
            server._engine = None
