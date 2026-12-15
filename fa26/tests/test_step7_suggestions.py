"""Step 7 (2026-12-01): follow-up suggestions come only from web/suggestions.json, which scripts/build_suggestions.py
pre-ran against the graph. Here: every stored suggestion passes the turn rule, the frame and the Q3 gate, binds in Q4,
and its count matches the snapshot CSVs (an independent oracle); the picker never offers the question just asked.
No API, no database."""
import csv
import json
import os
import sys
import unittest
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
for p in (FA26 / "web", FA26 / "src"):
    sys.path.insert(0, str(p))
from tools import qframe, turns  # noqa: E402
import suggest  # noqa: E402

# the weekly re-pin pull request: the suggestions are rebuilt by the release job after the graph holds the new data
PENDING = os.environ.get("IATI_SUGGESTIONS_PENDING") == "1"

SNAP = FA26 / "benchmark" / "snapshot"
SUGS = json.loads((FA26 / "web" / "suggestions.json").read_text())["suggestions"]


class Stored(unittest.TestCase):
    def test_every_suggestion_passes_the_checks_and_has_rows(self):
        csv.field_size_limit(10 ** 9)
        pub = {r["iati_identifier"]: r["publisher"] for r in csv.DictReader((SNAP / "nodes_activities.csv").open(encoding="utf-8"))}
        tg = {}
        for r in csv.DictReader((SNAP / "rel_targets_country.csv").open(encoding="utf-8")):
            tg.setdefault(r["country_code"], set()).add(r["iati_identifier"])
        self.assertGreaterEqual(len(SUGS), 20)
        for s in SUGS:
            self.assertIsNone(turns.classify(s["q"]), s["q"])
            fr = qframe.frame(s["q"])
            self.assertIsNone(qframe.gate(fr)[0], s["q"])
            self.assertIsNone(qframe.check_plan(fr, s["tool"], s["args"])["action"], s["q"])
            ids = set(pub)
            if s["args"].get("country_code"):
                ids &= tg.get(s["args"]["country_code"], set())
            if s["args"].get("publisher"):
                ids = {i for i in ids if pub[i] == s["args"]["publisher"]}
            self.assertGreater(len(ids), 0, s["q"])
            if s["tool"] == "count_activities":
                self.assertEqual(str(len(ids)), str(s["value"]), s["q"])


@unittest.skipIf(PENDING, "suggestions are rebuilt after the re-pin is merged")
class Picker(unittest.TestCase):
    def test_same_country_never_the_question_itself(self):
        a = {"status": "answer", "facts": {"count": {"value": "65"}}, "tool": "count_activities", "args": {"country_code": "HT"},
             "frame": {"structured_spans": [{"kind": "country", "value": "HT"}]}}
        out = suggest.pick(a, "How many activities target Haiti?")
        self.assertTrue(out)
        self.assertNotIn("How many activities target Haiti?", out)
        self.assertTrue(all("Haiti" in q for q in out), out)
        self.assertLessEqual(len(out), 3)

    def test_nothing_for_clarify_failed_or_outage(self):
        self.assertEqual(suggest.pick({"status": "clarify"}, "x"), [])
        self.assertEqual(suggest.pick({"status": "answer", "facts": {}}, "x"), [])
        self.assertEqual(suggest.pick({"status": "answer", "facts": {"c": {}}, "unavailable": "database"}, "x"), [])


@unittest.skipIf(PENDING, "suggestions are rebuilt after the re-pin is merged")
class NamesAndStaleness(unittest.TestCase):
    def test_names_in_rt_args_map_to_codes(self):
        a = {"status": "answer", "facts": {"x": {"value": "t"}}, "tool": "rt_activities", "args": {"country": "Somalia", "publisher": "WFP"}}
        out = suggest.pick(a, "List WFP activities in Somalia")
        self.assertTrue(out and all("Somalia" in q for q in out), out)

    def test_file_matches_the_snapshot(self):
        d = json.loads((FA26 / "web" / "suggestions.json").read_text())
        self.assertEqual(d["snapshot"], suggest.fingerprint())
