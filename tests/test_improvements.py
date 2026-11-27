import errno
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from neopod_companion import core, editor, lyrics


def _png_bytes(width=400, height=200, color=(10, 20, 30)):
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, "PNG")
    return buf.getvalue()


class ImprovementsTests(unittest.TestCase):
    def test_cover_prepare_dap_optimum(self):
        raw = _png_bytes(400, 200)
        out = editor.prepare_cover(raw, max_side=editor.DAP_OPTIMUM_SIDE, square_crop=True)
        img = Image.open(io.BytesIO(out))
        self.assertEqual(img.size, (128, 128))

    def test_cover_details_reports_folder_and_dimensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            album = tmp_path / "Artist" / "Album"
            album.mkdir(parents=True)
            track = album / "01.mp3"
            track.write_bytes(b"")
            (album / "cover.jpg").write_bytes(_png_bytes(300, 300))

            details = editor.cover_details(tmp_path, "Artist/Album/01.mp3")
            self.assertTrue(details["has_cover_jpg"])
            self.assertEqual(details["source"], "folder")
            self.assertEqual(details["folder"]["width"], 300)
            self.assertEqual(details["folder"]["height"], 300)
            self.assertIsNone(details["embedded"])

    def test_read_lyrics_oserror_raises_edit_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            track = tmp_path / "song.mp3"
            track.write_bytes(b"not-real-mp3")
            with patch("mutagen.File", side_effect=OSError(errno.EIO, "Input/output error")):
                with self.assertRaisesRegex(editor.EditError, "can't read song.mp3"):
                    lyrics.read_lyrics(tmp_path, "song.mp3")

    def test_write_playlist_rofs_raises_companion_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with patch("pathlib.Path.mkdir", side_effect=OSError(errno.EROFS, "Read-only file system")):
                with self.assertRaisesRegex(core.CompanionError, "read-only"):
                    core.write_playlist(tmp_path, "Mix", ["a.mp3"], folder="Playlists")

    def test_fetch_lrclib_synced(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            track = tmp_path / "song.mp3"
            track.write_bytes(b"")

            payload = json.dumps({
                "trackName": "Test Song",
                "artistName": "Test Artist",
                "albumName": "Test Album",
                "duration": 180,
                "instrumental": False,
                "syncedLyrics": "[00:01.00] Hello",
                "plainLyrics": "Hello",
            }).encode("utf-8")

            class FakeResp:
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    return False
                def read(self):
                    return payload

            with patch("urllib.request.urlopen", return_value=FakeResp()):
                res = lyrics.fetch_lrclib(
                    tmp_path, "song.mp3",
                    title="Test Song", artist="Test Artist", album="Test Album", duration=180,
                )
            self.assertTrue(res["found"])
            self.assertEqual(res["synced"], "[00:01.00] Hello")
            self.assertEqual(res["plain"], "Hello")


if __name__ == "__main__":
    unittest.main()
