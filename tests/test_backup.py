import io
import json
import zipfile

import pytest

from cadenza import backup, catalog, cli, rpc


def fresh(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    store = catalog.Catalog()
    store.add_root(library, "Test library")
    store.scan()
    return store


def rows(store):
    return store.query({"page_size": 100})["items"]


def seed_extras(store, home):
    image_dir = home / "metadata" / "images"
    image_dir.mkdir(parents=True, exist_ok=True)
    image = image_dir / "thumb.jpg"
    image.write_bytes(b"jpeg-bytes-for-a-test")
    with store.connection() as db:
        db.execute(
            "INSERT INTO hygiene_rules(id,name,enabled,config_json,updated_ns) VALUES(?,?,?,?,?)",
            ("rule-1", "Strip garbage", 1, json.dumps({"pattern": "junk", "action": "delete"}), 1))
        db.execute(
            "INSERT INTO metadata_providers(name,enabled,config_json,updated_ns) VALUES(?,?,?,?)",
            ("lastfm", 1, json.dumps({"key": "{env:LASTFM_API_KEY}"}), 1))
        db.execute(
            "INSERT INTO metadata_sources(id,name,url,license,attribution,terms) "
            "VALUES(1,'source','https://example.test','cc','test','')")
        db.execute(
            "INSERT INTO metadata_images(entity_type,entity_key,source_id,url,path,license,"
            "attribution,fetched_ns) VALUES('album','A|B',1,'https://example.test/thumb',?,'cc','test',1)",
            (str(image),))
        db.commit()
    return image


def test_export_import_round_trip(monkeypatch, tmp_path, library):
    store = fresh(monkeypatch, tmp_path, library)
    before = rows(store)
    seed_extras(store, tmp_path / "data")

    target = tmp_path / "backup.zip"
    summary = backup.export(target)
    assert summary["tables"]["tracks"] == 12
    assert summary["tables"]["roots"] == 1
    assert summary["images"] == 1
    assert summary["redacted_servers"] == 0

    with store.connection() as db:
        db.execute("UPDATE tracks SET title='Changed everywhere'")
        db.execute("DELETE FROM hygiene_rules")
        db.execute("UPDATE metadata_providers SET enabled=0")
        db.commit()
    assert rows(catalog.Catalog())[0]["title"] == "Changed everywhere"

    result = backup.import_archive(target)
    assert result["tables"]["tracks"] == 12
    assert result["images"] == 1
    assert result["skipped"] == {"mcp_servers": 0, "metadata_providers": 0}
    assert [row["title"] for row in rows(catalog.Catalog())] == [row["title"] for row in before]
    with catalog.Catalog().connection() as db:
        assert db.execute("SELECT name FROM hygiene_rules").fetchone()["name"] == "Strip garbage"
    assert catalog.Catalog().metadata_provider_rows()[0]["enabled"] == 1
    assert (tmp_path / "data" / "metadata" / "images" / "thumb.jpg").read_bytes() == b"jpeg-bytes-for-a-test"


def test_export_without_images_keeps_provenance_but_no_blobs(monkeypatch, tmp_path, library):
    store = fresh(monkeypatch, tmp_path, library)
    seed_extras(store, tmp_path / "data")
    target = tmp_path / "no-images.zip"
    summary = backup.export(target, include_images=False)
    assert summary["images"] == 0
    assert summary["tables"]["metadata_images"] == 1
    assert not [name for name in zipfile.ZipFile(target).namelist() if name.startswith("images/")]
    manifest = json.loads(zipfile.ZipFile(target).read("manifest.json"))
    row = manifest["tables"]["metadata_images"]["rows"][0]
    assert row["url"] == "https://example.test/thumb" and row["path"] == ""


def test_export_masks_secrets_and_skips_unsafe_configs(monkeypatch, tmp_path, library):
    store = fresh(monkeypatch, tmp_path, library)
    with store.connection() as db:
        db.execute(
            "INSERT INTO mcp_servers(name,config_json,enabled) VALUES('good',?,1)",
            (json.dumps({"transport": "stdio", "command": ["x"],
                         "env": {"API_KEY": "{env:KEY}"}}),))
        db.execute(
            "INSERT INTO mcp_servers(name,config_json,enabled) VALUES('bad',?,1)",
            (json.dumps({"transport": "stdio", "command": ["x"],
                         "env": {"API_KEY": "literal-mcp-secret-123"}}),))
        db.execute(
            "INSERT INTO mcp_audit(created_ns,host,tool,args_json,result_summary) "
            "VALUES(1,'host','tool',?,'ok')",
            (json.dumps({"authorization": "Bearer literal-audit-secret"}),))
        db.execute(
            "INSERT INTO metadata_providers(name,enabled,config_json,updated_ns) VALUES('discogs',1,?,1)",
            (json.dumps({"key": "literal-provider-secret"}),))
        db.commit()

    target = tmp_path / "secure.zip"
    summary = backup.export(target)
    assert summary["redacted_servers"] == 1
    assert summary["redacted_providers"] == 1
    payload = zipfile.ZipFile(target).read("manifest.json").decode("utf-8")
    assert "{env:KEY}" in payload  # placeholders survive
    for secret in ("literal-mcp-secret-123", "literal-audit-secret", "literal-provider-secret"):
        assert secret not in payload

    result = backup.import_archive(target)
    assert result["skipped"] == {"mcp_servers": 1, "metadata_providers": 1}
    assert [row["name"] for row in catalog.Catalog().mcp_servers_list()] == ["good"]
    assert catalog.Catalog().metadata_provider_rows() == []


def test_import_can_remap_library_roots(monkeypatch, tmp_path, library):
    store = fresh(monkeypatch, tmp_path, library)
    target = tmp_path / "remap.zip"
    backup.export(target)
    moved = tmp_path / "moved-library"
    moved.mkdir()

    result = backup.import_archive(target, root_map={str(library): str(moved)})
    assert result["root_changes"] == {str(library): str(moved)}
    assert catalog.Catalog().list_roots()[0]["path"] == str(moved)
    with catalog.Catalog().connection() as db:
        stored = db.execute("SELECT path FROM files LIMIT 1").fetchone()["path"]
    assert stored.startswith(str(moved))
    assert str(library) not in stored


def test_unsafe_archives_are_rejected_without_changing_the_catalog(monkeypatch, tmp_path, library):
    store = fresh(monkeypatch, tmp_path, library)
    good = tmp_path / "good.zip"
    backup.export(good)
    manifest = json.loads(zipfile.ZipFile(good).read("manifest.json"))

    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("../escaped.txt", "not allowed")
    with pytest.raises(backup.BackupError, match="unsafe archive member"):
        backup.info(evil)
    with pytest.raises(backup.BackupError, match="unsafe archive member"):
        backup.import_archive(evil)

    for label, mutate in (
        ("unsupported backup version", lambda spec: spec.update(version=99)),
        ("backup contains unknown tables", lambda spec: spec["tables"].update(secrets={"rows": []})),
    ):
        spec = json.loads(json.dumps(manifest))
        mutate(spec)
        bad = tmp_path / f"{label.split()[0]}.zip"
        with zipfile.ZipFile(bad, "w") as archive:
            archive.writestr("manifest.json", json.dumps(spec))
        with pytest.raises(backup.BackupError, match=label):
            backup.import_archive(bad)

    assert [row["title"] for row in rows(catalog.Catalog())] == [row["title"] for row in rows(store)]


def test_image_checksum_mismatch_is_rejected(monkeypatch, tmp_path, library):
    store = fresh(monkeypatch, tmp_path, library)
    image = seed_extras(store, tmp_path / "data")
    target = tmp_path / "images.zip"
    backup.export(target)
    image.unlink()
    backup.import_archive(target)
    assert image.read_bytes() == b"jpeg-bytes-for-a-test"

    manifest = json.loads(zipfile.ZipFile(target).read("manifest.json"))
    manifest["images"][0]["sha256"] = "0" * 64
    bad = tmp_path / "tampered.zip"
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        for item in manifest["images"]:
            archive.writestr(item["entry"], b"different bytes")
    with pytest.raises(backup.BackupError, match="checksum mismatch"):
        backup.import_archive(bad)


def test_rpc_export_preview_import_and_download(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    store = catalog.Catalog()
    store.add_root(library, "Test library")
    store.scan()

    def call(request):
        stdin = io.StringIO(json.dumps(request) + "\n")
        stdout = io.StringIO()
        rpc.serve(stdin, stdout)
        replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
        return {reply.get("id"): reply for reply in replies}[request["id"]]

    target = str(tmp_path / "rpc.zip")
    answer = call({"id": 1, "method": "backup_export", "params": {"path": target}})
    assert answer["ok"] and answer["result"]["tables"]["tracks"] == 12
    preview = call({"id": 2, "method": "backup_info", "params": {"path": target}})
    assert preview["ok"] and preview["result"]["version"] == backup.VERSION

    with store.connection() as db:
        db.execute("UPDATE tracks SET title='RPC changed'")
        db.commit()

    imported = call({"id": 3, "method": "backup_import", "params": {"path": target}})
    assert imported["ok"] and imported["result"]["tables"]["tracks"] == 12
    assert rows(catalog.Catalog())[0]["title"] != "RPC changed"

    chunk = call({"id": 4, "method": "backup_download", "params": {"path": target, "offset": 0}})
    assert chunk["ok"] and chunk["result"]["size"] > 0 and chunk["result"]["data"]

    missing = call({"id": 5, "method": "backup_info", "params": {"path": str(tmp_path / "nope.zip")}})
    assert not missing["ok"] and missing["error"]["code"] == "missing"


def test_cli_round_trip(monkeypatch, tmp_path, library, capsys):
    store = fresh(monkeypatch, tmp_path, library)
    target = tmp_path / "cli.zip"
    assert cli.main(["backup", "export", "--path", str(target)]) == 0
    assert "Wrote" in capsys.readouterr().out
    assert cli.main(["backup", "info", str(target)]) == 0
    assert "tracks=12" in capsys.readouterr().out

    with store.connection() as db:
        db.execute("UPDATE tracks SET title='CLI changed'")
        db.commit()
    assert cli.main(["backup", "restore", str(target)]) == 0
    capsys.readouterr()
    assert rows(catalog.Catalog())[0]["title"] != "CLI changed"
