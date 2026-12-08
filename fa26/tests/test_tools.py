"""Offline tests for the deterministic query tools and the entity resolver (no database, no API)."""
import re
import sys
import unittest
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FA26 / "src"))
from tools import TOOLS, validate_args, run_tool, OrgResolver  # noqa: E402
from text2cypher_eval import guard_query  # noqa: E402


class TemplateTests(unittest.TestCase):
    def test_every_template_passes_the_read_only_guard(self):
        for name, t in TOOLS.items():
            with self.subTest(tool=name):
                guard_query(t["cypher"].strip())

    def test_declared_params_match_cypher_placeholders(self):
        for name, t in TOOLS.items():
            with self.subTest(tool=name):
                self.assertEqual(set(re.findall(r"\$(\w+)", t["cypher"])), set(t["params"]))

    def test_every_template_returns_key_value_evidence(self):
        for name, t in TOOLS.items():
            with self.subTest(tool=name):
                for col in ("AS key", "AS value", "AS evidence"):
                    self.assertIn(col, t["cypher"])

    def test_required_and_enum_validation(self):
        with self.assertRaisesRegex(ValueError, "required"):
            validate_args("transaction_total", {"publisher": "wfp", "type_code": "1"})
        with self.assertRaisesRegex(ValueError, "not in"):
            validate_args("transaction_total", {"publisher": "wfp", "type_code": "9", "currency": "USD"})
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            validate_args("activities_per_publisher", {"start_from": "2020"})
        with self.assertRaisesRegex(ValueError, "unknown parameters"):
            validate_args("participants_by_role", {"role": "1"})

    def test_injection_cannot_reach_cypher(self):
        with self.assertRaises(ValueError):
            validate_args("count_activities_by_sector", {"publisher": "wfp", "sector_key": "1:72040' OR 1=1 //"})
        with self.assertRaises(ValueError):
            validate_args("activities_per_publisher_by_country", {"country_code": "SO RETURN 1"})

    def test_defaults_and_manifest_fallback(self):
        calls = []
        def fake_run(q, p):
            calls.append((q, p))
            return [{"key": "total", "value": 0, "evidence": [None]}]
        out = run_tool(fake_run, "transaction_total", {"publisher": "wfp", "type_code": "1", "currency": "USD"})
        self.assertEqual(calls[0][1]["date_from"], None)
        self.assertEqual(out["rows"][0]["evidence"], ["manifest:nodes_activities.csv", "manifest:nodes_transactions.csv"])
        out = run_tool(fake_run, "multi_publisher_participants", {})
        self.assertEqual(out["params"], {"min_publishers": 2})


class ResolverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = OrgResolver.from_csv(FA26 / "benchmark" / "snapshot" / "nodes_organisations.csv")

    def test_alias_groups_return_every_identifier(self):
        self.assertEqual(self.r.resolve("UK government")["refs"], ["XM-DAC-12", "XM-DAC-12-1"])
        self.assertEqual(set(self.r.resolve("WFP")["refs"]), {"XM-DAC-41140", "name:UN World Food Programme (WFP)"})
        self.assertEqual(len(self.r.resolve("ECHO")["refs"]), 2)

    def test_exact_name_beats_contained_alias(self):
        self.assertEqual(self.r.resolve("Oxfam Novib")["refs"], ["NL-KVK-27108436"])

    def test_typed_ref_resolves_to_itself(self):
        # a ref typed as-is must not be read as words ("US-EIN-..." used to resolve to the US government)
        for ref in ("US-EIN-23-7069110", "us-ein-23-7069110", "GB-CHC-202918", "XM-DAC-41140", "NL-KVK-27108436"):
            out = self.r.resolve(ref)
            self.assertEqual(out["refs"], [ref.upper()], ref)
            self.assertEqual(out["candidates"][0]["via"], "exact-ref", ref)

    def test_countries(self):
        self.assertEqual(self.r.resolve("DRC")["refs"], ["CD"])
        self.assertEqual(self.r.resolve("South Sudan")["kind"], "country")

    def test_placeholders_are_not_organisations(self):
        self.assertNotIn("MU", self.r.resolve("Multilateral")["refs"])

    def test_duplicate_groups_cover_known_pairs(self):
        groups = {g["group"]: g["n"] for g in self.r.duplicate_groups()}
        for g in ("WFP", "UK_GOV", "US_GOV", "EU_ECHO", "UNICEF"):
            self.assertGreaterEqual(groups.get(g, 0), 2, g)


