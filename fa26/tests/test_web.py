"""Offline tests for the web service (fa26/web): API contract, locked routes and models, dashboard views. No API keys, no database."""
import json
import sys
import unittest
from decimal import Decimal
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

SNAP = FA26 / "benchmark" / "snapshot"


def q12_rows():
    """Snapshot rows the transaction_total template cites for benchmark Q12 (Oxfam America, expenditure, USD)."""
    import csv
    acts = {r["iati_identifier"]: (i, r) for i, r in enumerate(csv.DictReader((SNAP / "nodes_activities.csv").open(encoding="utf-8")), 1)}
    ev, total = set(), Decimal(0)
    for i, t in enumerate(csv.DictReader((SNAP / "nodes_transactions.csv").open(encoding="utf-8")), 1):
        a = acts.get(t["iati_identifier"])
        if a and a[1]["publisher"] == "oxfamus" and t["type"] == "4" and t["currency"] == "USD":
            ev.add(f"nodes_transactions.csv:row:{i}"); ev.add(f"nodes_activities.csv:row:{a[0]}"); total += Decimal(t["value"])
    return sorted(ev), total


@unittest.skipUnless(HAVE_DEPS, "fastapi / langgraph not installed")
class WebTests(unittest.TestCase):
    def setUp(self):
        import server
        from ask import Engine
        self.server = server
        ev, self.total = q12_rows()
        plan = json.dumps({"status": "answer", "tool": "transaction_total",
                           "args": {"publisher": "oxfamus", "type_code": "4", "currency": "USD"}})
        rows = [{"key": "total", "value": float(self.total), "evidence": ev}]
        server._engine = Engine(llm=FakeListChatModel(responses=[plan] * 5), run_cypher=lambda q, p=None: rows, snapshot_dir=SNAP)
        self.client = TestClient(server.app)

    def tearDown(self):
        self.server._engine = None

    def test_ask_returns_answer_views_and_timings(self):
        r = self.client.post("/api/ask", json={"question": "What is the net sum of Oxfam America expenditure in USD?"})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        a, v = body["answer"], body["views"]
        self.assertEqual(a["facts"]["total"]["value"], "3781832.44")
        self.assertEqual(a["facts"]["total"]["evidence_n"], 31)
        for k in ("plan_ms", "query_ms", "format_ms", "total_ms"):
            self.assertIn(k, a["timings"])
        self.assertEqual(v["kpis"]["transactions"], 20)
        self.assertEqual(v["kpis"]["activities"], 11)
        self.assertTrue(v["reconcile"]["match"])
        self.assertAlmostEqual(sum(c["value"] for c in v["breakdowns"]["country"]), float(self.total), places=2)
        self.assertNotIn("evidence", a["facts"]["total"])     # ids stay server-side; the page gets rows

    def test_locked_model_and_route(self):
        r = self.client.post("/api/ask", json={"question": "How many activities?", "model": "zai/glm-5.3"})
        self.assertEqual(r.status_code, 423)
        r = self.client.post("/api/ask", json={"question": "How many activities?", "route": "template_only"})
        self.assertEqual(r.status_code, 423)

    def test_meta_reports_dataset_and_lock(self):
        m = self.client.get("/api/meta").json()
        self.assertEqual(m["routes"], ["auto"])
        self.assertEqual(m["models"], ["default"])
        self.assertTrue(m["compare"]["locked"])
        import dataset
        self.assertEqual(m["dataset"]["activities"], dataset.manifest(SNAP)["files"]["nodes_activities.csv"]["rows"])
        self.assertEqual(m["dataset"]["snapshot_id"], dataset.snapshot_id(SNAP))

    def test_basic_auth_when_configured(self):
        import base64
        self.server._AUTH = "team:secret"
        try:
            self.assertEqual(self.client.get("/api/meta").status_code, 401)
            self.assertEqual(self.client.get("/api/health").status_code, 200)
            ok = {"Authorization": "Basic " + base64.b64encode(b"team:secret").decode()}
            self.assertEqual(self.client.get("/api/meta", headers=ok).status_code, 200)
        finally:
            self.server._AUTH = ""

    def test_question_length_is_bounded(self):
        self.assertEqual(self.client.post("/api/ask", json={"question": "x" * 501}).status_code, 422)


