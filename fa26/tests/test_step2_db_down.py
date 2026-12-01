"""Step 2 (2026-12-01): the engine starts and answers what needs no database while Neo4j is down; a database outage
is never retried and never shows a raw exception name. Fake LLM, no API, no database (the connection is made to fail)."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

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

SNAP = FA26 / "benchmark" / "snapshot"
COUNT_PLAN = json.dumps({"status": "answer", "tool": "count_activities", "args": {"country_code": "HT"}, "explanation": "x"})
ABSTAIN = json.dumps({"status": "abstain", "reasons": ["outcomes_unavailable"], "explanation": "Outcomes are not in the data.", "tool": None})


class ServiceUnavailable(Exception):
    """Stands in for neo4j.exceptions.ServiceUnavailable (matched by class name)."""


def down(*a, **k):
    raise ServiceUnavailable("Failed to DNS resolve address xxxx.databases.neo4j.io:7687")


@unittest.skipUnless(HAVE_DEPS, "fastapi / langgraph not installed")
class EngineWithoutDatabase(unittest.TestCase):
    def make(self, responses):
        from ask import Engine
        with mock.patch("ask.connect_neo4j", side_effect=down) as cn:
            eng = Engine(llm=FakeListChatModel(responses=responses), snapshot_dir=SNAP)
            self.assertEqual(cn.call_count, 0)              # nothing connects when the engine starts
        return eng

    def test_topic_clarify_and_abstain_need_no_database(self):
        eng = self.make([ABSTAIN])
        with mock.patch("ask.connect_neo4j", side_effect=down) as cn:
            out = eng.ask("How many school meal projects are there in Haiti?")
            self.assertEqual((out["status"], out["reasons"], out["model_calls"]), ("clarify", ["topic_scope"], 0))
            out = eng.ask("Did WFP projects in Mali reduce hunger?")
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(cn.call_count, 0)

    def test_graph_question_fails_once_with_plain_text(self):
        eng = self.make([COUNT_PLAN] * 3)
        with mock.patch("ask.connect_neo4j", side_effect=down) as cn:
            out = eng.ask("How many activities target Haiti?")
            self.assertEqual((out["status"], out["facts"], out["retries"], out["model_calls"], out["unavailable"]),
                             ("answer", {}, 0, 1, "database"))
            self.assertNotIn("ServiceUnavailable", out["explanation"])
            self.assertIn("not reachable", out["explanation"])
            out2 = eng.ask("How many activities target Mali?")          # within the back-off window: no new connection
            self.assertEqual(out2["unavailable"], "database")
            self.assertEqual(cn.call_count, 1)

    def test_query_error_is_still_retried(self):
        from ask import Engine
        def bad(q, p=None): raise ValueError("Invalid input 'MATCHH'")
        eng = Engine(llm=FakeListChatModel(responses=[COUNT_PLAN] * 3), run_cypher=bad, snapshot_dir=SNAP)
        out = eng.ask("How many activities target Haiti?")
        self.assertEqual((out["retries"], out["unavailable"]), (2, None))

    def test_model_failure_is_a_service_message_and_a_bug_is_internal(self):
        from ask import Engine
        AuthenticationError = type("AuthenticationError", (Exception,), {"__module__": "anthropic._exceptions"})

        class Broken(FakeListChatModel):
            def invoke(self, *a, **k): raise AuthenticationError("invalid x-api-key")
        eng = Engine(llm=Broken(responses=["x"]), run_cypher=lambda q, p=None: [], snapshot_dir=SNAP)
        out = eng.ask("How many activities target Haiti?")
        self.assertEqual((out["status"], out["facts"], out["unavailable"]), ("answer", {}, "service"))
        self.assertNotIn("x-api-key", out["explanation"])

        class Buggy(FakeListChatModel):
            def invoke(self, *a, **k): raise KeyError("facts")
        eng = Engine(llm=Buggy(responses=["x"]), run_cypher=lambda q, p=None: [], snapshot_dir=SNAP)
        out = eng.ask("How many activities target Haiti?")
        self.assertEqual(out["unavailable"], "internal")      # a bug is not reported as an outage

    def test_rt_tool_outage_note_is_not_retried(self):
        from ask import Engine
        from tools.adapter import ToolError
        plan = json.dumps({"status": "answer", "tool": "rt_transaction_totals",
                           "args": {"publisher": "wfp", "country": "SO", "transaction_type": "Expenditure", "currency": "USD"},
                           "explanation": "x"})
        eng = Engine(llm=FakeListChatModel(responses=[plan] * 3), run_cypher=lambda q, p=None: [], snapshot_dir=SNAP)
        with mock.patch("ask.run_any", side_effect=ToolError("query failed: ServiceUnavailable: Couldn't connect")):
            out = eng.ask("How much did WFP spend in Somalia in USD?")
        self.assertEqual((out["retries"], out["model_calls"], out["unavailable"], out["understood_as"]), (0, 1, "database", None))

    def test_wrong_password_is_reported_as_settings(self):
        eng = self.make([COUNT_PLAN])
        AuthError = type("AuthError", (Exception,), {})
        with mock.patch("ask.connect_neo4j", side_effect=AuthError("unauthorized")):
            out = eng.ask("How many activities target Haiti?")
        self.assertEqual(out["unavailable"], "database")
        self.assertIn("connection settings", out["explanation"])

    def test_eager_engine_fails_fast_and_lazy_connects_once_under_threads(self):
        from ask import Engine, DatabaseUnavailable, lazy_neo4j
        with mock.patch("ask.connect_neo4j", side_effect=down):
            with self.assertRaises(DatabaseUnavailable):
                Engine(llm=FakeListChatModel(responses=["x"]), snapshot_dir=SNAP, eager_db=True)
        import threading, time as _t
        n = []

        def slow_ok():
            n.append(1); _t.sleep(0.2); return object(), (lambda q, p=None: [])
        with mock.patch("ask.connect_neo4j", side_effect=slow_ok):
            state, run = lazy_neo4j()
            ts = [threading.Thread(target=run, args=("MATCH (n) RETURN 1",)) for _ in range(5)]
            [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(len(n), 1)


@unittest.skipUnless(HAVE_DEPS, "fastapi / langgraph not installed")
class ServerWithoutDatabase(unittest.TestCase):
    def tearDown(self):
        import server
        server._engine = None

    def test_engine_start_failure_is_plain_words(self):
        import server
        server._engine = None
        with mock.patch("ask.Engine", side_effect=RuntimeError("ANTHROPIC_API_KEY missing")):
            r = TestClient(server.app).post("/api/ask", json={"question": "How many activities target Haiti?"})
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("RuntimeError", r.json()["detail"])
        self.assertIn("not available right now", r.json()["detail"])

    def test_page_shows_no_raw_exception_names(self):
        js = (FA26 / "web" / "static" / "app.js").read_text()
        self.assertNotIn("The answer service returned an error", js)
        self.assertIn("if (a.unavailable) return 'unavailable'", js)
        self.assertIn("Database not reachable", js)
