"""The dataset is a parameter (2026-12-02). One pinned directory of graph CSVs plus its manifest.json is the single
source for the engine (evidence rows, span lists), the website (label, counts, greeting text), the keyword KB, the
suggestions and the benchmark. Nothing else states what the data covers.

    DATASET_DIR     IATI_DATASET_DIR, else fa26/benchmark/snapshot (IATI_GRAPH_DIR is the pipeline's output folder,
                    which the scheduled refresh points at a staging area; it never selects the served dataset)
    manifest()      the verified manifest of DATASET_DIR (hashes checked once per process)
    scope()         the "dataset" block: label, activities, transactions, publishers, countries, date range
    check_graph()   whether the Neo4j database holds the same dataset (LoadMeta.snapshot_id, else activity count)

The manifest is written by scripts/build_dataset.py, which also builds the KB and the suggestions from the same
directory. The manifest's file hashes are the identity of the dataset: any derived artefact records the snapshot_id
it was built from and is refused when it does not match.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
_ENV = os.environ.get("IATI_DATASET_DIR")
DATASET_DIR = Path(_ENV).resolve() if _ENV else FA26 / "benchmark" / "snapshot"
MANIFEST_NAME = "manifest.json"

_cache: dict = {}


def manifest_path(dataset_dir: Path = DATASET_DIR) -> Path:
    return Path(dataset_dir) / MANIFEST_NAME


def digest(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot_id_of(files: dict) -> str:
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def read_manifest(dataset_dir: Path = DATASET_DIR) -> dict:
    """The manifest as written, no checks."""
    return json.loads(manifest_path(dataset_dir).read_text(encoding="utf-8"))


def verify(dataset_dir: Path = DATASET_DIR) -> dict:
    """The manifest after checking the directory against it: same CSV inventory, same hashes, consistent id."""
    dataset_dir = Path(dataset_dir)
    m = read_manifest(dataset_dir)
    actual = {p.name for p in dataset_dir.glob("*.csv")}
    if actual != set(m["files"]):
        raise ValueError(f"dataset {dataset_dir}: CSV inventory differs from its manifest "
                         f"(missing {sorted(set(m['files']) - actual)}, extra {sorted(actual - set(m['files']))})")
    for name, spec in m["files"].items():
        if digest(dataset_dir / name) != spec["sha256"]:
            raise ValueError(f"dataset {dataset_dir}: hash mismatch for {name}")
    if m["snapshot_id"] != snapshot_id_of(m["files"]):
        raise ValueError(f"dataset {dataset_dir}: snapshot_id does not match its file list")
    return m


def manifest(dataset_dir: Path = DATASET_DIR) -> dict:
    """verify() once per directory per process."""
    key = str(Path(dataset_dir).resolve())
    if key not in _cache:
        _cache[key] = verify(dataset_dir)
    return _cache[key]


def snapshot_id(dataset_dir: Path = DATASET_DIR) -> str:
    return manifest(dataset_dir)["snapshot_id"]


def fingerprint(dataset_dir: Path = DATASET_DIR) -> str:
    """Short id for derived artefacts (suggestions, KB): the first 16 hex digits of the snapshot id."""
    return snapshot_id(dataset_dir)[:16]


def scope(dataset_dir: Path = DATASET_DIR) -> dict:
    """The manifest's 'dataset' block (see describe()); an older manifest without one gets it computed."""
    m = manifest(dataset_dir)
    if "dataset" not in m:
        m["dataset"] = describe(dataset_dir)
    return m["dataset"]


def publisher_names(dataset_dir: Path = DATASET_DIR) -> dict[str, str]:
    """slug -> short label, e.g. {'wfp': 'WFP', 'oxfamgb': 'Oxfam GB', 'oxfamus': 'Oxfam America'}."""
    return {s: p["short"] for s, p in scope(dataset_dir)["publishers"].items()}


def publishers_phrase(dataset_dir: Path = DATASET_DIR) -> str:
    """'Oxfam GB, Oxfam America and WFP' in manifest order."""
    names = list(publisher_names(dataset_dir).values())
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def countries_phrase(dataset_dir: Path = DATASET_DIR) -> str:
    n = len(scope(dataset_dir)["countries"])
    return f"{n} hunger-hotspot {'country' if n == 1 else 'countries'}"


