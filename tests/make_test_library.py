#!/usr/bin/env python3
"""Generate a small, deterministic music library for the companion's tests.

Replaces the old dependency on a generator that lived outside this repository.
One short MP3 is encoded with ffmpeg and copied/tagged with mutagen, so a
60-track fixture takes well under a second.
"""
import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

from mutagen.mp3 import EasyMP3
from PIL import Image

GENRES = ("Folk", "Rock", "Jazz", "Electronic")
ARTISTS = ("Alice Ash", "Bea Brook", "Carl Clay", "Dora Dale", "Evan Elm", "Fay Forest")


def _template(directory):
    template = directory / "template.mp3"
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
               "sine=frequency=440:duration=1", "-c:a", "libmp3lame", str(template)]
    try:
        subprocess.run(command, check=True, capture_output=True)
    except FileNotFoundError as error:
        raise SystemExit("ffmpeg is required to generate test audio") from error
    return template


def _cover(directory, seed):
    out = directory / "cover.jpg"
    Image.new("RGB", (320, 320), (40 + seed * 10, 80, 160)).save(out, "JPEG", quality=85)
    return out.read_bytes()


def build(output, tracks, tracks_per_album=10, covers=False):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        template = _template(Path(work))
        albums = max(1, (tracks + tracks_per_album - 1) // tracks_per_album)
        for album_index in range(albums):
            artist = ARTISTS[album_index % len(ARTISTS)]
            album = f"Album {album_index + 1:02d}"
            folder = output / artist / album
            folder.mkdir(parents=True, exist_ok=True)
            if covers:
                (folder / "cover.jpg").write_bytes(_cover(Path(work), album_index))
            first = album_index * tracks_per_album + 1
            for number in range(first, min(first + tracks_per_album, tracks + 1)):
                target = folder / f"{number:03d} - Song {number:03d}.mp3"
                shutil.copy2(template, target)
                audio = EasyMP3(target)
                audio["title"] = f"Song {number:03d}"
                audio["artist"] = artist
                audio["albumartist"] = artist
                audio["album"] = album
                audio["genre"] = GENRES[album_index % len(GENRES)]
                audio["date"] = str(1990 + album_index)
                audio["tracknumber"] = str(number)
                audio["discnumber"] = "1"
                audio.save()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--tracks", type=int, default=30)
    parser.add_argument("--tracks-per-album", type=int, default=10)
    parser.add_argument("--covers", action="store_true")
    args = parser.parse_args(argv)
    build(args.output, args.tracks, args.tracks_per_album, args.covers)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
