import io
import json

from cadenza import rpc


def call(request, monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    stdin = io.StringIO(json.dumps(request) + "\n")
    stdout = io.StringIO()
    rpc.serve(stdin, stdout)
    replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
    return {reply.get("id"): reply for reply in replies}


def test_handshake_and_catalog_methods(monkeypatch, tmp_path, library):
    handshake = call({"id": 1, "method": "ping"}, monkeypatch, tmp_path)
    assert handshake[1]["result"]["protocol"] == rpc.PROTOCOL
    added = call({"id": 2, "method": "catalog_root_add",
                  "params": {"path": str(library)}}, monkeypatch, tmp_path)
    assert added[2]["ok"]
    scanned = call({"id": 3, "method": "catalog_scan"}, monkeypatch, tmp_path)
    assert scanned[3]["result"]["added"] == 12
    stats = call({"id": 4, "method": "catalog_stats"}, monkeypatch, tmp_path)
    assert stats[4]["result"]["tracks"] == 12
    page = call({"id": 5, "method": "catalog_query",
                 "params": {"page_size": 5, "sort": "title"}}, monkeypatch, tmp_path)
    assert len(page[5]["result"]["items"]) == 5


def test_library_grouping_rpcs(monkeypatch, tmp_path, library):
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)
    albums = call({"id": 3, "method": "library_groups",
                   "params": {"kind": "albums", "page_size": 50}}, monkeypatch, tmp_path)
    assert albums[3]["result"]["total"] == 3
    letters = call({"id": 4, "method": "library_letters",
                    "params": {"kind": "albums"}}, monkeypatch, tmp_path)
    assert letters[4]["result"]["items"]
    folders = call({"id": 5, "method": "library_folders", "params": {}}, monkeypatch, tmp_path)
    assert folders[5]["result"]["folders"]
    highlights = call({"id": 6, "method": "library_highlights"}, monkeypatch, tmp_path)
    assert len(highlights[6]["result"]["latest_albums"]) == 3


def test_unknown_method_and_garbage_do_not_kill_server(monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    stdin = io.StringIO('{"id": 1, "method": "missing"}\nnot json\n{"id": 2, "method": "ping"}\n')
    stdout = io.StringIO()
    rpc.serve(stdin, stdout)
    replies = {reply.get("id"): reply for reply in
               (json.loads(line) for line in stdout.getvalue().splitlines())}
    assert replies[1]["ok"] is False
    assert replies[None]["ok"] is False
    assert replies[2]["ok"] is True


def test_structured_ids_are_rejected(monkeypatch, tmp_path):
    replies = call({"id": {"x": 1}, "method": "ping"}, monkeypatch, tmp_path)
    assert replies[None]["ok"] is False


def test_tags_edits_and_feedback_over_rpc(monkeypatch, tmp_path, library):
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)
    page = call({"id": 3, "method": "catalog_query", "params": {"page_size": 1}},
                monkeypatch, tmp_path)
    track = page[3]["result"]["items"][0]
    relative = track["relative"]
    tags = call({"id": 4, "method": "tags", "params": {"path": str(library)}},
                monkeypatch, tmp_path)
    assert any(row["path"] == relative for row in tags[4]["result"])
    edited = call({"id": 5, "method": "apply_edits", "params": {
        "path": str(library), "changes": {relative: {"title": "RPC title"}}}},
        monkeypatch, tmp_path)
    assert edited[5]["result"]["changed"] == [relative]
    feedback = call({"id": 6, "method": "track_feedback", "params": {
        "path": track["path"], "played": True, "liked": True}}, monkeypatch, tmp_path)
    assert feedback[6]["result"]["liked"] == 1
    page = call({"id": 7, "method": "catalog_query", "params": {"page_size": 100}},
                monkeypatch, tmp_path)
    found = [i for i in page[7]["result"]["items"] if i["path"] == track["path"]][0]
    assert found["title"] == "RPC title"
    assert found["play_count"] == 1
    undone = call({"id": 8, "method": "undo"}, monkeypatch, tmp_path)
    assert undone[8]["result"]["restored"] == 1