def _rows(dataset_dir: Path, name: str) -> list[dict]:
    csv.field_size_limit(10_000_000)
    with (Path(dataset_dir) / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def describe(dataset_dir: Path = DATASET_DIR) -> dict:
    """Counts and scope computed from the CSVs themselves (what the manifest's 'dataset' block holds)."""
    import sys
    if str(FA26 / "src") not in sys.path:
        sys.path.insert(0, str(FA26 / "src"))
    from config import PUBLISHERS
    acts = _rows(dataset_dir, "nodes_activities.csv")
    txs = _rows(dataset_dir, "nodes_transactions.csv")
    countries = _rows(dataset_dir, "nodes_countries.csv")
    per_pub = {}
    for a in acts:
        per_pub[a["publisher"]] = per_pub.get(a["publisher"], 0) + 1
    per_country = {}
    for r in _rows(dataset_dir, "rel_targets_country.csv"):
        if r.get("is_hotspot", "").lower() in ("true", "1", "yes"):
            per_country[r["country_code"]] = per_country.get(r["country_code"], 0) + 1
    dates = [d for a in acts for d in (a.get("start_actual") or a.get("start_planned"),) if d]
    ends = [d for a in acts for d in (a.get("end_actual") or a.get("end_planned"),) if d]
    return {
        "activities": len(acts),
        "transactions": len(txs),
        "publishers": {s: {"label": PUBLISHERS.get(s, {}).get("label", s), "short": PUBLISHERS.get(s, {}).get("short", s),
                           "org_ref": PUBLISHERS.get(s, {}).get("org_ref"), "activities": n}
                       for s, n in sorted(per_pub.items(), key=lambda kv: -kv[1])},
        "countries": {c["code"]: {"name": c["name"], "tier": c.get("hotspot_tier"), "activities": per_country.get(c["code"], 0)}
                      for c in sorted(countries, key=lambda c: c["code"])},
        "activity_start_min": min(dates) if dates else None,
        "activity_end_max": max(ends) if ends else None,
    }


def write_manifest(dataset_dir: Path, version: int, label: str, source_commit: str | None, pinned_on: str,
                   source_directory: str = "fa26/data/graph") -> dict:
    """Pin: hash every CSV in dataset_dir and write its manifest (used by scripts/build_dataset.py)."""
    dataset_dir = Path(dataset_dir)
    files = {}
    for p in sorted(dataset_dir.glob("*.csv")):
        files[p.name] = {"sha256": digest(p), "rows": len(_rows(dataset_dir, p.name))}
    if not files:
        raise ValueError(f"no CSV files in {dataset_dir}")
    m = {"version": version, "label": label, "snapshot_id": snapshot_id_of(files), "source_commit": source_commit,
         "source_directory": source_directory, "pinned_on": pinned_on, "files": files,
         "dataset": describe(dataset_dir),
         "limitations": ["Exported filtered data, not raw XML or independently validated humanitarian ground truth.",
                         "No historical snapshots or external needs data.",
                         "Positional source IDs are meaningful only with this snapshot hash."]}
    manifest_path(dataset_dir).write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _cache.pop(str(dataset_dir.resolve()), None)
    return m


def check_graph(run_cypher, dataset_dir: Path = DATASET_DIR) -> dict:
    """Does the graph database hold this dataset? The loader records LoadMeta.snapshot_id when the directory it
    loaded had a manifest; otherwise the activity count is compared. Returns {'ok': True | False | None, 'detail',
    'graph_snapshot_id', 'graph_activities'}; None means it could not be checked (database down, unpinned
    directory). Never raises."""
    try:
        m = manifest(dataset_dir)
    except Exception as e:                                   # unpinned directory or a broken manifest
        return {"ok": None, "detail": f"dataset not pinned: {type(e).__name__}: {e}"[:200], "graph_snapshot_id": None,
                "graph_activities": None}
    want_id, want_n = m["snapshot_id"], m["files"].get("nodes_activities.csv", {}).get("rows")
    try:
        meta = run_cypher("MATCH (m:LoadMeta {name: 'retrieval-loader'}) RETURN m.snapshot_id AS sid, m.source AS src, "
                          "m.status AS status")
        got_id = (meta[0].get("sid") if meta else None)
        if meta and meta[0].get("status") in ("loading", "counts_mismatch"):
            return {"ok": False, "detail": f"the graph load is {meta[0]['status']}", "graph_snapshot_id": None,
                    "graph_activities": None}
        n = run_cypher("MATCH (a:Activity) RETURN count(a) AS n")
        got_n = n[0]["n"] if n else None
    except Exception as e:                                   # the database is down: not a dataset mismatch
        return {"ok": None, "detail": f"database not reachable: {type(e).__name__}", "graph_snapshot_id": None,
                "graph_activities": None}
    if not got_id and got_n is None:
        return {"ok": None, "detail": "the graph reports neither a snapshot id nor an activity count",
                "graph_snapshot_id": None, "graph_activities": None}
    if got_id:
        ok = got_id == want_id and (got_n is None or got_n == want_n)
        detail = ("graph snapshot id matches the dataset" if got_id == want_id else
                  f"graph holds snapshot {got_id[:12]}, dataset is {want_id[:12]}")
        if got_id == want_id and not ok:
            detail = f"graph snapshot id matches but it has {got_n} activities, dataset has {want_n} (partial load?)"
    else:
        # no snapshot id recorded (an older loader, or a load that did not finish): a matching count is not proof
        # (review D1), so it is "unverified" (None); a different count is a mismatch
        ok = None if got_n == want_n else False
        detail = (f"graph has {got_n} activities, dataset has {want_n}" + ("" if got_n == want_n else " (mismatch)")
                  + "; the loader did not record a snapshot id, so the match is unverified")
    return {"ok": ok, "detail": detail, "graph_snapshot_id": got_id, "graph_activities": got_n}
