"""Read ReplayGain tags for local playback.

The catalog never edits audio files from here. This module only reads the
standard REPLAYGAIN_* values and converts them into a gain in dB that the
HTML/WebAudio provider can apply. mpv applies the same tags itself.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from . import tag_io

_DB = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*dB", re.I)


def parse_db(value):
    """Return a gain in dB from ``+3.21 dB`` style tag text, or ``None``."""
    match = _DB.search(str(value or ""))
    return float(match.group(1)) if match else None


def parse_peak(value):
    """Return a linear peak from ``0.89124`` style tag text, or ``None``."""
    try:
        peak = float(str(value or "").strip())
    except (TypeError, ValueError):
        return None
    return peak if 0 < peak <= 10 else None


def gain_db(path, mode="track", preamp=0.0, fallback=0.0, clip=False):
    """Return the playback gain in dB for one file.

    ``track`` and ``album`` use their matching tag. If that tag is missing,
    the other gain is tried before the caller's fallback, so partially tagged
    albums still play at a sensible level. ``clip`` reduces the gain when the
    declared peak would exceed full scale after preamp.
    """
    if mode not in ("track", "album"):
        return 0.0
    values = tag_io.read_values(Path(path))
    wanted = f"replaygain_{mode}_gain"
    other = f"replaygain_{'album' if mode == 'track' else 'track'}_gain"
    base = None
    for field in (wanted, other):
        for text in values.get(field, []):
            parsed = parse_db(text)
            if parsed is not None:
                base = parsed
                break
        if base is not None:
            break
    if base is None:
        base = float(fallback)
    result = base + float(preamp)
    if clip:
        peak_field = f"replaygain_{mode}_peak"
        peak = None
        for text in values.get(peak_field, []):
            parsed = parse_peak(text)
            if parsed is not None:
                peak = parsed
                break
        if peak:
            ceiling = -20 * math.log10(peak)
            result = min(result, ceiling)
    return round(result, 3)
