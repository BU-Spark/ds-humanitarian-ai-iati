"""Tier 2 of the 2026-12-03 review, web layer: expired threads, rate limit, readable labels, outage details hidden,
no re-asking a detail already given, 'No. of ...' parsing, rewrite trigger. Fake engine, no database, no model."""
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
    HAVE = True
except ImportError:
    HAVE = False
SNAP = FA26 / "benchmark" / "snapshot"


class ThreadRules(unittest.TestCase):
    def test_no_of_is_a_question_and_relative_that_is_not_a_pronoun(self):
        from threads import confirm_reply, needs_rewrite
        self.assertIsNone(confirm_reply("No. of WFP activities in Mali?"))
        self.assertEqual(confirm_reply("not quite, for Mali"), ("refine", "for Mali"))
        self.assertFalse(needs_rewrite("Which activities in Yemen mention food security that started after 2020?"))
        self.assertTrue(needs_rewrite("and for that one?"))
        self.assertFalse(needs_rewrite("In 2021, how many WFP activities targeted Somalia and Yemen?"))
        self.assertTrue(needs_rewrite("in 2021?"))

    def test_next_missing_slot(self):
        from threads import next_missing_slot
        self.assertEqual(next_missing_slot(["CURRENCY_BASIS_REQUIRED"], {"measure": "x", "currency": "USD"}), "PERIOD_REQUIRED")
        self.assertIsNone(next_missing_slot(["PERIOD_REQUIRED"], {"measure": "x"}))

    def test_store_caps_sessions_and_rate(self):
        import threads
        st = threads.ThreadStore()
        ids = [st.create("s1")[0] for _ in range(threads.MAX_THREADS_PER_SESSION + 5)]
        self.assertEqual(sum(1 for t in st._t.values() if t["session"] == "s1"), threads.MAX_THREADS_PER_SESSION)
        self.assertIsNotNone(st.get(ids[-1], "s1"))
        self.assertTrue(all(st.allow("s2") for _ in range(threads.RATE_MAX)))
        self.assertFalse(st.allow("s2"))

    def test_site_cap_holds_across_new_sessions(self):
        import threads
        from unittest import mock
        with mock.patch.object(threads, "GLOBAL_MAX", 5):
            st = threads.ThreadStore()
            self.assertEqual([st.allow_detail(f"fresh{i}") for i in range(6)], [None] * 5 + ["site"])


@unittest.skipUnless(HAVE, "fastapi not installed")
class Server(unittest.TestCase):
    def setUp(self):
        import server
        self.server = server
        server.THREADS = server.ThreadStore()

    def tearDown(self):
        self.server._engine = None

    def client(self, responses, rows=None):
        from ask import Engine
        self.server._engine = Engine(llm=FakeListChatModel(responses=responses), run_cypher=lambda q, p=None: rows or [],
                                     snapshot_dir=SNAP)
        return TestClient(self.server.app)

    def test_expired_thread_is_reported(self):
        c = self.client(["{}"])
        r = c.post("/api/ask", json={"question": "hi", "thread_id": "zzzzzzzzzzzz"}).json()
        self.assertTrue(r["thread"]["reset"])
        self.assertNotEqual(r["thread"]["id"], "zzzzzzzzzzzz")

    def test_labels_and_no_exec_params(self):
        plan = json.dumps({"status": "answer", "tool": "activities_per_publisher", "args": {}, "explanation": "x"})
        rows = [{"key": "oxfamgb", "value": 316, "evidence": ["nodes_activities.csv:row:1"]},
                {"key": "wfp", "value": 122, "evidence": ["nodes_activities.csv:row:2"]}]
        r = self.client([plan], rows).post("/api/ask", json={"question": "How many activities does each publisher have?"}).json()
        self.assertEqual(r["answer"]["labels"], {"oxfamgb": "Oxfam GB", "wfp": "WFP"})
        self.assertNotIn("exec_params", r["answer"])

    def test_fact_labels_for_refs_and_currency(self):
        a = {"facts": {"name:Oxfam Germany [GBP]": {}, "XM-DAC-12 [GBP]": {}}, "exec_params": {"names": {"XM-DAC-12": "United Kingdom"}}}
        self.assertEqual(self.server.fact_labels(a), {"name:Oxfam Germany [GBP]": "Oxfam Germany (GBP)", "XM-DAC-12 [GBP]": "United Kingdom (GBP)"})

    def test_zero_width_only_question_is_rejected(self):
        r = self.client(["{}"]).post("/api/ask", json={"question": "​​"})
        self.assertEqual(r.status_code, 422)

    def test_openapi_is_not_served(self):
        self.assertEqual(self.client(["{}"]).get("/openapi.json").status_code, 404)
