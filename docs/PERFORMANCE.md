# Performance

Cadenza is local-first: scans, queries and graph work run against a local SQLite catalog. This
document records the measurements used for M10 hardening and how to reproduce them. No generated
benchmark audio is shipped with the app; the fixture is written to a temporary directory and removed
after the run.

## Reproduce

```sh
# Throwaway 200-track library and source Python core
python scripts/perf_report.py --tracks 200 --repeat 5

# A real library (read-only; a fresh temporary catalog is used)
python scripts/perf_report.py --library /path/to/music

# Measure a frozen Tauri sidecar instead of the source core
python scripts/perf_report.py --sidecar app/src-tauri/binaries/cadenza-core-<host-triple>

# Synthetic 100k-track library; graph work is opt-in above 10k tracks
python scripts/perf_report.py --tracks 100000 --generator synthetic --no-graph
```

The script keeps one `cadenza serve` process alive and sends requests in order, so the timings
include the same protocol round-trips the desktop app uses. Every report now includes a target
table (path walk < 10 s, unchanged scan < 30 s, sorted query < 200 ms, FTS < 300 ms); `REVIEW`
means the measured value missed the target on that host, not that the run failed.

## Real-library baseline

Measured on 2026-11-28 with the real library at `/run/media/mat/500GB/Albums`:

| Metric | Value |
| --- | ---: |
| Files parsed | 48,178 |
| Reused / missing / unreadable | 0 / 0 / 0 |
| Full scan time | 2,137.908 s (35.6 min) |
| Artists | 3,056 |
| Albums | 3,485 |
| Total duration | 11,252,480,835 ms |
| SQLite catalog | 165 MiB |
| Full-text search | on |

The 35.6-minute figure is a first-full-scan cost on that host. Scans are incremental: unchanged
files are reused rather than reparsed. Cover presence is backfilled once per root with the
`cover_presence_v1:<root_id>` catalog marker, so adding embedded/folder-art detection did not force a
second `PARSER_VERSION` bump or another full rescan.

## Generated-library report

Produced by `python scripts/perf_report.py --tracks 200 --repeat 3` on 2026-11-28:

| Operation | Samples | Median | Mean | Max |
| --- | ---: | ---: | ---: | ---: |
| Generate throwaway library | 1 | 0.12 s | 0.12 s | 0.12 s |
| First scan | 1 | 185.2 ms | 185.2 ms | 185.2 ms |
| Incremental rescan | 1 | 6.0 ms | 6.0 ms | 6.0 ms |
| Query, sorted page of 50 | 3 | 3.5 ms | 3.5 ms | 3.6 ms |
| FTS query, page of 50 | 3 | 1.8 ms | 1.8 ms | 1.8 ms |
| Album groups, page of 50 | 3 | 2.6 ms | 2.6 ms | 2.6 ms |
| Graph rebuild | 1 | 10.4 ms | 10.4 ms | 10.4 ms |
| Graph summary | 3 | 6.0 ms | 6.0 ms | 6.0 ms |

Correctness checks for that run:

- First scan parsed 200 files; rescan reused all 200 and parsed none.
- Sorted query returned 200 matches; the FTS query returned 1.
- Graph rebuild produced 230 nodes and 458 edges.

Environment: Linux x86_64, Python 3.14.10, protocol 2, FTS on, parser `cadenza-2`, 0.6 MiB
SQLite catalog. These are directional numbers, not a guarantee; filesystem speed and track count
dominate scan time.

## Synthetic 100k-track report

Produced by `python scripts/perf_report.py --tracks 100000 --generator synthetic --templates 2000
--repeat 3 --no-graph` on 2026-11-29. The generator hard-linked 2,000 tagged seed files into
100,000 tiny MP3s across 6 artists and 2,000 albums; graph work was skipped at this scale.

| Operation | Samples | Median | Mean | Max |
| --- | ---: | ---: | ---: | ---: |
| Path walk, no changes | 1 | 0.79 s | 0.79 s | 0.79 s |
| Generate throwaway library | 1 | 3.76 s | 3.76 s | 3.76 s |
| First scan | 1 | 104.6 s | 104.6 s | 104.6 s |
| Incremental rescan | 1 | 1.94 s | 1.94 s | 1.94 s |
| Query, sorted page of 50 | 3 | 24.8 ms | 24.9 ms | 25.2 ms |
| FTS query, page of 50 | 3 | 8.0 ms | 8.0 ms | 8.2 ms |
| Album groups, page of 50 | 3 | 147.5 ms | 147.8 ms | 148.3 ms |

All four M2 targets passed on this host:

| Operation | Measured | Target | Result |
| --- | ---: | ---: | --- |
| Path walk, no changes | 0.79 s | < 10 s | PASS |
| Unchanged-file scan | 1.94 s | < 30 s | PASS |
| Query + sort 50 rows | 24.8 ms | < 200 ms | PASS |
| FTS search | 8.0 ms | < 300 ms | PASS |

The first scan parsed 100,000 tracks with 0 reused, missing or unreadable; the rescan reused all
100,000 and parsed none. The sorted query returned 100,000 matches and FTS returned 50. The catalog
was 118.0 MiB with FTS on. The 104.6 s first scan is the full parse cost for synthetic tiny files;
the 35.6-minute real-library baseline above is dominated by reading audio from USB storage.

## Regression coverage

`tests/test_large_library.py` exercises a 60-track / 6-album library end to end through the RPC
surface: first scan, incremental rescan, sorted query, FTS query, album groups, graph rebuild and
visible graph summary. It runs on every platform in the CI matrix.
