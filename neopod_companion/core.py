"""Programmatic API over NeoPod's card tools. No printing: everything returns data or
reports progress through a callback, so a CLI and a GUI can share it."""
import contextlib
import dataclasses
import errno
import hashlib
import io
import json
import os
import shutil
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import cache, chapters, playlist_art, vendor  # noqa: F401  (vendor puts its tools on sys.path)
from .cache import BuildCache
from .paths import PathEscape, safe_relative
import cover_export
import echo_sync
import library_index

ECHO = echo_sync.ECHO_FOLDER


class CompanionError(Exception):
    pass


@dataclass
class CardInfo:
    root: Path
    file_system: str
    supported: bool
    caveat: str
    has_echo: bool
    free_bytes: int
    files: dict = field(default_factory=dict)  # name -> size or None
    read_only: bool = False
    total_bytes: int = 0
    used_bytes: int = 0
    tracks: int | None = None
    albums: int | None = None


@dataclass
class BuildReport:
    tracks: int
    albums: int
    artists: int
    playlists: int
    covers: int
    chapters: int
    albums_without_art: list
    unreadable_tags: list
    playlist_problems: dict
    fingerprint_recorded: bool
    wrote: dict
    seconds: float
    log: list
    model: object = None
    cache_stats: dict = field(default_factory=dict)


def _log_to(progress):
    class Writer(io.TextIOBase):
        def __init__(self):
            self.buffer = ""

        def write(self, text):
            self.buffer += text
            while "\n" in self.buffer:
                line, self.buffer = self.buffer.split("\n", 1)
                if line.strip():
                    progress(line.rstrip())
            return len(text)
    return Writer()


def _is_read_only(root):
    if hasattr(os, "statvfs") and hasattr(os, "ST_RDONLY"):
        try:
            if os.statvfs(root).f_flag & os.ST_RDONLY:
                return True
        except OSError:
            pass
    return not os.access(root, os.W_OK)


def _write_error(error, target):
    if error.errno == errno.EROFS:
        return CompanionError(
            f"{target} is on a read-only file system (check the SD card write-protect switch or filesystem errors)")
    return CompanionError(f"can't write {target}: {error}")


def _library_counts(library_file):
    try:
        with open(library_file, "rb") as handle:
            head = handle.read(8 + library_index.SECTION_ENTRY.size * 2)
        if len(head) < 8 + library_index.SECTION_ENTRY.size * 2 or head[:4] != library_index.MAGIC:
            return None, None
        _, track_count, _, _ = library_index.SECTION_ENTRY.unpack_from(head, 8)
        _, album_count, _, _ = library_index.SECTION_ENTRY.unpack_from(head, 8 + library_index.SECTION_ENTRY.size)
        return track_count, album_count
    except OSError:
        return None, None


def inspect_card(path):
    root = echo_sync.card_root(str(path))
    if not root.is_dir():
        raise CompanionError(f"{root} is not a folder or drive")
    volume = echo_sync.detect_volume(root)
    echo = root / ECHO
    files = {}
    for card_file in (echo_sync.LIBRARY_FILE, echo_sync.COVERS_FILE, echo_sync.SCAN_FILE,
                      chapters.FILE):
        files[card_file.name] = echo_sync.existing_size(echo / card_file.name)
    import shutil
    usage = shutil.disk_usage(root)
    tracks, albums = _library_counts(echo / echo_sync.LIBRARY_FILE.name)
    return CardInfo(root, volume.file_system or "unknown", volume.supported, volume.caveat,
                    echo.is_dir(), usage.free, files, _is_read_only(root),
                    usage.total, usage.used, tracks, albums)


def scope_value(scope):
    """Accept the firmware's numeric scope or the CLI/UI names."""
    if scope in (echo_sync.SCOPE_FULL, echo_sync.SCOPE_AUDIOBOOK_ONLY):
        return scope
    if scope == "full":
        return echo_sync.SCOPE_FULL
    if scope == "audiobook-only":
        return echo_sync.SCOPE_AUDIOBOOK_ONLY
    raise CompanionError(f"unknown fingerprint scope: {scope}")


