"""One command for the pinned dataset and everything derived from it (2026-12-02; src/dataset.py is the module).

    python fa26/scripts/build_dataset.py pin --from fa26/data/graph --version 3 --label "pipeline 2026-12-02"
        copy the pipeline's graph CSVs into the dataset directory and write its manifest.json (hashes, counts,
        publishers, countries, date range). Refuses to overwrite a pinned dataset unless --version is higher than
        the one pinned: a changed dataset is a new benchmark version, never a silent edit.

    python fa26/scripts/build_dataset.py build [--no-suggestions]
        build the keyword KB (kb/build.py) from the dataset, then the follow-up suggestions
        (scripts/build_suggestions.py; needs NEO4J_* in fa26/.env, the graph must already hold this dataset).

    python fa26/scripts/build_dataset.py check
        verify the manifest against the files, and report whether the KB and the suggestions were built from it.

    python fa26/scripts/build_dataset.py diff [--from fa26/data/graph]
        exit 0 when the candidate has the same content as the pinned dataset, 10 when it differs (weekly job).

    python fa26/scripts/build_dataset.py repin [--from fa26/data/graph] [--summary FILE]
        the weekly re-pin (2026-12-03, reviewed through a pull request): pin the candidate as version N+1, set the
        benchmark id to iati-v<N+1>-100-<date>, recompute both benchmark answer keys and controls, rebuild the KB and
        the page data. Suggestions are not rebuilt here: they need the graph loaded with the new data, which the
        release step does after the pull request is merged (bash fa26/scripts/release.sh <branch>).

The dataset directory is IATI_DATASET_DIR, else fa26/benchmark/snapshot. The pipeline and the scheduled refresh
(src/live_updates.py) write fa26/data/graph (IATI_GRAPH_DIR); that output goes live only through `pin` here.
"""
from __future__ import annotations

import argparse
import os
import datetime as dt
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(FA26 / "src"), str(FA26)]
import dataset  # noqa: E402


def pin(src: Path, version: int, label: str, force: bool) -> dict:
    """Stage the new dataset next to the pinned one, write its manifest there, then swap the directories, so the pinned
    directory is never half-written (review D6). --force only re-pins identical content (same snapshot id): a changed
    dataset is always a new version."""
    out = dataset.DATASET_DIR
    src = Path(src).resolve()
    if src == out.resolve():
        sys.exit("--from is the pinned directory itself")
    cur = dataset.read_manifest(out) if dataset.manifest_path(out).exists() else None
    csvs = sorted(p for p in src.glob("*.csv"))
    if not csvs:
        sys.exit(f"no CSV files in {src}")
    stage = out.parent / f".{out.name}.staging"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    for p in csvs:
        shutil.copyfile(p, stage / p.name)
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=FA26, text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        commit = None
    try:
        rel = str(src.relative_to(FA26.parent))       # never a home path in exported bundles
    except ValueError:
        rel = src.name
    m = dataset.write_manifest(stage, version=version, label=label, source_commit=commit,
                               pinned_on=dt.date.today().isoformat(), source_directory=rel)
    cand = src / "candidate.json"                   # written by the scheduled refresh: which snapshot run built it
    if cand.exists():
        m["candidate"] = json.loads(cand.read_text(encoding="utf-8"))
        dataset.manifest_path(stage).write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if cur:
        same = cur.get("snapshot_id") == m["snapshot_id"]
        if int(cur.get("version", 0)) >= version and not (force and same):
            shutil.rmtree(stage, ignore_errors=True)
            sys.exit(f"{out} is pinned as version {cur.get('version')} ({cur['snapshot_id'][:12]}); a changed dataset needs a "
                     f"higher --version (--force only re-pins identical content)")
    old = out.parent / f".{out.name}.previous"
    shutil.rmtree(old, ignore_errors=True)
    if out.exists():
        os.replace(out, old)
    os.replace(stage, out)
    shutil.rmtree(old, ignore_errors=True)
    dataset._cache.pop(str(out.resolve()), None)
    d = m["dataset"]
    pubs = ", ".join(f"{p['short']} {p['activities']}" for p in d["publishers"].values())
    print(f"pinned {len(m['files'])} files from {rel} -> {out}\n  version {version}, snapshot {m['snapshot_id'][:16]}, "
          f"{d['activities']} activities, {d['transactions']} transactions, {pubs}, "
          f"{len(d['countries'])} countries, {d['activity_start_min']} .. {d['activity_end_max']}")
    return m


def candidate_id(src: Path) -> str:
    files = {p.name: {"sha256": dataset.digest(p), "rows": len(dataset._rows(src, p.name))} for p in sorted(Path(src).glob("*.csv"))}
    return dataset.snapshot_id_of(files)


def diff(src: Path) -> int:
    cur = dataset.read_manifest()
    if not list(Path(src).glob("*.csv")):
        print(f"no candidate CSVs in {src}: nothing to compare")
        return 0
    new = candidate_id(src)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as fh:
            fh.write(f"candidate={new[:16]}\n")
    print(f"pinned {cur['snapshot_id'][:16]} (version {cur.get('version')}), candidate {new[:16]}: "
          f"{'same' if new == cur['snapshot_id'] else 'DIFFERENT'}")
    return 0 if new == cur["snapshot_id"] else 10