class CrosscheckTests(unittest.TestCase):
    """Independent csv/Decimal references used by notebook 07. The expected values are computed here a second way
    from the pinned dataset (not stored), so the test holds for any dataset version; the structural findings
    (WFP commitments mirror expenditure, no shared partner on raw refs between Oxfam GB and WFP) are asserted as such."""
    @classmethod
    def setUpClass(cls):
        import csv
        from tools import crosscheck as cc
        from config import SNAPSHOT_DIR
        cls.cc = cc; cls.t = cc.load(SNAPSHOT_DIR)
        csv.field_size_limit(10_000_000)
        def rows(name):
            with (SNAPSHOT_DIR / name).open(encoding="utf-8", newline="") as fh:
                return list(csv.DictReader(fh))
        cls.rows = staticmethod(rows)

    def test_participation_duplicates_explain_relationship_counts(self):
        from collections import Counter
        c = Counter((r["org_ref"], r["iati_identifier"], r["role"]) for r in self.rows("rel_participates.csv"))
        self.assertEqual(self.cc.participation_duplicates(self.t), sum(n - 1 for n in c.values()))

    def test_wfp_commitments_mirror_expenditure(self):
        from decimal import Decimal
        pub = {a["iati_identifier"]: a["publisher"] for a in self.rows("nodes_activities.csv")}
        m = self.cc.wfp_mirror(self.t)
        self.assertEqual(m["2"], m["4"])
        want = sum((Decimal(r["value"]) for r in self.rows("nodes_transactions.csv")
                    if r["type"] == "2" and pub[r["iati_identifier"]] == "wfp" and Decimal(r["value"]) > 0), Decimal(0))
        self.assertEqual(m["2"]["positive"], want)
        self.assertGreater(want, 0)

    def test_shared_partners_zero_on_raw_refs(self):
        self.assertEqual(self.cc.shared_partners(self.t, "oxfamgb", "wfp"), {})
        pub = {a["iati_identifier"]: a["publisher"] for a in self.rows("nodes_activities.csv")}
        acts = {}
        for r in self.rows("rel_participates.csv"):
            if pub[r["iati_identifier"]] in ("oxfamgb", "oxfamus"):
                acts.setdefault(r["org_ref"], set()).add(r["iati_identifier"])
        want = {ref: len(a) for ref, a in acts.items() if {pub[i] for i in a} == {"oxfamgb", "oxfamus"}}
        self.assertEqual(self.cc.shared_partners(self.t, "oxfamgb", "oxfamus"), want)
        self.assertIn("US-EIN-23-7069110", want)            # Oxfam America's own ref appears on Oxfam GB activities

    def test_somalia_top_funder_matches_independent_sum(self):
        from decimal import Decimal
        from collections import defaultdict
        so = {r["iati_identifier"] for r in self.rows("rel_targets_country.csv") if r["country_code"] == "SO"}
        tx = {r["tx_id"]: r for r in self.rows("nodes_transactions.csv")}
        reporter = {r["iati_identifier"]: r["org_ref"] for r in self.rows("rel_reports.csv")}
        agg = defaultdict(Decimal)
        for e in self.rows("rel_transaction_edges.csv"):
            r = tx.get(e["tx_id"])
            if (e["edge"] == "PROVIDED_BY" and r and r["iati_identifier"] in so and r["type"] == "1" and r["currency"] == "USD"
                    and e["org_ref"] != reporter.get(r["iati_identifier"])):      # exclude_self, as the tool does
                agg[e["org_ref"]] += Decimal(r["value"])
        ref, val = max(agg.items(), key=lambda kv: kv[1])
        top = self.cc.country_top_funders(self.t, "SO", ("1",), "USD", True, 1)
        self.assertEqual(list(top), [f"{ref} [USD]"])
        self.assertEqual(top[f"{ref} [USD]"], val)

if __name__ == "__main__":
    unittest.main(verbosity=1)
