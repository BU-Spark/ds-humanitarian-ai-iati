"""src/dataset.py (2026-12-02): the pinned dataset is the single source. Verification, scope computed from the CSVs,
the graph check's three outcomes, and /api/meta's report of them. No database, no model."""
import csv
import json
import shutil
import sys
import unittest
from collections import Counter
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
for p in (FA26 / "web", FA26 / "src"):
    sys.path.insert(0, str(p))
import dataset  # noqa: E402

SNAP = FA26 / "benchmark" / "snapshot"


def rows(d, name):
    csv.field_size_limit(10_000_000)
    with (Path(d) / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


class Manifest(unittest.TestCase):
    def test_pinned_dataset_verifies_and_is_cached(self):
        dataset._cache.clear()
        m = dataset.manifest(SNAP)
        self.assertEqual(m["snapshot_id"], dataset.snapshot_id_of(m["files"]))
        self.assertEqual(dataset.fingerprint(SNAP), m["snapshot_id"][:16])
        self.assertIs(dataset.manifest(SNAP), m)                      # verified once per process

    def test_scope_matches_independent_counts(self):
        s = dataset.scope(SNAP)
        acts = rows(SNAP, "nodes_activities.csv")
        self.assertEqual(s["activities"], len(acts))
        self.assertEqual({k: v["activities"] for k, v in s["publishers"].items()}, dict(Counter(a["publisher"] for a in acts)))
        self.assertEqual(s["transactions"], len(rows(SNAP, "nodes_transactions.csv")))
        per_c = Counter(r["country_code"] for r in rows(SNAP, "rel_targets_country.csv") if r["is_hotspot"].lower() in ("true", "1"))
        self.assertEqual({c: v["activities"] for c, v in s["countries"].items()}, {c: per_c.get(c, 0) for c in s["countries"]})
        self.assertEqual(set(dataset.publisher_names(SNAP)), set(s["publishers"]))
        self.assertIn(" and ", dataset.publishers_phrase(SNAP))
        self.assertTrue(dataset.countries_phrase(SNAP).startswith(f"{len(s['countries'])} hunger-hotspot"))

    def test_tampering_is_refused(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            for p in SNAP.glob("*"):
                shutil.copyfile(p, d / p.name)
            with (d / "nodes_activities.csv").open("ab") as fh:
                fh.write(b"\n")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                dataset.verify(d)
            shutil.copyfile(SNAP / "nodes_activities.csv", d / "nodes_activities.csv")
            (d / "extra.csv").write_text("a\n1\n")
            with self.assertRaisesRegex(ValueError, "inventory"):
                dataset.verify(d)
            (d / "extra.csv").unlink()
            m = json.loads((d / "manifest.json").read_text())
            m["snapshot_id"] = "0" * 64
            (d / "manifest.json").write_text(json.dumps(m))
            with self.assertRaisesRegex(ValueError, "snapshot_id"):
                dataset.verify(d)


class GraphCheck(unittest.TestCase):
    def run_cypher_with(self, sid, n):
        def rc(q, p=None):
            if "LoadMeta" in q:
                return [{"sid": sid, "src": "x"}] if sid is not None else []
            return [{"n": n}]
        return rc

    def test_three_outcomes(self):
        m = dataset.manifest(SNAP)
        want_n = m["files"]["nodes_activities.csv"]["rows"]
        self.assertTrue(dataset.check_graph(self.run_cypher_with(m["snapshot_id"], want_n), SNAP)["ok"])
        self.assertFalse(dataset.check_graph(self.run_cypher_with("f" * 64, want_n), SNAP)["ok"])
        self.assertFalse(dataset.check_graph(self.run_cypher_with(m["snapshot_id"], 1), SNAP)["ok"])    # partial load
        self.assertIsNone(dataset.check_graph(self.run_cypher_with(None, want_n), SNAP)["ok"])        # unverified (D1)
        self.assertFalse(dataset.check_graph(self.run_cypher_with(None, want_n + 1), SNAP)["ok"])

        def down(q, p=None):
            raise ConnectionError("x")
        self.assertIsNone(dataset.check_graph(down, SNAP)["ok"])
        import tempfile
        with tempfile.TemporaryDirectory() as t:                      # unpinned directory: not checkable, no raise
            self.assertIsNone(dataset.check_graph(self.run_cypher_with(None, 1), Path(t))["ok"])


try:
    from fastapi.testclient import TestClient
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    HAVE = True
except ImportError:
    HAVE = False


@unittest.skipUnless(HAVE, "fastapi not installed")
class MetaReportsTheGraph(unittest.TestCase):
    def tearDown(self):
        import server
        server._engine = None

    def meta_with(self, run_cypher):
        import server
        from ask import Engine
        server._engine = Engine(llm=FakeListChatModel(responses=["{}"]), run_cypher=run_cypher, snapshot_dir=SNAP)
        return TestClient(server.app).get("/api/meta").json()["dataset"]

    def test_match_mismatch_and_down(self):
        m = dataset.manifest(SNAP)
        sid, n = m["snapshot_id"], m["files"]["nodes_activities.csv"]["rows"]
        good = self.meta_with(lambda q, p=None: [{"sid": sid, "src": "x"}] if "LoadMeta" in q else [{"n": n}])
        self.assertEqual((good["snapshot_id"], good["graph"]["ok"]), (sid, True))
        bad = self.meta_with(lambda q, p=None: [{"sid": "a" * 64, "src": "x"}] if "LoadMeta" in q else [{"n": n}])
        self.assertFalse(bad["graph"]["ok"])
        self.assertIn("a" * 12, bad["graph"]["detail"])

        def down(q, p=None):
            raise ConnectionError("no")
        self.assertIsNone(self.meta_with(down)["graph"]["ok"])

    def test_engine_failure_does_not_break_meta(self):
        import server
        from unittest import mock
        server._engine = None
        with mock.patch("ask.Engine", side_effect=RuntimeError("no key")):
            d = TestClient(server.app).get("/api/meta").json()["dataset"]
        self.assertEqual((d["activities"], d["graph"]["ok"]), (dataset.scope(SNAP)["activities"], None))


class Pin(unittest.TestCase):
    """scripts/build_dataset.py pin: staged then swapped, provenance copied, a changed dataset needs a new version."""
    def test_pin_rules(self):
        import importlib.util, tempfile
        from unittest import mock
        spec = importlib.util.spec_from_file_location("build_dataset", FA26 / "scripts" / "build_dataset.py")
        bd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bd)
        with tempfile.TemporaryDirectory() as t:
            src, out = Path(t) / "graph", Path(t) / "pinned"
            src.mkdir()
            for p in SNAP.glob("*.csv"):
                shutil.copyfile(p, src / p.name)
            (src / "candidate.json").write_text(json.dumps({"built_runs": {"wfp": "r1"}}))
            with mock.patch.object(bd.dataset, "DATASET_DIR", out), mock.patch("builtins.print"):
                m = bd.pin(src, 1, "t", False)
                self.assertEqual(m["candidate"]["built_runs"], {"wfp": "r1"})
                self.assertEqual(dataset.verify(out)["snapshot_id"], dataset.manifest(SNAP)["snapshot_id"])
                with self.assertRaises(SystemExit):
                    bd.pin(src, 1, "t", False)                      # same version, no --force
                bd.pin(src, 1, "t", True)                           # identical content may be re-pinned
                with (src / "nodes_activities.csv").open("ab") as fh:
                    fh.write(b"\n")
                with self.assertRaises(SystemExit):
                    bd.pin(src, 1, "t", True)                       # changed content needs a higher version
                self.assertEqual(dataset.verify(out)["snapshot_id"], m["snapshot_id"])   # old pin intact
                self.assertFalse((out.parent / ".pinned.staging").exists())

    def test_diff_same_changed_and_empty(self):
        import importlib.util, tempfile
        from unittest import mock
        spec = importlib.util.spec_from_file_location("build_dataset", FA26 / "scripts" / "build_dataset.py")
        bd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bd)
        with tempfile.TemporaryDirectory() as t, mock.patch("builtins.print"), mock.patch.dict("os.environ", {"GITHUB_OUTPUT": ""}):
            src = Path(t)
            self.assertEqual(bd.diff(src), 0)                                  # empty: nothing to compare
            for p in SNAP.glob("*.csv"):
                shutil.copyfile(p, src / p.name)
            self.assertEqual(bd.diff(src), 0)
            with (src / "nodes_activities.csv").open("ab") as fh:
                fh.write(b"\n")
            self.assertEqual(bd.diff(src), 10)
