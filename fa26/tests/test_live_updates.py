"""Integrated refresh tests: scheduled updates (live_updates) writing through
the verified snapshot store (snapshot_download). Offline: fake index, fake
HTTP, temp dirs only. Most tests stub parse/resolve for speed; one test runs
the real scripts on the XML fixture end to end."""
import datetime as dt
import io
import json
import os
import shutil
from pathlib import Path

import pytest

import live_updates
import snapshot_download as snap
from live_updates import LiveUpdater, RefreshError

HERE = Path(__file__).parent
INDEX = json.loads((HERE / "fixture_datasets_minimal.json").read_text(encoding="utf-8"))
SS_URL = "https://bulk-data.iatistandard.org/oxfamgb/oxfamgb-ss.xml"
WFP_SD_URL = "https://example.org/wfp-sd.xml"   # no cached URL -> source_url fallback
SELECTED = ["oxfamgb/oxfamgb-998", "oxfamgb/oxfamgb-ss", "wfp/wfp-menaeeca", "wfp/wfp-sd"]


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(live_updates.time, "sleep", lambda s: None)


def xml(ident: str, n: int = 1) -> bytes:
    acts = "".join(f"<iati-activity><iati-identifier>{ident}-{i}</iati-identifier></iati-activity>"
                   for i in range(n))
    return f'<iati-activities version="2.03">{acts}</iati-activities>'.encode()


class FakeServer:
    """urlopen stand-in. Bump version[url] to 'publish' a change; add a url to
    `fail` for a connection error, or set body[url] to serve exact bytes."""
    def __init__(self):
        self.version, self.fail, self.body, self.calls = {}, set(), {}, 0

    def __call__(self, request, timeout=300):
        self.calls += 1
        url = request.full_url
        if url in self.fail:
            raise OSError("connection reset")
        return io.BytesIO(self.body.get(url) or xml(f"{url}#{self.version.get(url, 0)}"))


class FakeStages:
    """Stand-in for parse_filter/resolve_orgs: writes the required outputs,
    keeping 10 activities per staged XML file unless `kept` is set."""
    def __init__(self):
        self.calls, self.kept, self.fail = [], None, None

    def __call__(self, updater, script, args, env):
        self.calls.append(script)
        if script == self.fail:
            raise RefreshError(f"{script} failed (exit 1)")
        graph = Path(env["IATI_GRAPH_DIR"])
        if script == "parse_filter.py":
            raw = Path(env["IATI_RAW_DIR"])
            files = sorted(p.relative_to(raw).as_posix() for p in raw.rglob("*.xml"))
            for name in live_updates.REQUIRED_OUTPUTS[:-1]:
                (graph / name).write_text("id\n" + "\n".join(files) + "\n")
            kept = self.kept if self.kept is not None else 10 * len(files)
            (graph / "coverage_report.json").write_text(json.dumps({"counts": {"kept": kept}}))
            q = Path(env["IATI_REVIEW_QUEUE"])
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_text("iati_identifier,decision\n")


@pytest.fixture
def stages(monkeypatch):
    fake = FakeStages()
    monkeypatch.setattr(LiveUpdater, "_run_stage",
                        lambda self, script, args, env: fake(self, script, args, env))
    return fake


def make(tmp_path, server, **kw):
    kw.setdefault("publishers", ["oxfamgb", "wfp"])
    return LiveUpdater(raw_dir=tmp_path / "raw", graph_dir=tmp_path / "graph",
                       review_queue=tmp_path / "review" / "queue.csv",
                       review_decisions=tmp_path / "review" / "decisions.csv",
                       state_dir=tmp_path / "state", store_dir=tmp_path / "store",
                       fetch_index=lambda: INDEX, opener=server, **kw)


def objects(tmp_path):
    return sorted((tmp_path / "store" / "objects").rglob("*.xml"))


def tree(path: Path) -> dict:
    return {str(p.relative_to(path)): p.read_bytes() for p in sorted(path.rglob("*")) if p.is_file()}