def test_hygiene_scan_is_read_only(monkeypatch, tmp_path, library):
    (library / "Thumbs.db").write_bytes(b"junk")
    scanned = call({"id": 1, "method": "hygiene_scan",
                    "params": {"path": str(library)}}, monkeypatch, tmp_path)
    assert any(item["path"] == "Thumbs.db" for item in scanned[1]["result"]["items"])
    removed = call({"id": 2, "method": "hygiene_remove", "params": {
        "path": str(library), "paths": ["Thumbs.db"]}}, monkeypatch, tmp_path)
    assert removed[2]["result"]["removed"] == ["Thumbs.db"]
    assert not (library / "Thumbs.db").exists()


def test_pristine_scan_apply_and_undo_over_rpc(monkeypatch, tmp_path, library):
    from mutagen.id3 import ID3, TXXX
    from cadenza import pristine

    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)
    track = next(p.relative_to(library).as_posix() for p in library.rglob("*.mp3"))
    tags = ID3(library / track)
    tags.add(TXXX(encoding=3, desc="SOURCE", text=["Deezer"]))
    tags.add(TXXX(encoding=3, desc="KEEPME", text=["important"]))
    tags.save()
    original = (library / track).read_bytes()

    scanned = call({"id": 3, "method": "pristine_scan",
                    "params": {"path": str(library)}}, monkeypatch, tmp_path)
    items = scanned[3]["result"]["items"]
    assert len(items) == 1
    selected = [{"path": item["path"], "frame": item["frame"]} for item in items]
    applied = call({"id": 4, "method": "pristine_apply",
                    "params": {"path": str(library), "items": selected}}, monkeypatch, tmp_path)
    assert applied[4]["result"]["changed"] == [track]
    assert not any(item["path"] == track for item in pristine.scan(library))
    assert "TXXX:KEEPME" in ID3(library / track)

    # Catalog stays queryable even though the files changed underneath it.
    page = call({"id": 5, "method": "catalog_query", "params": {"page_size": 1}},
                monkeypatch, tmp_path)
    assert len(page[5]["result"]["items"]) == 1

    undone = call({"id": 6, "method": "undo",
                   "params": {"operation": applied[4]["result"]["operation"]}},
                  monkeypatch, tmp_path)
    assert undone[6]["result"]["restored"] == 1
    assert (library / track).read_bytes() == original


def test_mcp_approval_and_audit_over_rpc(monkeypatch, tmp_path, library):
    from cadenza import catalog

    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)
    store = catalog.Catalog()
    approval_id = store.mcp_approval_create(
        "hygiene_apply_preview", {"root_id": 1}, "host", {"root_id": 1, "paths": []})
    listed = call({"id": 3, "method": "mcp_approvals_list"}, monkeypatch, tmp_path)
    assert any(item["id"] == approval_id for item in listed[3]["result"]["items"])

    store.mcp_audit("host", "catalog_stats", {}, "12 tracks")
    audit = call({"id": 4, "method": "mcp_audit_list"}, monkeypatch, tmp_path)
    assert audit[4]["result"]["items"][0]["tool"] == "catalog_stats"

    decided = call({"id": 5, "method": "mcp_approval_decide",
                    "params": {"id": approval_id, "approved": False}}, monkeypatch, tmp_path)
    assert decided[5]["result"]["status"] == "rejected"
    assert store.mcp_approval_get(approval_id)["status"] == "rejected"


def test_mcp_server_config_over_rpc(monkeypatch, tmp_path):
    added = call({"id": 1, "method": "mcp_server_add",
                  "params": {"name": "metadata", "config": {"command": ["python", "-m", "x"]}}},
                 monkeypatch, tmp_path)
    server_id = added[1]["result"]["item"]["id"]
    servers = call({"id": 2, "method": "mcp_servers_list"}, monkeypatch, tmp_path)
    assert servers[2]["result"]["items"][0]["name"] == "metadata"
    updated = call({"id": 3, "method": "mcp_server_update",
                    "params": {"id": server_id, "enabled": False}}, monkeypatch, tmp_path)
    assert updated[3]["result"]["item"]["enabled"] is False
    removed = call({"id": 4, "method": "mcp_server_remove", "params": {"id": server_id}},
                   monkeypatch, tmp_path)
    assert removed[4]["result"]["removed"] is True


