"""Playlist artwork kept on this computer and packed into covers.bin at build time.

The firmware has no playlist-art lookup yet, but covers.bin is a generic key ->
128/64 px RGB565 record table. Giving playlists their own key namespace lets art be
carried on the card today without changing EMDB v4 or adding files to .echo.

Artwork never lives on the card as a separate file: only covers.bin is written.
"""
import hashlib
import io
import json
import os
import tempfile
from pathlib import Path

from . import vendor  # noqa: F401  (vendor puts its tools on sys.path)
import cover_export

KEY_PREFIX = b"playlist\x1f"
META_SUFFIX = ".json"
IMAGE_SUFFIX = ".png"


def art_dir():
    return Path(os.environ.get("NEOPOD_COMPANION_HOME",
                               Path.home() / ".neopod-companion")) / "playlist-art"


def playlist_key(name):
    """FNV-1a of a namespaced playlist name; cannot collide with album keys."""
    return cover_export.fnv1a(KEY_PREFIX + str(name).strip().encode("utf-8"))


def _identity(root, name):
    return f"{Path(root).resolve()}\0{str(name).strip().casefold()}"


def _stem(root, name):
    return hashlib.sha256(_identity(root, name).encode("utf-8")).hexdigest()[:24]


def _paths(root, name):
    stem = art_dir() / _stem(root, name)
    return stem.with_suffix(IMAGE_SUFFIX), stem.with_suffix(META_SUFFIX)


def _png(data):
    """Validate and normalise art; a corrupt image must never reach covers.bin."""
    image = cover_export.load_image(data)
    output = io.BytesIO()
    image.convert("RGB").save(output, "PNG")
    return output.getvalue()


def save(root, name, data):
    """Store art locally. Returns the key the firmware should look up."""
    name = str(name).strip()
    if not name:
        raise ValueError("playlist name is empty")
    image_path, meta_path = _paths(root, name)
    art_dir().mkdir(parents=True, exist_ok=True)
    png = _png(data)
    with tempfile.NamedTemporaryFile(dir=art_dir(), suffix=".tmp", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(png)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temporary, image_path)
            meta_path.write_text(json.dumps({
                "root": str(Path(root).resolve()), "name": name,
                "key": f"{playlist_key(name):08x}",
            }, ensure_ascii=False), encoding="utf-8")
        finally:
            temporary.unlink(missing_ok=True)
    return {"name": name, "key": f"{playlist_key(name):08x}", "bytes": len(png)}


def load(root, name):
    image_path, _meta = _paths(root, name)
    try:
        return image_path.read_bytes()
    except OSError:
        return None


def clear(root, name):
    image_path, meta_path = _paths(root, name)
    removed = image_path.exists() or meta_path.exists()
    image_path.unlink(missing_ok=True)
    meta_path.unlink(missing_ok=True)
    return removed


def for_card(root):
    """name -> PNG bytes for every playlist on this card that has stored art."""
    wanted = str(Path(root).resolve())
    found = {}
    directory = art_dir()
    if not directory.is_dir():
        return found
    for meta_path in directory.glob(f"*{META_SUFFIX}"):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("root") != wanted or not meta.get("name"):
                continue
            image_path = meta_path.with_suffix(IMAGE_SUFFIX)
            found[str(meta["name"])] = image_path.read_bytes()
        except (OSError, ValueError, TypeError):
            continue
    return found


def add_to_covers(root, found):
    """Merge stored playlist art into a CoverSet before encoding covers.bin."""
    added = 0
    for name, data in for_card(root).items():
        key = playlist_key(name)
        if key in found.records:
            continue
        try:
            found.records[key] = cover_export.cover_record(cover_export.load_image(data))
        except Exception:
            continue  # never let bad local art break a build
        found.stamps[key] = cover_export.fnv1a(data)
        added += 1
    return added
