import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for entry in (ROOT, ROOT / "scripts"):
    text = str(entry)
    if text not in sys.path:
        sys.path.insert(0, text)

import perf_report  # noqa: E402
from cadenza import tag_io  # noqa: E402


def test_synthetic_library_is_small_valid_and_hard_linked(tmp_path):
    root = tmp_path / "synthetic"
    templates = perf_report.build_synthetic_library(root, 24, templates=6)
    assert templates == 6
    files = sorted(root.rglob("*.mp3"))
    assert len(files) == 24
    probe = root / "link-probe"
    probe.write_bytes(b"probe")
    try:
        os.link(probe, root / "link-probe-copy")
    except OSError:
        pass  # Filesystem or host does not support hard links; copies are valid.
    else:
        assert len({path.stat().st_ino for path in files}) <= 6
    for path in files:
        assert path.stat().st_size < 100_000  # no full-length audio is shipped
    info = tag_io.read_track_info(files[0], root=root)
    assert info["title"].startswith("Song ") and info["artist"]


def test_perf_report_synthetic_mode_writes_targets(tmp_path):
    output = tmp_path / "report.md"
    assert perf_report.main([
        "--tracks", "12", "--generator", "synthetic", "--templates", "4",
        "--repeat", "1", "--output", str(output),
    ]) == 0
    report = output.read_text(encoding="utf-8")
    assert "generator: synthetic" in report
    assert "| Path walk, no changes |" in report
    assert "## Performance targets" in report
    assert "First scan: parsed 12, reused 0" in report
    assert "Rescan: parsed 0, reused 12" in report


def test_perf_report_no_graph_skips_graph_rows(tmp_path):
    output = tmp_path / "no-graph.md"
    assert perf_report.main([
        "--tracks", "12", "--generator", "synthetic", "--templates", "4",
        "--repeat", "1", "--no-graph", "--output", str(output),
    ]) == 0
    report = output.read_text(encoding="utf-8")
    assert "| Graph rebuild |" not in report
    assert "Graph rebuild produced" not in report
    assert "## Performance targets" in report


def test_target_row_marks_misses_for_review():
    assert "PASS" in perf_report.target_row("walk", 9.5, 10, "s")
    assert "REVIEW" in perf_report.target_row("scan", 31.0, 30, "s")
    assert "< 200.0 ms" in perf_report.target_row("query", 12.0, 200, "ms")