def check_fingerprint(path, scope=echo_sync.SCOPE_FULL, firmware_version=None):
    """Returns (matches, computed, stored) without writing anything.

    The firmware also checks the recorded scope and version, so a mismatch there
    counts as "not up to date" even when the music fingerprint matches.
    """
    scope = scope_value(scope)
    root = echo_sync.card_root(str(path))
    volume = echo_sync.detect_volume(root)
    computed = echo_sync.take_fingerprint(root, volume,
                                          scope == echo_sync.SCOPE_AUDIOBOOK_ONLY)
    prefix = echo_sync.read_prefix(root / ECHO / echo_sync.SCAN_FILE.name,
                                   echo_sync.SCAN_RECORD.size)
    stored = echo_sync.stored_fingerprint(prefix)
    matches = stored is not None and computed.complete and computed == stored
    matches = matches and echo_sync.stored_scope(prefix) == scope
    if firmware_version is not None:
        matches = matches and echo_sync.stored_version_text(prefix) == firmware_version
    return matches, computed, stored


def _verify_echo_target(root, echo):
    """Never follow a symlink out of the card, and never write to a non-folder .echo."""
    root_real = root.resolve()
    if echo.is_symlink():
        raise CompanionError(".echo is a symlink — remove it before building")
    if echo.exists():
        if not echo.is_dir():
            raise CompanionError(".echo exists but is not a folder")
        if echo.resolve().parent != root_real:
            raise CompanionError(".echo points outside the card")
    if (root_real / ECHO).is_symlink():
        raise CompanionError(".echo is a symlink — remove it before building")
    for name in (echo_sync.LIBRARY_FILE.name, echo_sync.COVERS_FILE.name,
                 echo_sync.SCAN_FILE.name, chapters.FILE.name):
        if (echo / name).is_symlink():
            raise CompanionError(f"{name} is a symlink — remove it before building")


def _fsync_dir(path):
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _stage_card_file(path, data, card_file):
    """Write a complete, validated file next to its target before touching the target."""
    size = echo_sync.target_size(echo_sync.existing_size(path), len(data), card_file.standard_size)
    if size < len(data):
        raise CompanionError(f"{path.name} needs more space than its current file allows")
    staged = path.with_name(f".neopod-stage-{uuid.uuid4().hex}-{path.name}")
    try:
        with staged.open("wb") as handle:
            handle.write(data)
            if size > len(data):
                handle.truncate(size)
            handle.flush()
            os.fsync(handle.fileno())
        return staged
    except Exception:
        staged.unlink(missing_ok=True)
        raise


def _commit_card_file(staged, target):
    os.replace(staged, target)
    _fsync_dir(target.parent)


