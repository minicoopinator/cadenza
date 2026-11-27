import argparse
import sys

from . import __version__, core


def _fingerprint_args(sp):
    sp.add_argument("--firmware-version",
                    help="version string in scan.bin (default: keep the card's version, "
                         "or NeoPod v1.8.2 for a new card)")
    sp.add_argument("--scope", choices=("full", "audiobook-only"), default="full",
                    help="which folders the player fingerprint includes")


def human(size):
    if size is None:
        return "missing"
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024 or unit == "GiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


def cmd_inspect(args):
    info = core.inspect_card(args.card)
    print(f"Card:        {info.root}")
    print(f"File system: {info.file_system} ({'OK' if info.supported else 'not FAT32/exFAT'})")
    print(f"Free space:  {human(info.free_bytes)}")
    print(f".echo:       {'present' if info.has_echo else 'not created yet'}")
    for name, size in info.files.items():
        print(f"  {name:<11}{human(size)}")
    if info.caveat:
        print(f"Note: {info.caveat}")
    return 0


def cmd_sync(args):
    report = core.build(args.card, library=not args.covers_only, covers=not args.no_covers,
                        fingerprint=not args.no_fingerprint, dry_run=args.dry_run,
                        allow_unmounted=args.allow_folder, progress=print,
                        use_cache=not args.no_cache, rebuild_cache=args.rebuild_cache,
                        firmware_version=args.firmware_version, scope=args.scope)
    if report.cache_stats:
        c = report.cache_stats
        print(f"\nCache: {c['tracks_reused']} tracks reused, {c['tracks_read']} read; "
              f"{c['covers_reused']} covers reused, {c['covers_rendered']} rendered")
    extra = f", {report.chapters} chapters" if report.chapters else ""
    print(f"\n{report.tracks} tracks, {report.albums} albums, {report.artists} artists, "
          f"{report.playlists} playlists, {report.covers} covers{extra} "
          f"in {report.seconds:.1f} s")
    if report.playlist_problems:
        for name, count in report.playlist_problems.items():
            print(f"  playlist '{name}': {count} entries not found")
    if args.dry_run:
        print("Nothing was written (--dry-run).")
    else:
        print("Fingerprint recorded: the player should not rescan." if report.fingerprint_recorded
              else "No fingerprint recorded: the player will scan once.")
        print("Eject the card safely before putting it back in the player.")
    return 0


def cmd_check(args):
    matches, computed, stored = core.check_fingerprint(
        args.card, scope=args.scope, firmware_version=args.firmware_version)
    print("Match: the player will not rescan." if matches else
          "No match: the player will rescan (or the card has no fingerprint yet).")
    return 0 if matches else 1


def cmd_playlist_new(args):
    model, _ = core.load_model(args.card)
    paths = core.tracks_matching(model, args.artist, args.album, args.genre)
    if not paths:
        print("No tracks match.", file=sys.stderr)
        return 2
    target = core.write_playlist(args.card, args.name, paths, args.folder, overwrite=args.replace)
    print(f"Wrote {target} ({len(paths)} tracks)")
    return 0


def cmd_playlist_validate(args):
    model, _ = core.load_model(args.card)
    bad = 0
    for playlist in model.playlists:
        note = f"{playlist.unresolved} not found" if playlist.unresolved else "ok"
        bad += bool(playlist.unresolved)
        print(f"{playlist.name}: {len(playlist.tracks)} tracks, {note}")
    return 1 if bad else 0


def cmd_tags_show(args):
    from . import editor
    for relative, tags in editor.scan_tracks(args.card):
        if args.filter and args.filter.lower() not in relative.lower() + " ".join(tags.values()).lower():
            continue
        print(f"{relative}\n    " + " | ".join(f"{k}={v}" for k, v in tags.items() if v))
    return 0


def _matching(args):
    from . import editor
    rows = editor.scan_tracks(args.card)
    wanted = [r for r, tags in rows
              if (not args.where_album or tags["album"].lower() == args.where_album.lower())
              and (not args.where_artist or tags["artist"].lower() == args.where_artist.lower())
              and (not args.paths or r in args.paths)]
    if not wanted:
        raise core.CompanionError("no tracks match")
    return wanted


def _report(result):
    from . import editor
    print(f"Changed {len(result.changed)} file(s); {len(result.covers_written)} folder cover(s).")
    for relative, reason in result.skipped.items():
        print(f"  skipped {relative}: {reason}")
    if result.changed or result.covers_written:
        print(f"Backed up to {result.backup}. Undo with: neopod-companion undo")
        print("Run sync again so the player sees the changes.")
    return 1 if result.skipped and not result.changed else 0


