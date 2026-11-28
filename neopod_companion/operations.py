"""Shared undo-operation identities.

Operation directories are sorted lexicographically to find "the last edit". Older IDs
combined wall-clock seconds with a wrapped nanosecond field, which sorted backwards when
two edits straddled a second boundary and made Undo restore the wrong version. IDs now use
fixed-width epoch nanoseconds, and the sort key also understands the old format so existing
backup folders remain usable.
"""
import calendar
import datetime
import time
import uuid

OLD_PREFIX_LENGTH = 8


def new_operation():
    """Return a lexicographically sortable operation ID for a new backup."""
    return f"{time.strftime('%Y%m%d')}-{time.time_ns():019d}-{uuid.uuid4().hex[:4]}"


def operation_sort_key(name):
    """Sort new and legacy operation IDs by actual time, not raw string order."""
    parts = str(name).split("-")
    if len(parts) >= 3 and len(parts[0]) == OLD_PREFIX_LENGTH and parts[0].isdigit():
        # Current format: YYYYMMDD-<19-digit epoch ns>-<uuid>.
        if len(parts[1]) == 19 and parts[1].isdigit():
            return (0, int(parts[1]), str(name))
        # Legacy format: YYYYMMDD-HHMMSS-<9-digit fraction>-<uuid>.
        if len(parts) >= 4 and len(parts[1]) == 6 and parts[1].isdigit() and parts[2].isdigit():
            try:
                stamp = datetime.datetime.strptime(parts[0] + parts[1], "%Y%m%d%H%M%S")
                seconds = calendar.timegm(stamp.timetuple())
                return (0, seconds * 1_000_000_000 + int(parts[2]), str(name))
            except ValueError:
                pass
    return (1, str(name))
