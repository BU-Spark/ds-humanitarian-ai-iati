"""The conversation host (src/host.py, 2026-12-03): assistant <-> tools loop, checkpointer memory, number guard.
Fake chat model, fake database."""
import json
import sys
import unittest
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
for p in (FA26 / "web", FA26 / "src"):
    sys.path.insert(0, str(p))

try:
    from langchain_core.language_models.fake_chat_models import FakeListChatModel, GenericFakeChatModel
    from langchain_core.messages import AIMessage
    import langgraph  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False
SNAP = FA26 / "benchmark" / "snapshot"


if HAVE:
    class ToolFake(GenericFakeChatModel):
        def bind_tools(self, tools, **kw):
            return self


def call(name, args, i="c1"):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": i, "type": "tool_call"}])


def plan(tool, args):
    return json.dumps({"status": "answer", "intent": "data", "reasons": [], "tool": tool, "args": args, "cypher": "",
                       "explanation": "x"})


@unittest.skipUnless(HAVE, "langgraph not installed")
class HostLoop(unittest.TestCase):
    def make(self, host_msgs, planner=(), rows=()):
        from ask import Engine
        from host import Host
        eng = Engine(llm=FakeListChatModel(responses=list(planner) or ["{}"]), run_cypher=lambda q, p=None: [dict(r) for r in rows],
                     snapshot_dir=SNAP)
        return Host(eng, llm=ToolFake(messages=iter(host_msgs)))

    def test_small_talk_needs_no_tool(self):
        h = self.make([AIMessage(content="Hi! Ask me about aid activities in Haiti or Somalia.")])
        out = h.turn("t1", "Wasup")
        self.assertEqual((out["answer"], out["tools"]), (None, []))
        self.assertTrue(out["reply"].startswith("Hi!"))

    def test_data_question_goes_through_the_pipeline(self):
        h = self.make([call("ask_data", {"question": "How many WFP activities target Somalia?"}),
                       AIMessage(content="WFP has 11 activities targeting Somalia.")],
                      planner=[plan("count_activities", {"publisher": "wfp", "country_code": "SO"})],
                      rows=[{"key": "count", "value": 11, "evidence": ["nodes_activities.csv:row:1"]}])
        out = h.turn("t1", "how many wfp things in somalia")
        self.assertEqual(out["tools"], [("ask_data", {"question": "How many WFP activities target Somalia?"})])
        self.assertEqual((out["answer"]["status"], out["answer"]["facts"]["count"]["value"]), ("answer", "11"))
        self.assertEqual(out["reply"], "WFP has 11 activities targeting Somalia.")

    def test_number_not_in_any_tool_result_is_replaced(self):
        h = self.make([call("ask_data", {"question": "How many WFP activities target Somalia?"}),
                       AIMessage(content="WFP has 57 activities there.")],
                      planner=[plan("count_activities", {"publisher": "wfp", "country_code": "SO"})],
                      rows=[{"key": "count", "value": 11, "evidence": ["nodes_activities.csv:row:1"]}])
        out = h.turn("t1", "how many wfp things in somalia")
        self.assertNotIn("57", out["reply"])
        self.assertTrue(any("not in any tool result" in c for c in out["checks"]))

    def test_small_talk_with_invented_number_falls_back(self):
        h = self.make([AIMessage(content="Haiti has 10 million people.")])
        out = h.turn("t1", "Do you know Haiti?")
        self.assertNotIn("10", out["reply"])

    def test_scope_numbers_are_allowed(self):
        import dataset
        n = dataset.scope(SNAP)["activities"]
        h = self.make([AIMessage(content=f"The dataset has {n} activities.")])
        self.assertIn(str(n), h.turn("t1", "how big is it?")["reply"])

    def test_memory_across_turns(self):
        h = self.make([AIMessage(content="Hello."), AIMessage(content="Hello again.")])
        h.turn("t9", "hi")
        st = h.graph.get_state({"configurable": {"thread_id": "t9"}}).values
        self.assertEqual(len(st["messages"]), 2)
        h.turn("t9", "hi again")
        st = h.graph.get_state({"configurable": {"thread_id": "t9"}}).values
        self.assertEqual(len(st["messages"]), 4)
        self.assertEqual(len(h.graph.get_state({"configurable": {"thread_id": "other"}}).values.get("messages", [])), 0)

    def test_round_limit(self):
        q = {"question": "Which countries does the dataset cover?"}
        h = self.make([call("ask_data", q, "a"), call("ask_data", q, "b"), call("ask_data", q, "c")],
                      planner=[json.dumps({"status": "answer", "intent": "scope", "reasons": [], "tool": "dataset_scope",
                                           "args": {"what": "countries"}, "cypher": "", "explanation": "x"})] * 3)
        out = h.turn("t1", "everything")
        self.assertTrue(any("round limit" in c for c in out["checks"]))
        self.assertTrue(out["reply"])


