"""User-defined regex hygiene rules and a deterministic garbage score.

Rules only *propose* new values. ``scan`` and ``preview`` are read-only; ``apply``
revalidates every proposal against the file, then hands the edits to the normal
tag engine so one backup and one undo cover the whole batch. No external service
is involved.
"""
import re
import uuid
from collections import defaultdict
from pathlib import Path

from . import editor, tag_io
from .paths import safe_relative

MAX_RULES = 100
MAX_PATTERN = 512
MAX_REPLACEMENT = 512
MAX_VALUE = 4096
MAX_VALUES_PER_FIELD = 20
DEFAULT_LIMIT = 5000
FLAGS = {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL}
ACTIONS = ("replace", "delete")

_URL = re.compile(r"(?:https?://|www\.)[^\s]+", re.IGNORECASE)
_DOWNLOADER = re.compile(
    r"(?:www\.|download|torrent|rarbg|yify|eztv|fastbit|proxies|bit\s*torrent|audiofx)",
    re.IGNORECASE)
_SPAM = re.compile(
    r"(?:follow\s+me|like\s+us|best\s+quality|visit\s+our|copyright\s+[^\s]+"
    r"|all\s+rights\s+reserved|promo|advert)", re.IGNORECASE)
_PUNCTUATION = re.compile(r"[!?*#~]{4,}")
_REPEAT = re.compile(r"(.)\1{7,}")


class HygieneError(ValueError):
    """A rule, preview row or apply row is invalid or stale."""


def validate_rule(rule):
    """Normalise and compile-test one rule without touching the library."""
    if not isinstance(rule, dict):
        raise HygieneError("a rule must be an object")
    rule_id = str(rule.get("id") or "").strip()
    if not rule_id:
        rule_id = f"rule-{uuid.uuid4().hex[:10]}"
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", rule_id):
        raise HygieneError("rule id may only use letters, numbers, '-' and '_'")
    name = str(rule.get("name") or "").strip()
    if not name or len(name) > 80:
        raise HygieneError("rule name must be 1–80 characters")
    field = str(rule.get("field") or "").strip()
    if field != "*" and field not in editor.FIELDS:
        raise HygieneError(f"unknown or unwritable field: {field or '(empty)'}")
    pattern = str(rule.get("pattern") or "")
    if not pattern or len(pattern) > MAX_PATTERN:
        raise HygieneError(f"pattern must be 1–{MAX_PATTERN} characters")
    flags = str(rule.get("flags") or "").strip()
    if any(flag not in FLAGS for flag in flags):
        raise HygieneError("flags may only contain i, m and s")
    flags = "".join(dict.fromkeys(flags))
    action = str(rule.get("action") or "replace").strip().casefold()
    if action not in ACTIONS:
        raise HygieneError("rule action must be replace or delete")
    replacement = str(rule.get("replacement") or "") if action == "replace" else ""
    if len(replacement) > MAX_REPLACEMENT:
        raise HygieneError(f"replacement must be at most {MAX_REPLACEMENT} characters")
    try:
        compiled = re.compile(pattern, sum(FLAGS[flag] for flag in flags))
    except re.error as error:
        raise HygieneError(f"invalid regex: {error}") from error
    try:
        compiled.sub(replacement, "sample https://example.com 123")
    except re.error as error:
        raise HygieneError(f"invalid replacement: {error}") from error
    return {
        "id": rule_id, "name": name, "field": field, "pattern": pattern,
        "flags": flags, "action": action, "replacement": replacement,
        "enabled": bool(rule.get("enabled", True)),
    }


def compile_rules(rules):
    """Return enabled, validated ``(rule, regex)`` pairs."""
    if rules is None:
        return []
    if not isinstance(rules, (list, tuple)) or len(rules) > MAX_RULES:
        raise HygieneError(f"at most {MAX_RULES} rules are allowed")
    compiled = []
    for raw in rules:
        rule = validate_rule(raw)
        if rule["enabled"]:
            compiled.append((rule, re.compile(rule["pattern"],
                                              sum(FLAGS[flag] for flag in rule["flags"]))))
    return compiled


def garbage_score(value):
    """Deterministic 0–100 hint for likely tag junk; never changes a value by itself."""
    text = str(value or "")
    score = 0
    if _URL.search(text):
        score += 35
    if _DOWNLOADER.search(text):
        score += 30
    if _SPAM.search(text):
        score += 30
    if _PUNCTUATION.search(text):
        score += 12
    if _REPEAT.search(text):
        score += 10
    if any(ord(char) < 32 and char not in "\t\n\r" for char in text):
        score += 15
    if not text.strip():
        score += 25
    if len(text) > 1000:
        score += 10
    return min(100, score)


def _apply_rules(value, field, compiled):
    planned, matched = value, []
    for rule, regex in compiled:
        if rule["field"] not in ("*", field) or not regex.search(value):
            continue
        matched.append(rule["id"])
        result = regex.sub("" if rule["action"] == "delete" else rule["replacement"], value)
        result = re.sub(r"\s+", " ", result).strip()
        if result != value:
            return result, matched
    return planned, matched


