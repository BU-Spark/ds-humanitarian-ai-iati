"""Answer confirmation (2026-12-01): after an answer with a dashboard the page asks "Is this what you were looking
for?". A click and a typed reply are the same turn and are recognised by the same rule: yes opens that answer's full
dashboard, no asks what should change, "no, <change>" is a follow-up. Fake LLM, no API, no database."""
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
from threads import confirm_reply, confirm_offered  # noqa: E402

SNAP = FA26 / "benchmark" / "snapshot"


class Recognise(unittest.TestCase):
    def test_yes(self):
        for t in ("Yes, open the dashboard", "yes", "Yes!", "yep", "that's it", "correct", "show me the dashboard", "right"):
            self.assertEqual(confirm_reply(t), ("yes", None), t)

    def test_no_and_refine(self):
        for t in ("Not quite", "no", "nope", "not really", "that's not it"):
            self.assertEqual(confirm_reply(t), ("no", None), t)
        self.assertEqual(confirm_reply("not quite, I meant Mali"), ("refine", "Mali"))
        self.assertEqual(confirm_reply("No, how many in Somalia?"), ("refine", "how many in Somalia?"))
        self.assertEqual(confirm_reply("wrong, use GBP"), ("refine", "GBP"))

    def test_other_turns_are_not_confirmations(self):
        for t in ("ok", "perfect", "How many in Mali?", "Nothing else", "and for WFP?"):
            self.assertIsNone(confirm_reply(t), t)
        for t in ("no thanks", "no worries", "nah its fine", "No, that is fine", "not now"):
            self.assertEqual(confirm_reply(t), ("dismiss", None), t)
        self.assertEqual(confirm_reply("wrong country"), ("no", None))
        self.assertEqual(confirm_reply("yes but in GBP"), ("refine", "in GBP"))
        for t in ("sure", "ok yes", "yes please", "oui", "sí", "exactly right"):
            self.assertEqual(confirm_reply(t), ("yes", None), t)

    def test_offered_only_for_dashboard_answers(self):
        base = {"status": "answer", "facts": {"count": {"value": "1"}}, "tool": "count_activities"}
        self.assertTrue(confirm_offered(base))
        for extra in ({"tool": "kb_search"}, {"error": "x"}, {"unavailable": "database"}, {"facts": {}}, {"status": "clarify"}, {"chat": "help"}):
            self.assertFalse(confirm_offered({**base, **extra}), extra)


@unittest.skipUnless(HAVE_DEPS, "fastapi / langgraph not installed")
class Flow(unittest.TestCase):
    def setUp(self):
        import server
        from ask import Engine
        self.server = server
        plan = lambda **a: json.dumps({"status": "answer", "tool": "count_activities", "args": a, "explanation": "x"})
        rows = [{"key": "count", "value": 7, "evidence": ["nodes_activities.csv:row:2"]}]
        server.THREADS = server.ThreadStore()
        self.calls = []
        server._engine = Engine(llm=FakeListChatModel(responses=[plan(country_code="HT"), plan(country_code="SO"), plan(country_code="SO")]),
                                run_cypher=lambda c, p=None: (self.calls.append(c), [dict(r) for r in rows])[1], snapshot_dir=SNAP)
        self.c = TestClient(server.app)

    def tearDown(self):
        self.server._engine = None

    def test_yes_opens_that_answer_and_no_asks_what_to_change(self):
        r = self.c.post("/api/ask", json={"question": "How many activities target Haiti?"}).json()
        tid, aid = r["thread"]["id"], r["answer"]["id"]
        self.assertTrue(r["thread"]["confirm"])
        y = self.c.post("/api/ask", json={"question": "yes", "thread_id": tid}).json()
        self.assertEqual((y["answer"]["chat"], y["thread"]["action"]), ("confirm_yes", {"open_dashboard": aid}))
        self.assertEqual(y["answer"]["model_calls"], 0)
        r2 = self.c.post("/api/ask", json={"question": "How many activities target Somalia?", "thread_id": tid}).json()
        n = self.c.post("/api/ask", json={"question": "Not quite", "thread_id": tid}).json()
        self.assertEqual(n["answer"]["chat"], "confirm_no")
        self.assertTrue(n["thread"]["fills"])
        self.assertFalse(n["thread"].get("action"))
        # after the "no" turn a typed "yes" is not a confirmation any more (nothing to confirm)
        self.assertNotIn("action", self.c.post("/api/ask", json={"question": "yes", "thread_id": tid}).json()["thread"])

    def test_no_with_a_change_is_a_follow_up_and_shows_the_typed_text(self):
        r = self.c.post("/api/ask", json={"question": "How many activities target Haiti?"}).json(); tid = r["thread"]["id"]
        f = self.c.post("/api/ask", json={"question": "No, how many activities target Somalia?", "thread_id": tid}).json()
        self.assertEqual(f["answer"]["status"], "answer")
        self.assertEqual(f["answer"]["question"], "No, how many activities target Somalia?")
        self.assertEqual(f["thread"]["standalone"], "how many activities target Somalia?")

    def test_chat_turns_are_left_out_of_the_rewrite_history(self):
        r = self.c.post("/api/ask", json={"question": "How many activities target Haiti?"}).json(); tid = r["thread"]["id"]
        self.c.post("/api/ask", json={"question": "Not quite", "thread_id": tid})
        t = self.server.THREADS.get(tid, next(iter(self.c.cookies.values())))
        self.assertEqual([x["answer"].get("chat") for x in t["turns"]], [None, "confirm_no"])


@unittest.skipUnless(HAVE_DEPS, "fastapi / langgraph not installed")
class ButtonsNameTheirAnswer(Flow):
    def test_yes_on_an_earlier_answer_opens_that_answer(self):
        r1 = self.c.post("/api/ask", json={"question": "How many activities target Haiti?"}).json(); tid = r1["thread"]["id"]
        r2 = self.c.post("/api/ask", json={"question": "How many activities target Somalia?", "thread_id": tid}).json()
        y = self.c.post("/api/ask", json={"question": "Yes, open the dashboard", "thread_id": tid,
                                          "confirm_for": r1["answer"]["id"]}).json()
        self.assertEqual(y["thread"]["action"], {"open_dashboard": r1["answer"]["id"]})
        self.assertIn("Haiti", y["answer"]["explanation"])
        self.assertNotEqual(r1["answer"]["id"], r2["answer"]["id"])

    def test_turn_numbers_keep_counting(self):
        r = self.c.post("/api/ask", json={"question": "How many activities target Haiti?"}).json(); tid = r["thread"]["id"]
        nums = [r["thread"]["turn"]] + [self.c.post("/api/ask", json={"question": q, "thread_id": tid}).json()["thread"]["turn"]
                                       for q in ("no thanks", "hi", "thanks")]
        self.assertEqual(nums, [1, 2, 3, 4])
