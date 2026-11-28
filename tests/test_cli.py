from cadenza import cli


def test_commands_are_registered():
    help_text = cli.parser().format_help()
    for name in ("serve", "root", "scan", "query", "stats", "tags", "cover", "undo",
                 "playlist"):
        assert name in help_text


def test_full_catalog_flow(monkeypatch, tmp_path, library, capsys):
    database = tmp_path / "catalog.sqlite3"
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    assert cli.main(["--database", str(database), "root", "add", str(library)]) == 0
    assert cli.main(["--database", str(database), "root", "list"]) == 0
    assert cli.main(["--database", str(database), "scan"]) == 0
    out = capsys.readouterr().out
    assert "Parsed 12 file(s)" in out
    assert cli.main(["--database", str(database), "stats"]) == 0
    assert "tracks: 12" in capsys.readouterr().out
    assert cli.main(["--database", str(database), "query", "Song 001"]) == 0
    assert "Song 001" in capsys.readouterr().out
    assert cli.main(["--database", str(database), "root", "remove", "1"]) == 0


def test_query_with_no_roots_is_empty(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    assert cli.main(["query"]) == 0
    assert "0 match" in capsys.readouterr().out