def cmd_tags_set(args):
    from . import editor
    fields = {k: getattr(args, k) for k in editor.FIELDS if getattr(args, k) is not None}
    if not fields:
        raise core.CompanionError("give at least one field, e.g. --genre Jazz")
    wanted = _matching(args)
    return _report(editor.apply(args.card, {r: fields for r in wanted}))


def cmd_cover_set(args):
    from . import editor
    wanted = _matching(args)
    data = open(args.image, "rb").read()
    return _report(editor.apply(args.card, {r: {} for r in wanted}, cover=data,
                                embed=not args.no_embed, folder=args.folder))


def cmd_undo(args):
    from . import editor
    try:
        print(f"Restored {editor.undo(args.operation)} file(s).")
    except editor.EditError as error:
        raise core.CompanionError(str(error)) from error
    return 0


def cmd_serve(args):
    from . import rpc
    return rpc.serve()


def cmd_gui(args):
    try:
        from . import gui
    except ImportError:
        print("The window needs PySide6: pip install PySide6-Essentials", file=sys.stderr)
        return 2
    return gui.main()


def parser():
    p = argparse.ArgumentParser(prog="neopod-companion",
                                description="Prepare an SD card for NeoPod-based firmware.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("inspect", help="show the card's file system and .echo files")
    s.add_argument("card")
    s.set_defaults(func=cmd_inspect)
    s = sub.add_parser("sync", help="build library.db, covers.bin and scan.bin")
    s.add_argument("card")
    s.add_argument("--no-covers", action="store_true")
    s.add_argument("--covers-only", action="store_true")
    s.add_argument("--no-fingerprint", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--no-cache", action="store_true", help="read everything from scratch")
    s.add_argument("--rebuild-cache", action="store_true", help="discard the cache first")
    s.add_argument("--allow-folder", action="store_true",
                   help="allow a plain folder (testing); normally the card root is required")
    _fingerprint_args(s)
    s.set_defaults(func=cmd_sync)
    s = sub.add_parser("check", help="does the card's fingerprint match this computer's?")
    s.add_argument("card")
    _fingerprint_args(s)
    s.set_defaults(func=cmd_check)
    def selectors(sp):
        sp.add_argument("card")
        sp.add_argument("paths", nargs="*", help="relative track paths (default: use filters)")
        sp.add_argument("--where-album", help="only tracks on this album")
        sp.add_argument("--where-artist", help="only tracks by this artist")
    tg = sub.add_parser("tags").add_subparsers(dest="action", required=True)
    sp = tg.add_parser("show", help="list tracks and their tags")
    sp.add_argument("card")
    sp.add_argument("--filter")
    sp.set_defaults(func=cmd_tags_show)
    sp = tg.add_parser("set", help="edit tags on matching tracks (backed up, verified)")
    selectors(sp)
    from .editor import FIELD_LABELS, FIELDS
    for name in FIELDS:
        sp.add_argument(f"--{name.replace('_', '-')}", dest=name, help=FIELD_LABELS[name])
    sp.set_defaults(func=cmd_tags_set)
    sp = sub.add_parser("cover", help="set album art on matching tracks")
    sp = sp.add_subparsers(dest="action", required=True).add_parser("set")
    selectors(sp)
    sp.add_argument("--image", required=True)
    sp.add_argument("--no-embed", action="store_true")
    sp.add_argument("--folder", action="store_true", help="also write cover.jpg in each folder")
    sp.set_defaults(func=cmd_cover_set)
    sp = sub.add_parser("undo", help="undo the last tag/cover edit")
    sp.add_argument("operation", nargs="?")
    sp.set_defaults(func=cmd_undo)
    s = sub.add_parser("serve", help="JSON-lines RPC on stdin/stdout (used by the desktop app)")
    s.set_defaults(func=cmd_serve)
    s = sub.add_parser("gui", help="open the old Qt window (needs PySide6)")
    s.set_defaults(func=cmd_gui)
    pl = sub.add_parser("playlist").add_subparsers(dest="action", required=True)
    s = pl.add_parser("new", help="write an .m3u8 from an artist/album/genre")
    s.add_argument("card")
    s.add_argument("name")
    s.add_argument("--artist")
    s.add_argument("--album")
    s.add_argument("--genre")
    s.add_argument("--folder", default="Playlists")
    s.add_argument("--replace", action="store_true", help="overwrite an existing playlist (backed up)")
    s.set_defaults(func=cmd_playlist_new)
    s = pl.add_parser("validate", help="report playlist entries the library can't find")
    s.add_argument("card")
    s.set_defaults(func=cmd_playlist_validate)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return args.func(args)
    except core.CompanionError as error:
        print(f"neopod-companion: {error}", file=sys.stderr)
        return 2
