# Scheduled refresh: live updates + verified snapshots

This joins the `iati-live-updates` branch (scheduling) with the
`feat-snapshot` branch (verified, deduplicated raw storage) into one refresh
process. Commands are in the [README](../README.md#scheduled-refresh-live-updates--verified-snapshots).

## What each branch brought, and what changed

| | `iati-live-updates` | `feat-snapshot` | Integrated |
|---|---|---|---|
| When to run | 7–14 day interval, daily-safe, run lock | manual only | live_updates schedule + lock |
| Where XML goes | overwrites `data/raw/`, old copy to `data/raw_archive/<stamp>/` | content-addressed `data/snapshots/objects/`, per-run manifest | snapshot store; `data/raw/` becomes a mirror of the built snapshot |
| Unchanged files | re-downloaded, not replaced | re-downloaded, stored once | stored once (verified on reuse) |
| XML validation | none | IATI 2.x root, no DTD/entities, size cap | snapshot rules |
| A file fails | others still replaced → mixed old/new `data/raw/`, run marked successful | whole batch fails, `latest` unchanged | whole batch fails, nothing changes, **next daily run retries** |
| Graph rebuild | in place in `data/graph/`; a crash mid-rebuild leaves partial CSVs | not covered | staged → validated → promoted with rollback |
| Restore | copy files back from `raw_archive` by hand | `export` a run to a folder | `--restore RUN_ID` rebuilds graph + raw and pins |

Small shared fixes kept from `feat-snapshot`: `lineterminator="\n"` in CSV
writers (stable diffs across OSes) and the updated `spaces/app.py` /
`hunger-filter.md` wording. Paths now accept `IATI_RAW_DIR`,
`IATI_GRAPH_DIR`, `IATI_REVIEW_QUEUE`, `IATI_REVIEW_DECISIONS` overrides;
unset, everything behaves as before.

## One refresh, step by step

1. **Due?** Last *successful* refresh ≥ `--interval-days` ago (default 7).
2. **Capture** (`snapshot_download.capture`): fetch the Bulk Data index once,
   select files with `download.wanted`, stream each to staging (connection
   errors get up to 3 attempts), validate, hash, store by SHA-256 (reuse if present
   and verified), write the manifest, verify it, then move `latest.json`.
3. **Compare** with `built_files` in `data/live_updates/state.json` (the exact
   files the current graph came from). Report new / changed / unchanged /
   vanished in `update_log.jsonl`.
4. **Rebuild only if different**: copy the files from the store into
   `data/live_updates/.build-*/raw` (checksums re-checked), run
   `parse_filter.py` and `resolve_orgs.py` with the env overrides pointing
   into the staging folder.
5. **Validate**: required CSVs non-empty; `kept > 0`; `kept` did not fall by
   more than `--max-drop` (default 50%) compared with the live graph.
6. **Promote**: harvest any decisions reviewers typed into the live review
   queue, replace `data/graph/` files and the queue (rolled back if a
   replace fails), then swap each `data/raw/<publisher>/` for the snapshot.
7. **Record** success, `built_files`, `built_runs`; reset the failure count.

A `--publisher wfp` run captures only WFP but builds from WFP's new snapshot
plus the other publishers' last-built files, so the graph never loses a
publisher because of a partial refresh.

## Failure behaviour

| What fails | Snapshot store | `data/raw/`, `data/graph/` | Next run |
|---|---|---|---|
| Index fetch, download, bad XML, missing publisher, size cap | failed run manifest; `latest` unchanged; any already-stored objects kept for reuse | unchanged | retries (refresh not marked successful) |
| parse/resolve crash, validation (0 kept, big drop) | new snapshot kept (it is valid raw data) | unchanged; staging kept in `data/live_updates/failed-builds/<stamp>/` | rebuilds even if upstream didn't change again |
| Error while replacing graph files | — | graph rolled back to previous files | retries |
| Overlapping run | — | — | second run exits `skipped_locked` |
| Process killed | stale lock removed after 6 h (`update.lock`) or by hand (`.capture-lock` in the store) | unchanged unless killed mid-promotion (then rerun or `--restore`) | retries |

Every failure exits 1, appears in `update_log.jsonl`, and shows as
`FAILING: N consecutive failure(s)` in `--status`.

## Restoring an older version

```bash
python src/live_updates.py --list
python src/live_updates.py --restore 20261201T061700123456Z-ab12cd34
python src/live_updates.py --unpin        # when upstream is fixed
```

`--restore` re-verifies every object, rebuilds through the same staged path,
and **pins** the graph. While pinned, scheduled runs still capture new
snapshots (nothing upstream is lost) but do not rebuild. `--unpin` makes the
next run due and rebuild from the newest snapshot. To just inspect old XML
without touching the graph: `snapshot_download.py export DIR --run RUN_ID`.

## Decisions for the team to confirm

These are the defaults chosen in this integration. Each is one flag or one
line to change.

1. **All-or-nothing capture.** One broken publisher file blocks the whole
   refresh until it's fixed upstream (the old branch would partially update).
   Safer data, but a permanently broken file needs a human. Alternative:
   carry the last good copy forward for that file and flag it.
2. **Vanished datasets are dropped from the graph** on the next rebuild
   (the old branch kept the stale file on disk). They are listed in the log
   and `--status` warnings.
3. **Drop guard at 50%** (`--max-drop`). Too strict blocks real large
   changes; too loose lets a broken upstream through.
4. **`resolve_orgs.py` runs online** in scheduled refreshes. If its codelist
   download fails the rebuild fails safely. `--offline-resolve` avoids that
   dependency at the cost of fresher codelists.
5. **Where the store lives.** GitHub Actions cache is not durable (7-day
   eviction, 10 GB cap). The workflow runs daily, which keeps the cache
   warm, and uploads manifests as artifacts, but the real version history
   should be on durable storage (a team drive, bucket, or BU SCC) with
   `--store /path`.
6. **No retention policy yet.** Objects are never deleted. At our three
   publishers this grows only by changed files.

## Checking it yourself

```bash
cd fa26
python -m pytest -q tests/test_live_updates.py   # integration (25 tests)
python -m pytest -q                              # everything
python scripts/demo_snapshots.py /tmp/snap-demo  # snapshot-only demo
```

`tests/test_live_updates.py` covers: unchanged refresh stores 0 new objects
and skips the rebuild; one changed file stores exactly 1 new object and the
old run still verifies; download failure, bad XML and missing publisher
leave graph/raw/`latest.json` byte-identical and are retried; rebuild
failure, zero-kept and large-drop builds are not published; rollback on a
failed replace; reviewer decisions survive a rebuild; restore + pin +
unpin; corrupted object detected on restore; legacy state migration; and
one end-to-end run of the real parser and resolver on the XML fixture.