def test_mcp_export_is_secret_free_and_disabling_hides_tools(monkeypatch, tmp_path):
    from cadenza import catalog
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    store = catalog.Catalog()
    server = store.mcp_server_add("legacy", {
        "command": ["python", "--token=abc123"], "env": {"API_KEY": "literal-secret"}})
    store.mcp_tools_replace(server["id"], [{"name": "search"}])

    exported = call({"id": 1, "method": "mcp_config_export"}, monkeypatch, tmp_path)[1]
    listed = call({"id": 2, "method": "mcp_servers_list"}, monkeypatch, tmp_path)[2]
    for payload in (json.dumps(exported), json.dumps(listed)):
        assert "abc123" not in payload and "literal-secret" not in payload
    assert exported["result"]["servers"][0]["config"]["env"]["API_KEY"] == "***"

    call({"id": 3, "method": "mcp_server_update",
          "params": {"id": server["id"], "enabled": False}}, monkeypatch, tmp_path)
    tools = call({"id": 4, "method": "mcp_tools_list"}, monkeypatch, tmp_path)[4]
    assert tools["result"]["items"] == []

    rejected = call({"id": 5, "method": "mcp_server_add",
                     "params": {"name": "bad", "config": {"command": ["python", "--token=abc"]}}},
                    monkeypatch, tmp_path)[5]
    assert rejected["ok"] is False


def test_field_registry_album_detail_and_tags_read(monkeypatch, tmp_path, library):
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)

    music = call({"id": 3, "method": "field_registry", "params": {"library_kind": "music"}},
                 monkeypatch, tmp_path)[3]["result"]
    book = call({"id": 4, "method": "field_registry", "params": {"library_kind": "audiobook"}},
                monkeypatch, tmp_path)[4]["result"]
    music_names = {field["name"] for group in music["groups"] for field in group["fields"]}
    book_names = {field["name"] for group in book["groups"] for field in group["fields"]}
    assert "title" in music_names and "tracknumber" in music_names
    assert "narrator" not in music_names and "podcast" not in music_names
    assert {"narrator", "series", "author", "volume"}.issubset(book_names)

    detail = call({"id": 5, "method": "album_detail",
                   "params": {"artist": "Alice Ash", "album": "Album 01"}},
                  monkeypatch, tmp_path)[5]["result"]
    assert detail["artist"] == "Alice Ash"
    assert len(detail["tracks"]) == 4
    assert detail["shared"]["album"] == "Album 01"
    assert detail["shared"]["genre"] == "Folk"
    assert detail["tracks"][0]["tags"]["title"] == ["Song 001"]

    relative = detail["tracks"][0]["relative"]
    rows = call({"id": 6, "method": "tags_read",
                 "params": {"path": str(library), "tracks": [relative]}},
                monkeypatch, tmp_path)[6]["result"]
    assert rows[0]["tags"]["title"] == "Song 001"
    assert rows[0]["tags"]["genre"] == "Folk"


def test_library_kind_filters_views_and_stats(monkeypatch, tmp_path, library):
    from make_test_library import build

    books = tmp_path / "books"
    build(books, 3, tracks_per_album=3)
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    added = call({"id": 2, "method": "catalog_root_add",
                  "params": {"path": str(books), "kind": "audiobook", "label": "Books"}},
                 monkeypatch, tmp_path)
    assert added[2]["result"]["kind"] == "audiobook"
    call({"id": 3, "method": "catalog_scan"}, monkeypatch, tmp_path)

    music = call({"id": 4, "method": "catalog_query",
                  "params": {"library_kind": "music", "page_size": 100}},
                 monkeypatch, tmp_path)[4]["result"]
    book = call({"id": 5, "method": "catalog_query",
                 "params": {"library_kind": "audiobook", "page_size": 100}},
                monkeypatch, tmp_path)[5]["result"]
    assert music["total"] == 12
    assert book["total"] == 3

    stats = call({"id": 6, "method": "catalog_stats", "params": {"library_kind": "audiobook"}},
                 monkeypatch, tmp_path)[6]["result"]
    assert stats["tracks"] == 3
    assert stats["roots"] == 1
    groups = call({"id": 7, "method": "library_groups",
                   "params": {"kind": "albums", "library_kind": "audiobook"}},
                  monkeypatch, tmp_path)[7]["result"]
    assert groups["total"] == 1

    call({"id": 8, "method": "catalog_root_set_kind",
          "params": {"root_id": added[2]["result"]["id"], "kind": "music"}},
         monkeypatch, tmp_path)
    music = call({"id": 9, "method": "catalog_query",
                  "params": {"library_kind": "music", "page_size": 100}},
                 monkeypatch, tmp_path)[9]["result"]
    assert music["total"] == 15


