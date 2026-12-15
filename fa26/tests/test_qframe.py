"""Question frame (tools/qframe.py): Q1 frame, Q3 topic gate, Q4 plan coverage. Fake LLM, stub run_cypher; no API, no DB.
All question texts here are written for these tests (none come from the benchmark)."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

FA26 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FA26 / "src"))
try:
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    import langgraph  # noqa: F401
    HAVE_LANGGRAPH = True
except ImportError:
    HAVE_LANGGRAPH = False
from tools import qframe  # noqa: E402

ROWS = [{"key": "count", "value": 4, "evidence": ["nodes_activities.csv:row:2"]}]


def plan(tool, args, status="answer", **kw):
    return json.dumps({"status": status, "tool": tool, "args": args, "explanation": "x", **kw})


class FrameTests(unittest.TestCase):
    def test_intent_words_three_languages(self):
        for q in ("How many projects target Mali?", "What is the number of activities?", "Total spend in Yemen",
                  "Which publisher has the most activities?", "Rank the funders of Haiti",
                  "Combien de projets au Mali ?", "Quel est le montant total ?", "Quel pays reçoit le plus ?",
                  "¿Cuántos proyectos hay en Somalia?", "¿Cuál es el número de actividades?", "¿Qué país recibe más?"):
            self.assertEqual(qframe.intent_of(q), "aggregate", q)
        for q in ("Which projects work on school meals in Yemen?", "List WFP activities in Mali",
                  "Quels projets au Mali ?", "¿Cuáles proyectos hay en Haití?"):
            self.assertEqual(qframe.intent_of(q), "list", q)
        self.assertEqual(qframe.intent_of("When did the earliest WFP activity start?"), "lookup")
        self.assertEqual(qframe.intent_of("Which activities have at least one location?"), "list")

    def test_structured_question_has_no_topic(self):
        fr = qframe.frame("How many completed Oxfam America activities in South Sudan started before 2019 in USD?")
        self.assertIsNone(fr["topic"])
        kinds = {(s["kind"], s["value"]) for s in fr["structured_spans"]}
        self.assertTrue({("status", "3"), ("publisher", "oxfamus"), ("country", "SS"), ("year", 2019), ("currency", "USD")} <= kinds)

    def test_topic_and_names(self):
        self.assertEqual(qframe.frame("How many cash transfer projects in Haiti?")["topic"], "cash transfer")
        fr = qframe.frame("How much did ECHO give to WFP in Yemen?")       # ECHO: organisation acronym from the snapshot
        self.assertIsNone(fr["topic"])
        self.assertIn("organisation", {s["kind"] for s in fr["structured_spans"]})

    def test_outcome_wording_defers(self):
        cl, note = qframe.gate(qframe.frame("How many children were saved by WFP projects in Mali?"))
        self.assertIsNone(cl)
        self.assertIn("planner decides", note)

    def test_clarify_text_and_options(self):
        with mock.patch("tools.qframe.kb_hits", return_value=12):
            cl, _ = qframe.gate(qframe.frame("How many nutrition projects target Somalia?"))
        self.assertEqual(cl["reasons"], ["topic_scope"])
        self.assertIn("no field for 'nutrition'", cl["explanation"])
        self.assertIn("other languages", cl["explanation"])
        self.assertIn("finds 12 activities that mention it in Somalia", cl["explanation"])
        self.assertEqual(cl["options"], ["List activities that mention nutrition in Somalia",
                                         "Count activities in Somalia classified under Basic nutrition"])
        self.assertFalse(any("without" in o.lower() or "all activities" in o.lower() for o in cl["options"]))
        self.assertNotIn("candidates:", cl["explanation"])          # options are structured, never in the text

    def test_topic_scope_not_in_planner_prompt_but_in_output_vocabulary(self):
        from ask import build_system, REASON_CODES, OUTPUT_REASON_CODES
        self.assertNotIn("topic_scope", build_system())
        self.assertNotIn("topic_scope", REASON_CODES)
        self.assertIn("topic_scope", OUTPUT_REASON_CODES)


@unittest.skipUnless(HAVE_LANGGRAPH, "langgraph not installed")
class EngineQFrameTests(unittest.TestCase):
    def setUp(self):              # option wording without a keyword KB (with one, a list that finds nothing is not offered)
        import os
        from unittest import mock
        p = mock.patch.dict(os.environ)
        p.start(); self.addCleanup(p.stop)
        os.environ.pop("IATI_KB_PATH", None)

    def make(self, responses, rows=ROWS):
        from ask import Engine
        calls = []

        def fake_cypher(q, params=None):
            calls.append((q, params)); return [dict(r) for r in rows]
        return Engine(llm=FakeListChatModel(responses=responses), run_cypher=fake_cypher,
                      snapshot_dir=FA26 / "benchmark" / "snapshot"), calls

    def assert_topic_clarify(self, q, topic_words):
        eng, calls = self.make([plan("count_activities", {})])
        out = eng.ask(q)
        self.assertEqual((out["status"], out["reasons"], out["model_calls"], calls, out["facts"]),
                         ("clarify", ["topic_scope"], 0, [], {}), q)
        self.assertIn(topic_words, out["explanation"])
        self.assertRegex(out["options"][0], r"^List (WFP |Oxfam GB |Oxfam America )?activities that mention")
        self.assertTrue(any("topic_scope" in c for c in out["checks"]))
        return out

    def test_topic_count_english_french_spanish(self):
        out = self.assert_topic_clarify("How many school feeding projects does WFP run in Haiti?", "school feeding")
        self.assertEqual(out["options"][0], "List WFP activities that mention school feeding in Haiti")
        self.assert_topic_clarify("Combien de projets de cantines scolaires au Mali ?", "cantines scolaires")
        self.assert_topic_clarify("¿Cuántos proyectos de transferencias de efectivo hay en Somalia?", "transferencias efectivo")

    def test_superlative_over_topic(self):
        self.assert_topic_clarify("Which cash transfer project in Yemen has the largest budget?", "cash transfer")

    def test_structured_sector_name_count_not_gated(self):
        cy = ("MATCH (a:Activity)-[r:CLASSIFIED_AS]->(s:Sector {sector_key: '1:12240'}) "
              "RETURN 'count' AS key, count(DISTINCT a) AS value, collect(DISTINCT a.source_id) AS evidence")
        eng, calls = self.make([plan("free_cypher", {}, cypher=cy)])
        out = eng.ask("How many activities are classified under Basic nutrition?")
        self.assertEqual((out["status"], out["facts"]["count"]["value"], out["model_calls"], len(calls), out["checks"]),
                         ("answer", "4", 1, 1, []))
        self.assertIsNone(out["frame"]["topic"])

    def test_plain_structured_count_unchanged(self):
        eng, calls = self.make([plan("count_activities", {"publisher": "wfp", "country_code": "YE"})])
        out = eng.ask("How many WFP activities target Yemen?")
        self.assertEqual((out["status"], out["facts"]["count"]["value"], out["model_calls"], out["retries"], len(calls), out["checks"]),
                         ("answer", "4", 1, 0, 1, []))
        self.assertEqual(out["understood_as"], "Count of activities: by WFP, in Yemen")

    def test_bare_oxfam_list_unbound_publisher_clarifies(self):
        eng, calls = self.make([plan("rt_activities", {"country": "Yemen"})])
        out = eng.ask("Which Oxfam projects target Yemen?")
        self.assertEqual((out["status"], out["reasons"], calls), ("clarify", ["organisation_scope"], []))
        self.assertEqual(out["options"], ["Oxfam GB", "Oxfam America"])
        self.assertTrue(any("ambiguous organisation" in c for c in out["checks"]))

    def test_free_cypher_contains_count_blocked(self):
        # the topic hides behind an outcome cue, so the gate defers; Q4 catches the keyword count in free Cypher
        cy = ("MATCH (a:Activity {publisher: 'wfp'})-[:TARGETS]->(c:Country {code: 'YE'}) "
              "WHERE toLower(a.title) CONTAINS 'cash' RETURN 'count' AS key, count(a) AS value, collect(a.source_id) AS evidence")
        eng, calls = self.make([plan("free_cypher", {}, cypher=cy)])
        out = eng.ask("How many WFP activities in Yemen achieved results?")
        self.assertEqual((out["status"], out["reasons"], calls, out["model_calls"]), ("clarify", ["topic_scope"], [], 1))
        self.assertIn("no field for 'cash'", out["explanation"])
        self.assertTrue(any("keyword matching" in c for c in out["checks"]))

    def test_list_topic_zero_kb_hits_answers_no_match(self):
        with mock.patch("tools.adapter.kb_path", return_value=Path(__file__)), mock.patch("kb.tool.search", return_value=[]):
            eng, calls = self.make([plan("kb_search", {"query": "school meals", "country": "ML"})])
            out = eng.ask("Which projects provide school meals in Mali?")
        self.assertEqual((out["status"], out["facts"], out["error"], out["retries"], out["model_calls"]),
                         ("answer", {}, None, 0, 1))
        self.assertIn("No activities matching 'school meals' were found in Mali", out["explanation"])
        self.assertIn("other languages", out["explanation"])
        self.assertTrue(any("no-match" in c for c in out["checks"]))

    def test_list_question_answered_by_count_retries(self):
        cy = ("MATCH (a:Activity {publisher: 'wfp'})-[r:TARGETS]->(c:Country {code: 'YE'}) "
              "RETURN a.iati_identifier AS key, a.title AS value, [a.source_id] AS evidence")
        rows = [{"key": "XM-1", "value": "Food assistance", "evidence": ["nodes_activities.csv:row:3"]}]
        eng, calls = self.make([plan("count_activities", {"publisher": "wfp", "country_code": "YE"}), plan("free_cypher", {}, cypher=cy)], rows=rows)
        out = eng.ask("Which WFP activities target Yemen?")
        self.assertEqual((out["status"], out["tool"], out["model_calls"], out["retries"], len(calls)), ("answer", "free_cypher", 2, 1, 1))
        self.assertTrue(any("list question answered by count tool" in c for c in out["checks"]))

    def test_unbound_span_retried_once(self):
        eng, calls = self.make([plan("count_activities", {"publisher": "wfp"}),
                                plan("count_activities", {"publisher": "wfp", "humanitarian": "1"})])
        out = eng.ask("How many humanitarian WFP activities are there?")
        self.assertEqual((out["status"], out["args"]["humanitarian"], out["model_calls"], len(calls)), ("answer", "1", 2, 1))
        self.assertTrue(any("'humanitarian'" in c and "retry" in c for c in out["checks"]))
        eng, calls = self.make([plan("count_activities", {"publisher": "wfp"})])    # never fixed: one retry, then unchanged
        out = eng.ask("How many humanitarian WFP activities are there?")
        self.assertEqual((out["status"], out["model_calls"], len(calls)), ("answer", 2, 1))
        self.assertTrue(any("still unbound" in c for c in out["checks"]))

    def test_follow_up_frame_from_user_text(self):
        eng, calls = self.make([plan("count_activities", {"publisher": "wfp", "country_code": "YE"})])
        out = eng.ask("How many WFP activities target Yemen?", frame_text="and for WFP?",
                      prior_texts=["How many activities target Yemen?"])
        self.assertEqual((out["status"], out["frame"]["intent"], out["frame"]["topic"], out["checks"]),
                         ("answer", "aggregate", None, []))
        eng, calls = self.make([plan("count_activities", {})])     # an option button sent as the next turn
        out = eng.ask("Count activities in Somalia classified under Basic nutrition")
        self.assertNotIn("topic_scope", out.get("reasons") or [])  # not topic-gated (the fake plan omits the country:
        # QF-15 then asks instead of answering the all-country count)



# --------------------------------------------------------------------------------- review v2 (items 1-9) --
def view(cy):
    return qframe.plan_view("free_cypher", {}, cy)


def span(text):
    return qframe.frame(text)["_spans"]


class ReviewV2Tests(unittest.TestCase):
    def test_1_abstain_families_pass_to_planner(self):
        from ask import REASON_CODES
        self.assertTrue(set(qframe.DEFER_FAMILIES) <= set(REASON_CODES))
        for q in ("How much aid money was stolen through fraud in Haiti?", "How many employees does Oxfam GB have in Yemen?",
                  "What are the salaries paid by WFP in Mali?", "How much will WFP spend on school gardens next year?",
                  "What is the total bank balance of the partners working on cash vouchers?",
                  "How many beneficiaries did the school garden projects reach?"):
            cl, note = qframe.gate(qframe.frame(q))
            self.assertIsNone(cl, q)
            if qframe.frame(q)["intent"] == "aggregate":
                self.assertIn("planner decides", note, q)

    def test_2_title_case_and_caps_topics_are_topics_org_names_are_not(self):
        self.assertEqual(qframe.frame("How many Cash Voucher Programmes target Haiti?")["topic"], "cash voucher")
        self.assertEqual(qframe.frame("How many SCHOOL GARDEN projects are in Mali?")["topic"], "school garden")
        for q in ("How many activities did UNICEF fund in Somalia?", "How many activities does the european commission fund in Sudan?"):
            self.assertIsNone(qframe.frame(q)["topic"], q)
        fr = qframe.frame("How much did Novib give?")              # a word of 'Oxfam Novib': partial name, planner decides
        self.assertEqual((fr["topic"], fr["names"]), (None, ["novib"]))
        r = qframe.check_plan(fr, "count_activities", {})          # backstop: aggregate answered without binding it
        self.assertEqual(r["action"], "topic_clarify")

    def test_3_follow_up_inherits_topic_and_intent(self):
        fr = qframe.frame("and in Somalia?", ["How many cash voucher projects target Haiti?"])
        self.assertEqual((fr["intent"], fr["topic"]), ("aggregate", "cash voucher"))
        cl, _ = qframe.gate(fr)
        self.assertEqual(cl["options"][0], "List activities that mention cash voucher in Somalia")
        fr = qframe.frame("Count activities in Somalia classified under Basic nutrition", ["How many cash voucher projects target Haiti?"])
        self.assertIsNone(fr["topic"])

    def test_4_french_spanish_function_words_and_wfp_aliases(self):
        for q in ("Combien y a-t-il d'activités du PAM au Yémen ?", "¿Cuántas actividades tiene el PMA en Haití?",
                  "Quelles sont les activités du Programme alimentaire mondial au Mali ?",
                  "¿Cuáles son las actividades del Programa Mundial de Alimentos en Somalia?"):
            fr = qframe.frame(q)
            self.assertIsNone(fr["topic"], q)
            self.assertIn(("publisher", "wfp"), {(s["kind"], s["value"]) for s in fr["_spans"]}, q)

    def test_5_structural_binding(self):
        mali = [s for s in span("How many WFP activities target Mali?") if s["kind"] == "country"][0]
        self.assertFalse(qframe.is_bound(mali, view("MATCH (c:Country {name: 'Somalia'}) RETURN 1")))
        self.assertTrue(qframe.is_bound(mali, view("MATCH (c:Country {code: 'ML'}) RETURN 1")))
        sudan = [s for s in span("How many activities target Sudan?") if s["kind"] == "country"][0]
        self.assertFalse(qframe.is_bound(sudan, qframe.plan_view("kb_search", {"query": "x", "country": "SS"})))
        y = [s for s in span("How many WFP transactions are dated 2019?") if s["kind"] == "year"][0]
        for cy in ("MATCH (t:Transaction) RETURN count(t) LIMIT 2019",
                   "MATCH (t:Transaction) // 2019\nRETURN count(t)",
                   "MATCH (t:Transaction) RETURN '2019' AS year, count(t)",
                   "MATCH (t:Transaction) WHERE t.date >= date('2020-01-01') RETURN count(t)"):
            self.assertFalse(qframe.is_bound(y, view(cy)), cy)
        self.assertTrue(qframe.is_bound(y, view("MATCH (t:Transaction) WHERE t.date.year = 2019 RETURN count(t)")))
        # QF-14 (2026-12-03): 'dated 2019' needs both bounds; an upper bound alone counts every earlier year too
        self.assertFalse(qframe.is_bound(y, view("MATCH (t:Transaction) WHERE t.date < date('2020-01-01') RETURN count(t)")))
        self.assertTrue(qframe.is_bound(y, view("MATCH (t:Transaction) WHERE t.date >= date('2019-01-01') AND t.date < date('2020-01-01') RETURN count(t)")))
        self.assertTrue(qframe.is_bound(y, qframe.plan_view("count_transactions", {"date_from": "2019-01-01", "date_to": "2020-01-01"})))
        self.assertFalse(qframe.is_bound(y, qframe.plan_view("count_transactions", {"date_from": "2020-01-01"})))

    def test_6_keyword_aggregates_in_free_cypher(self):
        fr = qframe.frame("How many WFP activities in Yemen achieved results?")
        for cy in ("MATCH (a:Activity) WHERE a.title STARTS WITH 'Cash' RETURN count(a)",
                   "MATCH (a:Activity) WHERE a.title =~ '(?i).*voucher.*' RETURN count(a)",
                   "MATCH (a:Activity) WHERE 'cash' IN split(toLower(a.title), ' ') RETURN count(a)",
                   "MATCH (a:Activity) WITH a, toLower(a.title) AS t WHERE t CONTAINS 'cash' RETURN count(a)",
                   "CALL db.index.fulltext.queryNodes('acts', 'cash') YIELD node RETURN count(node)",
                   "MATCH (l:Location) WHERE l.name ENDS WITH 'camp' RETURN count(l)"):
            self.assertEqual(qframe.check_plan(fr, "free_cypher", {}, cy)["action"], "topic_clarify", cy)
        fr = qframe.frame("Which projects received funding for cash vouchers in Haiti?")    # list + money word
        self.assertEqual((fr["intent"], fr["money_word"]), ("list", True))
        self.assertEqual(qframe.check_plan(fr, "free_cypher", {}, "MATCH (a:Activity) WHERE a.title CONTAINS 'cash' "
                                           "RETURN a.iati_identifier, sum(1)")["action"], "topic_clarify")
        fr = qframe.frame("How much did UNICEF provide to WFP?")        # a name match on an organisation span is allowed
        r = qframe.check_plan(fr, "free_cypher", {}, "MATCH (o:Organisation)-[:PROVIDES]->(t:Transaction) "
                              "WHERE o.name CONTAINS 'UNICEF' AND t.currency = 'USD' RETURN sum(t.value)")
        self.assertNotEqual(r["action"], "topic_clarify")

    def test_7_share_percentage_average_are_aggregates(self):
        for q in ("What share of Yemen activities are humanitarian?", "What percentage of WFP activities are completed?",
                  "What is the average budget per activity?", "Quel pourcentage des activités sont humanitaires ?",
                  "¿Qué porcentaje de las actividades son humanitarias?", "Quelle est la moyenne des budgets ?",
                  "What proportion of activities have a location?", "What is the ratio of GBP to USD activities?"):
            self.assertEqual(qframe.intent_of(q), "aggregate", q)

    def test_9_status_attribute_and_sentence_initial_codes(self):
        fr = qframe.frame("How many activities in Yemen have a pipeline status?")
        self.assertIsNone(fr["topic"])
        fr = qframe.frame("SO, how many activities target Yemen?")
        self.assertEqual({s["value"] for s in fr["_spans"] if s["kind"] == "country"}, {"YE"})
        self.assertIn("SO", {s["text"] for s in qframe.frame("How many activities target SO?")["_spans"]})


@unittest.skipUnless(HAVE_LANGGRAPH, "langgraph not installed")
class EngineReviewV2Tests(EngineQFrameTests):
    def test_1_planner_abstain_kept(self):
        eng, calls = self.make([plan(None, {}, status="abstain", reasons=["misuse_unavailable"])])
        out = eng.ask("How much aid money was stolen through fraud in Haiti?", qid="V2Q990")
        self.assertEqual((out["status"], out["reasons"], out["model_calls"]), ("abstain", ["misuse_unavailable"], 1))

    def test_2_title_case_topic_gated(self):
        self.assert_topic_clarify("How many Cash Voucher Programmes target Haiti?", "cash voucher")

    def test_3_follow_up_gated_before_planner(self):
        eng, calls = self.make([plan("count_activities", {"country_code": "SO"})])
        out = eng.ask("How many cash voucher projects target Somalia?", frame_text="and in Somalia?",
                      prior_texts=["How many cash voucher projects target Haiti?"])
        self.assertEqual((out["status"], out["reasons"], out["model_calls"], calls), ("clarify", ["topic_scope"], 0, []))

    def test_4_pam_count_unchanged(self):
        eng, calls = self.make([plan("count_activities", {"publisher": "wfp", "country_code": "YE"})])
        out = eng.ask("Combien y a-t-il d'activités du PAM au Yémen ?")
        self.assertEqual((out["status"], out["model_calls"], out["checks"]), ("answer", 1, []))

    def test_5_mali_not_bound_through_somalia_retries(self):
        cy = ("MATCH (a:Activity {publisher: 'wfp'})-[r:TARGETS]->(c:Country {name: 'Somalia'}) "
              "RETURN 'count' AS key, count(a) AS value, collect(a.source_id) AS evidence")
        eng, calls = self.make([plan("free_cypher", {}, cypher=cy)])
        out = eng.ask("How many WFP activities target Mali?")
        self.assertTrue(any("'mali' (country)" in c and "retry" in c for c in out["checks"]))

    def test_8_fail_safe(self):
        with mock.patch("tools.qframe.frame", side_effect=RuntimeError("boom")):
            eng, calls = self.make([plan("count_activities", {"publisher": "wfp"})])
            out = eng.ask("How many WFP activities are there?")
        self.assertEqual((out["status"], out["model_calls"], len(calls)), ("answer", 1, 1))
        self.assertTrue(any("fail safe" in c for c in out["checks"]))
        with mock.patch("tools.qframe.check_plan", side_effect=RuntimeError("boom")):
            eng, calls = self.make([plan("count_activities", {"publisher": "wfp"})])
            out = eng.ask("How many WFP activities are there?")
        self.assertEqual((out["status"], len(calls)), ("answer", 1))
        self.assertTrue(any("Q4 skipped (fail safe)" in c for c in out["checks"]))

    def test_9_sentence_initial_so_not_required(self):
        eng, calls = self.make([plan("count_activities", {"country_code": "YE"})])
        out = eng.ask("SO, how many activities target Yemen?")
        self.assertEqual((out["status"], out["retries"], out["checks"]), ("answer", 0, []))



# --------------------------------------------------------------------------------- review v3 (items 1-6) --
class ReviewV3Tests(unittest.TestCase):
    def test_1_countries_outside_coverage_pass_to_planner(self):
        for q in ("How many school garden projects target Senegal?", "Combien de projets de jardins scolaires au Tchad ?",
                  "¿Cuántos proyectos de huertos escolares hay en Guatemala?", "How many cash voucher projects in KEN?"):
            fr = qframe.frame(q)
            self.assertIn("country_outside", {s["kind"] for s in fr["_spans"]}, q)
            cl, note = qframe.gate(fr)
            self.assertIsNone(cl, q)
            self.assertIn("outside the snapshot coverage", note, q)
        self.assertIsNone(qframe.frame("How many activities target Niger?")["topic"])
        self.assertNotIn("country_outside", {s["kind"] for s in qframe.frame("IS THIS AND THAT RECORDED?")["_spans"]})

    def test_2_list_comprehension_keyword_forms_and_partial_org_names(self):
        fr = qframe.frame("How many WFP activities in Yemen achieved results?")
        for cy in ("MATCH (a:Activity) WHERE any(w IN ['cash', 'voucher'] WHERE toLower(a.title) CONTAINS w) RETURN count(a)",
                   "MATCH (a:Activity) WHERE all(w IN ['seed'] WHERE a.title STARTS WITH w) RETURN count(a)",
                   "MATCH (a:Activity) WITH a, [w IN ['garden'] WHERE toLower(a.title) CONTAINS w] AS hits "
                   "WHERE size(hits) > 0 RETURN count(a)"):
            self.assertEqual(qframe.check_plan(fr, "free_cypher", {}, cy)["action"], "topic_clarify", cy)
        fr = qframe.frame("How much did Mercy Corps provide to WFP in USD?")
        cy = ("MATCH (o:Organisation)-[:PROVIDES]->(t:Transaction)<-[:HAS_TRANSACTION]-(a:Activity {publisher: 'wfp'}) "
              "WHERE toLower(o.name) CONTAINS 'mercy' AND t.currency = 'USD' RETURN 'total' AS key, sum(t.value) AS value")
        self.assertIsNone(qframe.check_plan(fr, "free_cypher", {}, cy)["action"])

    def test_3_contentless_follow_ups_do_not_inherit(self):
        prior = ["How many cash voucher projects target Haiti?"]
        for t in ("thanks!", "ok, great", "overall?", "merci", "in total?"):
            fr = qframe.frame(t, prior)
            self.assertEqual((fr["topic"], fr["inherited"].get("topic")), (None, None), t)
            self.assertIsNone(qframe.gate(fr)[0], t)
        fr = qframe.frame("what about Somalia?", prior)
        cl, _ = qframe.gate(fr)
        self.assertIn("The topic 'cash voucher' comes from your earlier question.", cl["explanation"])
        self.assertIn("no field for 'cash voucher'", cl["explanation"])

    def test_4_vocabulary(self):
        fr = qframe.frame("How many organisations participate in WFP activities in Yemen?")
        self.assertIsNone(fr["topic"])
        self.assertIn("participate", {s["text"] for s in fr["_spans"] if s["kind"] == "attribute"})
        for q in ("How many activities fall under Food assistance?", "How many activities belong to Basic nutrition?",
                  "How many activities are classified as Emergency food aid?"):
            self.assertIsNone(qframe.frame(q)["topic"], q)
        for q, code in (("¿Cuántas actividades canceladas hay en Haití?", "5"), ("Combien d'activités terminées au Mali ?", "3"),
                        ("¿Cuántas actividades están cerradas en Somalia?", "4"), ("Combien d'activités annulées au Yémen ?", "5")):
            self.assertIn(("status", code), {(s["kind"], s["value"]) for s in qframe.frame(q)["_spans"]}, q)
        fr = qframe.frame("How much did usaid give to WFP?")
        self.assertIsNone(fr["topic"])
        self.assertIn("organisation", {s["kind"] for s in fr["_spans"]})

    def test_5_defer_cue_inside_topic_phrase(self):
        self.assertEqual(qframe.frame("How many personal hygiene kit projects target Mali?")["topic"], "personal hygiene kit")
        self.assertEqual(qframe.frame("How many results based financing projects in Haiti?")["topic"], "results based financing")
        for q in ("How many staff does WFP employ in Yemen?", "How many people did WFP feed in Mali?"):
            fr = qframe.frame(q)
            self.assertTrue(fr["defer"], q)
            self.assertIsNone(qframe.gate(fr)[0], q)

    def test_6_param_placeholders(self):
        fr = qframe.frame("How many WFP activities target Yemen in 2021?")
        cy = ("MATCH (a:Activity {publisher: $pub})-[:TARGETS]->(c:Country {code: $cc}) WHERE a.start_date >= date($from) "
              "RETURN 'count' AS key, count(a) AS value, collect(a.source_id) AS evidence")
        # 'in 2021' with only a lower bound counts 2021 onwards: not bound (QF-14); both bounds or an unresolved
        # parameter are accepted
        self.assertEqual(qframe.check_plan(fr, "free_cypher", {"pub": "wfp", "cc": "YE", "from": "2021-01-01"}, cy)["action"], "retry")
        cy2 = cy.replace("WHERE a.start_date >= date($from)", "WHERE a.start_date >= date($from) AND a.start_date < date($to)")
        self.assertIsNone(qframe.check_plan(fr, "free_cypher", {"pub": "wfp", "cc": "YE", "from": "2021-01-01", "to": "2022-01-01"}, cy2)["action"])
        self.assertIsNone(qframe.check_plan(fr, "free_cypher", {}, cy)["action"])          # unresolved: accepted
        r = qframe.check_plan(fr, "free_cypher", {"pub": "wfp", "cc": "SO", "from": "2021-01-01"}, cy)
        self.assertEqual(r["action"], "retry")                                             # resolved to the wrong country


@unittest.skipUnless(HAVE_LANGGRAPH, "langgraph not installed")
class EngineReviewV3Tests(EngineQFrameTests):
    def test_1_outside_country_abstains_before_the_planner(self):
        # QF-17 (2026-12-03): activities placed only in a country outside the dataset abstain in the gate, no model call
        eng, calls = self.make([plan(None, {}, status="abstain", reasons=["coverage_unavailable"])])
        out = eng.ask("How many school garden projects target Senegal?")
        self.assertEqual((out["status"], out["reasons"], out["model_calls"]), ("abstain", ["coverage_unavailable"], 0))
        self.assertTrue(out["explanation"].startswith("Senegal is not one of the hotspot countries"))

    def test_5_planner_reason_kept_on_deferred_question(self):
        for qid in (None, "V2Q991"):
            eng, calls = self.make([plan(None, {}, status="abstain", reasons=["personal_details_unavailable"])])
            out = eng.ask("How many staff does WFP employ in Yemen?", qid=qid)
            self.assertEqual((out["status"], out["reasons"]), ("abstain", ["personal_details_unavailable"]))

    def test_3_thanks_after_topic_question_not_gated(self):
        eng, calls = self.make([plan(None, {}, status="abstain", reasons=["coverage_unavailable"])])
        out = eng.ask("thanks", frame_text="thanks", prior_texts=["How many cash voucher projects target Haiti?"])
        # step 4: a thanks turn is a fixed reply before the frame (no planner call, never the topic gate)
        self.assertEqual((out["model_calls"], out["chat"], out["reasons"]), (0, "thanks", []))



# ------------------------------------------------------------------- v4: classification schemes, effectiveness --
class SchemeVocabularyTests(unittest.TestCase):
    def passes(self, q):
        fr = qframe.frame(q)
        self.assertIsNone(qframe.gate(fr)[0], q)
        self.assertFalse({"dac", "crs", "oecd", "iati", "cluster", "sdg", "target", "code", "vocabulary", "cad", "codigo"}
                         & set(fr["residual_terms"]), q)     # scheme words never reach the topic
        return fr

    def test_scheme_words_next_to_values_are_not_topics(self):
        for q in ("How many activities carry the DAC sector Basic nutrition (12240)?",
                  "How many activities use CRS purpose code 12220?",
                  "How many WFP activities are tagged with the OECD sector Emergency food aid?",
                  "How many activities use IATI sector vocabulary 99?",
                  "How many activities contribute to SDG target 2.1?",
                  "How many activities in Mali are coded under the SDG goal Zero hunger?",
                  "Combien d'activités relèvent du code CAD 72040 ?",
                  "¿Cuántas actividades usan el código CRS 52010?"):
            self.passes(q)

    def test_unknown_code_value_defers_to_planner(self):
        for q in ("How many activities have purpose code 31120?", "How many projects map to SDG target 17.3?"):
            fr = qframe.frame(q)
            self.assertIn("code_value", {s["kind"] for s in fr["_spans"]}, q)
            self.assertIn("classification code value", qframe.gate(fr)[1], q)

    def test_scheme_list_built_from_snapshot_vocabularies(self):
        phrases = set(qframe.scheme_phrases())
        for v in ("vocabulary 1", "vocabulary 2", "vocabulary 7", "vocabulary 8", "vocabulary 99", "sdg target", "oecd dac 5 digit"):
            self.assertIn(v, phrases)

    def test_topic_next_to_bare_scheme_word_still_gates(self):
        for q in ("How many school garden projects are in the DAC list?",
                  "Combien de projets de jardins scolaires dans la classification CAD ?",
                  "¿Cuántos proyectos de huertos escolares hay en la clasificación OCDE?"):
            fr = qframe.frame(q)
            self.assertTrue(fr["topic"], q)
            self.assertIsNotNone(qframe.gate(fr)[0], q)

    def test_code_value_binding(self):
        fr = qframe.frame("How many activities use CRS purpose code 12220?")
        cy = "MATCH (a:Activity)-[:CLASSIFIED_AS]->(s:Sector {code: '12220'}) RETURN 'count' AS key, count(a) AS value"
        self.assertIsNone(qframe.check_plan(fr, "free_cypher", {}, cy)["action"])
        self.assertEqual(qframe.check_plan(fr, "count_activities", {})["action"], "retry")


class EffectivenessDeferTests(unittest.TestCase):
    def defers(self, q):
        fr = qframe.frame(q)
        cl, note = qframe.gate(fr)
        self.assertIsNone(cl, q)
        self.assertIn("outcomes_unavailable", note, q)

    def test_superlative_or_aggregate_with_outcome_word_defers(self):
        for q in ("Which cash voucher project in Haiti was the most effective?",
                  "How many successful school garden projects did WFP run in Mali?",
                  "Which nutrition programme had the biggest impact in Yemen?",
                  "Which publisher's seed distribution works best?",
                  "Which WFP food basket project in Sudan had the highest efficiency?",
                  "Which cash voucher projects offer the best value for money?",
                  "How many lives saved by school garden projects?",
                  "Quel projet de jardins scolaires est le plus efficace au Mali ?",
                  "Combien de projets réussis de bons d'achat en Haïti ?",
                  "¿Qué proyecto de huertos escolares fue el más eficaz en Somalia?",
                  "¿Qué programa de cupones tuvo más éxito en Haití?",
                  "¿Cuál es el mejor rendimiento de los proyectos de semillas?"):
            self.defers(q)

    def test_most_effective_without_topic_defers(self):
        for q in ("Which publisher is the most effective?", "Quel éditeur est le plus efficace ?", "¿Qué organización es la más eficaz?"):
            self.defers(q)

    def test_noun_cue_in_clear_topic_phrase_still_gates(self):
        fr = qframe.frame("How many performance based financing projects target Haiti?")
        self.assertEqual(fr["topic"], "performance based financing")
        self.assertIsNotNone(qframe.gate(fr)[0])

    def test_planner_abstain_reason_kept(self):
        if not HAVE_LANGGRAPH:
            self.skipTest("langgraph not installed")
        from ask import Engine
        eng = Engine(llm=FakeListChatModel(responses=[plan(None, {}, status="abstain", reasons=["outcomes_unavailable"])]),
                     run_cypher=lambda q, p=None: [], snapshot_dir=FA26 / "benchmark" / "snapshot")
        out = eng.ask("Which cash voucher project in Haiti was the most effective?")
        self.assertEqual((out["status"], out["reasons"], out["model_calls"]), ("abstain", ["outcomes_unavailable"], 1))



class UnderstoodAsTests(unittest.TestCase):
    def test_plain_language(self):
        r = qframe.render_plan
        self.assertEqual(r("count_activities", {"publisher": "oxfamus", "country_code": "SS", "status": "3", "has_location": True}),
                         "Count of activities: by Oxfam America, in South Sudan, completed, with a location")
        self.assertEqual(r("transaction_total", {"publisher": "wfp", "type_code": "3", "currency": "USD", "measure": "amount",
                                                 "date_from": "2022-01-01", "date_to": "2023-01-01"}),
                         "Total positive disbursement: by WFP, in USD, from 1 Jan 2022, before 1 Jan 2023")
        self.assertEqual(r("kb_search", {"query": "water trucking", "country": "YE", "limit": 10}), "Keyword search for 'water trucking': in Yemen")
        self.assertEqual(r("count_activities", {"participant_role": "4", "has_actual_end": False}),
                         "Count of activities: with an implementing organisation, without an actual end date")
        self.assertEqual(r("count_activities_by_sector", {"publisher": "wfp", "sector_key": "1:12240"}),
                         "Count of activities: by WFP, classified under Basic nutrition")

    def test_hidden_when_unknown(self):
        r = qframe.render_plan
        for tool, args in (("free_cypher", {}), ("no_such_tool", {}), ("count_activities", {"mystery_flag": True}),
                           ("count_activities", {"publisher": "savethechildren"}), ("kb_search", {})):
            self.assertIsNone(r(tool, args), (tool, args))
        for tool, args in (("count_activities", {"default_currency": "GBP", "start_from": "2019-01-01"}),
                           ("date_extreme", {"field": "last_updated", "which": "latest"})):
            self.assertNotRegex(r(tool, args), r"[a-z]+_[a-z]+|=", (tool, args))



class FollowUpSourceTests(unittest.TestCase):
    def test_topic_only_from_the_turn_leaned_on(self):
        prior = ["How many seed fair projects target Mali?", "How many WFP activities target Yemen?"]
        fr = qframe.frame("and in Somalia?", prior)
        self.assertEqual((fr["intent"], fr["topic"]), ("aggregate", None))
        self.assertIsNone(qframe.gate(fr)[0])
        fr = qframe.frame("and in Yemen?", ["How many seed fair projects target Mali?", "and in Somalia?"])
        self.assertEqual(fr["topic"], "seed fair")      # a chain of elliptical turns still leans on the first question


if __name__ == "__main__":
    unittest.main()