class ViewTests(unittest.TestCase):
    def test_count_answer_uses_activity_rows(self):
        import csv
        from views import build_views
        tables = {}

        def table(name):
            if name not in tables:
                tables[name] = list(csv.DictReader((SNAP / name).open(encoding="utf-8")))
            return tables[name]
        acts = table("nodes_activities.csv")
        wfp = [i for i, a in enumerate(acts, 1) if a["publisher"] == "wfp"]
        ev = [{"id": f"nodes_activities.csv:row:{i}", "table": "nodes_activities.csv", "row": i, **acts[i - 1]} for i in wfp]
        ans = {"status": "answer", "facts": {"count": {"value": str(len(wfp)), "evidence": [e["id"] for e in ev]}}}
        v = build_views(ans, ev, table)
        self.assertEqual(v["measure"], "count")
        self.assertEqual(v["kpis"]["activities"], len(wfp))
        self.assertEqual(sum(c["value"] for c in v["breakdowns"]["country"]), len(wfp))
        self.assertEqual(v["breakdowns"]["publisher"], [{"key": "WFP", "value": len(wfp)}])

    def test_layout_poster_for_single_numbers_and_dashboard_otherwise(self):
        import csv
        from views import build_views
        tables = {}

        def table(name):
            if name not in tables:
                tables[name] = list(csv.DictReader((SNAP / name).open(encoding="utf-8")))
            return tables[name]
        zero = {"status": "answer", "facts": {"total": {"value": "0.00", "evidence": ["manifest:nodes_transactions.csv"]}}}
        v = build_views(zero, [], table)
        self.assertEqual((v["layout"], v["manifest_scope"]), ("poster", ["nodes_transactions.csv"]))
        clarify = {"status": "clarify", "facts": {}, "reasons": ["organisation_scope"]}
        self.assertEqual(build_views(clarify, [], table)["layout"], "poster")
        multi = {"status": "answer", "facts": {"GBP": {"value": "1", "evidence": []}, "USD": {"value": "2", "evidence": []}}}
        self.assertEqual(build_views(multi, [], table)["layout"], "dashboard")

if __name__ == "__main__":
    unittest.main(verbosity=1)


