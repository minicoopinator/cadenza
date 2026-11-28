import hashlib
from pathlib import Path

import pytest

from cadenza import catalog, editor, rename, rpc


def first_track(library):
    return sorted(path.relative_to(library).as_posix()
                  for path in library.rglob("*.mp3"))[0]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_rename_preview_is_read_only_and_validates_template(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    relative = first_track(library)
    before = digest(library / relative)
    template = "{artist}/{album}/{tracknumber:02d} - {title}"
    plan = rename.preview(library, [relative], template)
    assert plan["total"] == 1
    assert plan["items"][0]["planned"] == f"Alice Ash/Album 01/01 - Song 001.mp3"
    assert plan["items"][0]["error"] is None
    assert digest(library / relative) == before

    bad = rename.preview(library, [relative], "{artist}/../{title}")
    assert bad["items"][0]["planned"] is None
    assert bad["items"][0]["error"]
    assert rename.preview(library, [relative], "{missing}/{title}")["items"][0]["error"]
    assert digest(library / relative) == before


def test_rename_apply_and_undo_preserve_bytes_and_taste(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    store = catalog.Catalog()
    store.add_root(library, "Test library")
    store.scan()
    relative = first_track(library)
    original = library / relative
    before = digest(original)
    row = store.query({"page_size": 100})["items"]
    file_id = [item for item in row if item["relative"] == relative][0]["file_id"]
    with store.connection() as db:
        db.execute("UPDATE tracks SET favorite=1, play_count=7, liked=1 WHERE file_id=?", (file_id,))
        db.commit()

    destination = "Renamed/Artist/Title.mp3"
    result = rename.apply(library, {relative: destination})
    assert result.moved == [{"from": relative, "to": destination}]
    assert not original.exists()
    assert (library / destination).is_file()
    assert digest(library / destination) == before
    store.rename_paths([(str(original), str(library / destination))])
    moved = [item for item in store.query({"page_size": 100})["items"]
             if item["path"] == str(library / destination)]
    assert len(moved) == 1
    assert moved[0]["file_id"] == file_id
    assert moved[0]["favorite"] == 1 and moved[0]["play_count"] == 7
    assert renamed_paths_are_recorded(tmp_path)

    assert editor.undo() == 1
    assert original.exists() and not (library / destination).exists()
    assert digest(original) == before
    store.rename_paths([(str(library / destination), str(original))])
    restored = [item for item in store.query({"page_size": 100})["items"]
                if item["path"] == str(original)]
    assert len(restored) == 1
    assert restored[0]["file_id"] == file_id
    assert restored[0]["favorite"] == 1 and restored[0]["play_count"] == 7
    with store.connection() as db:
        stale = db.execute("SELECT COUNT(*) AS total FROM files WHERE path LIKE '%Renamed%'"
                           ).fetchone()["total"]
        assert stale == 0


def renamed_paths_are_recorded(tmp_path):
    operation = editor.list_operations(tmp_path / "data" / "backups")[-1]
    manifest = (tmp_path / "data" / "backups" / operation / "manifest.json").read_text()
    return '"moves"' in manifest and '"created_dirs"' in manifest


def test_rename_rejects_collision_and_escape(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    relative = first_track(library)
    before = digest(library / relative)
    with pytest.raises(rename.RenameError, match="already has the target name"):
        rename.apply(library, {relative: relative})
    with pytest.raises(rename.RenameError, match="outside the library"):
        rename.apply(library, {relative: "../outside.mp3"})
    assert digest(library / relative) == before
    assert not (library.parent / "outside.mp3").exists()


def test_parse_from_filename_preview_and_apply(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    relative = first_track(library)
    # Give the tag a different title so the filename has something to restore.
    editor.apply(library, {relative: {"title": "Old title"}})
    assert editor.read_tags(library, relative)["title"] == "Old title"

    plan = rename.parse_names(library, [relative])
    assert plan["items"][0]["error"] is None
    assert plan["items"][0]["planned"]["title"] == ["Song 001"]

    result = editor.apply(library, {relative: plan["items"][0]["planned"]})
    assert result.changed == [relative]
    assert editor.read_tags(library, relative)["title"] == "Song 001"
    assert editor.undo() == 1
    assert editor.read_tags(library, relative)["title"] == "Old title"


def test_rename_and_parse_rpcs_are_read_only_until_applied(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    call = lambda request: call_rpc(request, monkeypatch, tmp_path)
    call({"id": 1, "method": "catalog_root_add", "params": {"path": str(library)}})
    call({"id": 2, "method": "catalog_scan"})
    page = call({"id": 3, "method": "catalog_query", "params": {"page_size": 1}})
    relative = page[3]["result"]["items"][0]["relative"]
    original = library / relative
    before = digest(original)

    preview = call({"id": 4, "method": "rename_preview", "params": {
        "path": str(library), "tracks": [relative],
        "template": rename.DEFAULT_TEMPLATE}})
    planned = preview[4]["result"]["items"][0]["planned"]
    assert planned.endswith(".mp3") and digest(original) == before

    applied = call({"id": 5, "method": "rename_apply", "params": {
        "path": str(library), "moves": {relative: planned}}})
    assert applied[5]["result"]["moved"][0]["to"] == planned
    assert not original.exists()
    found = call({"id": 6, "method": "catalog_query", "params": {"page_size": 100}})
    assert any(item["path"] == str(library / planned)
               for item in found[6]["result"]["items"])

    parsed = call({"id": 7, "method": "filename_parse", "params": {
        "path": str(library), "tracks": [planned]}})
    assert parsed[7]["result"]["items"][0]["error"] == "filename already matches these tags"

    undone = call({"id": 8, "method": "undo"})
    assert undone[8]["result"]["restored"] == 1
    assert original.exists() and digest(original) == before


def call_rpc(request, monkeypatch, tmp_path):
    import io
    import json
    stdin = io.StringIO(json.dumps(request) + "\n")
    stdout = io.StringIO()
    rpc.serve(stdin, stdout)
    replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
    return {reply.get("id"): reply for reply in replies}