# ---- scheduling -----------------------------------------------------------

def test_first_run_captures_builds_and_mirrors(tmp_path, stages):
    res = make(tmp_path, FakeServer()).run()
    assert res["status"] == "ok" and res["rebuilt"] is True
    assert res["files"]["new"] == SELECTED
    assert res["snapshot"]["new_objects"] == 4
    assert snap.verify(tmp_path / "store")["run_id"] == res["snapshot"]["run_id"]
    assert (tmp_path / "raw" / "oxfamgb" / "oxfamgb-ss.xml").exists()
    assert json.loads((tmp_path / "graph" / "coverage_report.json").read_text())["counts"]["kept"] == 40
    assert (tmp_path / "review" / "queue.csv").exists()
    assert not list((tmp_path / "state").glob(".build-*"))


def test_not_due_skips_without_network(tmp_path, stages):
    server = FakeServer()
    make(tmp_path, server).run()
    calls = server.calls
    res = make(tmp_path, server).run()          # fresh instance reads state
    assert res["status"] == "skipped_not_due"
    assert server.calls == calls


def test_due_after_interval(tmp_path, stages):
    up = make(tmp_path, FakeServer(), interval_days=14)
    up.run()
    last = up.last_success()
    assert not up.is_due(last + dt.timedelta(days=13))
    assert up.is_due(last + dt.timedelta(days=14))


# ---- storage: unchanged files are not stored twice -------------------------

def test_unchanged_refresh_stores_nothing_new_and_skips_rebuild(tmp_path, stages):
    server = FakeServer()
    make(tmp_path, server).run()
    before = objects(tmp_path)
    stages.calls.clear()
    res = make(tmp_path, server).run(force=True)
    assert res["files"] == {"unchanged": SELECTED}
    assert res["snapshot"]["reused_objects"] == 4 and res["snapshot"]["new_objects"] == 0
    assert objects(tmp_path) == before
    assert res["rebuilt"] is False and stages.calls == []
    # Both runs are recorded as separate versions with the same content id.
    runs = [json.loads(p.read_text()) for p in (tmp_path / "store" / "runs").glob("*.json")]
    assert len(runs) == 2 and len({r["content_id"] for r in runs}) == 1


def test_one_changed_file_adds_one_object_and_keeps_old_version(tmp_path, stages):
    server = FakeServer()
    first = make(tmp_path, server).run()
    server.version[SS_URL] = 1
    res = make(tmp_path, server).run(force=True)
    assert res["files"]["changed"] == ["oxfamgb/oxfamgb-ss"]
    assert len(res["files"]["unchanged"]) == 3
    assert res["snapshot"]["new_objects"] == 1 and len(objects(tmp_path)) == 5
    assert res["rebuilt"] is True
    # the older version is still complete and verifiable
    assert snap.verify(tmp_path / "store", first["snapshot"]["run_id"])
    assert b"#1" in (tmp_path / "raw" / "oxfamgb" / "oxfamgb-ss.xml").read_bytes()


# ---- failures ----------------------------------------------------------------

def _outputs(tmp_path):
    return tree(tmp_path / "graph"), tree(tmp_path / "raw"), \
        (tmp_path / "store" / "latest.json").read_bytes()


def test_failed_download_changes_nothing_and_retries_next_run(tmp_path, stages):
    server = FakeServer()
    up = make(tmp_path, server, retries=2)
    up.run()
    before = _outputs(tmp_path)
    last = up.last_success()

    server.fail.add(SS_URL)
    server.version[WFP_SD_URL] = 1  # would-be change
    res = make(tmp_path, server, retries=2).run(force=True)
    assert res["status"] == "error" and "capture failed" in res["error"]
    assert _outputs(tmp_path) == before            # graph, raw and latest pointer intact
    up2 = make(tmp_path, server)
    assert up2.last_success() == last               # not marked successful ...
    assert up2.state["consecutive_failures"] == 1
    assert "FAILING" in up2.status()
    failed = [json.loads(p.read_text()) for p in (tmp_path / "store" / "runs").glob("*.json")]
    assert sum(r["status"] == "failed" for r in failed) == 1

    server.fail.clear()                             # ... so a later run recovers
    ok = make(tmp_path, server).run(force=True)
    assert ok["status"] == "ok" and ok["files"]["changed"] == ["wfp/wfp-sd"]
    assert make(tmp_path, server).state["consecutive_failures"] == 0


