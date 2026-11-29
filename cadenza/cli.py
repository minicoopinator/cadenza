"""Command-line interface for Cadenza. The desktop app uses ``serve`` over stdio."""
import argparse
import sys

from . import __version__, catalog, core, editor


def _catalog(args):
    return catalog.Catalog(getattr(args, "database", None))


def cmd_serve(args):
    from . import rpc
    return rpc.serve()


def cmd_root_add(args):
    root = _catalog(args).add_root(args.path, args.label, args.kind)
    print(f"Added {root['kind']} root {root['id']}: {root['path']}")
    return 0


def cmd_root_list(args):
    roots = _catalog(args).list_roots()
    if not roots:
        print("No library roots configured. Add one with: cadenza root add /path/to/music")
        return 0
    for root in roots:
        state = "enabled" if root["enabled"] else "disabled"
        print(f"{root['id']:>3}  {root['path']}  [{state}, {root['kind']}]  "
              f"{root['tracks']} tracks, {root['albums']} albums")
    return 0


def cmd_root_remove(args):
    _catalog(args).remove_root(args.root_id)
    print(f"Removed root {args.root_id}")
    return 0


def cmd_root_set_kind(args):
    root = _catalog(args).set_root_kind(args.root_id, args.kind)
    print(f"Root {root['id']} is now a {root['kind']} library")
    return 0


def cmd_scan(args):
    report = _catalog(args).scan(root_id=args.root_id, progress=print if args.verbose else None)
    print(f"Parsed {report['parsed']} file(s), reused {report['reused']}, "
          f"missing {report['missing']}, unreadable {report['unreadable']} "
          f"in {report['seconds']}s")
    return 0


def cmd_query(args):
    params = {"q": args.query, "page": args.page, "page_size": args.limit,
              "sort": args.sort, "root_id": args.root_id}
    params = {key: value for key, value in params.items() if value is not None}
    result = _catalog(args).query(params)
    print(f"{result['total']} match(es), page {result['page']}:")
    for item in result["items"]:
        print(f"  {item.get('artist') or '?'} — {item.get('album') or '?'} — "
              f"{item.get('title') or item['relative']}")
    return 0


def cmd_stats(args):
    for key, value in _catalog(args).stats().items():
        print(f"{key}: {value}")
    return 0


def cmd_tags_show(args):
    for relative, tags in editor.scan_tracks(args.path):
        if args.filter and args.filter.casefold() not in (
                relative + " " + " ".join(tags.values())).casefold():
            continue
        print(relative)
        print("    " + " | ".join(f"{key}={value}" for key, value in tags.items() if value))
    return 0


def cmd_tags_set(args):
    fields = {key: getattr(args, key) for key in editor.FIELDS
              if getattr(args, key) is not None}
    if not fields:
        raise core.CompanionError("give at least one field, e.g. --genre Jazz")
    changes = {path: fields for path in args.paths}
    result = editor.apply(args.root, changes)
    print(f"Changed {len(result.changed)} file(s); {len(result.skipped)} skipped")
    if result.changed:
        print(f"Backup: {result.backup}. Undo with: cadenza undo")
    return 1 if result.skipped and not result.changed else 0


def cmd_cover_set(args):
    with open(args.image, "rb") as handle:
        data = handle.read()
    result = editor.apply(args.root, {path: {} for path in args.paths}, cover=data,
                          embed=not args.no_embed, folder=args.folder)
    print(f"Changed {len(result.changed)} file(s); {len(result.skipped)} skipped")
    return 0


def cmd_undo(args):
    print(f"Restored {editor.undo(args.operation)} file(s).")
    return 0


def cmd_backup_export(args):
    from . import backup
    try:
        result = backup.export(args.path, include_images=not args.no_images)
    except backup.BackupError as error:
        print(f"cadenza: {error}", file=sys.stderr)
        return 2
    print(f"Wrote {result['path']} ({result['size']} bytes, {result['images']} cached images, "
          f"{result['redacted_servers'] + result['redacted_providers']} masked configs).")
    return 0


def cmd_backup_info(args):
    from . import backup
    try:
        result = backup.info(args.path)
    except backup.BackupError as error:
        print(f"cadenza: {error}", file=sys.stderr)
        return 2
    counts = ", ".join(f"{name}={count}" for name, count in result["tables"].items() if count)
    print(f"{result['path']}: version {result['version']}, {result['size']} bytes, "
          f"{result['images']} cached images")
    print(counts or "(empty catalog)")
    return 0


def cmd_backup_restore(args):
    from . import backup
    mapping = {}
    for item in args.root_map:
        if "=" not in item:
            print(f"cadenza: root map must be OLD=NEW, got {item!r}", file=sys.stderr)
            return 2
        old, new = item.split("=", 1)
        mapping[old] = new
    try:
        result = backup.import_archive(args.path, mapping)
    except backup.BackupError as error:
        print(f"cadenza: {error}", file=sys.stderr)
        return 2
    restored = sum(count for name, count in result["tables"].items())
    print(f"Restored {restored} row(s) and {result['images']} cached image(s); "
          f"skipped {result['skipped']['mcp_servers']} unsafe server config(s).")
    return 0


def cmd_mcp(args):
    try:
        from . import mcp_server
    except ImportError as error:
        print(f"cadenza: MCP support needs the 'mcp' extra ({error})", file=sys.stderr)
        return 2
    mcp_server.main()
    return 0


