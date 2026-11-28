# Firmware handoff: playlist artwork and richer Recently Played

Prepared from the NeoPod firmware source in
`/home/mat/Downloads/NeoPod-Fosi-DAP-Neo-Custom-Firmware/src` and the companion
implementation in this repository. **No firmware files were changed.** This is a
handoff for the firmware work; the companion side is already implemented.

## 1. What the companion writes today

The companion now accepts artwork for a playlist (paste an image from Gemini or
another tool, choose a file, or generate one with a local OpenAI-compatible image
server) and stores it under `~/.neopod-companion/playlist-art/`. On **Build** the
art is rendered to the existing 128 px and 64 px RGB565 records and merged into
`/.echo/covers.bin`. No new file is written to the card.

The art is keyed by a namespace prefix so it cannot collide with album art:

```text
key = FNV-1a( "playlist" 0x1F + UTF-8(trimmed playlist name) )
```

- Initial value: `2166136261` (`0x811c9dc5`), prime `16777619` (`0x01000193`).
- The prefix is 9 bytes: 8 ASCII letters plus `0x1F`.
- Album art uses `FNV-1a(album artist + 0x1F + album title)`, implemented by
  `library_album_key()` in `src/library/library.c`.
- Reference implementation: `neopod_companion/playlist_art.py::playlist_key`
  and `tests/test_playlist_art.py`.

The key is derived from the playlist **name** at lookup time. Do **not** add a
cover field to `LibraryGroup`/`GROUP_RECORD`: EMDB v4's header is full and that
would force a v5 format bump. Renaming a playlist changes its key; the companion
stores art by name, so renamed playlists need the art picked again.

## 2. Showing art in the Playlists list

Current behaviour:

- `src/app/app_screens.c` maps Playlists to `BROWSE_PLAYLISTS`.
- `src/library/library_browse.c` returns a `BROWSE_ITEM_GROUP` with the group
  name as the label and no detail line.
- `src/app/browse_screen.c:row_icon()` returns `LIST_ICON_PLAYLIST`.
- `src/ui/list_view.c:draw_row_icon()` draws a small vector icon and
  `ListModel` (`src/ui/include/ui/list_view.h`) has an `icon` callback but no
  image callback.

Suggested change:

1. Add an image callback to `ListModel`, for example
   `bool (*image)(const void *context, int index, Image *image)` or return a
   `CoverState`. Keep `icon` as the fallback.
2. In `browse_screen.c`, when `query.kind == BROWSE_PLAYLISTS`, compute the
   playlist key from the group name and load the 64 px record through
   `covers_find()`/`covers_read()` (or add a key-based wrapper in
   `cover_cache.c`). On `COVER_MISSING`, draw the existing playlist icon.
3. In `list_view.c:draw_row_icon()`, if the image callback returns an image,
   draw it in `icon_area` instead of the vector glyph. The existing 64 px slot
   is already the right size for a row.
4. Avoid the current `cover_cache_load_half(position, album)` slot identity for
   playlists: row positions shift. Use the playlist key or group index plus a
   distinct namespace bit as the slot identity, or add a small keyed lookup
   cache. Keep album-loading unchanged.

No `library.db` or `covers.bin` layout change is needed. The firmware already
reads arbitrary keys from the EMCV table; it currently just always asks for
`library_album_key()` (`src/app/cover_cache.c:read_cover()`).

## 3. Expanding Recently Played to albums and playlists

Current behaviour:

- `src/app/recent_store.c` stores up to 64 **track indices** in
  `/.echo/recent.bin`, magic `REC1`, 8-byte header + `u16` entries.
- `src/app/recent_store.h` exposes only `tracks/count`.
- The Recently Played menu entry uses `BROWSE_ALBUMS` as its seed
  (`src/app/app_screens.c`) but `browse_screen.c` uses the recent store for the
  visible rows, so the rows are tracks with `LIST_ICON_RECENT` and durations.
- `src/playback/resume_state.c` records the active queue source, including
  `BROWSE_PLAYLIST_TRACKS` plus group/subject, but only for resume. It is not a
  history.

The companion deliberately does not write `/.echo/recent.bin`; that file is
firmware-owned. Firmware must record the extra history itself.

Two implementation paths:

### Minimal: derive rows from existing track history

- Map recent tracks to albums, newest first, dedupe, and display album rows.
  Artwork works immediately through `library_album_key()` and the 64 px cover
  path.
- Approximate playlists by scanning `LIBRARY_PLAYLISTS` groups for recent
  tracks and showing the most recently touched groups. This needs no format
  change but will mark playlists that merely share a song as recent.

### Proper: typed REC2 entries

- Keep reading `REC1` for existing cards. Add magic `REC2` with typed entries,
  e.g. `{u8 kind, u8 reserved, u16 id}` where kind is track, album or playlist.
- Record on play/queue-start: track always; album when the queue came from an
  album browse; playlist when `source.kind == BROWSE_PLAYLIST_TRACKS`.
- Cap the list, dedupe by `(kind, id)` and move the newest entry to the front.
- Make `BROWSE_RECENTLY_PLAYED` return typed `BrowseItem`s and give the browse
  screen a mixed row renderer: albums/playlists use the image callback above,
  tracks keep the duration detail line.
- Validate `id` against the corresponding library section at load time, exactly
  as `REC1` validates track indices today.

### Suggested order

1. Key-based cover lookup and the `ListModel` image callback.
2. Playlist art rows with icon fallback.
3. Typed recents for albums (small change, strong visual win).
4. Typed recents for playlists using the resume source.
5. Tests: no-`covers.bin` fallback, missing playlist key → icon, stale REC2 ids,
   REC1 compatibility, renamed playlist → no art, and a regression that the
   existing track-only Recently Played screen is unchanged when no new entries
   exist.

## 4. Companion-side notes

- The Art button lives on the Playlists page and is enabled once a name is
  typed, so art can be prepared before the first `.m3u8` save.
- Generated/previewed images are bounded before crossing the RPC channel; the
  accepted image is re-encoded to PNG locally and rendered to RGB565 by
  `cover_export.cover_record()` at Build time.
- Only `library.db`, `covers.bin`, `scan.bin` and optional `chapters.bin` are
  written to the card. `recent.bin` and `bookmarks.bin` remain untouched.
- The optional local image server is never contacted unless **Models** or
  **Generate** is pressed. It uses `GET /v1/models` and `POST
  /v1/images/generations` with `response_format=b64_json`; an optional bearer
  token is stored locally with the other settings.
