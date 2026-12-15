"""Host follow-ups (src/host.py, 2026-12-03 second pass): bare details rerun ask_data (by rule when placeable, else
with the tool forced), "compare both" suggestion, last data question in the prompt, comparison check, clarify loop
stop, stored-message cap, forgetting threads, Postgres persistence. Fake chat models, fake database."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
for p in (FA26 / "web", FA26 / "src"):
    sys.path.insert(0, str(p))

try:
    from langchain_core.language_models.fake_chat_models import FakeListChatModel, GenericFakeChatModel
    from langchain_core.messages import AIMessage, HumanMessage
    import langgraph  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False
SNAP = FA26 / "benchmark" / "snapshot"
SEEN = []


if HAVE:
    class ToolFake(GenericFakeChatModel):
        """Records the tool_choice and the system prompt of every call (in SEEN)."""

        def bind_tools(self, tools, **kw):
            return self.bind(tool_choice=kw.get("tool_choice"))

        def _generate(self, messages, stop=None, run_manager=None, **kw):
            SEEN.append({"tool_choice": kw.get("tool_choice"), "system": messages[0].content})
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kw)


def call(q, i="c1"):
    return AIMessage(content="", tool_calls=[{"name": "ask_data", "args": {"question": q}, "id": i, "type": "tool_call"}])


def plan(tool, args, status="answer", reasons=()):
    return json.dumps({"status": status, "intent": "data", "reasons": list(reasons), "tool": tool, "args": args,
                       "cypher": "", "explanation": "x"})


Q1 = "How many WFP activities target Somalia?"


class Detail(unittest.TestCase):
    def setUp(self):
        import host
        self.h = host

    def test_bare_details_are_found(self):
        for t in ["expenditure", "I mean expenditure", "In USD", "Mali?", "and for WFP", "2022", "what about 2021?",
                  "also Mali", "Across all dates", "I mean Oxfam GB", "completed ones"]:
            self.assertIsNotNone(self.h.detail_of(t), t)

    def test_other_messages_are_not_details(self):
        for t in ["is that USD?", "not 2020", "Do you know Haiti?", "why only 10?", "thanks", "food security",
                  "How many WFP activities target Mali in 2022?", ""]:
            self.assertIsNone(self.h.detail_of(t), t)

    def compose(self, prev, text):
        import dataset
        return self.h.compose_detail(prev, self.h.detail_of(text), text, dataset.scope(SNAP))

    def test_country_is_replaced_and_compare_offered(self):
        q, alt = self.compose(Q1, "Mali?")
        self.assertEqual(q, "How many WFP activities target Mali?")
        self.assertEqual(alt, "How many WFP activities target Somalia and Mali?")

    def test_also_adds(self):
        q, alt = self.compose(Q1, "also Mali")
        self.assertEqual((q, alt), ("How many WFP activities target Somalia and Mali?", None))

    def test_new_slot_is_appended(self):
        q, _ = self.compose("How much did WFP spend in Somalia?", "In USD")
        self.assertEqual(q, "How much did WFP spend in Somalia, in USD?")
        q, _ = self.compose("How much did WFP spend in Somalia?", "expenditure")
        self.assertEqual(q, "How much did WFP spend in Somalia, counting expenditure?")

    def test_value_is_replaced_not_repeated(self):
        q, _ = self.compose("WFP disbursements in Somalia in 2021 in USD?", "2022")
        self.assertEqual(q, "WFP disbursements in Somalia in 2022 in USD?")
        q, _ = self.compose("WFP disbursements in Somalia in USD?", "expenditure")
        self.assertEqual(q, "WFP expenditure in Somalia in USD?")

    def test_confirmation_asks_the_same_question(self):
        q, alt = self.compose("WFP expenditure in Somalia in USD?", "expenditure")
        self.assertEqual((q, alt), ("WFP expenditure in Somalia in USD?", None))

    def test_ambiguous_publisher_is_resolved(self):
        q, _ = self.compose("How much did Oxfam spend in Somalia?", "I mean Oxfam GB")
        self.assertEqual(q, "How much did Oxfam GB spend in Somalia?")

    def test_not_placeable_by_rule(self):
        self.assertIsNone(self.compose("WFP spending in Somalia between 2018 and 2020?", "2022"))
        self.assertIsNone(self.compose("WFP spending in Somalia in 2020?", "Across all dates"))

    def test_comparison_claims(self):
        c = self.h.comparison_claims
        self.assertTrue(c("WFP has the most activities in Somalia."))
        self.assertTrue(c("Spending increased after 2020."))
        self.assertFalse(c("You can ask which publisher has the most activities."))
        self.assertFalse(c("Which country has the largest budget?"))
        self.assertFalse(c("WFP has 11 activities targeting Somalia."))


@unittest.skipUnless(HAVE, "langgraph not installed")
class Turns(unittest.TestCase):
    def make(self, host_msgs, planner=(), rows=(), checkpointer=None):
        from ask import Engine
        from host import Host
        eng = Engine(llm=FakeListChatModel(responses=list(planner) or ["{}"]), run_cypher=lambda q, p=None: [dict(r) for r in rows],
                     snapshot_dir=SNAP, cache=False)
        SEEN.clear()
        return Host(eng, llm=ToolFake(messages=iter(host_msgs)), checkpointer=checkpointer)

    ROWS = [{"key": "count", "value": 11, "evidence": ["nodes_activities.csv:row:1"]}]
    P = plan("count_activities", {"publisher": "wfp", "country_code": "SO"})

    def test_bare_detail_reruns_without_a_host_decision_call(self):
        h = self.make([call(Q1), AIMessage(content="WFP has 11 activities in Somalia."),
                       AIMessage(content="Here it is for Mali: 11 activities.")],
                      planner=[self.P, plan("count_activities", {"publisher": "wfp", "country_code": "ML"})], rows=self.ROWS)
        h.turn("t1", "how many wfp things in somalia")
        n_calls = len(SEEN)
        out = h.turn("t1", "Mali?")
        self.assertEqual(out["tools"], [("ask_data", {"question": "How many WFP activities target Mali?"})])
        self.assertEqual(len(SEEN) - n_calls, 1)            # only the reply: the tool call was made by rule
        self.assertEqual(out["alt"], "How many WFP activities target Somalia and Mali?")
        self.assertIn("How many WFP activities target Mali?", SEEN[-1]["system"])   # LastDataQuestion

    def test_unplaceable_detail_forces_the_tool(self):
        q0 = "WFP spending in Somalia between 2018 and 2020?"
        h = self.make([call(q0), AIMessage(content="Here is WFP spending."),
                       call("WFP spending in Somalia in 2022?", "c2"), AIMessage(content="And 2022.")],
                      planner=[self.P, self.P], rows=self.ROWS)
        h.turn("t1", "wfp spending somalia 2018-2020")
        out = h.turn("t1", "2022")
        self.assertEqual(out["tools"], [("ask_data", {"question": "WFP spending in Somalia in 2022?"})])
        self.assertEqual(SEEN[-2]["tool_choice"], "ask_data")
        self.assertIsNone(SEEN[-1]["tool_choice"])           # the reply after the tool is not forced

    def test_question_about_the_answer_is_not_forced(self):
        h = self.make([call(Q1), AIMessage(content="WFP has 11 activities in Somalia."),
                       AIMessage(content="The count is of activities, not money.")], planner=[self.P], rows=self.ROWS)
        h.turn("t1", "how many wfp things in somalia")
        out = h.turn("t1", "is that USD?")
        self.assertEqual(out["tools"], [])
        self.assertIsNone(SEEN[-1]["tool_choice"])

    def test_detail_after_a_chat_turn_is_not_a_follow_up(self):
        h = self.make([call(Q1), AIMessage(content="WFP has 11 activities in Somalia."),
                       AIMessage(content="You are welcome."), AIMessage(content="Which question should I use it for?")],
                      planner=[self.P], rows=self.ROWS)
        h.turn("t1", "how many wfp things in somalia")
        h.turn("t1", "thanks a lot, nice tool")
        out = h.turn("t1", "expenditure")
        self.assertEqual(out["tools"], [])

    def test_unsupported_comparison_reruns_ask_data(self):
        h = self.make([AIMessage(content="WFP has the most activities of all publishers."),
                       call("Which publisher has the most activities?"),
                       AIMessage(content="Oxfam GB has the most activities.")],
                      planner=[plan("count_activities", {"publisher": "wfp", "country_code": "SO"})],
                      rows=[{"key": "Oxfam GB", "value": 316, "evidence": ["nodes_activities.csv:row:1"]},
                            {"key": "WFP", "value": 122, "evidence": ["nodes_activities.csv:row:2"]}])
        out = h.turn("t1", "who is the biggest publisher?")
        self.assertEqual(out["tools"], [("ask_data", {"question": "Which publisher has the most activities?"})])
        self.assertEqual(out["reply"], "Oxfam GB has the most activities.")
        self.assertTrue(any("comparison without" in c for c in out["checks"]))
        stored = h.graph.get_state({"configurable": {"thread_id": "t1"}}).values["messages"]
        self.assertFalse(any("WFP has the most" in str(m.content) for m in stored))     # the draft was dropped

    def test_same_clarify_twice_stops_forcing(self):
        clar = plan("transaction_totals", {"publisher": "wfp"}, status="clarify", reasons=["funding_scope"])
        h = self.make([call("How much did WFP spend?"), AIMessage(content="Which measure?"),
                       AIMessage(content="Which measure?"),
                       AIMessage(content="I need the money measure: expenditure, disbursements, commitments or incoming funds.")],
                      planner=[clar, clar])
        h.turn("t1", "how much did wfp spend")
        h.turn("t1", "In USD")                    # by rule: the same clarify comes back (clarify_n 2)
        n = len(SEEN)
        out = h.turn("t1", "In USD")
        self.assertEqual(out["tools"], [])
        self.assertEqual(len(SEEN) - n, 1)

    def test_stored_messages_are_capped_at_a_user_message(self):
        import host as H
        old = H.STORE_MESSAGES
        H.STORE_MESSAGES = 5
        try:
            h = self.make([AIMessage(content=f"Hello {i}.") for i in range(6)])
            for i in range(6):
                h.turn("t1", f"hi {i}")
            msgs = h.graph.get_state({"configurable": {"thread_id": "t1"}}).values["messages"]
            self.assertLessEqual(len(msgs), 6)
            self.assertIsInstance(msgs[0], HumanMessage)
        finally:
            H.STORE_MESSAGES = old

    def test_forget_deletes_the_thread(self):
        h = self.make([AIMessage(content="Hello.")])
        h.turn("t1", "hi")
        h.forget("t1")
        self.assertFalse(h.graph.get_state({"configurable": {"thread_id": "t1"}}).values)


def _pg():
    """A throwaway local Postgres (the binaries of the test machine), or None."""
    base = Path("/usr/lib/postgresql")
    bins = sorted(base.glob("*/bin")) if base.exists() else []
    if not bins:
        return None
    b = bins[-1]
    d = tempfile.mkdtemp()
    user = "postgres"
    try:
        shutil.chown(d, user)
    except Exception:
        return None
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    run = lambda *a: subprocess.run(["runuser", "-u", user, "--", *a], capture_output=True, text=True)
    if run(str(b / "initdb"), "-D", f"{d}/data", "-A", "trust", "-U", "postgres").returncode:
        return None
    if run(str(b / "pg_ctl"), "-D", f"{d}/data", "-o", f"-p {port} -k {d} -c listen_addresses=127.0.0.1", "-l",
           f"{d}/log", "-w", "start").returncode:
        return None
    return {"url": f"postgresql://postgres@127.0.0.1:{port}/postgres", "stop": lambda: run(str(b / "pg_ctl"), "-D",
            f"{d}/data", "-m", "immediate", "stop")}


@unittest.skipUnless(HAVE, "langgraph not installed")
class Postgres(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import psycopg  # noqa: F401
            from langgraph.checkpoint.postgres import PostgresSaver  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("psycopg / langgraph-checkpoint-postgres not installed")
        cls.pg = _pg()
        if not cls.pg:
            raise unittest.SkipTest("no local Postgres")

    @classmethod
    def tearDownClass(cls):
        cls.pg["stop"]()

    def test_conversation_survives_a_new_process(self):
        from host import make_checkpointer
        t = Turns()
        h1 = t.make([call(Q1), AIMessage(content="WFP has 11 activities in Somalia.")],
                    planner=[Turns.P], rows=Turns.ROWS, checkpointer=make_checkpointer(self.pg["url"]))
        h1.turn("pg1", "how many wfp things in somalia")
        h2 = t.make([AIMessage(content="For Mali: 11.")], planner=[plan("count_activities", {"publisher": "wfp", "country_code": "ML"})],
                    rows=Turns.ROWS, checkpointer=make_checkpointer(self.pg["url"]))       # a redeploy: new process
        out = h2.turn("pg1", "Mali?")
        self.assertEqual(out["tools"], [("ask_data", {"question": "How many WFP activities target Mali?"})])
        h2.forget("pg1")
        self.assertFalse(h2.graph.get_state({"configurable": {"thread_id": "pg1"}}).values)

    def test_threads_survive_a_new_process_and_expire(self):
        import threads as T
        s1 = T.ThreadStore(db_url=self.pg["url"])
        tid, t = s1.create("sess")
        s1.add_turn(t, {"question": "q", "standalone": "q", "answer": {"status": "answer"}, "views": {}, "thread": {}})
        s2 = T.ThreadStore(db_url=self.pg["url"])                    # a redeploy
        got = s2.get(tid, "sess")
        self.assertEqual(len(got["turns"]), 1)
        self.assertIsNone(s2.get(tid, "other session"))
        gone = []
        s3 = T.ThreadStore(db_url=self.pg["url"])
        s3.on_expire.append(gone.append)
        old = T.THREAD_TTL_S
        T.THREAD_TTL_S = -1
        try:
            s3._sweep(time.time())
        finally:
            T.THREAD_TTL_S = old
        self.assertIn(tid, gone)
        self.assertIsNone(T.ThreadStore(db_url=self.pg["url"]).get(tid, "sess"))


if __name__ == "__main__":
    unittest.main()
