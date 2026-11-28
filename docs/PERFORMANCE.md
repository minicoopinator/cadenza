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
```

The script keeps one `cadenza serve` process alive and sends requests in order, so the timings
include the same protocol round-trips the desktop app uses.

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

## Regression coverage

`tests/test_large_library.py` exercises a 60-track / 6-album library end to end through the RPC
surface: first scan, incremental rescan, sorted query, FTS query, album groups, graph rebuild and
visible graph summary. It runs on every platform in the CI matrix.