def test_generic_tag_value_filter(monkeypatch, tmp_path, library):
    from cadenza import catalog, editor

    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)
    track = next(p.relative_to(library).as_posix() for p in library.rglob("*.mp3"))
    editor.apply(library, {track: {"label": "Special Label"}})
    call({"id": 3, "method": "catalog_scan"}, monkeypatch, tmp_path)
    page = call({"id": 4, "method": "catalog_query",
                 "params": {"tag_field": "label", "tag_value": "special", "page_size": 100}},
                monkeypatch, tmp_path)[4]["result"]
    assert page["total"] == 1
    assert page["items"][0]["path"] == str(library / track)


def test_edits_preview_is_read_only_and_validates(monkeypatch, tmp_path, library):
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)
    page = call({"id": 3, "method": "catalog_query", "params": {"page_size": 1}},
                monkeypatch, tmp_path)[3]["result"]
    track = page["items"][0]
    original = (library / track["relative"]).read_bytes()
    preview = call({"id": 4, "method": "edits_preview", "params": {
        "path": str(library), "changes": {
            track["relative"]: {"genre": ["Rock", "Jazz"], "mb_release_id": "release-1"},
        }}}, monkeypatch, tmp_path)[4]["result"]
    assert preview["total"] == 1
    assert preview["items"][0]["planned"]["genre"] == ["Rock", "Jazz"]
    assert preview["items"][0]["current"]["genre"] == "Folk"
    assert (library / track["relative"]).read_bytes() == original

    invalid = call({"id": 5, "method": "edits_preview", "params": {
        "path": str(library), "changes": {track["relative"]: {"tracknumber": "not a number"}},
    }}, monkeypatch, tmp_path)[5]["result"]
    assert invalid["items"][0]["error"]
    assert invalid["items"][0]["planned"] == {}


def test_raw_frames_read_preview_apply_and_undo(monkeypatch, tmp_path, library):
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}},
         monkeypatch, tmp_path)
    call({"id": 2, "method": "catalog_scan"}, monkeypatch, tmp_path)
    track = call({"id": 3, "method": "catalog_query", "params": {"page_size": 1}},
                 monkeypatch, tmp_path)[3]["result"]["items"][0]["relative"]
    original = (library / track).read_bytes()
    operation = {"format": "id3", "kind": "TXXX", "key": "RPC CUSTOM", "values": ["one", "two"]}

    empty = call({"id": 4, "method": "raw_frames_read", "params": {
        "path": str(library), "tracks": [track]}}, monkeypatch, tmp_path)[4]["result"]
    assert empty == [{"path": track, "frames": []}]

    preview = call({"id": 5, "method": "raw_frames_preview", "params": {
        "path": str(library), "raw_changes": {track: [operation]}}},
        monkeypatch, tmp_path)[5]["result"]
    assert preview["items"][0]["planned"] == [operation]
    assert preview["items"][0]["error"] is None
    assert (library / track).read_bytes() == original

    applied = call({"id": 6, "method": "apply_edits", "params": {
        "path": str(library), "changes": {}, "raw_changes": {track: [operation]}}},
        monkeypatch, tmp_path)[6]["result"]
    assert applied["changed"] == [track]
    assert applied["raw_changed"] == [track]
    assert (library / track).read_bytes() != original
    after = call({"id": 7, "method": "raw_frames_read", "params": {
        "path": str(library), "tracks": [track]}}, monkeypatch, tmp_path)[7]["result"]
    assert after[0]["frames"][0]["key"] == "RPC CUSTOM"
    assert after[0]["frames"][0]["values"] == ["one", "two"]

    undone = call({"id": 8, "method": "undo"}, monkeypatch, tmp_path)[8]["result"]
    assert undone["restored"] == 1
    assert (library / track).read_bytes() == original
