#!/usr/bin/env python3
"""Produce a repeatable Cadenza core performance report.

By default a throwaway MP3 library is generated in a temporary directory and a
single ``cadenza serve`` process handles every request, matching the desktop
app's lifecycle. Pass ``--library`` to point the same measurement at a real
library instead; nothing in the library is modified.
"""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from rpc_probe import ROOT, CoreClient

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from cadenza import tag_io  # noqa: E402
from make_test_library import build  # noqa: E402  (test helper, not a shipped module)


def elapsed_ms(callable_):
    start = time.perf_counter()
    result = callable_()
    return result, (time.perf_counter() - start) * 1000


def sample(core, method, params, repeat, timeout=300):
    """Call a method repeatedly and return (last result, latencies in ms)."""
    results, times = [], []
    for _ in range(max(1, repeat)):
        result, milliseconds = elapsed_ms(
            lambda: core.call(method, params, timeout=timeout))
        results.append(result)
        times.append(milliseconds)
    return results[-1], times


def build_synthetic_library(output, tracks, templates=None):
    """Create a large library of hard-linked tiny MP3s.

    A small set of properly tagged seed files is generated once with the same
    ffmpeg/mutagen helper the tests use, then each requested track is a cheap
    hard link to one seed (a copy where hard links are unavailable). Tags repeat
    every ``templates`` files, which is intentional: the benchmark measures the
    scan/query machinery, not metadata variety. Nothing is shipped with the app;
    the caller's temporary directory is removed after the report.
    """
    templates = min(max(1, templates or min(2000, tracks)), tracks)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cadenza-synth-seed-") as raw:
        seed = Path(raw) / "seed"
        build(seed, templates, tracks_per_album=1, covers=False)
        sources = sorted(seed.rglob("*.mp3"))
        for index in range(tracks):
            source = sources[index % len(sources)]
            folder = output / source.relative_to(seed).parent
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{index + 1:06d}.mp3"
            try:
                os.link(source, target)
            except OSError:
                shutil.copyfile(source, target)
    return len(sources)


def target_row(name, value, target, unit, suffix=""):
    """Compare a measured value with the M2 performance target."""
    passed = value < target
    shown = f"{value:.1f} {unit}{suffix}" if unit == "ms" else f"{value:.2f} {unit}"
    wanted = f"{target:.1f} {unit}{suffix}" if unit == "ms" else f"{target:.2f} {unit}"
    return f"| {name} | {shown} | < {wanted} | {'PASS' if passed else 'REVIEW'} |"