def test_transient_error_is_retried_within_a_run(tmp_path, stages):
    server = FakeServer()
    flaky = {"left": 1}
    def opener(request, timeout=300):
        if request.full_url == SS_URL and flaky["left"]:
            flaky["left"] -= 1
            raise OSError("blip")
        return server(request, timeout)
    assert make(tmp_path, opener, retries=2).run()["status"] == "ok"


def test_malformed_xml_is_rejected_before_it_reaches_raw(tmp_path, stages):
    server = FakeServer()
    make(tmp_path, server).run()
    before = _outputs(tmp_path)
    server.body[SS_URL] = b"<html>maintenance</html>"
    res = make(tmp_path, server).run(force=True)
    assert res["status"] == "error" and "IATI 2" in res["error"]
    assert _outputs(tmp_path) == before


def test_failed_rebuild_keeps_graph_and_retries_build(tmp_path, stages):
    server = FakeServer()
    make(tmp_path, server).run()
    before = _outputs(tmp_path)[:2]
    server.version[SS_URL] = 1
    stages.fail = "resolve_orgs.py"
    res = make(tmp_path, server).run(force=True)
    assert res["status"] == "error" and "resolve_orgs.py" in res["error"]
    assert _outputs(tmp_path)[:2] == before
    assert list((tmp_path / "state" / "failed-builds").iterdir())

    # upstream unchanged since, but the graph is still behind -> rebuild now
    stages.fail = None
    res = make(tmp_path, server).run(force=True)
    assert res["files"] == {"unchanged": SELECTED}
    assert res["graph_stale"] is True and res["rebuilt"] is True


def test_large_drop_in_kept_activities_is_not_published(tmp_path, stages):
    server = FakeServer()
    make(tmp_path, server).run()
    before = _outputs(tmp_path)[0]
    server.version[SS_URL] = 1
    stages.kept = 3                                 # 40 -> 3
    res = make(tmp_path, server).run(force=True)
    assert res["status"] == "error" and "fell from 40 to 3" in res["error"]
    assert _outputs(tmp_path)[0] == before
    # an operator who expects the drop can lower the guard
    assert make(tmp_path, server, max_drop=1).run(force=True)["rebuilt"] is True


def test_zero_kept_is_never_published(tmp_path, stages):
    stages.kept = 0
    res = make(tmp_path, FakeServer()).run()
    assert res["status"] == "error" and "kept 0" in res["error"]
    assert not (tmp_path / "graph").exists()


def test_promotion_failure_rolls_back_graph(tmp_path, stages, monkeypatch):
    server = FakeServer()
    make(tmp_path, server).run()
    before = _outputs(tmp_path)[0]
    server.version[SS_URL] = 1
    real = os.replace
    count = {"n": 0}
    def flaky_replace(src, dst):
        if Path(dst).parent == tmp_path / "graph":
            count["n"] += 1
            if count["n"] == 3:
                raise OSError("disk full")
        return real(src, dst)
    monkeypatch.setattr(live_updates.os, "replace", flaky_replace)
    res = make(tmp_path, server).run(force=True)
    assert res["status"] == "error"
    assert _outputs(tmp_path)[0] == before


