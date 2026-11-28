"""Cover-art helpers shared by the catalog, tag editor and UI previews."""
from __future__ import annotations

import io
import posixpath
from dataclasses import dataclass
from pathlib import Path

from mutagen import File, MutagenError

FRONT_COVER = 3
FOLDER_IMAGE_STEMS = ("cover", "folder", "front", "albumart")
FOLDER_IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")


@dataclass(frozen=True)
class Art:
    data: bytes
    file: Path
    relative: str
    picture_length: int = None


def square_crop(image):
    width, height = image.size
    side = min(width, height)
    left, top = (width - side) // 2, (height - side) // 2
    return image.crop((left, top, left + side, top + side))


def cover_pixels(image, size):
    """RGB565 pixels with Floyd-Steinberg dithering, used for compact previews."""
    from PIL import Image

    resized = square_crop(image.convert("RGB")).resize((size, size), Image.Resampling.LANCZOS)
    width, height = resized.size
    data = list(resized.getdata())
    grid = [[list(data[y * width + x]) for x in range(width)] for y in range(height)]
    out = []
    for y in range(height):
        row = grid[y]
        for x in range(width):
            r, g, b = (min(255, max(0, float(v))) for v in row[x])
            r5 = int(round(r * 31 / 255))
            g6 = int(round(g * 63 / 255))
            b5 = int(round(b * 31 / 255))
            r5, g6, b5 = min(31, r5), min(63, g6), min(31, b5)
            out.append((r5 << 11) | (g6 << 5) | b5)
            qr, qg, qb = r5 * 255 / 31, g6 * 255 / 63, b5 * 255 / 31
            er, eg, eb = r - qr, g - qg, b - qb
            if x + 1 < width:
                row[x + 1][0] += er * 7 / 16
                row[x + 1][1] += eg * 7 / 16
                row[x + 1][2] += eb * 7 / 16
            if y + 1 < height:
                below = grid[y + 1]
                if x > 0:
                    below[x - 1][0] += er * 3 / 16
                    below[x - 1][1] += eg * 3 / 16
                    below[x - 1][2] += eb * 3 / 16
                below[x][0] += er * 5 / 16
                below[x][1] += eg * 5 / 16
                below[x][2] += eb * 5 / 16
                if x + 1 < width:
                    below[x + 1][0] += er / 16
                    below[x + 1][1] += eg / 16
                    below[x + 1][2] += eb / 16
    return out


def mp4_pictures(tags):
    try:
        from mutagen.mp4 import MP4Cover
    except ImportError:
        return []
    return [(FRONT_COVER, bytes(cover)) for cover in tags.get("covr", [])
            if isinstance(cover, MP4Cover)]


def ape_pictures(tags):
    from mutagen.apev2 import BINARY

    pictures = []
    for key, value in tags.items():
        if key.lower().startswith("cover art (") and getattr(value, "kind", None) == BINARY:
            separator = value.value.find(b"\x00")
            if separator >= 0:
                pictures.append((FRONT_COVER, value.value[separator + 1:]))
    return pictures


def asf_pictures(tags):
    pictures = []
    for attribute in tags.get("WM/Picture", []):
        data = getattr(attribute, "value", None)
        if not isinstance(data, bytes) or len(data) < 5:
            continue
        kind = data[0]
        length = int.from_bytes(data[1:5], "little")
        cursor = 5
        for _ in range(2):  # mime type and description, both UTF-16LE with terminator
            while cursor + 2 <= len(data):
                unit = data[cursor:cursor + 2]
                cursor += 2
                if unit == b"\x00\x00":
                    break
        if cursor + length <= len(data):
            pictures.append((kind, data[cursor:cursor + length]))
    return pictures


def tag_pictures(tags):
    from mutagen.apev2 import APEv2
    from mutagen.asf import ASFTags
    from mutagen.mp4 import MP4Tags

    if isinstance(tags, MP4Tags):
        return mp4_pictures(tags)
    if isinstance(tags, APEv2):
        return ape_pictures(tags)
    if isinstance(tags, ASFTags):
        return asf_pictures(tags)
    if hasattr(tags, "getall"):
        return [(getattr(frame, "type", 0), frame.data) for frame in tags.getall("APIC")]
    return []


def embedded_pictures(path):
    try:
        audio = File(path)
    except (MutagenError, OSError, ValueError):
        return []
    if audio is None:
        return []
    pictures = [(getattr(picture, "type", 0), picture.data)
                for picture in getattr(audio, "pictures", [])]
    tags = getattr(audio, "tags", None)
    if tags is not None:
        try:
            pictures += tag_pictures(tags)
        except Exception:
            pass
    return pictures


def chosen_picture(pictures):
    for kind, data in pictures:
        if kind == FRONT_COVER:
            return data
    return pictures[0][1] if pictures else None


def folder_image(folder):
    try:
        candidates = sorted((p for p in Path(folder).iterdir() if p.is_file()),
                            key=lambda p: p.name.encode("utf-8", "surrogateescape"))
    except OSError:
        return None
    for stem in FOLDER_IMAGE_STEMS:
        for path in candidates:
            if path.stem.lower() == stem and path.suffix.lower() in FOLDER_IMAGE_SUFFIXES:
                return path
    return None


def locate_art(root, relative_paths):
    """Bytes of the first embedded or folder image for a set of tracks."""
    if not relative_paths:
        return None
    root = Path(root)
    first = relative_paths[0]
    picture = chosen_picture(embedded_pictures(root / first))
    if picture is not None:
        return Art(picture, root / first, first, len(picture))
    for relative in relative_paths:
        folder = posixpath.dirname(relative)
        image = folder_image(root / folder)
        if image is not None:
            try:
                return Art(image.read_bytes(), image, posixpath.join(folder, image.name))
            except OSError:
                continue
    return None


def has_cover(path, audio=None):
    """True when embedded art or a recognised folder image exists.

    ``audio`` may be an already-open Mutagen file so a scan does not reopen it.
    """
    if audio is not None:
        pictures = [(getattr(picture, "type", 0), picture.data)
                    for picture in getattr(audio, "pictures", []) or []]
        tags = getattr(audio, "tags", None)
        if tags is not None:
            try:
                pictures += tag_pictures(tags)
            except Exception:
                pass
        if chosen_picture(pictures) is not None:
            return True
    elif chosen_picture(embedded_pictures(path)) is not None:
        return True
    return folder_image(Path(path).parent) is not None


def image_info(data):
    from PIL import Image, UnidentifiedImageError

    try:
        image = Image.open(io.BytesIO(data))
        return {"width": image.width, "height": image.height, "bytes": len(data)}
    except (UnidentifiedImageError, OSError):
        return {"width": None, "height": None, "bytes": len(data)}