def table_row(name, times, suffix="ms"):
    times = [round(value, 1) for value in times]
    return (f"| {name} | {len(times)} | {statistics.median(times):.1f} {suffix} | "
            f"{statistics.mean(times):.1f} {suffix} | {max(times):.1f} {suffix} |")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path,
                        help="use an existing library instead of generating one")
    parser.add_argument("--tracks", type=int, default=200,
                        help="generated tracks when --library is absent (default: 200)")
    parser.add_argument("--tracks-per-album", type=int, default=10)
    parser.add_argument("--generator", choices=("baseline", "synthetic"), default="baseline",
                        help="baseline copies every tagged file; synthetic hard-links one of "
                             "--templates seeds (default: baseline)")
    parser.add_argument("--templates", type=int, default=2000,
                        help="distinct tagged seeds for --generator synthetic (default: 2000)")
    parser.add_argument("--graph", dest="graph", action="store_true", default=None,
                        help="measure graph rebuild even for very large libraries")
    parser.add_argument("--no-graph", dest="graph", action="store_false",
                        help="skip graph rebuild (automatic above 10,000 tracks)")
    parser.add_argument("--repeat", type=int, default=5,
                        help="lightweight query samples (default: 5)")
    parser.add_argument("--sidecar", type=Path,
                        help="measure a frozen sidecar instead of the source core")
    parser.add_argument("--output", type=Path, help="write markdown here as well as stdout")
    args = parser.parse_args(argv)
    if args.tracks < 1 or args.repeat < 1:
        raise SystemExit("--tracks and --repeat must be at least 1")
    if args.templates < 1:
        raise SystemExit("--templates must be at least 1")
    run_graph = args.graph if args.graph is not None else args.tracks <= 10000

    with tempfile.TemporaryDirectory(prefix="cadenza-perf-") as raw:
        work = Path(raw)
        if args.library:
            library = args.library.expanduser().resolve()
            if not library.is_dir():
                raise SystemExit(f"library does not exist: {library}")
            build_seconds = None
            generated = False
        elif args.generator == "synthetic":
            library = work / "music"
            _, build_ms = elapsed_ms(
                lambda: build_synthetic_library(library, args.tracks, args.templates))
            build_seconds = build_ms / 1000
            generated = True
        else:
            library = work / "music"
            _, build_ms = elapsed_ms(
                lambda: build(library, args.tracks, args.tracks_per_album, covers=True))
            build_seconds = build_ms / 1000
            generated = True

        # The core's own file walker, without touching tags or the catalog.
        _, walk_ms = elapsed_ms(lambda: sum(1 for _ in tag_io.visible_files(library)))
        walk_seconds = walk_ms / 1000

        env = {"CADENZA_HOME": str(work / "data")}
        command = [str(args.sidecar), "serve"] if args.sidecar else None
        with CoreClient(command, env=env) as core:
            ping = core.call("ping")
            root = core.call("catalog_root_add", {
                "path": str(library), "kind": "music", "label": "Performance probe",
            })
            first_scan, scan_ms = elapsed_ms(
                lambda: core.call("catalog_scan", {"root_id": root["id"]}, timeout=3600))
            second_scan, rescan_ms = elapsed_ms(
                lambda: core.call("catalog_scan", {"root_id": root["id"]}, timeout=3600))
            stats = core.call("catalog_stats")
            sorted_page, query_ms = sample(core, "catalog_query", {
                "sort": "title", "page_size": 50,
            }, args.repeat)
            fts_page, fts_ms = sample(core, "catalog_query", {
                "q": "Song 001", "page_size": 50,
            }, args.repeat)
            _, group_ms = sample(core, "library_groups", {
                "kind": "albums", "page_size": 50,
            }, args.repeat)
            if run_graph:
                graph_rebuild, rebuild_ms = elapsed_ms(lambda: core.call("graph_rebuild"))
                _, summary_ms = sample(core, "graph_summary", {}, args.repeat)
            else:
                graph_rebuild = None
            db_path = Path(stats["database"])
            db_size = db_path.stat().st_size / (1024 * 1024) if db_path.exists() else 0

    if first_scan["unreadable"]:
        raise SystemExit(f"scan reported unreadable files: {first_scan['unreadable']}")
    if generated and (first_scan["parsed"] != args.tracks
                      or second_scan["reused"] != args.tracks):
        raise SystemExit(f"unexpected scan counts: {first_scan!r} / {second_scan!r}")

    lines = [
        "# Cadenza performance report",
        "",
        f"Generated by `python scripts/perf_report.py` on "
        f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}.",
        "",
        "## Environment",
        "",
        f"- OS: {platform.system()} {platform.release()} ({platform.machine()})",
        f"- Python: {platform.python_version()}",
        f"- Core protocol: {ping['protocol']} (one persistent `cadenza serve` process)",
        f"- Library: {library} ({'generated' if generated else 'existing'}; "
        f"generator: {args.generator if generated else 'n/a'})",
        f"- Tracks: {stats['tracks']:,}; artists: {stats['artists']:,}; "
        f"albums: {stats['albums']:,}",
        f"- SQLite: {db_size:.1f} MiB; FTS: {'on' if stats['fts'] else 'off'}; "
        f"parser: {stats['parser_version']}",
        "",
        "## Results",
        "",
        "| Operation | Samples | Median | Mean | Max |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    lines.append(f"| Path walk, no changes | 1 | {walk_seconds:.2f} s | "
                 f"{walk_seconds:.2f} s | {walk_seconds:.2f} s |")
    if build_seconds is not None:
        lines.append(f"| Generate throwaway library | 1 | {build_seconds:.2f} s | "
                     f"{build_seconds:.2f} s | {build_seconds:.2f} s |")
    lines.extend([
        f"| First scan | 1 | {scan_ms:.1f} ms | {scan_ms:.1f} ms | {scan_ms:.1f} ms |",
        f"| Incremental rescan | 1 | {rescan_ms:.1f} ms | {rescan_ms:.1f} ms | "
        f"{rescan_ms:.1f} ms |",
        table_row("Query, sorted page of 50", query_ms),
        table_row("FTS query, page of 50", fts_ms),
        table_row("Album groups, page of 50", group_ms),
    ])
    if run_graph:
        lines.extend([
            f"| Graph rebuild | 1 | {rebuild_ms:.1f} ms | {rebuild_ms:.1f} ms | "
            f"{rebuild_ms:.1f} ms |",
            table_row("Graph summary", summary_ms),
        ])
    lines.extend([
        "",
        "## Performance targets",
        "",
        "| Operation | Measured | Target | Result |",
        "| --- | ---: | ---: | --- |",
        target_row("Path walk, no changes", walk_seconds, 10, "s"),
        target_row("Unchanged-file scan", rescan_ms / 1000, 30, "s"),
        target_row("Query + sort 50 rows", statistics.median(query_ms), 200, "ms"),
        target_row("FTS search", statistics.median(fts_ms), 300, "ms"),
        "",
        "## Correctness checks",
        "",
        f"- First scan: parsed {first_scan['parsed']:,}, reused {first_scan['reused']:,}, "
        f"missing {first_scan['missing']:,}, unreadable {first_scan['unreadable']:,}.",
        f"- Rescan: parsed {second_scan['parsed']:,}, reused {second_scan['reused']:,}, "
        f"cover backfill {second_scan.get('covers_backfilled', 0):,}.",
        f"- Sorted query returned {sorted_page['total']:,} match(es); FTS returned "
        f"{fts_page['total']:,}.",
    ])
    if run_graph:
        lines.append(f"- Graph rebuild produced {graph_rebuild['nodes']:,} nodes and "
                     f"{graph_rebuild['edges']:,} edges.")
    lines.append("")
    report = "\n".join(lines)
    print(report)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding="utf-8")
        print(f"Wrote {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