def test_reviewer_decisions_in_live_queue_survive_rebuild(tmp_path, stages):
    server = FakeServer()
    make(tmp_path, server).run()
    q = tmp_path / "review" / "queue.csv"
    q.write_text("iati_identifier,decision,reviewer,notes,title,match_basis\n"
                 "XM-1,exclude,jf,not hunger,Some title,keyword_weak\n", encoding="utf-8")
    server.version[SS_URL] = 1
    assert make(tmp_path, server).run(force=True)["rebuilt"]
    decisions = (tmp_path / "review" / "decisions.csv").read_text(encoding="utf-8-sig")
    assert "XM-1,exclude,jf" in decisions


# ---- restoring older versions ---------------------------------------------

def test_restore_older_version_and_pin(tmp_path, stages):
    server = FakeServer()
    first = make(tmp_path, server).run()
    graph_v1 = tree(tmp_path / "graph")
    raw_v1 = tree(tmp_path / "raw")
    server.version[SS_URL] = 1
    make(tmp_path, server).run(force=True)
    assert tree(tmp_path / "raw") != raw_v1

    up = make(tmp_path, server)
    res = up.restore(first["snapshot"]["run_id"])
    assert res["status"] == "restored"
    assert tree(tmp_path / "graph") == graph_v1 and tree(tmp_path / "raw") == raw_v1
    assert "PINNED" in up.status() and "built pinned" in up.list_runs()

    # pinned: scheduled runs still capture new data but leave the graph alone
    server.version[SS_URL] = 2
    res = make(tmp_path, server).run(force=True)
    assert res["status"] == "ok" and res["rebuilt"] is False
    assert any("pinned" in w for w in res["warnings"])
    assert tree(tmp_path / "raw") == raw_v1

    up = make(tmp_path, server)
    up.unpin()
    assert up.is_due()
    res = make(tmp_path, server).run()
    assert res["rebuilt"] is True
    assert b"#2" in (tmp_path / "raw" / "oxfamgb" / "oxfamgb-ss.xml").read_bytes()


def test_restore_unknown_or_failed_run_changes_nothing(tmp_path, stages):
    server = FakeServer()
    make(tmp_path, server).run()
    before = _outputs(tmp_path)[:2]
    assert make(tmp_path, server).restore("20990101T000000000000Z-deadbeef")["status"] == "error"
    assert _outputs(tmp_path)[:2] == before


def test_restore_detects_corrupted_object(tmp_path, stages):
    server = FakeServer()
    first = make(tmp_path, server).run()
    objects(tmp_path)[0].write_bytes(xml("tampered"))
    res = make(tmp_path, server).restore(first["snapshot"]["run_id"])
    assert res["status"] == "error" and "mismatch" in res["error"].lower()


# ---- scope, migration, reporting --------------------------------------------

def test_single_publisher_refresh_keeps_other_publishers_in_build(tmp_path, stages):
    server = FakeServer()
    make(tmp_path, server).run()
    server.version[WFP_SD_URL] = 1
    res = make(tmp_path, server, publishers=["wfp"]).run(force=True)
    assert res["rebuilt"] is True
    nodes = (tmp_path / "graph" / "nodes_activities.csv").read_text()
    assert "oxfamgb/oxfamgb-ss.xml" in nodes and "wfp/wfp-sd.xml" in nodes


def test_legacy_state_migrates_without_needless_rebuild(tmp_path, stages):
    server = FakeServer()
    # what the old iati-live-updates branch left behind
    (tmp_path / "state").mkdir()
    files = {}
    for key in SELECTED:
        pub, name = key.split("/")
        url = f"https://bulk-data.iatistandard.org/{pub}/{name}.xml"
        if name == "wfp-sd":
            url = next(d["source_url"] for d in INDEX["datasets"] if d["short_name"] == "wfp-sd")
        body = xml(f"{url}#0")
        files[key] = {"sha256": live_updates.hashlib.sha256(body).hexdigest(), "url": url}
    (tmp_path / "state" / "state.json").write_text(json.dumps(
        {"last_success": "2026-11-01T00:00:00+00:00", "files": files}))
    res = make(tmp_path, server).run()
    assert res["status"] == "ok"
    assert res["files"] == {"unchanged": SELECTED} and res["rebuilt"] is False
    assert stages.calls == []


