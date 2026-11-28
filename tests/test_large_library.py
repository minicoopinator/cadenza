import io
import json

from cadenza import rpc
from make_test_library import build


TRACKS = 60
ALBUMS = 6


def call(request, monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    stdin = io.StringIO(json.dumps(request) + "\n")
    stdout = io.StringIO()
    rpc.serve(stdin, stdout)
    replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
    answer = next(reply for reply in replies
                  if reply.get("id") == request["id"] and "ok" in reply)
    assert answer["ok"], answer.get("error")
    return answer["result"]


def test_large_library_scan_query_group_and_graph(monkeypatch, tmp_path):
    """A medium library must stay incremental and traversable end to end."""
    library = tmp_path / "music"
    build(library, TRACKS, tracks_per_album=10, covers=True)

    root = call({"id": 1, "method": "catalog_root_add",
                 "params": {"path": str(library), "kind": "music"}}, monkeypatch, tmp_path)
    first = call({"id": 2, "method": "catalog_scan",
                  "params": {"root_id": root["id"]}}, monkeypatch, tmp_path)
    assert first["parsed"] == TRACKS
    assert first["reused"] == 0
    assert first["unreadable"] == 0

    second = call({"id": 3, "method": "catalog_scan",
                   "params": {"root_id": root["id"]}}, monkeypatch, tmp_path)
    assert second["parsed"] == 0
    assert second["reused"] == TRACKS
    assert second["missing"] == 0

    page = call({"id": 4, "method": "catalog_query",
                 "params": {"sort": "title", "page_size": 500}}, monkeypatch, tmp_path)
    assert page["total"] == TRACKS
    assert len(page["items"]) == TRACKS
    assert all(item.get("has_cover") for item in page["items"])

    search = call({"id": 5, "method": "catalog_query",
                   "params": {"q": "Song 001", "page_size": 50}}, monkeypatch, tmp_path)
    assert search["total"] >= 1

    groups = call({"id": 6, "method": "library_groups",
                   "params": {"kind": "albums", "page_size": 50}}, monkeypatch, tmp_path)
    assert groups["total"] == ALBUMS
    assert sum(item["track_count"] for item in groups["items"]) == TRACKS

    counts = call({"id": 7, "method": "graph_rebuild", "params": {}},
                  monkeypatch, tmp_path)
    assert counts["nodes"] > 0
    assert counts["edges"] > 0
    summary = call({"id": 8, "method": "graph_summary", "params": {}},
                   monkeypatch, tmp_path)
    assert 0 < summary["visible_nodes"] <= summary["nodes"]
    assert 0 < summary["visible_edges"] <= summary["edges"]