def repin(src: Path, summary: Path | None) -> None:
    old = dataset.read_manifest()
    old_d = old.get("dataset") or {}
    version = int(old.get("version", 0)) + 1
    today = dt.date.today().isoformat()
    m = pin(src, version, f"refresh {today}", False)
    bid = f"iati-v{version}-100-{today}"
    vfile = FA26 / "benchmark" / "v2" / "version.py"
    import re
    vfile.write_text(re.sub(r"BENCHMARK_ID = '[^']*'.*", f"BENCHMARK_ID = '{bid}'   # weekly re-pin {today} (answers recomputed)",
                            vfile.read_text()), encoding="utf-8")
    steps = [["benchmark/reference.py"], ["benchmark/sql_baseline.py"], ["benchmark/make_examples.py"],
             ["benchmark/v2/build.py"], ["web/build_site.py"], ["web/src/assemble.py"]]
    for st in steps:
        r = subprocess.run([sys.executable, str(FA26 / st[0])], cwd=FA26.parent, capture_output=True, text=True)
        if r.returncode:
            sys.exit(f"{st[0]} failed:\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    from config import KB_PATH
    from kb import build as kb_build
    kb_build.build(dataset.DATASET_DIR, KB_PATH)          # the KB only: suggestions wait for the graph (release.sh)
    d = m["dataset"]
    lines = [f"Weekly re-pin: dataset version {old.get('version')} -> {version}, benchmark id `{bid}`.", "",
             "| | before | after |", "|---|---|---|",
             f"| snapshot | `{old['snapshot_id'][:16]}` | `{m['snapshot_id'][:16]}` |",
             f"| activities | {old_d.get('activities')} | {d['activities']} |",
             f"| transactions | {old_d.get('transactions')} | {d['transactions']} |"]
    for slug, p in d["publishers"].items():
        lines.append(f"| {p['short']} activities | {(old_d.get('publishers') or {}).get(slug, {}).get('activities')} | {p['activities']} |")
    lines += ["", "Recomputed: both benchmark answer keys and controls, the KB, the page data. Scores from earlier "
              "versions are not comparable; rerun the baseline after merging.",
              "After merge, run `bash fa26/scripts/release.sh <branch>` locally: it loads the graph, rebuilds the suggestions and deploys "
              "(the site answers 503 between the graph load and the deploy)."]
    if summary:
        Path(summary).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


def build(suggestions: bool) -> None:
    m = dataset.manifest()
    from config import KB_PATH
    from kb import build as kb_build
    out = kb_build.build(dataset.DATASET_DIR, KB_PATH)
    print(f"KB {out} built from snapshot {m['snapshot_id'][:16]}")
    if suggestions:
        r = subprocess.run([sys.executable, str(FA26 / "scripts" / "build_suggestions.py")], cwd=FA26.parent)
        if r.returncode:
            sys.exit("suggestions failed (is NEO4J_* set and the graph loaded with this dataset?)")
    check()


def check(strict: bool = False) -> None:
    """Exit status 1 when the KB or the suggestions were built from another dataset (a deploy gate). --strict also
    fails when either is missing, and when the manifest's scope block (labels and counts shown on the page) differs
    from what the CSVs say (review D11)."""
    stale = []
    m = dataset.verify()
    d = m.get("dataset") or dataset.describe()
    if "dataset" in m and m["dataset"] != dataset.describe():
        stale.append("manifest scope block (edited by hand?)")
    print(f"dataset {dataset.DATASET_DIR}: version {m.get('version')} '{m.get('label')}', snapshot {m['snapshot_id'][:16]}, "
          f"pinned {m.get('pinned_on')}, {d['activities']} activities, {len(d['countries'])} countries, "
          f"publishers {', '.join(d['publishers'])}")
    from config import KB_PATH
    if Path(KB_PATH).is_file():
        meta = dict(sqlite3.connect(f"file:{KB_PATH}?mode=ro", uri=True).execute("SELECT key, value FROM kb_meta"))
        ok = meta.get("snapshot_id") == m["snapshot_id"]
        stale += [] if ok else ["KB"]
        print(f"KB {KB_PATH}: {'matches' if ok else 'STALE (' + (meta.get('snapshot_id') or 'no id')[:12] + ')'}, "
              f"{meta.get('activities')} activities, built {meta.get('built_on')}")
    else:
        print(f"KB {KB_PATH}: not built")
        stale += ["KB missing"] if strict else []
    sug = FA26 / "web" / "suggestions.json"
    if sug.is_file():
        s = json.loads(sug.read_text())
        ok = s.get("snapshot") == dataset.fingerprint()
        stale += [] if ok else ["suggestions"]
        print(f"suggestions: {'match' if ok else 'STALE (' + str(s.get('snapshot')) + ')'}, {s.get('count')} questions, built {s.get('built')}")
    else:
        print("suggestions: not built")
        stale += ["suggestions missing"] if strict else []
    if stale:
        sys.exit(f"stale: {', '.join(stale)} (run `build_dataset.py build`)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pin")
    p.add_argument("--from", dest="src", type=Path, default=FA26 / "data" / "graph")
    p.add_argument("--version", type=int, required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--force", action="store_true")
    b = sub.add_parser("build")
    b.add_argument("--no-suggestions", action="store_true")
    df = sub.add_parser("diff")
    df.add_argument("--from", dest="src", type=Path, default=FA26 / "data" / "graph")
    rp = sub.add_parser("repin")
    rp.add_argument("--from", dest="src", type=Path, default=FA26 / "data" / "graph")
    rp.add_argument("--summary", type=Path)
    c = sub.add_parser("check")
    c.add_argument("--strict", action="store_true", help="also fail when the KB or the suggestions are missing")
    a = ap.parse_args()
    if a.cmd == "pin":
        pin(a.src, a.version, a.label, a.force)
    elif a.cmd == "build":
        build(not a.no_suggestions)
    elif a.cmd == "diff":
        sys.exit(diff(a.src))
    elif a.cmd == "repin":
        repin(a.src, a.summary)
    else:
        check(a.strict)
