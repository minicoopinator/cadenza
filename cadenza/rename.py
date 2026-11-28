"""Template-based file rename and filename-to-tag parsing.

Both directions are read-only until the user approves a preview. Renames reuse the
editor backup manifest so one Activity undo restores every path in a batch.
"""
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import catalog, editor, operations, tag_io
from .paths import safe_relative

DEFAULT_TEMPLATE = "{artist}/{album}/{tracknumber:02d} - {title}"
DEFAULT_PARSE_PATTERN = "{artist}/{album}/{tracknumber} - {title}"

TOKEN = re.compile(r"\{([a-z][a-z0-9_]*)(?::([^}]+))?\}")
ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
WIDTH = re.compile(r"0?(\d{1,3})[dD]?$")
NUMERIC_TOKENS = {"tracknumber", "tracktotal", "discnumber", "disctotal", "year"}
RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{n}" for n in range(1, 10)),
    *(f"LPT{n}" for n in range(1, 10)),
}
MAX_TEMPLATE = 512
MAX_COMPONENT = 180


class RenameError(Exception):
    """A template, destination or parsed value is unsafe or unsupported."""


@dataclass
class RenameResult:
    operation: str
    moved: list = field(default_factory=list)   # [{"from": relative, "to": relative}]
    skipped: dict = field(default_factory=dict)
    backup: Path = None


def _template_parts(template, allowed):
    """Parse ``{field[:width]}`` tokens; reject anything else before touching files."""
    if not isinstance(template, str) or not template.strip():
        raise RenameError("name template can't be empty")
    if len(template) > MAX_TEMPLATE:
        raise RenameError(f"name template must be at most {MAX_TEMPLATE} characters")
    parts, position = [], 0
    for match in TOKEN.finditer(template):
        literal = template[position:match.start()]
        if "{" in literal or "}" in literal or "\x00" in literal:
            raise RenameError("name template has an unclosed or invalid field")
        name = match.group(1)
        if name not in allowed:
            raise RenameError(f"unknown name field: {name}")
        width = 0
        spec = match.group(2)
        if spec is not None:
            found = WIDTH.fullmatch(spec.strip())
            if not found:
                raise RenameError(f"invalid width for {name}: {spec}")
            width = int(found.group(1))
            if width > 6:
                raise RenameError(f"width for {name} must be at most 6")
        if literal:
            parts.append(("literal", literal))
        parts.append(("field", name, width))
        position = match.end()
    tail = template[position:]
    if "{" in tail or "}" in tail or "\x00" in tail:
        raise RenameError("name template has an unclosed or invalid field")
    if tail:
        parts.append(("literal", tail))
    if not any(part[0] == "field" for part in parts):
        raise RenameError("name template needs at least one field, such as {title}")
    return parts


def _clean_component(text, label):
    """Make one rendered path component safe on every supported filesystem."""
    value = re.sub(r"\s+", " ", str(text or "")).strip().strip(" .")
    value = ILLEGAL.sub("_", value)
    value = re.sub(r"_{2,}", "_", value).strip(" .")
    if not value or value in (".", ".."):
        raise RenameError(f"{label} would produce an empty filename")
    if len(value) > MAX_COMPONENT:
        raise RenameError(f"{label} is longer than {MAX_COMPONENT} characters")
    if value.split(".", 1)[0].upper() in RESERVED:
        value = "_" + value
    return value


def render_template(root, relative, template):
    """Return the safe, library-relative destination for one track."""
    parts = _template_parts(template, set(editor.FIELDS))
    try:
        source, _ = safe_relative(root, relative, "track")
    except Exception as error:
        raise RenameError(str(error)) from error
    if not source.is_file():
        raise RenameError("source file no longer exists")
    values = editor.read_tags(root, relative)
    rendered = []
    for part in parts:
        if part[0] == "literal":
            rendered.append(part[1])
            continue
        _, name, width = part
        raw = str(values.get(name) or "").strip()
        if not raw:
            raise RenameError(f"missing {name}; set it in the Tags panel first")
        if width:
            number = tag_io.split_pair(raw)[0] or tag_io.parse_number(raw)
            if not number:
                raise RenameError(f"{name} must be a whole number")
            rendered.append(str(number).zfill(width))
        else:
            rendered.append(_clean_component(raw, name))
    segments = []
    for piece in "".join(rendered).split("/"):
        piece = piece.strip()
        if piece:
            segments.append(_clean_component(piece, "name template"))
    if not segments:
        raise RenameError("name template produced no filename")
    suffix = source.suffix
    if suffix and not segments[-1].casefold().endswith(suffix.casefold()):
        segments[-1] += suffix
    destination = Path(*segments).as_posix()
    try:
        target, normalised = safe_relative(root, destination, "rename target")
    except Exception as error:
        raise RenameError(str(error)) from error
    if target.resolve() == source.resolve():
        raise RenameError("already has the target name")
    if target.exists():
        raise RenameError("a file already exists at the target path")
    if target.suffix.casefold() != suffix.casefold():
        raise RenameError("the target must keep the original file extension")
    return normalised


def preview(root, tracks, template):
    """Read-only rename plan. Never creates folders or moves files."""
    rows, seen = [], {}
    for relative in tracks or []:
        try:
            planned = render_template(root, relative, template)
            key = planned.casefold()
            if key in seen:
                raise RenameError(f"two tracks would use {planned}")
            seen[key] = relative
            rows.append({"path": relative, "current": relative, "planned": planned, "error": None})
        except (RenameError, editor.EditError) as error:
            rows.append({"path": relative, "current": relative, "planned": None, "error": str(error)})
    return {"items": rows, "total": len(rows)}


