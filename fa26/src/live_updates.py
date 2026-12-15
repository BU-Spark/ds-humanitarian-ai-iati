"""
live_updates.py -- scheduled refresh of the IATI raw XML and graph CSVs,
built on the verified snapshot store (snapshot_download.py).

One refresh process, two halves:

  * live_updates (this file) decides WHEN to refresh (every 7-14 days, safe
    to schedule daily), holds a run lock, logs every run, and decides
    WHETHER the graph needs rebuilding.
  * snapshot_download decides HOW raw XML is stored: every download is
    validated as IATI 2.x XML, stored once per unique SHA-256 under
    data/snapshots/objects/, and recorded in a run manifest. A capture is
    all-or-nothing: if any file fails, no new snapshot is published.

How a run works:
  1. Due? (now - last successful refresh >= interval_days). If not, exit.
  2. Capture a snapshot of the selected files (same selection rules as
     download.py). Unchanged files are re-downloaded and re-verified but
     reuse the stored object, so they take no extra space.
  3. Compare the snapshot with the files the current graph was built from.
     Nothing changed -> done, no rebuild.
  4. Something changed -> staged rebuild:
       a. export the snapshot's files into a staging raw/ folder (checksums
          re-verified on copy);
       b. run parse_filter.py and resolve_orgs.py with IATI_RAW_DIR /
          IATI_GRAPH_DIR / IATI_REVIEW_QUEUE pointing at the staging area;
       c. validate the staged outputs (expected CSVs present and non-empty,
          activities kept > 0, no drop of more than --max-drop vs the
          current graph);
       d. promote: replace data/graph/ files and the review queue (rolling
          back if a replace fails), then mirror the snapshot into data/raw/.
  5. Record the result in state.json and one JSON line in update_log.jsonl.

Failure handling:
  * Capture fails (network, bad XML, a publisher missing, size limit):
    no snapshot is published, data/raw and data/graph are untouched, and
    the refresh is NOT marked successful, so the next scheduled run retries.
  * Rebuild or validation fails: data/graph is untouched; the (valid)
    snapshot stays in the store; the next run retries the rebuild. The
    staging folder is kept under data/live_updates/failed-builds/ for
    debugging.
  * Exit code is 1 on failure so cron / GitHub Actions show it.

Restoring an older version:
    python src/live_updates.py --list               # snapshot run ids
    python src/live_updates.py --restore RUN_ID     # rebuild graph from it
Restoring pins the graph to that snapshot: scheduled runs keep capturing
(so nothing upstream is lost) but do not rebuild until --unpin.

Usage:
    python src/live_updates.py                  # run if due (default 7 days)
    python src/live_updates.py --interval-days 14
    python src/live_updates.py --force          # run now regardless
    python src/live_updates.py --dry-run        # show what would change
    python src/live_updates.py --status         # last run, next due, pins
    python src/live_updates.py --no-rebuild     # capture + mirror raw only
    python src/live_updates.py --sync           # also copy CSVs to spaces/data
    python src/pipeline.py update               # same as the first line

Standard library only, like the rest of the pipeline.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import download
import review
import snapshot_download as snap
from config import GRAPH_DIR, PUBLISHERS, RAW_DIR, REVIEW_DECISIONS, REVIEW_QUEUE, ROOT

SRC = Path(__file__).resolve().parent
LIVE_DIR = ROOT / "data" / "live_updates"
STORE_DIR = snap.DEFAULT_STORE

# Graph files a successful parse -> resolve must produce (non-empty).
REQUIRED_OUTPUTS = ("nodes_activities.csv", "nodes_organisations.csv",
                    "nodes_countries.csv", "rel_reports.csv",
                    "coverage_report.json")

log = logging.getLogger("live_updates")


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def retrying_opener(retries: int = 3, base_wait: float = 5,
                    opener=urllib.request.urlopen):
    """Wrap urlopen so transient connection errors are retried before the
    snapshot capture gives up (a capture failure aborts the whole batch)."""
    def _open(request, timeout=300):
        for attempt in range(1, retries + 1):
            try:
                return opener(request, timeout=timeout)
            except (urllib.error.URLError, OSError, TimeoutError) as e:
                if attempt == retries:
                    raise
                wait = base_wait * attempt
                log.warning("  retry %d/%d for %s in %ss (%s)", attempt, retries,
                            getattr(request, "full_url", request), wait, e)
                time.sleep(wait)
    return _open


class RefreshError(RuntimeError):
    """A refresh step failed; outputs were left as they were."""


class LiveUpdater:
    """Periodic, change-aware refresh backed by the snapshot store."""

    def __init__(
        self,
        publishers=None,
        interval_days: float = 7,
        raw_dir: Path = RAW_DIR,
        graph_dir: Path = GRAPH_DIR,
        review_queue: Path = REVIEW_QUEUE,
        review_decisions: Path = REVIEW_DECISIONS,
        state_dir: Path = LIVE_DIR,
        store_dir: Path = STORE_DIR,
        all_files: bool = False,
        retries: int = 3,
        max_bytes: int = 512 * 1024 * 1024,
        max_drop: float = 0.5,
        offline_resolve: bool = False,
        fetch_index=None,
        opener=None,
    ):
        if not 1 <= interval_days <= 31:
            raise ValueError("interval_days should be between 1 and 31")
        if not 0 <= max_drop <= 1:
            raise ValueError("max_drop should be between 0 and 1")
        self.publishers = list(publishers or PUBLISHERS)
        self.interval = dt.timedelta(days=interval_days)
        self.raw_dir = Path(raw_dir)
        self.graph_dir = Path(graph_dir)
        self.review_queue = Path(review_queue)
        self.review_decisions = Path(review_decisions)
        self.state_dir = Path(state_dir)
        self.store = Path(store_dir)
        self.all_files = all_files
        self.max_bytes = max_bytes
        self.max_drop = max_drop
        self.offline_resolve = offline_resolve
        # Network hooks (swapped out in tests)
        self.fetch_index = fetch_index or (
            lambda: download.get_json(f"{download.BULK}/datasets-minimal"))
        self.opener = retrying_opener(retries, opener=opener or urllib.request.urlopen)

        self.state_path = self.state_dir / "state.json"
        self.log_path = self.state_dir / "update_log.jsonl"
        self.lock_path = self.state_dir / "update.lock"
        self.state = self._load_state()

    # ---- state ----------------------------------------------------------
    def _load_state(self) -> dict:
        state = {"last_success": None, "built_files": {}, "built_runs": {},
                 "last_run_id": None, "pinned_run": None,
                 "consecutive_failures": 0}
        if self.state_path.exists():
            saved = json.loads(self.state_path.read_text(encoding="utf-8"))
            # Pre-snapshot state (iati-live-updates branch) kept
            # {"files": {key: {"sha256": ...}}}. Those are the files the
            # current graph was built from, so carry them over: an unchanged
            # upstream then does not trigger a needless first rebuild.
            legacy = saved.pop("files", None)
            if legacy and not saved.get("built_files"):
                saved["built_files"] = {k: v["sha256"] for k, v in legacy.items()
                                        if isinstance(v, dict) and "sha256" in v}
            state.update(saved)
        return state

    def _save_state(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        os.replace(tmp, self.state_path)

    def last_success(self) -> dt.datetime | None:
        s = self.state.get("last_success")
        return dt.datetime.fromisoformat(s) if s else None

    def next_due(self) -> dt.datetime | None:
        last = self.last_success()
        return last + self.interval if last else None

    def is_due(self, now: dt.datetime | None = None) -> bool:
        due = self.next_due()
        return due is None or (now or _now()) >= due

    # ---- locking (stops two scheduled runs overlapping) -----------------
    def _acquire_lock(self) -> bool:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        if self.lock_path.exists():
            age = time.time() - self.lock_path.stat().st_mtime
            if age < 6 * 3600:
                return False
            log.warning("removing stale lock (%.1f h old)", age / 3600)
            self.lock_path.unlink()
        self.lock_path.write_text(str(os.getpid()))
        return True

    def _release_lock(self) -> None:
        self.lock_path.unlink(missing_ok=True)

    # ---- comparing snapshots -------------------------------------------
    @staticmethod
    def _files_of(manifest: dict) -> dict:
        return {f"{e['publisher']}/{e['dataset']}": e["sha256"] for e in manifest["files"]}

    def _previous_capture(self) -> dict:
        """Files of the last snapshot this updater captured (for vanished /
        changed reporting). Falls back to what the graph was built from."""
        run_id = self.state.get("last_run_id")
        if run_id:
            try:
                return self._files_of(snap.read_manifest(self.store, run_id))
            except (OSError, ValueError, KeyError) as e:
                log.warning("previous snapshot %s unreadable (%s)", run_id, e)
        return dict(self.state.get("built_files", {}))

    def classify(self, new: dict, old: dict, scope: list[str]) -> dict:
        files: dict[str, list[str]] = {}
        for key, digest in sorted(new.items()):
            status = ("new" if key not in old else
                      "unchanged" if old[key] == digest else "changed")
            files.setdefault(status, []).append(key)
        vanished = sorted(k for k in old if k.split("/")[0] in scope and k not in new)
        if vanished:
            files["vanished"] = vanished
        return files

    # ---- staged rebuild -------------------------------------------------
    def _compose_input(self, new_files: dict, scope: list[str]) -> dict:
        """Files to build from: the new snapshot for in-scope publishers,
        plus whatever the current graph used for every other publisher."""
        files = dict(new_files)
        for key, digest in self.state.get("built_files", {}).items():
            if key.split("/")[0] not in scope:
                files[key] = digest
        return files

    def _stage_raw(self, files: dict, dest: Path) -> list[str]:
        warnings = []
        for key, digest in sorted(files.items()):
            pub, dataset = key.split("/", 1)
            target = dest / snap.safe_name(pub) / (snap.safe_name(dataset) + ".xml")
            target.parent.mkdir(parents=True, exist_ok=True)
            obj = snap.object_path(self.store, digest)
            if obj.exists():
                shutil.copyfile(obj, target)
            else:
                # Out-of-scope publisher from a pre-snapshot build: the only
                # copy is the working data/raw mirror.
                legacy = self.raw_dir / pub / (dataset + ".xml")
                if not legacy.exists():
                    raise RefreshError(f"no stored copy of {key}")
                shutil.copyfile(legacy, target)
                warnings.append(f"{key} taken from data/raw (not in snapshot store)")
            if _sha256(target) != digest:
                raise RefreshError(f"checksum mismatch staging {key}")
        return warnings

    def _run_stage(self, script: str, args: list[str], env: dict) -> None:
        log.info("[rebuild] %s %s", script, " ".join(args))
        r = subprocess.run([sys.executable, str(SRC / script), *args], cwd=SRC, env=env)
        if r.returncode != 0:
            raise RefreshError(f"{script} failed (exit {r.returncode})")

    def _validate(self, graph: Path) -> dict:
        for name in REQUIRED_OUTPUTS:
            p = graph / name
            if not p.exists() or p.stat().st_size == 0:
                raise RefreshError(f"rebuild produced no {name}")
        report = json.loads((graph / "coverage_report.json").read_text())
        kept = report.get("counts", {}).get("kept")
        if not isinstance(kept, int) or kept <= 0:
            raise RefreshError(f"rebuild kept {kept!r} activities; refusing to publish")
        current = self.graph_dir / "coverage_report.json"
        if current.exists() and self.max_drop < 1:
            try:
                old = json.loads(current.read_text())
                old_kept = old.get("counts", {}).get("kept")
            except (ValueError, AttributeError):
                old_kept = None
            if isinstance(old_kept, int) and old_kept > 0 and kept < old_kept * (1 - self.max_drop):
                raise RefreshError(
                    f"kept activities fell from {old_kept} to {kept} "
                    f"(> {self.max_drop:.0%} drop); refusing to publish. "
                    "Check the update log, then rerun with a higher --max-drop if expected.")
        return {"kept": kept}

    def _promote(self, staging: Path) -> list[str]:
        """Move staged outputs into place. Graph + queue are rolled back if any
        replace fails; the raw mirror is updated last."""
        # Pick up decisions reviewers typed into the live queue since the
        # build started, before the queue is replaced.
        review.harvest(self.review_queue, self.review_decisions)

        moves = [(p, self.graph_dir / p.name) for p in sorted((staging / "graph").iterdir())
                 if p.is_file() and not p.name.endswith(".bak")]
        queue = staging / "review" / self.review_queue.name
        if queue.exists():
            moves.append((queue, self.review_queue))
        backup = staging / "previous"
        backup.mkdir()
        done = []
        try:
            for src, dst in moves:
                dst.parent.mkdir(parents=True, exist_ok=True)
                if dst.exists():
                    shutil.copy2(dst, backup / f"{len(done)}-{dst.name}")
                os.replace(src, dst)
                done.append(dst)
        except Exception:
            for i, dst in enumerate(done):
                saved = backup / f"{i}-{dst.name}"
                if saved.exists():
                    os.replace(saved, dst)
                else:
                    dst.unlink(missing_ok=True)
            raise
        # a table the new build did not produce must not survive from an older build (review): moved aside, not kept
        built = {dst.name for _, dst in moves}
        for old_csv in sorted(self.graph_dir.glob("*.csv")):
            if old_csv.name not in built:
                os.replace(old_csv, backup / f"stale-{old_csv.name}")

        # data/raw is a working mirror of the built snapshot (gitignored).
        promoted = []
        for pub_dir in sorted((staging / "raw").iterdir()):
            target = self.raw_dir / pub_dir.name
            old = self.raw_dir / f".{pub_dir.name}.previous"
            self.raw_dir.mkdir(parents=True, exist_ok=True)
            shutil.rmtree(old, ignore_errors=True)
            if target.exists():
                os.replace(target, old)
            os.replace(pub_dir, target)
            shutil.rmtree(old, ignore_errors=True)
            promoted.append(pub_dir.name)
        return promoted

    def build(self, files: dict, stamp: str, sync: bool = False) -> dict:
        """Staged parse -> resolve -> validate -> promote. Raises RefreshError
        (outputs untouched) on any failure before promotion."""
        self.state_dir.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(dir=self.state_dir, prefix=f".build-{stamp}-"))
        try:
            warnings = self._stage_raw(files, staging / "raw")
            (staging / "graph").mkdir()
            env = {**os.environ,
                   "IATI_RAW_DIR": str(staging / "raw"),
                   "IATI_GRAPH_DIR": str(staging / "graph"),
                   "IATI_REVIEW_QUEUE": str(staging / "review" / self.review_queue.name),
                   "IATI_REVIEW_DECISIONS": str(self.review_decisions)}
            self._run_stage("parse_filter.py", [], env)
            self._run_stage("resolve_orgs.py", ["--offline"] if self.offline_resolve else [], env)
            checks = self._validate(staging / "graph")
            self._promote(staging)
        except Exception:
            failed = self.state_dir / "failed-builds"
            failed.mkdir(exist_ok=True)
            keep = failed / stamp
            shutil.rmtree(keep, ignore_errors=True)
            os.replace(staging, keep)
            log.error("rebuild failed; outputs unchanged; staging kept at %s", keep)
            raise
        shutil.rmtree(staging, ignore_errors=True)
        if sync:
            subprocess.run([sys.executable, str(SRC / "pipeline.py"), "sync"],
                           cwd=SRC, check=True)
        return {**checks, "warnings": warnings}

    def mirror_raw(self, files: dict, stamp: str) -> None:
        """--no-rebuild: refresh data/raw from the snapshot without touching the graph."""
        staging = Path(tempfile.mkdtemp(dir=self.state_dir, prefix=f".raw-{stamp}-"))
        try:
            self._stage_raw(files, staging)
            for pub_dir in sorted(staging.iterdir()):
                target = self.raw_dir / pub_dir.name
                old = self.raw_dir / f".{pub_dir.name}.previous"
                self.raw_dir.mkdir(parents=True, exist_ok=True)
                shutil.rmtree(old, ignore_errors=True)
                if target.exists():
                    os.replace(target, old)
                os.replace(pub_dir, target)
                shutil.rmtree(old, ignore_errors=True)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def _record_build(self, files: dict, runs: dict) -> None:
        self.state["built_files"] = dict(sorted(files.items()))
        self.state["built_runs"] = {**self.state.get("built_runs", {}), **runs}
        # provenance of the candidate in data/graph: which snapshot runs and raw files built it. scripts/build_dataset.py
        # pin copies it into the dataset manifest, so a pinned version names the data it came from (review)
        try:
            prov = {"built_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                    "built_runs": self.state["built_runs"], "n_raw_files": len(files),
                    "raw_files_sha256": hashlib.sha256(json.dumps(self.state["built_files"], sort_keys=True).encode()).hexdigest()}
            (self.graph_dir / "candidate.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
        except OSError as e:
            log.warning("could not write candidate.json: %s", e)

    # ---- dry run --------------------------------------------------------
    def _dry_run(self, index: dict, summary: dict) -> None:
        entries = snap.selection(self.publishers, self.all_files, index=index)
        new = {}
        for e in entries:
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "f.xml"
                req = urllib.request.Request(e["source"], headers=download.UA)
                with self.opener(req, timeout=300) as r, open(dest, "wb") as f:
                    shutil.copyfileobj(r, f)
                new[f"{e['publisher']}/{e['dataset']}"] = _sha256(dest)
        summary["files"] = self.classify(new, self.state.get("built_files", {}), self.publishers)

    # ---- main entry -----------------------------------------------------
    def _log(self, summary: dict) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(summary) + "\n")

    def run(self, force=False, dry_run=False, rebuild=True, sync=False) -> dict:
        if not force and not self.is_due():
            log.info("not due; next update after %s", self.next_due().isoformat())
            return {"status": "skipped_not_due", "next_due": self.next_due().isoformat()}
        if not dry_run and not self._acquire_lock():
            log.warning("another update is running; exiting")
            return {"status": "skipped_locked"}

        started = _now()
        stamp = started.strftime("%Y%m%dT%H%M%SZ")
        summary = {"started": started.isoformat(), "dry_run": dry_run,
                   "publishers": self.publishers, "counts": {}, "files": {},
                   "warnings": [], "rebuilt": False}
        try:
            log.info("fetching dataset index ...")
            index = self.fetch_index()
            known = {d.get("reporting_org_short_name") for d in index.get("datasets", [])}
            for pub in self.publishers:
                if pub not in known:
                    summary["warnings"].append(
                        f"publisher '{pub}' not found in index "
                        "(check slug with download.py --find-publisher)")
            if dry_run:
                self._dry_run(index, summary)
                summary["status"] = "dry_run"
                return summary

            # 1. capture (all-or-nothing; dedups unchanged content)
            objects_before = self._object_count()
            try:
                manifest = snap.capture(self.store, self.publishers, all_files=self.all_files,
                                        index=index, max_bytes=self.max_bytes, opener=self.opener)
            except Exception as e:  # noqa: BLE001
                raise RefreshError(f"snapshot capture failed: {type(e).__name__}: {e}") from e
            new = self._files_of(manifest)
            summary["snapshot"] = {
                "run_id": manifest["run_id"], "content_id": manifest["content_id"],
                "files": len(new),
                "reused_objects": sum(e["reused"] for e in manifest["files"]),
                "new_objects": self._object_count() - objects_before,
            }
            summary["files"] = self.classify(new, self._previous_capture(), self.publishers)
            for w in ([f"{len(summary['files']['vanished'])} dataset(s) no longer in index: "
                       + ", ".join(summary["files"]["vanished"])]
                      if "vanished" in summary["files"] else []):
                summary["warnings"].append(w)
            self.state["last_run_id"] = manifest["run_id"]

            # 2. rebuild only if the graph's inputs differ
            built = self.state.get("built_files", {})
            graph_stale = any(built.get(k) != v for k, v in new.items()) or any(
                k.split("/")[0] in self.publishers and k not in new for k in built)
            summary["graph_stale"] = graph_stale
            pinned = self.state.get("pinned_run")
            if graph_stale and pinned:
                summary["warnings"].append(
                    f"graph pinned to snapshot {pinned}; new data captured but not built "
                    "(run --unpin to resume)")
            elif graph_stale and rebuild:
                files = self._compose_input(new, self.publishers)
                result = self.build(files, stamp, sync=sync)
                summary["warnings"] += result.pop("warnings")
                summary["rebuilt"] = True
                summary["build"] = result
                self._record_build(files, {p: manifest["run_id"] for p in self.publishers})
            elif graph_stale:
                self.mirror_raw(new, stamp)
                summary["raw_mirrored"] = True

            self.state["last_success"] = started.isoformat()
            self.state["last_summary"] = {k: len(v) for k, v in summary["files"].items()}
            self.state["consecutive_failures"] = 0
            self.state.pop("last_error", None)
            self._save_state()
            summary["status"] = "ok"
        except Exception as e:  # noqa: BLE001
            summary["status"] = "error"
            summary["error"] = f"{type(e).__name__}: {e}"
            log.error("live update failed: %s", summary["error"])
            if not dry_run:
                # Not marked successful -> the next scheduled run retries.
                self.state["consecutive_failures"] = self.state.get("consecutive_failures", 0) + 1
                self.state["last_error"] = {"at": started.isoformat(), "error": summary["error"]}
                self._save_state()
        finally:
            summary["counts"] = {k: len(v) for k, v in summary["files"].items()}
            summary["finished"] = _now().isoformat()
            if not dry_run:
                self._release_lock()
                self._log(summary)
        log.info("result: %s %s", summary["status"], summary["counts"])
        return summary

    def restore(self, run_id: str, sync: bool = False) -> dict:
        """Rebuild the graph from an older verified snapshot and pin it."""
        if not self._acquire_lock():
            return {"status": "skipped_locked"}
        started = _now()
        stamp = started.strftime("%Y%m%dT%H%M%SZ")
        summary = {"started": started.isoformat(), "action": "restore", "run_id": run_id}
        try:
            manifest = snap.verify(self.store, run_id)
            scope = sorted({e["publisher"] for e in manifest["files"]})
            files = self._compose_input(self._files_of(manifest), scope)
            result = self.build(files, stamp, sync=sync)
            self._record_build(files, {p: manifest["run_id"] for p in scope})
            self.state["pinned_run"] = manifest["run_id"]
            self._save_state()
            summary.update(status="restored", publishers=scope, build=result)
        except Exception as e:  # noqa: BLE001
            summary.update(status="error", error=f"{type(e).__name__}: {e}")
            log.error("restore failed: %s", summary["error"])
        finally:
            summary["finished"] = _now().isoformat()
            self._release_lock()
            self._log(summary)
        return summary

    def unpin(self) -> None:
        self.state["pinned_run"] = None
        # Make the next run due so it rebuilds from the newest snapshot.
        self.state["last_success"] = None
        self._save_state()

    def _object_count(self) -> int:
        return sum(1 for _ in (self.store / "objects").rglob("*.xml")) \
            if (self.store / "objects").exists() else 0

    def list_runs(self) -> str:
        lines = []
        built = set(self.state.get("built_runs", {}).values())
        for path in sorted((self.store / "runs").glob("*.json")):
            r = json.loads(path.read_text())
            pubs = ",".join(r.get("scope", {}).get("publishers", []))
            tags = [t for t, on in (("built", r["run_id"] in built),
                                    ("pinned", r["run_id"] == self.state.get("pinned_run"))) if on]
            lines.append(f"{r['run_id']}  {r['status']:<8} {len(r['files']):>3} files  "
                         f"{pubs}  {' '.join(tags)}  {r.get('error', '')}".rstrip())
        return "\n".join(lines) or "no snapshots yet"

    def status(self) -> str:
        last, due = self.last_success(), self.next_due()
        out = []
        if not last:
            out.append("no successful refresh yet; an update is due now")
        else:
            out.append(f"last update: {last:%Y-%m-%d %H:%M} UTC  "
                       f"({self.state.get('last_summary', {})})")
            out.append(f"next due:    {due:%Y-%m-%d %H:%M} UTC  "
                       f"({'DUE' if self.is_due() else 'not yet'})")
        out.append(f"graph built from: {self.state.get('built_runs') or 'unknown'}")
        if self.state.get("pinned_run"):
            out.append(f"PINNED to {self.state['pinned_run']} (run --unpin to resume rebuilds)")
        if self.state.get("consecutive_failures"):
            err = self.state.get("last_error", {})
            out.append(f"FAILING: {self.state['consecutive_failures']} consecutive failure(s); "
                       f"last: {err.get('error')}")
        return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--interval-days", type=float, default=7,
                    help="minimum days between updates (default 7; use 14 for biweekly)")
    ap.add_argument("--force", action="store_true", help="run even if not due")
    ap.add_argument("--dry-run", action="store_true", help="report changes, write nothing")
    ap.add_argument("--status", action="store_true", help="show last/next run and exit")
    ap.add_argument("--list", action="store_true", help="list stored snapshot runs and exit")
    ap.add_argument("--restore", metavar="RUN_ID",
                    help="rebuild the graph from an older snapshot and pin it")
    ap.add_argument("--unpin", action="store_true",
                    help="clear a --restore pin; the next run rebuilds from the newest data")
    ap.add_argument("--no-rebuild", action="store_true",
                    help="capture a snapshot and refresh data/raw only")
    ap.add_argument("--sync", action="store_true", help="also copy CSVs to spaces/data")
    ap.add_argument("--publisher", action="append", choices=sorted(PUBLISHERS),
                    help="limit to one publisher (repeatable)")
    ap.add_argument("--all-files", action="store_true",
                    help="download every activity file, not just hotspot/global")
    ap.add_argument("--store", type=Path, default=STORE_DIR,
                    help="snapshot store directory (default data/snapshots)")
    ap.add_argument("--max-mib", type=int, default=512, help="per-file size limit")
    ap.add_argument("--max-drop", type=float, default=0.5,
                    help="refuse to publish if kept activities drop by more than this "
                         "fraction (default 0.5; 1 disables)")
    ap.add_argument("--offline-resolve", action="store_true",
                    help="pass --offline to resolve_orgs.py (skip codelist download)")
    ap.add_argument("--no-archive", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    LIVE_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(),
                  logging.FileHandler(LIVE_DIR / "live_updates.log", encoding="utf-8")])
    if args.no_archive:
        log.warning("--no-archive is obsolete: versions now live in the snapshot "
                    "store, which stores unchanged files only once")

    up = LiveUpdater(publishers=args.publisher, interval_days=args.interval_days,
                     all_files=args.all_files, store_dir=args.store,
                     max_bytes=args.max_mib * 1024 * 1024, max_drop=args.max_drop,
                     offline_resolve=args.offline_resolve)
    if args.status:
        print(up.status())
        return 0
    if args.list:
        print(up.list_runs())
        return 0
    if args.unpin:
        up.unpin()
        print("unpinned; the next run will rebuild from the newest snapshot")
        return 0
    if args.restore:
        res = up.restore(args.restore, sync=args.sync)
    else:
        res = up.run(force=args.force, dry_run=args.dry_run,
                     rebuild=not args.no_rebuild, sync=args.sync)
    return 1 if res["status"] == "error" else 0


if __name__ == "__main__":
    sys.exit(main())