@unittest.skipUnless(HAVE_DEPS, "fastapi / langgraph not installed")
class ThreadTests(unittest.TestCase):
    """Follow-up questions: rewritten into one standalone question, threads private to the browser session."""
    PLAN = json.dumps({"status": "answer", "tool": "count_activities", "args": {"publisher": "wfp"}})
    ROWS = [{"key": "count", "value": 82, "evidence": ["nodes_activities.csv:row:2"]}]

    def setUp(self):
        import server
        from ask import Engine
        self.server = server
        server.THREADS = server.ThreadStore()
        rw = json.dumps({"standalone": "How many activities does Oxfam GB have?"})
        server._engine = Engine(llm=FakeListChatModel(responses=[self.PLAN, rw, self.PLAN, self.PLAN]),
                                run_cypher=lambda q, p=None: [dict(r) for r in self.ROWS], snapshot_dir=SNAP)
        self.client = TestClient(server.app)

    def tearDown(self):
        self.server._engine = None

    def test_first_question_starts_a_thread_without_rewrite(self):
        r = self.client.post("/api/ask", json={"question": "How many activities does WFP have?"})
        t = r.json()["thread"]
        self.assertEqual((t["turn"], t["rewritten"]), (1, False))
        self.assertEqual(t["standalone"], "How many activities does WFP have?")
        self.assertIn("atlas_sid", r.cookies)
        self.assertNotIn(r.cookies["atlas_sid"], json.dumps(r.json()))

    def test_follow_up_is_rewritten_and_shown(self):
        t1 = self.client.post("/api/ask", json={"question": "How many activities does WFP have?"}).json()["thread"]
        r = self.client.post("/api/ask", json={"question": "and Oxfam GB?", "thread_id": t1["id"]}).json()
        self.assertEqual(r["thread"]["id"], t1["id"])
        self.assertEqual(r["thread"]["turn"], 2)
        self.assertTrue(r["thread"]["rewritten"])
        self.assertEqual(r["answer"]["question"], "and Oxfam GB?")
        self.assertEqual(r["answer"]["standalone"], "How many activities does Oxfam GB have?")

    def test_thread_is_private_to_its_session(self):
        t1 = self.client.post("/api/ask", json={"question": "How many activities does WFP have?"}).json()["thread"]
        self.assertEqual(self.client.get(f"/api/thread/{t1['id']}").status_code, 200)
        other = TestClient(self.server.app)
        self.assertEqual(other.get(f"/api/thread/{t1['id']}").status_code, 404)
        r = other.post("/api/ask", json={"question": "How many activities does WFP have?", "thread_id": t1["id"]}).json()
        self.assertNotEqual(r["thread"]["id"], t1["id"])      # a foreign thread id starts a new thread

    def test_client_routes_serve_the_page(self):
        for path in ("/t/abc123", "/library", "/library/templates/transaction_total"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertIn("text/html", r.headers["content-type"])

    def test_complete_question_in_a_thread_is_not_rewritten(self):
        t1 = self.client.post("/api/ask", json={"question": "How many activities does WFP have?"}).json()["thread"]
        r = self.client.post("/api/ask", json={"question": "How much funding did Oxfam provide?", "thread_id": t1["id"]}).json()
        self.assertFalse(r["thread"]["rewritten"])
        self.assertEqual(r["answer"]["standalone"], "How much funding did Oxfam provide?")

    def test_needs_rewrite_rule(self):
        from threads import needs_rewrite
        for q in ("and for WFP?", "What about 2021?", "I mean expenditure", "How much did they spend?", "Oxfam GB"):
            self.assertTrue(needs_rewrite(q), q)
        for q in ("How much funding did Oxfam provide?", "How many activities target Yemen?"):
            self.assertFalse(needs_rewrite(q), q)

    def test_topic_scope_options_and_frame_from_user_words(self):
        r = self.client.post("/api/ask", json={"question": "How many cash voucher projects target Haiti?"}).json()
        self.assertEqual((r["answer"]["status"], r["answer"]["reasons"], r["answer"]["model_calls"]), ("clarify", ["topic_scope"], 0))
        self.assertEqual(r["thread"]["options"][0], "List activities that mention cash voucher in Haiti")
        r2 = self.client.post("/api/ask", json={"question": "and in Somalia?", "thread_id": r["thread"]["id"]}).json()
        self.assertEqual((r2["answer"]["status"], r2["answer"]["reasons"]), ("clarify", ["topic_scope"]))   # framed from the user's turns
        self.assertIn("comes from your earlier question", r2["answer"]["explanation"])
        self.assertEqual(r2["thread"]["options"][0], "List activities that mention cash voucher in Somalia")

    def test_answer_carries_understood_as(self):
        r = self.client.post("/api/ask", json={"question": "How many activities does WFP have?"}).json()
        self.assertEqual(r["answer"]["understood_as"], "Count of activities: by WFP")

    def test_clarify_options(self):
        from threads import clarify_options
        self.assertEqual(clarify_options({"status": "clarify", "reasons": ["topic_scope"], "options": ["List activities that mention x"],
                                          "explanation": "No field. candidates: List activities that mention x"}),
                         ["List activities that mention x"])
        a = {"status": "clarify", "reasons": ["organisation_scope"], "explanation": "ambiguous.", "options": ["Oxfam GB", "Oxfam America"]}
        self.assertEqual(clarify_options(a), ["I mean Oxfam GB", "I mean Oxfam America"])   # structured, never parsed from text
        self.assertIn("I mean expenditure", clarify_options({"status": "clarify", "reasons": ["funding_scope"]}))
        self.assertEqual(clarify_options({"status": "answer"}), [])
        o = clarify_options({"status": "clarify", "reasons": ["organisation_scope"],
                             "explanation": "Oxfam could refer to Oxfam GB (oxfamgb) or Oxfam America (oxfamus)."})
        self.assertEqual(o, ["I mean Oxfam GB", "I mean Oxfam America"])


@unittest.skipUnless(HAVE_DEPS, "fastapi / langgraph not installed")
class TopicKbEndToEndTests(unittest.TestCase):
    """topic_scope clarify -> option click -> list, against a real KB built from the pinned snapshot: the count in the
    clarify text, the option filters and the list size ('Showing N of M') must agree."""

    @classmethod
    def setUpClass(cls):
        import subprocess
        import tempfile
        cls.tmp = tempfile.TemporaryDirectory()
        cls.kb = Path(cls.tmp.name) / "kb.sqlite"
        subprocess.run([sys.executable, "-m", "kb.build", "--graph-dir", str(SNAP.resolve()), "--out", str(cls.kb)],
                       cwd=FA26, check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        from unittest import mock
        self.env = mock.patch.dict("os.environ", {"IATI_KB_PATH": str(self.kb)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        import server
        server._engine = None

    def thread(self, plans):
        import server
        from ask import Engine
        server.THREADS = server.ThreadStore()
        server._engine = Engine(llm=FakeListChatModel(responses=plans or ["{}"]), run_cypher=lambda q, p=None: [], snapshot_dir=SNAP)
        return TestClient(server.app)

    @staticmethod
    def kb_plan(**args):
        return json.dumps({"status": "answer", "tool": "kb_search", "args": args, "explanation": "x"})

    def kb_count(self, query, country=None, publisher=None):
        """The dataset's own count (kb.search.count), so the assertions hold for any pinned dataset."""
        from kb.search import count
        return count(query, country, publisher, None, self.kb)

    def test_many_hits_option_click_shows_n_of_m(self):
        c = self.thread([self.kb_plan(query="cash", country="SO")])
        r = c.post("/api/ask", json={"question": "How many cash projects target Somalia?"}).json()
        n = self.kb_count("cash", "SO")
        self.assertGreater(n, 10)                                     # more than one page, so the list is cut
        self.assertIn(f"finds {n} activities that mention it in Somalia", r["answer"]["explanation"])
        self.assertEqual(r["thread"]["options"][0], "List activities that mention cash in Somalia")
        r2 = c.post("/api/ask", json={"question": r["thread"]["options"][0], "thread_id": r["thread"]["id"]}).json()
        a = r2["answer"]
        self.assertEqual((a["status"], len(a["facts"]), a["list_total"]), ("answer", 10, n))
        self.assertEqual(a["understood_as"], "Keyword search for 'cash': in Somalia")

    def test_publisher_in_option_when_count_used_it(self):
        c = self.thread([self.kb_plan(query="cash", country="SO", publisher="wfp")])
        r = c.post("/api/ask", json={"question": "How many cash projects does WFP run in Somalia?"}).json()
        n = self.kb_count("cash", "SO", "wfp")
        self.assertTrue(1 < n <= 10)
        self.assertIn(f"finds {n} WFP activities that mention it in Somalia", r["answer"]["explanation"])
        self.assertEqual(r["thread"]["options"][0], "List WFP activities that mention cash in Somalia")
        a = c.post("/api/ask", json={"question": r["thread"]["options"][0], "thread_id": r["thread"]["id"]}).json()["answer"]
        self.assertEqual((len(a["facts"]), a["list_total"]), (n, n))
        self.assertEqual(a["understood_as"], "Keyword search for 'cash': in Somalia, by WFP")

    def test_singular(self):
        r = self.thread([]).post("/api/ask", json={"question": "How many irrigation projects target Yemen?"}).json()
        self.assertIn("finds 1 activity that mention", r["answer"]["explanation"])

    def test_zero_hits_only_sector_option(self):
        r = self.thread([]).post("/api/ask", json={"question": "How many nutritionist projects are there?"}).json()
        self.assertIn("finds no activities that mention every part of it", r["answer"]["explanation"])
        self.assertEqual(r["thread"]["options"], ["Count activities classified under Basic nutrition"])

    def test_zero_hits_no_sector_no_buttons(self):
        r = self.thread([]).post("/api/ask", json={"question": "How many submarine projects are there?"}).json()
        a = r["answer"]
        self.assertEqual((a["status"], a["reasons"], r["thread"]["options"]), ("clarify", ["topic_scope"], []))
        self.assertIn("finds no activities that mention every part of it", a["explanation"])
        self.assertIn("other languages", a["explanation"])
        self.assertNotIn("candidates:", a["explanation"])
