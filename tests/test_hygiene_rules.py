import io
import json

import pytest

from cadenza import catalog, editor, hygiene, rpc, tag_io


def _rule(**overrides):
    rule = {
        "id": "urls", "name": "Drop URLs", "field": "comment",
        "pattern": r"https?://\S+", "flags": "i", "action": "replace",
        "replacement": "",
    }
    rule.update(overrides)
    return rule


def _scan_row(library, rules=None, **kwargs):
    result = hygiene.scan(library, rules, fields=["comment"], **kwargs)
    assert result["items"]
    row = result["items"][0]
    return {key: row[key] for key in ("path", "field", "index", "value", "planned", "delete")}


def test_validate_rule_rejects_unsafe_or_invalid_rules():
    assert hygiene.validate_rule(_rule())["enabled"] is True
    for bad in (
        _rule(pattern="[unclosed"),
        _rule(field="not_a_field"),
        _rule(field="year"),  # derived, not writable
        _rule(flags="x"),
        _rule(action="drop"),
        _rule(id="../escape"),
        _rule(pattern="(", replacement=""),
        _rule(name=""),
    ):
        with pytest.raises(hygiene.HygieneError):
            hygiene.validate_rule(bad)
    assert hygiene.validate_rule(_rule(action="delete"))["replacement"] == ""


def test_garbage_score_is_deterministic_and_bounded():
    clean = hygiene.garbage_score("Alice Ash")
    junk = hygiene.garbage_score("visit http://bad.example download now!!!!")
    assert clean == hygiene.garbage_score("Alice Ash")
    assert junk > clean
    assert 0 <= clean <= 100 and 0 <= junk <= 100
    assert hygiene.garbage_score("") >= 25


def test_scan_is_read_only_and_reports_planned_changes(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    path = "Alice Ash/Album 01/001 - Song 001.mp3"
    editor.apply(library, {path: {"comment": ["visit https://bad.example now"]}})
    before = (library / path).read_bytes()
    result = hygiene.scan(library, [_rule()], fields=["comment"])
    assert result["total"] == 1
    row = result["items"][0]
    assert row["planned"] == "visit now"
    assert row["rules"] == ["urls"]
    assert row["score"] > 0
    assert (library / path).read_bytes() == before


def test_preview_rejects_stale_or_unscanned_values(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    path = "Alice Ash/Album 01/001 - Song 001.mp3"
    editor.apply(library, {path: {"comment": ["visit https://bad.example now"]}})
    item = _scan_row(library, [_rule()])
    assert hygiene.preview(library, [item])["items"][0]["error"] is None
    stale = {**item, "value": "something else"}
    assert "changed since the scan" in hygiene.preview(library, [stale])["items"][0]["error"]
    escaped = {**item, "path": "../outside.mp3"}
    assert hygiene.preview(library, [escaped])["items"][0]["error"]


def test_apply_is_backed_up_verified_and_undoable(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    path = "Alice Ash/Album 01/001 - Song 001.mp3"
    editor.apply(library, {path: {"comment": ["visit https://bad.example now"]}})
    before = (library / path).read_bytes()
    item = _scan_row(library, [_rule()])
    result = hygiene.apply(library, [item])
    assert result["changed"] == [path]
    assert tag_io.read_values(library / path)["comment"] == ["visit now"]
    assert (library / path).read_bytes() != before
    assert editor.undo(result["operation"]) == 1
    assert (library / path).read_bytes() == before


def test_delete_rule_removes_a_value(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    path = "Alice Ash/Album 01/001 - Song 001.mp3"
    editor.apply(library, {path: {"comment": ["download https://bad.example here"]}})
    rule = _rule(id="spam", pattern=r"(?i).*download.*", action="delete")
    item = _scan_row(library, [rule])
    assert item["delete"] is True
    result = hygiene.apply(library, [item])
    assert result["changed"] == [path]
    assert "comment" not in tag_io.read_values(library / path)


def test_multi_value_edits_are_combined(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    path = "Alice Ash/Album 01/001 - Song 001.mp3"
    editor.apply(library, {path: {"comment": [
        "visit https://one.example", "visit https://two.example"]}})
    rows = [item for item in hygiene.scan(library, [_rule()], fields=["comment"])["items"]]
    assert len(rows) == 2
    items = [{key: row[key] for key in ("path", "field", "index", "value", "planned", "delete")}
             for row in rows]
    result = hygiene.apply(library, items)
    assert result["changed"] == [path]
    values = tag_io.read_values(library / path)["comment"]
    assert values == ["visit"]  # both indices rewritten and deduplicated by the tag writer


def test_apply_rejects_escape_and_stale_scan(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    item = {"path": "../outside.mp3", "field": "comment", "index": 0,
            "value": "x", "planned": "y", "delete": False}
    with pytest.raises(hygiene.HygieneError):
        hygiene.apply(library, [item])
    with pytest.raises(hygiene.HygieneError):
        hygiene.apply(library, [{"path": "Alice Ash/Album 01/001 - Song 001.mp3",
                                 "field": "comment", "index": 0, "value": "x",
                                 "planned": "y", "delete": False}])


def test_catalog_rule_crud_persists(monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    store = catalog.Catalog()
    rule = hygiene.validate_rule(_rule())
    store.save_hygiene_rule(rule)
    assert store.hygiene_rules() == [rule]
    changed = hygiene.validate_rule(_rule(name="Updated"))
    store.save_hygiene_rule(changed)
    assert [item["name"] for item in store.hygiene_rules()] == ["Updated"]
    assert store.delete_hygiene_rule(rule["id"]) is True
    assert store.hygiene_rules() == []


def test_rpc_rules_scan_preview_apply_and_undo(monkeypatch, tmp_path, library):
    def call(request):
        stdin = io.StringIO(json.dumps(request) + "\n")
        stdout = io.StringIO()
        rpc.serve(stdin, stdout)
        replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
        return {reply.get("id"): reply for reply in replies}[request["id"]]

    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    path = "Alice Ash/Album 01/001 - Song 001.mp3"
    editor.apply(library, {path: {"comment": ["visit https://bad.example now"]}})
    root = str(library)
    saved = call({"id": 1, "method": "hygiene_rule_save", "params": {"rule": _rule()}})
    assert saved["result"]["id"] == "urls"
    listed = call({"id": 2, "method": "hygiene_rules_list"})
    assert len(listed["result"]["items"]) == 1
    scanned = call({"id": 3, "method": "hygiene_rules_scan",
                    "params": {"path": root, "fields": ["comment"]}})
    assert scanned["result"]["total"] == 1
    row = scanned["result"]["items"][0]
    item = {key: row[key] for key in ("path", "field", "index", "value", "planned", "delete")}
    checked = call({"id": 4, "method": "hygiene_preview",
                    "params": {"path": root, "items": [item]}})
    assert checked["result"]["items"][0]["error"] is None
    applied = call({"id": 5, "method": "hygiene_apply",
                    "params": {"path": root, "items": [item]}})
    assert applied["result"]["changed"] == [path]
    undone = call({"id": 6, "method": "undo",
                   "params": {"operation": applied["result"]["operation"]}})
    assert undone["result"]["restored"] == 1
    deleted = call({"id": 7, "method": "hygiene_rule_delete", "params": {"id": "urls"}})
    assert deleted["result"]["deleted"] is True