def apply(root, moves, backup_root=None):
    """Move files to approved destinations with one backup and one undo record."""
    moves = moves or {}
    if not isinstance(moves, dict) or not moves:
        raise RenameError("no renames selected")
    root = Path(root)
    checked, seen = [], set()
    for relative, destination in moves.items():
        try:
            source, source_relative = safe_relative(root, relative, "track")
            target, target_relative = safe_relative(root, destination, "rename target")
        except Exception as error:
            raise RenameError(str(error)) from error
        if not source.is_file():
            raise RenameError(f"{source_relative} no longer exists")
        if source.resolve() == target.resolve():
            raise RenameError(f"{source_relative} already has the target name")
        if target.exists():
            raise RenameError(f"a file already exists at {target_relative}")
        if source.suffix.casefold() != target.suffix.casefold():
            raise RenameError(f"{target_relative} must keep the original file extension")
        key = target_relative.casefold()
        if key in seen:
            raise RenameError(f"two tracks would use {target_relative}")
        seen.add(key)
        checked.append((source, target, source_relative, target_relative))

    backup_root = Path(backup_root) if backup_root else editor.default_backup_root()
    operation = operations.new_operation()
    backup_dir = backup_root / operation
    result = RenameResult(operation, backup=backup_dir)
    manifest = {"root": str(root), "files": [], "created": [], "replaced_covers": [],
                "moves": [], "created_dirs": []}

    for index, (source, target, source_relative, target_relative) in enumerate(checked):
        fingerprint = catalog.quick_hash(source)
        entry = {"from": source_relative, "to": target_relative,
                 "hash": fingerprint, "size": source.stat().st_size}
        created = []
        moved = False
        try:
            saved = editor._backup_file(source, backup_dir, f"{index:05d}")
            entry["backup"] = str(saved.relative_to(backup_dir))
            manifest["moves"].append(entry)
            parent = target.parent
            while parent != root.resolve() and parent != parent.parent:
                if not parent.exists():
                    created.append(parent.relative_to(root.resolve()).as_posix())
                parent = parent.parent
            manifest["created_dirs"].extend(reversed(created))
            # The manifest is on disk before the first os.replace, so an interrupted
            # batch still has one undo path for every file already moved.
            editor._write_manifest(backup_dir, manifest)
            target.parent.mkdir(parents=True, exist_ok=True)
            if catalog.quick_hash(source) != fingerprint:
                raise RenameError(f"{source_relative} changed during the rename; nothing was moved")
            os.replace(source, target)
            moved = True
            if catalog.quick_hash(target) != fingerprint:
                raise RenameError(f"verification failed for {target_relative}")
            result.moved.append({"from": source_relative, "to": target_relative})
        except Exception as error:
            result.skipped[source_relative] = str(error)
            if not moved:
                # Nothing was renamed, so don't leave an undo record claiming it was.
                manifest["moves"].remove(entry)
                manifest["created_dirs"] = [item for item in manifest["created_dirs"]
                                            if item not in created]
                editor._write_manifest(backup_dir, manifest)
            # After a move, keep the entry: undo must still be able to restore the
            # backup even when post-move verification failed.
    if not manifest["moves"]:
        shutil.rmtree(backup_dir, ignore_errors=True)
    return result


def parse_pattern(pattern, allowed):
    """Compile a read-only filename pattern into a regex with named fields."""
    if pattern is None or pattern == "":
        pattern = DEFAULT_PARSE_PATTERN
    parts = _template_parts(pattern, allowed)
    pieces, names = [], {}
    for index, part in enumerate(parts):
        if part[0] == "literal":
            pieces.append(re.escape(part[1]))
            continue
        _, name, _ = part
        group = f"field{index}"
        names[group] = name
        pattern_part = r"\d+" if name in NUMERIC_TOKENS else r"[^/]+?"
        pieces.append(f"(?P<{group}>{pattern_part})")
    try:
        return re.compile("^" + "".join(pieces) + "$"), names
    except re.error as error:
        raise RenameError(f"invalid name pattern: {error}") from error


def parse_names(root, tracks, pattern=None):
    """Read fields from filenames; returns the same preview shape as edit previews."""
    compiled, names = parse_pattern(pattern, set(editor.FIELDS))
    rows = []
    for relative in tracks or []:
        current = editor.read_tags(root, relative)
        try:
            source, _ = safe_relative(root, relative, "track")
        except Exception as error:
            rows.append({"path": relative, "current": current, "planned": {}, "error": str(error)})
            continue
        text = Path(relative).as_posix()
        suffix = source.suffix
        if suffix and text.casefold().endswith(suffix.casefold()):
            text = text[:-len(suffix)]
        match = compiled.match(text)
        if match is None:
            rows.append({"path": relative, "current": current, "planned": {},
                         "error": "filename does not match the pattern"})
            continue
        planned = {}
        try:
            for group, name in names.items():
                value = match.group(group)
                cleaned = editor.normalise_edit(name, value)
                if cleaned and (current.get(name, "") != cleaned[0]):
                    planned[name] = cleaned
            if not planned:
                raise RenameError("filename already matches these tags")
        except (RenameError, editor.EditError) as error:
            rows.append({"path": relative, "current": current, "planned": {}, "error": str(error)})
            continue
        rows.append({"path": relative, "current": current, "planned": planned, "error": None})
    return {"items": rows, "total": len(rows)}
