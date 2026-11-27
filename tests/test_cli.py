import subprocess
import sys
from pathlib import Path

import pytest

from neopod_companion import editor
from neopod_companion.cli import main

MAKER = Path(__file__).with_name("make_test_library.py")


@pytest.fixture(scope="module")
def card(tmp_path_factory):
    root = tmp_path_factory.mktemp("clicard")
    subprocess.run([sys.executable, str(MAKER), "--output", str(root), "--tracks", "30",
                    "--covers", "--tracks-per-album", "10"], check=True, capture_output=True)
    return str(root)


def test_every_command_is_registered(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    for name in ("inspect", "sync", "check", "tags", "cover", "undo", "gui", "playlist"):
        assert name in out


def test_tags_set_accepts_voice_flags(card, tmp_path, monkeypatch):
    monkeypatch.setenv("NEOPOD_COMPANION_HOME", str(tmp_path / "home"))
    relative = editor.scan_tracks(card)[0][0]
    assert main(["tags", "set", card, relative, "--narrator", "CLI Narrator",
                 "--series", "CLI Series", "--series-part", "2", "--volume", "5"]) == 0
    tags = dict(editor.scan_tracks(card))[relative]
    assert (tags["narrator"], tags["series"], tags["series_part"], tags["volume"]) == (
        "CLI Narrator", "CLI Series", "2", "5")


def test_full_cli_flow(card, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NEOPOD_COMPANION_HOME", str(tmp_path / "home"))
    assert main(["inspect", card]) == 0
    assert main(["sync", card, "--allow-folder"]) == 0
    assert "Cache:" in capsys.readouterr().out
    assert main(["tags", "show", card, "--filter", "zzzz-no-match"]) == 0
    assert main(["tags", "set", card, "--genre", "Jazz", "--where-artist", "nobody"]) == 2
    assert main(["playlist", "new", card, "Mix", "--genre", "Folk"]) in (0, 2)
    assert main(["playlist", "validate", card]) in (0, 1)
    assert main(["undo"]) == 2  # nothing to undo yet


def test_dry_run_does_not_create_echo(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NEOPOD_COMPANION_HOME", str(tmp_path / "home"))
    dry_card = tmp_path / "dry-card"
    subprocess.run([sys.executable, str(MAKER), "--output", str(dry_card), "--tracks", "4"],
                   check=True, capture_output=True)
    assert main(["sync", str(dry_card), "--allow-folder", "--dry-run"]) == 0
    assert "Nothing was written (--dry-run)." in capsys.readouterr().out
    assert not (dry_card / ".echo").exists()
