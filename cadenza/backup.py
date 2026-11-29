"""Portable, explicit catalog backup and restore.

A backup is a versioned zip containing an allow-listed set of catalog tables as
JSON rows plus any cached metadata images. It is written only when the user asks
for an export, restored only when the user asks for an import, and it never
contains literal secrets: MCP/provider configs with secret-shaped values are masked
and unsafe rows are skipped on restore. Library audio files are not copied --
the catalog is the source of truth, and roots can be remapped on import.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
import zipfile
from pathlib import Path

from . import catalog, mcp_client, paths, providers

FORMAT = "cadenza-backup"
VERSION = 1
MANIFEST = "manifest.json"

# Parent-first: foreign keys are satisfied on insert and reverse-delete is safe.
TABLES = (
    "meta", "roots", "files", "tracks", "tag_values",
    "mcp_servers", "mcp_tools", "mcp_audit", "mcp_approvals", "agent_operations",
    "metadata_sources", "metadata_facts", "metadata_images", "profile_notes",
    "graph_nodes", "graph_edges", "hygiene_rules", "metadata_providers",
)

MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_CHUNK_BYTES = 2 * 1024 * 1024
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_IMAGE_BYTES = 128 * 1024 * 1024
SAFE_MEMBER = re.compile(r"^(manifest\.json|images/[A-Za-z0-9._/-]+)$")


class BackupError(Exception):
    """Invalid archive, unsafe member, or a failed backup operation."""


def _home():
    return Path(os.environ.get("CADENZA_HOME", Path.home() / ".cadenza")).resolve()


def _default_path():
    return _home() / "exports" / f"cadenza-backup-{time.strftime('%Y%m%d-%H%M%S')}.zip"


def _target_path(path):
    text = str(path or "").strip()
    if not text or "\x00" in text:
        raise BackupError("a backup path is required")
    target = Path(text).expanduser()
    if not target.is_absolute():
        target = Path.cwd() / target
    return target.resolve()


def _atomic(target, write):
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + f".{os.getpid()}.tmp")
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
            write(archive)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _sanitise_rows(manifest):
    """Mask secret-shaped values in stored JSON before it leaves this machine."""
    for spec in manifest["tables"].values():
        for row in spec["rows"]:
            for key, value in list(row.items()):
                if not key.endswith("_json") or not isinstance(value, str):
                    continue
                try:
                    parsed = json.loads(value)
                except (TypeError, ValueError):
                    row[key] = "{}"
                    continue
                row[key] = json.dumps(mcp_client.redact(parsed), ensure_ascii=False)


def _mark_redacted_servers(manifest):
    """List servers whose config cannot be restored so import can skip them."""
    redacted = []
    for row in manifest["tables"].get("mcp_servers", {}).get("rows", []):
        try:
            parsed = json.loads(row.get("config_json") or "{}")
            mcp_client.normalise_config(parsed if isinstance(parsed, dict) else {})
        except (TypeError, ValueError, mcp_client.ClientError):
            if row.get("id") is not None:
                try:
                    redacted.append(int(row["id"]))
                except (TypeError, ValueError):
                    pass
    manifest["redacted_mcp_servers"] = redacted
    return len(redacted)


def _mark_redacted_providers(manifest):
    """Literal provider keys never leave the machine; those rows are skipped later."""
    redacted = []
    for row in manifest["tables"].get("metadata_providers", {}).get("rows", []):
        try:
            config = json.loads(row.get("config_json") or "{}")
            providers.validate_config(row.get("name"), config)
        except (TypeError, ValueError, providers.ProviderError):
            row["config_json"] = json.dumps({"key": "***"})
            redacted.append(str(row.get("name") or ""))
    manifest["redacted_providers"] = redacted
    return len(redacted)


def export(path=None, include_images=True, progress=None):
    """Write a versioned, secret-safe catalog backup. Returns a summary dict."""
    home = _home()
    target = _target_path(path) if path else _default_path()
    store = catalog.Catalog()
    manifest = {
        "format": FORMAT, "version": VERSION, "created_ns": time.time_ns(),
        "app": "cadenza", "source_home": str(home),
        "schema": "1", "parser_version": None,
        "tables": {}, "images": [], "redacted_mcp_servers": [], "redacted_providers": [],
        "include_images": bool(include_images),
    }
    with store.connection() as db:
        meta = dict(db.execute("SELECT key, value FROM meta").fetchall())
        manifest["parser_version"] = meta.get("parser_version", "")
        for table in TABLES:
            if progress:
                progress(f"Exporting {table}…")
            try:
                columns = [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
                rows = [dict(row) for row in db.execute(f"SELECT * FROM {table}")]
            except Exception as error:
                raise BackupError(f"cannot read {table}: {error}") from error
            manifest["tables"][table] = {"columns": columns, "rows": rows}

    _sanitise_rows(manifest)
    redacted = _mark_redacted_servers(manifest)
    provider_redacted = _mark_redacted_providers(manifest)
    image_rows = manifest["tables"].get("metadata_images", {}).get("rows", [])
    if not include_images:
        for row in image_rows:
            row["path"] = ""
    total_image_bytes = 0
    blobs = {}
    if include_images:
        for row in image_rows:
            source = str(row.get("path") or "")
            if not source:
                continue
            try:
                candidate = Path(source).resolve()
                relative = candidate.relative_to(home).as_posix()
                _, relative = paths.safe_relative(home, relative, "metadata image")
            except (OSError, ValueError, paths.PathEscape):
                row["path"] = ""  # outside this catalog; provenance is still exported
                continue
            if not candidate.is_file():
                row["path"] = ""
                continue
            size = candidate.stat().st_size
            if size > MAX_IMAGE_BYTES or total_image_bytes + size > MAX_TOTAL_IMAGE_BYTES:
                row["path"] = ""
                continue
            data = candidate.read_bytes()
            entry = f"images/{relative}"
            manifest["images"].append({
                "entry": entry, "path": relative, "size": size,
                "sha256": hashlib.sha256(data).hexdigest(),
            })
            blobs[entry] = data
            row["path"] = relative
            total_image_bytes += size

    def write(archive):
        archive.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=1))
        for entry, data in blobs.items():
            archive.writestr(entry, data)

    _atomic(target, write)
    return {
        "path": str(target), "size": target.stat().st_size,
        "tables": {name: len(spec["rows"]) for name, spec in manifest["tables"].items()},
        "images": len(manifest["images"]), "redacted_servers": redacted,
        "redacted_providers": provider_redacted,
        "format": FORMAT, "version": VERSION, "created_ns": manifest["created_ns"],
    }


def _read_manifest(archive, names):
    if MANIFEST not in names:
        raise BackupError("archive has no manifest.json")
    try:
        manifest = json.loads(archive.read(MANIFEST).decode("utf-8", "replace"))
    except (UnicodeError, ValueError) as error:
        raise BackupError("invalid backup manifest") from error
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise BackupError("not a Cadenza backup archive")
    try:
        version = int(manifest.get("version") or 0)
    except (TypeError, ValueError):
        raise BackupError("invalid backup version") from None
    if version != VERSION:
        raise BackupError(f"unsupported backup version: {manifest.get('version')}")
    tables = manifest.get("tables")
    if not isinstance(tables, dict) or any(not isinstance(key, str) for key in tables):
        raise BackupError("invalid backup tables")
    if set(tables) - set(TABLES):
        raise BackupError("backup contains unknown tables")
    for name, spec in tables.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("rows"), list):
            raise BackupError(f"invalid table data: {name}")
        if any(not isinstance(row, dict) for row in spec["rows"]):
            raise BackupError(f"invalid rows in table: {name}")
    for key in ("images", "redacted_mcp_servers", "redacted_providers"):
        if not isinstance(manifest.get(key) or [], list):
            raise BackupError(f"invalid {key} in backup")
    return manifest


def info(path):
    """Read-only archive summary for a preview before import."""
    archive_path = _target_path(path)
    if not archive_path.is_file() or not zipfile.is_zipfile(archive_path):
        raise BackupError("backup file does not exist or is not a zip archive")
    if archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise BackupError("backup file is too large")
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        _validate_members(names)
        manifest = _read_manifest(archive, names)
    tables = {name: len(spec["rows"]) for name, spec in manifest["tables"].items()}
    return {
        "path": str(archive_path), "size": archive_path.stat().st_size,
        "format": manifest["format"], "version": manifest["version"],
        "created_ns": manifest.get("created_ns", 0),
        "source_home": manifest.get("source_home", ""),
        "parser_version": manifest.get("parser_version", ""),
        "tables": tables, "images": len(manifest.get("images") or []),
        "redacted_servers": len(manifest.get("redacted_mcp_servers") or []),
        "redacted_providers": len(manifest.get("redacted_providers") or []),
    }


def _validate_members(names):
    seen = set()
    for name in names:
        if not SAFE_MEMBER.fullmatch(name) or name in seen or name.endswith("/"):
            raise BackupError(f"unsafe archive member: {name}")
        seen.add(name)
    if MANIFEST not in seen:
        raise BackupError("archive has no manifest.json")


def _normalise_root_map(root_map):
    if not root_map:
        return {}
    if not isinstance(root_map, dict):
        raise BackupError("root_map must be an object")
    result = {}
    for old, new in root_map.items():
        old_text, new_text = str(old or "").strip(), str(new or "").strip()
        if not old_text or not new_text or "\x00" in old_text or "\x00" in new_text:
            raise BackupError("root_map entries must be non-empty paths")
        old_path = Path(old_text).expanduser().resolve().as_posix()
        new_path = Path(new_text).expanduser().resolve().as_posix()
        result[old_path] = new_path
    return result


def _remap_root(value, root_map):
    text = str(value or "")
    old = Path(text).expanduser().resolve().as_posix()
    for source, target in root_map.items():
        if old == source:
            return target
        prefix = source.rstrip("/") + "/"
        if old.startswith(prefix):
            return target.rstrip("/") + "/" + old[len(prefix):]
    return value


def _import_rows(db, manifest, home, root_map, redacted):
    skipped = {"mcp_servers": 0, "metadata_providers": 0}
    counts = {}
    # Children before parents so foreign keys stay enabled throughout.
    for table in reversed(TABLES):
        db.execute(f"DELETE FROM {table}")
    for table in TABLES:
        spec = manifest["tables"].get(table) or {}
        rows = spec.get("rows") or []
        columns = [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
        usable = [column for column in (spec.get("columns") or []) if column in columns]
        if not usable:
            counts[table] = 0
            continue
        placeholders = ",".join("?" for _ in usable)
        written = 0
        for row in rows:
            if table == "mcp_servers":
                if row.get("id") in redacted:
                    skipped["mcp_servers"] += 1
                    continue
                try:
                    mcp_client.normalise_config(json.loads(row.get("config_json") or "{}"))
                except (TypeError, ValueError, mcp_client.ClientError):
                    skipped["mcp_servers"] += 1
                    continue
            if table == "metadata_providers":
                try:
                    providers.validate_config(
                        row.get("name"), json.loads(row.get("config_json") or "{}"))
                except (TypeError, ValueError, providers.ProviderError):
                    skipped["metadata_providers"] += 1
                    continue
            values = []
            for column in usable:
                value = row.get(column)
                if table in ("roots", "graph_nodes") and column in ("path", "root_path"):
                    value = _remap_root(value, root_map)
                elif table == "files" and column == "path":
                    value = _remap_root(value, root_map)
                elif table == "metadata_images" and column == "path":
                    text = str(value or "")
                    if text and not Path(text).is_absolute():
                        value = str(home / text)
                    elif text:
                        value = _remap_root(text, root_map)
                values.append(value)
            db.execute(
                f"INSERT INTO {table} ({','.join(usable)}) VALUES ({placeholders})", values)
            written += 1
        counts[table] = written
    return counts, skipped


def import_archive(path, root_map=None, progress=None):
    """Restore a portable backup into the current catalog. No audio files are touched."""
    archive_path = _target_path(path)
    if not archive_path.is_file() or not zipfile.is_zipfile(archive_path):
        raise BackupError("backup file does not exist or is not a zip archive")
    if archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise BackupError("backup file is too large")
    mapping = _normalise_root_map(root_map)
    home = _home()
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        _validate_members(names)
        manifest = _read_manifest(archive, names)
        members = {item.filename: item for item in archive.infolist()}
        images = []
        total = 0
        for item in manifest.get("images") or []:
            if not isinstance(item, dict):
                raise BackupError("invalid image entry in backup")
            entry, relative = str(item.get("entry") or ""), str(item.get("path") or "")
            if not SAFE_MEMBER.fullmatch(entry) or entry not in members:
                raise BackupError(f"missing or unsafe image member: {entry}")
            if members[entry].file_size > MAX_IMAGE_BYTES:
                raise BackupError(f"image member is too large: {entry}")
            try:
                _, safe = paths.safe_relative(home, relative, "metadata image")
            except paths.PathEscape as error:
                raise BackupError(str(error)) from error
            data = archive.read(entry)
            if len(data) > MAX_IMAGE_BYTES or total + len(data) > MAX_TOTAL_IMAGE_BYTES:
                raise BackupError("backup images exceed the size limit")
            digest = str(item.get("sha256") or "")
            if digest and hashlib.sha256(data).hexdigest() != digest:
                raise BackupError(f"image checksum mismatch: {entry}")
            images.append((safe, data))
            total += len(data)

    redacted = set()
    for value in manifest.get("redacted_mcp_servers") or []:
        try:
            redacted.add(int(value))
        except (TypeError, ValueError):
            continue
    store = catalog.Catalog()
    with store.connection() as db:
        if progress:
            progress("Restoring catalog tables…")
        try:
            counts, skipped = _import_rows(db, manifest, home, mapping, redacted)
            db.commit()
        except Exception as error:
            db.rollback()
            raise BackupError(f"restore failed, catalog unchanged: {error}") from error

    written = 0
    try:
        for relative, data in images:
            target = home / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_suffix(".tmp")
            temporary.write_bytes(data)
            os.replace(temporary, target)
            written += 1
    except OSError as error:
        raise BackupError(f"catalog restored, but cached images could not be written: {error}") from error
    return {
        "tables": counts, "images": written, "skipped": skipped,
        "root_changes": mapping, "created_ns": manifest.get("created_ns", 0),
    }


def download_chunk(path, offset=0, length=MAX_CHUNK_BYTES):
    """Base64 chunk of an archive, bounded to fit the JSON-lines RPC limit."""
    archive_path = _target_path(path)
    if not archive_path.is_file():
        raise BackupError("backup file does not exist")
    size = archive_path.stat().st_size
    start = max(0, int(offset or 0))
    requested = int(length or 0)
    count = MAX_CHUNK_BYTES if requested <= 0 else max(1, min(MAX_CHUNK_BYTES, requested))
    with archive_path.open("rb") as handle:
        handle.seek(start)
        data = handle.read(count)
    return {"data": base64.b64encode(data).decode("ascii"), "offset": start,
            "size": size, "done": start + len(data) >= size}