def test_vanished_dataset_flagged(tmp_path, stages):
    server = FakeServer()
    up = make(tmp_path, server)
    up.run()
    smaller = {"datasets": [d for d in INDEX["datasets"] if d["short_name"] != "oxfamgb-998"]}
    up2 = make(tmp_path, server)
    up2.fetch_index = lambda: smaller
    res = up2.run(force=True)
    assert res["files"]["vanished"] == ["oxfamgb/oxfamgb-998"]
    assert any("no longer in index" in w for w in res["warnings"])
    assert res["rebuilt"] is True     # graph must drop it -> rebuild


def test_missing_publisher_fails_whole_refresh(tmp_path, stages):
    res = make(tmp_path, FakeServer(), publishers=["oxfamgb", "oxfamus"]).run()
    assert res["status"] == "error"
    assert any("oxfamus" in w and "not found" in w for w in res["warnings"])
    assert not (tmp_path / "store" / "latest.json").exists()


def test_dry_run_writes_nothing(tmp_path, stages):
    res = make(tmp_path, FakeServer()).run(dry_run=True)
    assert res["status"] == "dry_run" and res["files"]["new"] == SELECTED
    assert not (tmp_path / "state" / "state.json").exists()
    assert not (tmp_path / "store").exists() and not (tmp_path / "raw").exists()


def test_no_rebuild_mirrors_raw_only(tmp_path, stages):
    res = make(tmp_path, FakeServer()).run(rebuild=False)
    assert res["raw_mirrored"] is True and stages.calls == []
    assert (tmp_path / "raw" / "wfp" / "wfp-sd.xml").exists()
    assert not (tmp_path / "graph").exists()


def test_log_appended_each_run(tmp_path, stages):
    server = FakeServer()
    make(tmp_path, server).run()
    server.fail.add(SS_URL)
    make(tmp_path, server, retries=1).run(force=True)
    lines = (tmp_path / "state" / "update_log.jsonl").read_text().splitlines()
    assert [json.loads(l)["status"] for l in lines] == ["ok", "error"]


def test_concurrent_run_is_refused(tmp_path, stages):
    up = make(tmp_path, FakeServer())
    (tmp_path / "state").mkdir()
    up.lock_path.write_text("123")
    assert up.run(force=True)["status"] == "skipped_locked"


# ---- end to end with the real parse_filter / resolve_orgs ------------------

def test_end_to_end_real_pipeline_on_fixture(tmp_path):
    fixture = (HERE / "fixture_iati_2.03.xml").read_bytes()
    server = FakeServer()
    server.body[SS_URL] = fixture
    up = make(tmp_path, server, publishers=["oxfamgb"], offline_resolve=True)
    res = up.run()
    assert res["status"] == "ok" and res["rebuilt"] is True, res.get("error")
    kept = json.loads((tmp_path / "graph" / "coverage_report.json").read_text())["counts"]["kept"]
    assert kept == res["build"]["kept"] > 0
    assert (tmp_path / "graph" / "nodes_activities.csv").stat().st_size > 0
    # the real repo outputs were not touched by the staged build
    assert not list((tmp_path / "graph").glob("*.bak"))


def test_promotion_writes_provenance_and_drops_stale_tables(tmp_path, stages):
    (tmp_path / "graph").mkdir(parents=True)
    (tmp_path / "graph" / "nodes_retired.csv").write_text("id\nold\n")
    res = make(tmp_path, FakeServer()).run()
    assert res["status"] == "ok" and res["rebuilt"] is True
    assert not (tmp_path / "graph" / "nodes_retired.csv").exists()
    prov = json.loads((tmp_path / "graph" / "candidate.json").read_text())
    assert prov["n_raw_files"] == len(SELECTED) and prov["built_runs"] and len(prov["raw_files_sha256"]) == 64
