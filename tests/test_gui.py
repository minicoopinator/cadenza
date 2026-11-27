import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# The superseded Qt window needs an optional dependency; require an explicit opt-in
# so a normal test run never silently claims it covered the GUI.
GUI_ENABLED = os.environ.get("NEOPOD_TEST_GUI") == "1"
pytestmark = pytest.mark.skipif(not GUI_ENABLED,
                                reason="set NEOPOD_TEST_GUI=1 to run the legacy Qt GUI test")
if GUI_ENABLED:
    pytest.importorskip("PySide6", reason="install PySide6-Essentials for the GUI test")
    from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
    from PySide6.QtWidgets import QApplication  # noqa: E402
    from neopod_companion import gui  # noqa: E402
else:
    QEventLoop = QTimer = QApplication = gui = None

MAKER = Path(__file__).with_name("make_test_library.py")


def wait(app, window, ms=15000):
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(50)

    def poll():
        if window.progress.maximum() == 1:
            loop.quit()
    timer.timeout.connect(poll)
    QTimer.singleShot(ms, loop.quit)
    timer.start()
    loop.exec()


def test_gui_flow(tmp_path):
    subprocess.run([sys.executable, str(MAKER), "--output", str(tmp_path), "--tracks", "40",
                    "--covers", "--tracks-per-album", "10"], check=True, capture_output=True)
    app = QApplication.instance() or QApplication([])
    window = gui.Window()
    window.card.setText(str(tmp_path))
    window.refresh()
    assert window.chip_fs.value.text().startswith("ext4")
    window.opt_folder.setChecked(True)
    window.start_build()
    wait(app, window)
    assert (tmp_path / ".echo" / "library.db").exists()
    assert "40 tracks" in window.log.toPlainText()
    window.go(1)
    window.load_playlists()
    wait(app, window)
    assert window.library.rowCount() == 40
    window.lib_search.setText("a")
    assert 0 < window.library.rowCount() <= 40
    window.lib_search.setText("")
    window.library.selectRow(5)
    window.library.selectRow(30)
    window.add_selected()
    window.library.selectRow(2)
    window.add_selected()
    assert window.mix.count() == 2
    window.move_mix(0)
    window.name.setText("gui mix")
    gui.QMessageBox.information = lambda *a, **k: None
    window.save_mix()
    assert (tmp_path / "Playlists" / "gui mix.m3u8").exists()
    wait(app, window)
    window.grab().save(str(tmp_path / "gui_playlists.png"))
    window.open_existing(1 + [p.name for p in window.existing].index("gui mix"))
    assert window.mix.count() == 2
    window.go(2)
    window.load_tracks()
    wait(app, window)
    assert window.tracks.rowCount() == 40
    window.tracks.selectRow(0)
    window.tracks.selectRow(1)
    window.fields["genre"].setText("Test Genre")
    window.fields["narrator"].setText("GUI Narrator")
    window.dirty.update({"genre", "narrator"})
    tmp = tmp_path / "newcover.png"
    from PIL import Image
    Image.new("RGB", (500, 400), (200, 60, 90)).save(tmp)
    window.cover_chosen(str(tmp))
    gui.QMessageBox.question = lambda *a, **k: gui.QMessageBox.Yes
    import os
    os.environ["NEOPOD_COMPANION_HOME"] = str(tmp_path / "np")
    window.opt_folder.setChecked(True)
    window.apply_edits()
    wait(app, window)
    assert any(t["genre"] == "Test Genre" and t["narrator"] == "GUI Narrator"
               for _, t in window.rows)
    window.tracks.selectRow(0)
    from PySide6.QtTest import QTest
    QTest.qWait(300)
    window.grab().save(str(tmp_path / "gui_editor.png"))
    window.undo_last()
    wait(app, window)
    assert not any(t["genre"] == "Test Genre" or t["narrator"] == "GUI Narrator"
                   for _, t in window.rows)
    window.close()
