"""Step 4 (2026-12-01): greetings, thanks, goodbyes and help questions get a fixed reply before the frame; a planner
abstain on words with nothing of the data gets the friendly off-topic wording. Data questions are never routed there.
Fake LLM, no API, no database. Texts are written for these tests (none from the benchmark or any frozen test set)."""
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
from tools import turns  # noqa: E402

SNAP = FA26 / "benchmark" / "snapshot"


class Classify(unittest.TestCase):
    def test_chat_turns(self):
        for t, k in [("hi", "greeting"), ("Hey there!", "greeting"), ("good evening, how are you doing?", "greeting"),
                     ("Bonjour, ça va ?", "greeting"), ("¡Buenas tardes!", "greeting"), ("ok", "thanks"), ("Thanks a lot!", "thanks"),
                     ("cheers, that helps", "thanks"), ("bye", "goodbye"), ("Thanks, bye!", "goodbye"), ("help", "help"),
                     ("What kind of questions can I ask?", "help"), ("what can you do?", "help"), ("How does this work?", "help"),
                     ("Hi! What can you do?", "help"), ("what's in this dataset?", "help"), ("que puedo preguntar?", "help")]:
            self.assertEqual(turns.classify(t), k, t)

    def test_data_turns_are_never_chat(self):
        for t in ["What can WFP fund in Haiti?", "Hi, how many activities target Mali?", "help me find WFP projects in Yemen",
                  "what can I ask about Somalia?", "Thanks, and how many in Haiti?", "OK so what about Yemen",
                  "Is there any data on 2021?", "Tell me about Oxfam GB", "How are funds split in Sudan?",
                  "ok, list them", "hello, total spend in USD?", "how are you funding Lebanon"]:
            self.assertIsNone(turns.classify(t), t)

    def test_benchmark_texts_unaffected_rule(self):
        # the gate scripts check the 60 regression and development texts; here only the rule shape: a span blocks chat
        self.assertIsNone(turns.classify("Hello WFP"))
        self.assertIsNone(turns.classify("help Somalia"))


@unittest.skipUnless(HAVE_DEPS, "fastapi / langgraph not installed")
class EngineAndServer(unittest.TestCase):
    AB = json.dumps({"status": "abstain", "reasons": ["NEEDS_DATA_MISSING"], "explanation": "Not about the data.", "tool": None})

    def post(self, q, replies):
        import server
        from ask import Engine
        server.THREADS = server.ThreadStore()
        server._engine = Engine(llm=FakeListChatModel(responses=replies), run_cypher=lambda c, p=None: [], snapshot_dir=SNAP)
        try:
            return TestClient(server.app).post("/api/ask", json={"question": q})
        finally:
            server._engine = None

    def test_greeting_needs_no_model_and_offers_examples(self):
        r = self.post("hi", [self.AB]).json()
        a = r["answer"]
        self.assertEqual((a["status"], a["chat"], a["model_calls"], a["reasons"]), ("abstain", "greeting", 0, []))
        self.assertEqual(r["thread"]["options"], turns.EXAMPLES)
        self.assertTrue(a["explanation"].endswith("?"))

    def test_off_topic_abstain_gets_friendly_wording_reason_kept(self):
        a = self.post("Tell me a joke", [self.AB]).json()["answer"]
        self.assertEqual((a["status"], a["reasons"], a["chat"], a["model_calls"]), ("abstain", ["NEEDS_DATA_MISSING"], "off_topic", 1))
        self.assertEqual(a["detail"], "Not about the data.")

    def test_data_abstain_keeps_its_own_text(self):
        ab = json.dumps({"status": "abstain", "reasons": ["outcomes_unavailable"], "explanation": "Outcomes are not in the data.", "tool": None})
        a = self.post("Did WFP reduce hunger in Mali?", [ab]).json()["answer"]
        self.assertIsNone(a["chat"])
        self.assertEqual(a["explanation"], "Outcomes are not in the data.")

    def test_short_input_is_allowed_blank_is_not(self):
        self.assertEqual(self.post("ok", [self.AB]).json()["answer"]["chat"], "thanks")
        self.assertEqual(self.post("   ", [self.AB]).status_code, 422)


@unittest.skipUnless(HAVE_DEPS, "fastapi / langgraph not installed")
class OffTopicIsNarrow(unittest.TestCase):
    def eng(self, replies):
        from ask import Engine
        return Engine(llm=FakeListChatModel(responses=replies), run_cypher=lambda c, p=None: [], snapshot_dir=SNAP)

    def ab(self, reason):
        return json.dumps({"status": "abstain", "reasons": [reason], "explanation": "planner text", "tool": None})

    def test_follow_ups_and_questions_about_the_data_keep_the_planner_text(self):
        a = self.eng([self.ab("NEEDS_DATA_MISSING")]).ask("How many WFP activities per year?", frame_text="and by year?",
                                                           prior_texts=["How many WFP activities target Mali?"])
        self.assertIsNone(a["chat"])
        for q in ("is the data reliable?", "where does this data come from?", "can you export this as csv?"):
            self.assertIsNone(self.eng([self.ab("NEEDS_DATA_MISSING")]).ask(q)["chat"], q)

    def test_only_a_plain_not_about_the_data_reason_gets_off_topic(self):
        self.assertIsNone(self.eng([self.ab("outcomes_unavailable")]).ask("did the programs work?")["chat"])
        self.assertEqual(self.eng([self.ab("NEEDS_DATA_MISSING")]).ask("Tell me a joke")["chat"], "off_topic")

    def test_ok_right_after_a_clarify_goes_to_the_planner(self):
        cl = json.dumps({"status": "clarify", "reasons": ["CURRENCY_BASIS_REQUIRED"], "explanation": "Which currency?", "tool": None})
        e = self.eng([cl])
        a = e.ask("ok", after_clarify=True)
        self.assertEqual((a["chat"], a["model_calls"]), (None, 1))
        self.assertEqual(self.eng([cl]).ask("ok")["chat"], "thanks")

    def test_goodbye_makes_no_storage_claim(self):
        self.assertNotIn("browser", turns.REPLIES["goodbye"])
        for t in ("thank u", "cheers mate", "who made you?"):
            self.assertIsNotNone(turns.classify(t), t)
