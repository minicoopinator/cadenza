"""Containment checks for card-relative names coming from the RPC or CLI.

Everything the player reads lives under one card root.  Names arriving over the wire
are untrusted, so an absolute path or a ``..`` escape must never reach a file
operation.  The same rule applies to backup operation names.
"""
import os
from pathlib import Path


class PathEscape(ValueError):
    """A supplied name would leave the card (or backup) root."""


def safe_relative(root, relative, label="path"):
    """Return (absolute Path, normalised relative POSIX string) inside ``root``.

    Symlinks are resolved before the check, so a link pointing off the card is
    rejected too.  The returned relative string is the canonical name to record
    in backup manifests.
    """
    root = Path(root).resolve()
    text = str(relative)
    if not text or "\x00" in text:
        raise PathEscape(f"empty or invalid {label}")
    try:
        candidate = (root / text).resolve()
        normalised = candidate.relative_to(root).as_posix()
    except (OSError, ValueError) as error:
        raise PathEscape(f"{label} {relative!r} is outside the card") from error
    if normalised in ("", "."):
        raise PathEscape(f"{label} must name a file below the card")
    return candidate, normalised


def safe_operation(name, label="operation"):
    """Validate a single backup-operation directory name."""
    text = str(name)
    if (not text or text in (".", "..") or "/" in text or "\\" in text
            or os.path.isabs(text) or "\x00" in text):
        raise PathEscape(f"{label} {name!r} is outside the backup root")
    return text