class Guard(unittest.TestCase):
    def test_rounding_and_exact(self):
        sys.path.insert(0, str(FA26 / "src"))
        from host import unlicensed, numbers_in
        allowed = numbers_in("GBP 199548739.00, 11 activities, 37.4%")
        self.assertEqual(unlicensed("about GBP 199.5 million across 11 activities (37.4%)", allowed), set())
        self.assertEqual(unlicensed("GBP 250 million", allowed), {"250000000"})
        self.assertEqual(unlicensed("12 activities", allowed), {"12"})


try:
    from fastapi.testclient import TestClient
    HAVE_WEB = HAVE
except ImportError:
    HAVE_WEB = False


@unittest.skipUnless(HAVE_WEB, "fastapi not installed")
class HostWeb(unittest.TestCase):
    def setUp(self):
        import os
        from unittest import mock
        p = mock.patch.dict(os.environ, {"IATI_HOST": "1"})
        p.start(); self.addCleanup(p.stop)

    def tearDown(self):
        import server
        server._engine = server._host = None

    def client(self, host_msgs, planner=(), rows=()):
        import server
        from ask import Engine
        from host import Host
        eng = Engine(llm=FakeListChatModel(responses=list(planner) or ["{}"]), run_cypher=lambda q, p=None: [dict(r) for r in rows],
                     snapshot_dir=SNAP)
        eng.dataset_check = lambda refresh=False: {"ok": True}
        server._engine = eng
        server._host = Host(eng, llm=ToolFake(messages=iter(host_msgs)), dataset_dir=SNAP)
        return TestClient(server.app)

    def test_chat_turn(self):
        c = self.client([AIMessage(content="Hi! I can tell you about aid activities in Haiti, for example how many there are.")])
        a = c.post("/api/ask", json={"question": "Can I ask something about Haiti?"}).json()["answer"]
        self.assertEqual((a["chat"], a["facts"], a["host_text"]), ("host", {}, None))
        self.assertTrue(a["explanation"].startswith("Hi!"))

    def test_data_turn_has_host_text_and_cards(self):
        c = self.client([call("ask_data", {"question": "How many WFP activities target Somalia?"}),
                         AIMessage(content="WFP has 11 activities targeting Somalia.")],
                        planner=[plan("count_activities", {"publisher": "wfp", "country_code": "SO"})],
                        rows=[{"key": "count", "value": 11, "evidence": ["nodes_activities.csv:row:1"]}])
        r = c.post("/api/ask", json={"question": "wfp in somalia how many"}).json()
        self.assertEqual(r["answer"]["host_text"], "WFP has 11 activities targeting Somalia.")
        self.assertEqual(r["answer"]["facts"]["count"]["value"], "11")
        self.assertEqual(r["thread"]["standalone"], "How many WFP activities target Somalia?")
        self.assertTrue(r["thread"]["host"])