def cmd_playlist_new(args):
    items = _catalog(args).all_tracks()
    paths = core.tracks_matching(items, args.artist, args.album, args.genre)
    if not paths:
        print("No tracks match.", file=sys.stderr)
        return 2
    target = core.write_playlist(args.root, args.name, paths, args.folder,
                                 overwrite=args.replace)
    print(f"Wrote {target} ({len(paths)} tracks)")
    return 0


def cmd_playlist_validate(args):
    from . import playlists
    items = _catalog(args).all_tracks()
    found = playlists.list_playlists(args.root, [item["path"] for item in items])
    bad = 0
    for playlist in found:
        count = len(playlist.missing)
        bad += count
        print(f"{playlist.name}: {len(playlist.tracks)} tracks, "
              f"{count} missing" if count else f"{playlist.name}: ok")
    return 1 if bad else 0


def parser():
    p = argparse.ArgumentParser(prog="cadenza",
                                description="Local-first music tagger, catalog and playlist studio")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--database", help="path to catalog.sqlite3")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("serve", help="JSON-lines RPC on stdin/stdout (used by the desktop app)")
    s.set_defaults(func=cmd_serve)

    root = sub.add_parser("root", help="manage library folders").add_subparsers(
        dest="action", required=True)
    s = root.add_parser("add", help="add a library folder")
    s.add_argument("path")
    s.add_argument("--label", default="")
    s.add_argument("--kind", choices=("music", "audiobook"), default="music")
    s.set_defaults(func=cmd_root_add)
    s = root.add_parser("list", help="list library folders")
    s.set_defaults(func=cmd_root_list)
    s = root.add_parser("remove", help="stop tracking a library folder")
    s.add_argument("root_id", type=int)
    s.set_defaults(func=cmd_root_remove)
    s = root.add_parser("kind", help="change a folder's library type")
    s.add_argument("root_id", type=int)
    s.add_argument("kind", choices=("music", "audiobook"))
    s.set_defaults(func=cmd_root_set_kind)

    s = sub.add_parser("scan", help="incrementally index configured roots")
    s.add_argument("--root-id", type=int)
    s.add_argument("--verbose", action="store_true")
    s.set_defaults(func=cmd_scan)

    s = sub.add_parser("query", help="search the catalog")
    s.add_argument("query", nargs="?")
    s.add_argument("--root-id", type=int)
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--page", type=int, default=1)
    s.add_argument("--sort", choices=("path", "title", "artist", "album", "year", "recent"))
    s.set_defaults(func=cmd_query)

    s = sub.add_parser("stats", help="catalog statistics")
    s.set_defaults(func=cmd_stats)

    tags = sub.add_parser("tags", help="read and edit tags").add_subparsers(
        dest="action", required=True)
    s = tags.add_parser("show", help="list tracks and their tags")
    s.add_argument("path")
    s.add_argument("--filter")
    s.set_defaults(func=cmd_tags_show)
    s = tags.add_parser("set", help="edit tags on matching tracks (backed up, verified)")
    s.add_argument("root")
    s.add_argument("paths", nargs="+", help="library-relative track paths")
    from .editor import FIELD_LABELS, FIELDS
    for name in FIELDS:
        s.add_argument(f"--{name.replace('_', '-')}", dest=name, help=FIELD_LABELS[name])
    s.set_defaults(func=cmd_tags_set)

    s = sub.add_parser("cover", help="set album art on matching tracks")
    s = s.add_subparsers(dest="action", required=True).add_parser("set")
    s.add_argument("root")
    s.add_argument("paths", nargs="+")
    s.add_argument("--image", required=True)
    s.add_argument("--no-embed", action="store_true")
    s.add_argument("--folder", action="store_true")
    s.set_defaults(func=cmd_cover_set)

    s = sub.add_parser("undo", help="undo the last tag/cover edit")
    s.add_argument("operation", nargs="?")
    s.set_defaults(func=cmd_undo)

    backup = sub.add_parser("backup", help="portable catalog backup and restore").add_subparsers(
        dest="action", required=True)
    s = backup.add_parser("export", help="write a versioned catalog archive")
    s.add_argument("--path", help="destination .zip (default: CADENZA_HOME/exports/…)")
    s.add_argument("--no-images", action="store_true", help="omit cached cover images")
    s.set_defaults(func=cmd_backup_export)
    s = backup.add_parser("info", help="preview an archive without restoring it")
    s.add_argument("path")
    s.set_defaults(func=cmd_backup_info)
    s = backup.add_parser("restore", help="replace the current catalog from an archive")
    s.add_argument("path")
    s.add_argument("--root-map", action="append", default=[], metavar="OLD=NEW",
                   help="remap a stored library root path (repeatable)")
    s.set_defaults(func=cmd_backup_restore)

    s = sub.add_parser("mcp", help="serve the local read-only MCP server over stdio")
    s.set_defaults(func=cmd_mcp)

    playlist = sub.add_parser("playlist").add_subparsers(dest="action", required=True)
    s = playlist.add_parser("new", help="write an .m3u8 from an artist/album/genre")
    s.add_argument("root")
    s.add_argument("name")
    s.add_argument("--artist")
    s.add_argument("--album")
    s.add_argument("--genre")
    s.add_argument("--folder", default="Playlists")
    s.add_argument("--replace", action="store_true")
    s.set_defaults(func=cmd_playlist_new)
    s = playlist.add_parser("validate", help="report playlist entries that are missing")
    s.add_argument("root")
    s.set_defaults(func=cmd_playlist_validate)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return args.func(args)
    except (core.CompanionError, catalog.CatalogError, editor.EditError) as error:
        print(f"cadenza: {error}", file=sys.stderr)
        return 2