def scan(root, rules=None, min_score=0, fields=None, limit=DEFAULT_LIMIT):
    """Read-only rule/score report. Each row identifies one value by field and index."""
    compiled = compile_rules(rules)
    try:
        minimum = min(100, max(0, int(min_score or 0)))
        limit = min(DEFAULT_LIMIT, max(1, int(limit or DEFAULT_LIMIT)))
    except (TypeError, ValueError) as error:
        raise HygieneError("invalid score or limit") from error
    wanted = set(fields or []) if fields else None
    if wanted is not None:
        for field in wanted:
            if field not in editor.FIELDS:
                raise HygieneError(f"unknown or unwritable field: {field}")
    root = Path(root).resolve()
    rows = []
    for path in tag_io.visible_files(root):
        relative = path.relative_to(root).as_posix()
        try:
            values = tag_io.read_values(path)
        except Exception:
            continue
        for field in editor.FIELDS:
            if wanted is not None and field not in wanted:
                continue
            for index, raw in enumerate((values.get(field) or [])[:MAX_VALUES_PER_FIELD]):
                value = str(raw)
                if len(value) > MAX_VALUE:
                    continue
                score = garbage_score(value)
                planned, matched = _apply_rules(value, field, compiled)
                if score < minimum and not matched:
                    continue
                changed = planned != value
                rows.append({
                    "path": relative, "field": field, "index": index,
                    "value": value, "planned": planned if changed else None,
                    "delete": bool(changed and not planned),
                    "rules": matched, "score": score,
                })
    rows.sort(key=lambda row: (-row["score"], row["path"], row["field"], row["index"]))
    shown = rows[:limit]
    return {"items": shown, "total": len(rows), "limited": len(shown) < len(rows)}


def preview(root, items):
    """Re-read each proposed value so a stale scan can never be applied silently."""
    rows = []
    for item in items or []:
        row = {"path": str(item.get("path") or ""), "field": str(item.get("field") or ""),
               "index": 0, "current": "", "planned": None,
               "delete": bool(item.get("delete", False)), "error": None}
        try:
            row["index"] = int(item.get("index") or 0)
            if row["index"] < 0:
                raise HygieneError("invalid value index")
            if row["field"] not in editor.FIELDS:
                raise HygieneError(f"unknown or unwritable field: {row['field']}")
            source, _ = safe_relative(root, row["path"], "hygiene path")
            values = tag_io.read_values(source).get(row["field"]) or []
            if row["index"] >= len(values):
                raise HygieneError("the value is no longer in the file; scan again")
            current = str(values[row["index"]])
            if current != str(item.get("value") or ""):
                raise HygieneError("the value changed since the scan; scan again")
            row["current"] = current
            if row["delete"]:
                row["planned"] = None
            else:
                planned = item.get("planned")
                if planned is None:
                    raise HygieneError("no rule proposed a change for this value")
                cleaned = editor.normalise_edit(row["field"], planned)
                if len(cleaned) != 1:
                    raise HygieneError("a rule must propose exactly one value")
                row["planned"] = cleaned[0]
        except (HygieneError, editor.EditError, ValueError) as error:
            row["error"] = str(error)
            row["planned"] = None
            row["delete"] = False
        except Exception as error:
            row["error"] = str(error)
            row["planned"] = None
            row["delete"] = False
        rows.append(row)
    return {"items": rows, "total": len(rows)}


def apply(root, items, backup_root=None):
    """Apply revalidated proposals through the normal, backed-up tag writer."""
    # Group by (path, field) so several indices of one multi-value field are written
    # together instead of clobbering one another.
    groups = defaultdict(list)
    skipped = {}
    for row in preview(root, items)["items"]:
        if row["error"]:
            skipped[row["path"]] = row["error"]
            continue
        _, relative = safe_relative(root, row["path"], "hygiene path")
        groups[(relative, row["field"])].append(
            (row["index"], row["current"], row["delete"], row["planned"]))
    changes = defaultdict(dict)
    for (relative, field), edits in groups.items():
        source, _ = safe_relative(root, relative, "hygiene path")
        values = [str(value) for value in (tag_io.read_values(source).get(field) or [])]
        updated = list(values)
        stale = False
        for index, current, delete, planned in sorted(edits, key=lambda item: item[0], reverse=True):
            if index >= len(values) or values[index] != current:
                stale = True
                break
            if delete:
                updated.pop(index)
            else:
                updated[index] = planned
        if stale:
            skipped[relative] = "the file changed during preview; nothing was written"
            continue
        # The tag writer deduplicates values; do the same here so verification sees
        # exactly what was written when two rules propose the same replacement.
        updated = list(dict.fromkeys(updated))
        if updated == values:
            skipped[relative] = "no change to apply"
            continue
        changes[relative][field] = updated or None
    if not changes:
        raise HygieneError("none of the selected values can be changed; scan again")
    result = editor.apply(root, dict(changes), backup_root=backup_root)
    skipped.update(result.skipped)
    return {"operation": result.operation, "changed": result.changed, "skipped": skipped}