def _track_digest(track):
    data = dataclasses.asdict(track)
    return hashlib.sha1(json.dumps(data, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _build_backup_root(cache_dir=None):
    base = Path(cache_dir).parent if cache_dir else cache.default_cache_dir().parent
    base.mkdir(parents=True, exist_ok=True)
    return base


def _fingerprint_record(echo, root, volume, before, options):
    """Build the scan.bin payload without writing it (the caller stages it transactionally)."""
    print("Checking the music again...")
    after = echo_sync.take_fingerprint(
        root, volume, options.scope == echo_sync.SCOPE_AUDIOBOOK_ONLY)
    if not (before.complete and after.complete):
        print("incomplete")
        print("  The music couldn't be fingerprinted completely (folders more than 31 levels "
              "deep, paths over 1,023 bytes or an unreadable file), so the player will rescan.")
        return None
    if before != after:
        print("changed")
        print("  The music changed while this ran. The player will rescan it.")
        return None
    print(f"{after.entries:,} files and folders, unchanged")
    previous = echo_sync.read_prefix(echo / echo_sync.SCAN_FILE.name, echo_sync.SCAN_RECORD.size)
    version = options.firmware_version or echo_sync.stored_version_text(previous) \
        or echo_sync.DEFAULT_FIRMWARE_VERSION
    return echo_sync.scan_record(after, version, options.scope)


def build(path, library=True, covers=True, fingerprint=True, dry_run=False,
          allow_unmounted=False, progress=lambda line: None, use_cache=True,
          rebuild_cache=False, cache_dir=None, firmware_version=None,
          scope=echo_sync.SCOPE_FULL):
    """Build library.db, covers.bin, scan.bin and optional chapters.bin on the card.

    Outputs are staged, validated and swapped in as a group. If any swap fails, the
    previous .echo files are restored, so the player never sees a mixed-generation set.
    """
    scope = scope_value(scope)
    started = time.monotonic()
    root = echo_sync.card_root(str(path))
    volume = echo_sync.detect_volume(root)
    echo = root / ECHO
    log = []

    import sys
    real_stdout = sys.stdout

    def say(line):
        log.append(line)
        with contextlib.redirect_stdout(real_stdout):
            progress(line)

    out = _log_to(say)
    cache = None
    cache_stats = {}
    try:
        if not allow_unmounted:
            echo_sync.check_target(root, volume, echo.is_dir())
        elif not root.is_dir():
            raise CompanionError(f"{root} is not a folder")
        _verify_echo_target(root, echo)
        options = echo_sync.SyncOptions(library=library, covers=covers,
                                        fingerprint=fingerprint, dry_run=dry_run, verbose=True,
                                        firmware_version=firmware_version, scope=scope)
        if not echo.is_dir() and not dry_run:
            echo.mkdir()
            _verify_echo_target(root, echo)
        library_path = echo / echo_sync.LIBRARY_FILE.name
        chapter_path = echo / chapters.FILE.name
        cache = BuildCache(root, cache_dir, enabled=use_cache and not dry_run)
        if rebuild_cache and cache.enabled:
            cache.clear()
        model = library_data = covers_data = chapters_data = before = None
        recorded = False
        wrote, missing, failures, cover_count = {}, [], [], 0
        chapter_count = 0
        with contextlib.redirect_stdout(out), cache.active():
            if library and fingerprint:
                before = echo_sync.take_fingerprint(
                    root, volume, scope == echo_sync.SCOPE_AUDIOBOOK_ONLY)
            if library:
                tracks, playlists, failures = library_index.scan(root)
                model = library_index.build_library(tracks, playlists)
                try:
                    library_data = library_index.encode_library(model)
                except ValueError as error:
                    raise CompanionError(f"library too big for the player: {error}") from error
                for failure in failures:
                    print(f"skipped (tags unreadable) {failure}")
                if failures and not tracks:
                    raise CompanionError(
                        f"none of the {len(failures)} audio files could be read; "
                        f"nothing was written. First problem: {failures[0]}")
                embedded = chapters.collect(root, model)
                chapter_count = len(embedded)
                if embedded:
                    chapters_data = chapters.encode(embedded)
                    print(f"{chapter_count} embedded chapters in "
                          f"{len({item.path for item in embedded})} files")
            if covers:
                sources = echo_sync.album_sources(root, model, library_path)
                found = cover_export.collect_covers(root, sources,
                                                    cache.cover_record if cache.enabled
                                                    else cover_export.cover_record,
                                                    echo_sync.art_describer(volume))
                playlist_covers = playlist_art.add_to_covers(root, found)
                if playlist_covers:
                    print(f"{playlist_covers} playlist cover(s)")
                missing = list(found.missing)
                cover_count = len(found.records)
                capacity = echo_sync.covers_capacity(echo / echo_sync.COVERS_FILE.name,
                                                     len(found.records))
                covers_data = cover_export.encode_stamped(found.records, found.stamps, capacity)
                print(f"{len(found.records)} covers, {len(missing)} without art")

            planned = []
            if library_data is not None:
                planned.append((library_path, library_data, echo_sync.LIBRARY_FILE))
            if covers_data is not None:
                planned.append((echo / echo_sync.COVERS_FILE.name, covers_data,
                                echo_sync.COVERS_FILE))
            if chapters_data is not None:
                planned.append((chapter_path, chapters_data, chapters.FILE))
            stale_chapter = (library and chapters_data is None
                             and echo_sync.existing_size(chapter_path) is not None)
            if before is not None:
                if dry_run:
                    echo_sync.record_fingerprint(echo, root, volume, before, options)
                else:
                    record = _fingerprint_record(echo, root, volume, before, options)
                    if record is not None:
                        planned.append((echo / echo_sync.SCAN_FILE.name, record,
                                        echo_sync.SCAN_FILE))
                        recorded = True
            if stale_chapter:
                if dry_run:
                    say(f"would remove stale {chapters.FILE.name}: no embedded chapters found")
                else:
                    planned.append((chapter_path, None, chapters.FILE))

            if dry_run:
                for path, data, card_file in planned:
                    if data is not None:
                        echo_sync.write_or_report(path, data, card_file, options)
            else:
                staged = []
                targets = [item[0] for item in planned]
                transaction = Path(tempfile.mkdtemp(prefix="build-",
                                                    dir=_build_backup_root(cache_dir)))
                try:
                    for path in targets:
                        if path.exists():
                            shutil.copy2(path, transaction / path.name)
                    for path, data, card_file in planned:
                        if data is not None:
                            staged.append((_stage_card_file(path, data, card_file), path))
                    for staged_file, target in staged:
                        _commit_card_file(staged_file, target)
                        print(f"  {target.name:<11} staged and installed atomically")
                        wrote[target.name] = target.stat().st_size
                    for path, data, _card_file in planned:
                        if data is None and path.exists():
                            path.unlink()
                            say(f"removed stale {chapters.FILE.name}: no embedded chapters found")
                except Exception:
                    for path in targets:
                        backup = transaction / path.name
                        if backup.exists():
                            os.replace(backup, path)
                        elif path.exists():
                            path.unlink()
                    raise
                finally:
                    shutil.rmtree(transaction, ignore_errors=True)
                    for staged_file, _target in staged:
                        staged_file.unlink(missing_ok=True)

            if library and not dry_run and cache.enabled:
                cache.save_manifest({t.path: _track_digest(t) for t in model.tracks})
        out.flush()
        if cache is not None:
            cache.finish(scanned_tracks=library, scanned_covers=covers)
            cache_stats = cache.stats() if cache.enabled else {}
    except echo_sync.SyncError as error:
        raise CompanionError(str(error)) from error
    except OSError as error:
        raise _write_error(error, root) from error
    finally:
        out.flush()
        if cache is not None:
            cache.close()
    problems = {p.name: p.unresolved for p in (model.playlists if model else []) if p.unresolved}
    return BuildReport(
        tracks=len(model.tracks) if model else 0, albums=len(model.albums) if model else 0,
        artists=len(model.artists) if model else 0,
        playlists=len(model.playlists) if model else 0,
        covers=cover_count, chapters=chapter_count,
        albums_without_art=missing, unreadable_tags=failures, playlist_problems=problems,
        fingerprint_recorded=recorded, wrote=wrote, seconds=time.monotonic() - started,
        log=log, model=model, cache_stats=cache_stats)


def preflight(path, library=True, covers=True, fingerprint=True, use_cache=True,
              cache_dir=None, firmware_version=None, scope=echo_sync.SCOPE_FULL,
              allow_folder=False):
    """Read-only review of what a build would write, including a diff since the last build."""
    scope = scope_value(scope)
    root = echo_sync.card_root(str(path))
    info = inspect_card(root)
    echo = root / ECHO
    blockers, warnings = [], []
    if not info.supported:
        blockers.append(f"unsupported file system: {info.file_system}")
    if info.read_only:
        blockers.append("the card or folder is read-only")
    if echo.is_symlink() or (root / ECHO).is_symlink():
        blockers.append(".echo is a symlink; remove it before building")
    elif echo.exists() and not echo.is_dir():
        blockers.append(".echo exists but is not a folder")
    if not echo.is_dir() and not allow_folder:
        warnings.append(".echo does not exist yet; it will be created")

    cache = BuildCache(root, cache_dir, enabled=use_cache)
    try:
        with cache.active():
            tracks, _playlists, failures = library_index.scan(root)
        model = library_index.build_library(tracks, _playlists)
        if not model.tracks:
            blockers.append("no readable audio files found on the card")
        previous = cache.load_manifest()
        current = {t.path: _track_digest(t) for t in model.tracks}
        changes = {
            "added": sorted(set(current) - set(previous)),
            "removed": sorted(set(previous) - set(current)),
            "changed": sorted(p for p in set(current) & set(previous)
                              if current[p] != previous[p]),
        }
        if failures:
            warnings.append(f"{len(failures)} audio file(s) could not be read and will be skipped")
        if model.playlists:
            unresolved = sum(len(p.unresolved) for p in model.playlists)
            if unresolved:
                warnings.append(f"{unresolved} playlist entry/entries will not resolve")

        estimated = {}
        if library:
            try:
                estimated["library.db"] = len(library_index.encode_library(model))
            except ValueError as error:
                blockers.append(f"library too big for the player: {error}")
        if covers:
            sources = echo_sync.album_sources(root, model, echo / echo_sync.LIBRARY_FILE.name)
            found = cover_export.collect_covers(root, sources, cover_export.cover_record,
                                                echo_sync.art_describer(
                                                    echo_sync.detect_volume(root)))
            playlist_art.add_to_covers(root, found)
            capacity = echo_sync.covers_capacity(echo / echo_sync.COVERS_FILE.name,
                                                 len(found.records))
            estimated["covers.bin"] = len(cover_export.encode_stamped(
                found.records, found.stamps, capacity))
            if found.missing:
                warnings.append(f"{len(found.missing)} album(s) have no cover art")
        embedded = chapters.collect(root, model) if library else []
        if embedded:
            estimated[chapters.FILE.name] = len(chapters.encode(embedded))
        elif library and echo_sync.existing_size(echo / chapters.FILE.name) is not None:
            warnings.append("a stale chapters.bin will be removed")
        if fingerprint:
            estimated["scan.bin"] = echo_sync.SCAN_RECORD.size
            matches, _computed, stored = check_fingerprint(
                root, scope=scope, firmware_version=firmware_version)
            if stored is None:
                warnings.append("no fingerprint is stored; the player will rescan")
            elif not matches:
                warnings.append("the stored fingerprint does not match; it will be rewritten")
    finally:
        cache.close()

    total = sum(estimated.values())
    if total > info.free_bytes:
        blockers.append(f"estimated output {total // (1024 * 1024)} MiB exceeds "
                        f"{info.free_bytes // (1024 * 1024)} MiB free")
    elif info.free_bytes - total < 64 * 1024 * 1024:
        warnings.append("less than 64 MiB will remain after the build")
    return {
        "ready": not blockers,
        "blockers": blockers,
        "warnings": warnings,
        "changes": changes,
        "estimated": estimated,
        "estimated_total": total,
        "free_bytes": info.free_bytes,
        "tracks": len(model.tracks),
        "albums": len(model.albums),
        "chapters": len(embedded),
        "wrote": sorted(name for name in estimated
                        if name != "covers.bin" or covers),
        "previous_build": bool(previous),
    }


def clear_cache(cache_dir=None):
    """Remove every cached build database for this machine."""
    directory = Path(cache_dir) if cache_dir else cache.default_cache_dir()
    removed = 0
    if directory.is_dir():
        for path in directory.glob("*.sqlite"):
            path.unlink()
            removed += 1
    return {"removed": removed, "directory": str(directory)}


def load_model(path, use_cache=True, cache_dir=None):
    root = echo_sync.card_root(str(path))
    cache = BuildCache(root, cache_dir, enabled=use_cache)
    try:
        with cache.active():
            tracks, playlists, failures = library_index.scan(root)
        cache.finish(scanned_covers=False)
    finally:
        cache.close()
    return library_index.build_library(tracks, playlists), failures


def write_playlist(root, name, track_paths, folder="", overwrite=False, backup_root=None):
    """Write a UTF-8 .m3u8 with paths relative to its own folder."""
    root = Path(root)
    try:
        target_dir, _ = safe_relative(root, folder, "folder") if folder else (root.resolve(), "")
        tracks = [safe_relative(root, track, "track")[0] for track in track_paths]
    except PathEscape as error:
        raise CompanionError(str(error)) from error
    safe = "".join(c for c in name if c not in '\\/:*?"<>|').strip()
    if not safe:
        raise CompanionError("playlist name is empty")
    target = target_dir / f"{safe}.m3u8"
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        if target.exists():
            if not overwrite:
                raise CompanionError(f"{target.name} already exists")
            from .playlists import backup_existing
            backup_existing(target, backup_root, root=root)
        lines = ["#EXTM3U"]
        for track in tracks:
            lines.append(Path(os.path.relpath(track, target_dir)).as_posix())
        temporary = target.with_name(f".neopod-tmp-{target.name}")
        temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(temporary, target)
    except OSError as error:
        raise _write_error(error, target_dir) from error
    return target


def tracks_matching(model, artist=None, album=None, genre=None):
    paths = []
    for index, track in enumerate(model.tracks):
        if artist and track.artist.lower() != artist.lower():
            continue
        if album and track.album.lower() != album.lower():
            continue
        if genre and track.genre.lower() != genre.lower():
            continue
        paths.append(track.path)
    return paths


def browse_dirs(path=None):
    """List directories for a dedicated UI folder picker."""
    if not path:
        roots = []
        home = Path.home()
        if home.is_dir():
            roots.append({"name": "Home", "path": str(home)})
        if os.name == "nt":
            import string
            for letter in string.ascii_uppercase:
                drive = Path(f"{letter}:\\")
                if drive.is_dir() and str(drive) not in {r["path"] for r in roots}:
                    roots.append({"name": f"{letter}:\\", "path": str(drive)})
        else:
            for base in (Path("/run/media") / os.environ.get("USER", ""), Path("/media") / os.environ.get("USER", ""), Path("/media"), Path("/mnt")):
                if base.is_dir():
                    for child in sorted(base.iterdir()):
                        if child.is_dir() and str(child) not in {r["path"] for r in roots}:
                            roots.append({"name": child.name, "path": str(child)})
        return {"current": "", "parent": None, "roots": roots, "dirs": roots}

    target = Path(path).expanduser().resolve()
    if not target.is_dir():
        raise CompanionError(f"{target} is not a folder")
    dirs = []
    try:
        for entry in sorted(target.iterdir(), key=lambda p: p.name.casefold()):
            if entry.is_dir() and not entry.name.startswith("."):
                dirs.append({"name": entry.name, "path": str(entry)})
    except OSError as error:
        raise CompanionError(f"can't read {target}: {error}") from error
    parent = str(target.parent) if target.parent != target else None
    return {"current": str(target), "parent": parent, "roots": [], "dirs": dirs}


def list_block_devices():
    """Return removable block devices/partitions safe to offer for SD card formatting (Linux)."""
    import json
    import subprocess
    if os.name != "posix" or not os.path.exists("/usr/bin/lsblk"):
        return []
    try:
        out = subprocess.check_output(
            ["lsblk", "-J", "-b", "-o", "NAME,PATH,MOUNTPOINT,FSTYPE,SIZE,RM,TRAN,LABEL,MODEL"],
            text=True,
        )
        data = json.loads(out)
    except Exception as error:
        raise CompanionError(f"can't list drives: {error}") from error

    protected_mounts = {"/", "/boot", "/boot/efi", "/home", "/usr", "/var"}
    devices = []

    def walk(node, parent_rm=False, parent_tran=None, parent_model=""):
        rm = bool(node.get("rm")) or parent_rm
        tran = node.get("tran") or parent_tran
        model = (node.get("model") or parent_model or "").strip()
        children = node.get("children") or []
        mount = node.get("mountpoint")
        is_removable = rm or tran in ("usb", "mmc")
        if is_removable and not children and mount not in protected_mounts:
            devices.append({
                "name": node.get("name", ""),
                "path": node.get("path", ""),
                "mountpoint": mount,
                "fstype": node.get("fstype") or "",
                "size": int(node.get("size") or 0),
                "label": (node.get("label") or "").strip(),
                "model": model,
                "tran": tran or "",
            })
        for child in children:
            walk(child, rm, tran, model)

    for dev in data.get("blockdevices", []):
        walk(dev)
    return devices


def unmount_card(device):
    """Safely unmount a removable SD card partition (Linux)."""
    import subprocess
    if os.name != "posix":
        raise CompanionError("unmounting is currently supported on Linux only")
    allowed = {d["path"]: d for d in list_block_devices()}
    if device not in allowed:
        raise CompanionError(f"{device} is not a recognised removable drive")
    mountpoint = allowed[device]["mountpoint"]
    if not mountpoint:
        return {"device": device, "unmounted": True}
    res = subprocess.run(["udisksctl", "unmount", "-b", device], capture_output=True, text=True)
    if res.returncode != 0:
        err = (res.stderr or res.stdout).strip()
        if "busy" in err.lower():
            raise CompanionError(
                f"{device} is busy — close any file manager, terminal, or player using {mountpoint} and try again"
            )
        raise CompanionError(f"can't unmount {device}: {err}")
    return {"device": device, "unmounted": True}
