"""Step 3 (2026-12-01): every clarify shown to the user is a question: it ends with '?', carries no reason code and no
'candidates:' tail; options are structured buttons; the engine's own wording and the codes stay under Details.
Fake LLM, no API, no database. Question texts are written for these tests (none from the benchmark)."""
import json
import re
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

SNAP = FA26 / "benchmark" / "snapshot"
CODE = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b|\b[a-z]+_(?:scope|unavailable|required|missing)\b")


def plan(status="answer", tool=None, args=None, reasons=None, explanation="x"):
    return json.dumps({"status": status, "tool": tool, "args": args or {}, "reasons": reasons or [], "explanation": explanation})


@unittest.skipUnless(HAVE_DEPS, "fastapi / langgraph not installed")
class ClarifyIsAQuestion(unittest.TestCase):
    CASES = [
        # (question, planner replies) -> a clarify from the gate, G1, Q4, or the planner
        ("How many seed fair projects target Mali?", []),                                            # topic gate
        ("What is the total of recent WFP transactions?", []),                                       # vague period gate
        ("How many Oxfam activities target Yemen?", [plan(tool="count_activities", args={"publisher": "oxfamus", "country_code": "YE"})]),  # G1
        ("How many activities target Congo?", [plan(tool="count_activities", args={"country_code": "CD"})]),                              # G1 country
        ("How much did WFP spend in Mali?", [plan("clarify", reasons=["FUNDING_DEFINITION_REQUIRED"],
                                                  explanation="The question does not specify which transaction type (FUNDING_DEFINITION_REQUIRED) to use; candidates: expenditure, disbursement")]),
        ("How much WFP expenditure in Mali?", [plan("clarify", reasons=["CURRENCY_BASIS_REQUIRED"],
                                                    explanation="The currency of the total is not given")]),
        ("Tell me about the money", [plan("clarify", reasons=["funding_scope"], explanation="")]),
    ]

    def ask(self, q, replies):
        import server
        from ask import Engine
        server.THREADS = server.ThreadStore()
        server._engine = Engine(llm=FakeListChatModel(responses=replies or ["{}"]), run_cypher=lambda c, p=None: [], snapshot_dir=SNAP)
        try:
            return TestClient(server.app).post("/api/ask", json={"question": q}).json()
        finally:
            server._engine = None

    def test_every_clarify_is_a_plain_question_with_structured_options(self):
        for q, replies in self.CASES:
            r = self.ask(q, replies)
            a, opts = r["answer"], r["thread"]["options"]
            self.assertEqual(a["status"], "clarify", q)
            t = a["explanation"]
            self.assertTrue(t.endswith("?"), (q, t))
            self.assertNotIn("candidates:", t, q)
            self.assertIsNone(CODE.search(t), (q, t))
            self.assertTrue(a["reasons"], q)                 # codes are still in the answer (shown under Details)
            self.assertIn("detail", a, q)
            if "Congo" in q:
                self.assertEqual(opts, ["I mean Democratic Republic of the Congo"])
            if "Oxfam" in q:
                self.assertEqual(opts[:2], ["I mean Oxfam GB", "I mean Oxfam America"])

    def test_page_moves_reason_codes_into_details(self):
        js = (FA26 / "web" / "static" / "app.js").read_text()
        self.assertIn('<details class="tdetail">', js)
        self.assertNotIn("candidates:", js.split("function turnHtml")[1].split("function placeDash")[0])


class PhraseEdgeCases(unittest.TestCase):
    def phrase(self, expl, reasons):
        from threads import phrase_clarify, clarify_options
        a = {"status": "clarify", "reasons": reasons, "explanation": expl}
        return phrase_clarify(a, clarify_options(a)), clarify_options(a)

    def test_only_engine_codes_are_removed(self):
        t, _ = self.phrase("Use `organisation_scope` (code: organisation_scope) for FY_2021 and XM-DAC-41114-PROJECT_00123 [PERIOD_REQUIRED].",
                           ["organisation_scope"])
        self.assertIn("FY_2021", t); self.assertIn("XM-DAC-41114-PROJECT_00123", t)
        self.assertNotIn("organisation_scope", t); self.assertNotIn("PERIOD_REQUIRED", t)
        for bad in ("``", "[]", "()", "(code: )"):
            self.assertNotIn(bad, t)
        self.assertTrue(t.endswith("?"))

    def test_empty_colon_capital_candidates_and_existing_question(self):
        self.assertEqual(self.phrase("", ["coverage_unavailable"])[0], "Could you say a little more about what you mean?")
        self.assertEqual(self.phrase("Please choose one of:", ["CURRENCY_BASIS_REQUIRED"])[0],
                         "Please choose one of. Which currency should the total be in?")
        self.assertEqual(self.phrase("Candidates: a, b", ["topic_scope"])[0],
                         "Could you ask about a country, an organisation, a sector or a year instead?")
        self.assertEqual(self.phrase("Which currency: USD or GBP", ["CURRENCY_BASIS_REQUIRED"])[0], "Which currency: USD or GBP?")

    def test_several_reasons_ask_one_detail_with_its_buttons(self):
        t, opts = self.phrase("Measure, currency and period are missing.",
                              ["FUNDING_DEFINITION_REQUIRED", "CURRENCY_BASIS_REQUIRED", "PERIOD_REQUIRED"])
        self.assertTrue(t.endswith("incoming funds?"))
        self.assertEqual(opts, ["I mean expenditure", "I mean disbursements", "I mean commitments", "I mean incoming funds"])
