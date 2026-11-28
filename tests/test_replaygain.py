import math

import pytest

from cadenza import replaygain, tag_io


def test_parse_db_and_peak():
    assert replaygain.parse_db("+2.45 dB") == pytest.approx(2.45)
    assert replaygain.parse_db("-6 dB") == pytest.approx(-6)
    assert replaygain.parse_db("not a gain") is None
    assert replaygain.parse_peak("0.89124") == pytest.approx(0.89124)
    assert replaygain.parse_peak("") is None


def test_gain_uses_the_selected_mode_and_preamp(monkeypatch, tmp_path):
    track = tmp_path / "song.mp3"
    values = {
        "replaygain_track_gain": ["+3.00 dB"],
        "replaygain_album_gain": ["-1.00 dB"],
    }
    monkeypatch.setattr(tag_io, "read_values", lambda path: values)
    assert replaygain.gain_db(track, "track", preamp=1) == pytest.approx(4)
    assert replaygain.gain_db(track, "album", preamp=0.5) == pytest.approx(-0.5)
    assert replaygain.gain_db(track, "off") == 0


def test_gain_falls_back_when_a_mode_is_missing(monkeypatch, tmp_path):
    track = tmp_path / "song.mp3"
    monkeypatch.setattr(tag_io, "read_values",
                        lambda path: {"replaygain_track_gain": ["+2 dB"]})
    assert replaygain.gain_db(track, "album") == pytest.approx(2)
    monkeypatch.setattr(tag_io, "read_values", lambda path: {})
    assert replaygain.gain_db(track, "track", fallback=-4) == pytest.approx(-4)


def test_clip_reduces_gain_above_the_declared_peak(monkeypatch, tmp_path):
    track = tmp_path / "song.mp3"
    monkeypatch.setattr(tag_io, "read_values", lambda path: {
        "replaygain_track_gain": ["+6 dB"],
        "replaygain_track_peak": ["1.50000"],
    })
    without = replaygain.gain_db(track, "track")
    with_clip = replaygain.gain_db(track, "track", clip=True)
    assert with_clip < without
    assert with_clip == pytest.approx(-20 * math.log10(1.5), abs=0.01)
