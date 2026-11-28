import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from neopod_companion import core, editor, rpc

MAKER = Path(__file__).with_name("make_test_library.py")


@pytest.fixture
def card(tmp_path):
    root = tmp_path / "card"
    subprocess.run([sys.executable, str(MAKER), "--output", str(root), "--tracks", "6",
                    "--covers", "--tracks-per-album", "3"], check=True, capture_output=True)
    return root


def test_build_rolls_back_when_a_swap_fails(card, tmp_path, monkeypatch):
    monkeypatch.setenv("NEOPOD_COMPANION_HOME", str(tmp_path / "home"))
    core.build(card, allow_unmounted=True)
    echo = card / ".echo"
    before = {name: (echo / name).read_bytes() for name in ("library.db", "covers.bin", "scan.bin")}

    real_commit = core._commit_card_file

    def fail_on_covers(staged, target):
        if target.name == "covers.bin":
            raise OSError("simulated interrupted write")
        return real_commit(staged, target)

    monkeypatch.setattr(core, "_commit_card_file", fail_on_covers)
    with pytest.raises(core.CompanionError, match="simulated"):
        core.build(card, allow_unmounted=True)

    after = {name: (echo / name).read_bytes() for name in before}
    assert after == before
    assert not list(echo.glob(".neopod-stage-*")), "staged files must be cleaned up"


def test_build_refuses_symlinked_echo(card, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    link = card / ".echo"
    link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(core.CompanionError, match="symlink"):
        core.build(card, allow_unmounted=True)
    assert not list(outside.iterdir()), "nothing may be written through the symlink"


def test_build_refuses_symlinked_output(card, tmp_path):
    echo = card / ".echo"
    echo.mkdir()
    outside = tmp_path / "library.db"
    outside.write_bytes(b"do not touch")
    (echo / "library.db").symlink_to(outside)
    with pytest.raises(core.CompanionError, match="library.db is a symlink"):
        core.build(card, allow_unmounted=True)
    assert outside.read_bytes() == b"do not touch"


def test_preflight_reports_changes_since_last_build(card, tmp_path):
    home = tmp_path / "home"
    cache_dir = home / "cache"
    monkeypatch_home = pytest.MonkeyPatch()
    monkeypatch_home.setenv("NEOPOD_COMPANION_HOME", str(home))
    try:
        core.build(card, allow_unmounted=True, cache_dir=cache_dir)
        track = sorted(card.rglob("*.mp3"))[0]
        relative = track.relative_to(card).as_posix()

        clean = core.preflight(card, allow_folder=True, cache_dir=cache_dir)
        assert clean["tracks"] == 6
        assert clean["estimated_total"] > 0
        assert clean["changes"]["changed"] == []

        editor.apply(card, {relative: {"title": "Renamed"}},
                     backup_root=home / "backups")
        changed = core.preflight(card, allow_folder=True, cache_dir=cache_dir)
        assert changed["changes"]["changed"] == [relative]
        assert changed["changes"]["added"] == []
        assert changed["changes"]["removed"] == []

        track.unlink()
        removed = core.preflight(card, allow_folder=True, cache_dir=cache_dir)
        assert relative in removed["changes"]["removed"]
    finally:
        monkeypatch_home.undo()


def test_operation_details_are_scoped_to_a_card(card, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    shutil.copy2(sorted(card.rglob("*.mp3"))[0], other / "two.mp3")
    source = sorted(card.rglob("*.mp3"))[0].relative_to(card).as_posix()
    editor.apply(card, {source: {"genre": "A"}}, backup_root=tmp_path / "backups")
    editor.apply(other, {"two.mp3": {"genre": "B"}}, backup_root=tmp_path / "backups")
    details = editor.operation_details(tmp_path / "backups")
    assert {item["root"] for item in details} == {str(card), str(other)}
    assert all(item["files"] == 1 for item in details)
    assert len(details) == 2


@pytest.mark.skipif(os.name != "posix", reason="unmount uses udisksctl on POSIX only")
def test_unmount_requires_an_exact_detected_card(monkeypatch):
    monkeypatch.setattr(core, "list_block_devices", lambda: [
        {"path": "/dev/sdb1", "mountpoint": "/media/DAPNEO"},
    ])
    with pytest.raises(core.CompanionError, match="recognised removable drive"):
        core.unmount_card("/dev/sda1")


def test_card_format_and_repair_are_gone():
    assert not hasattr(core, "format_card")
    assert not hasattr(core, "repair_card")
    sent = []
    for method in ("format_card", "repair_card"):
        rpc.handle(json.dumps({"id": 1, "method": method, "params": {}}), sent.append)
        assert sent[-1]["error"]["code"] == "bad"


def test_rpc_rejects_structured_ids_and_unsafe_images(tmp_path):
    sent = []
    rpc.handle(json.dumps({"id": {"attack": 1}, "method": "ping"}), sent.append)
    assert sent[-1]["id"] is None
    assert sent[-1]["error"]["code"] == "bad"

    with pytest.raises(rpc.RpcError, match="data URLs"):
        rpc.image_bytes({"image_b64": "not-a-data-url"})
    with pytest.raises(rpc.RpcError, match="symlink"):
        image = tmp_path / "art.png"
        image.write_bytes(b"x")
        link = tmp_path / "link.png"
        link.symlink_to(image)
        rpc.image_bytes({"image_path": str(link)})
    with pytest.raises(rpc.RpcError, match="image file"):
        text = tmp_path / "notes.txt"
        text.write_bytes(b"x")
        rpc.image_bytes({"image_path": str(text)})
