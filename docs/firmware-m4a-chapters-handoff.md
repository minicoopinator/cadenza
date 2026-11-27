# Firmware handoff: M4A voice tags and embedded chapters

Prepared from the NeoPod firmware source in
`/home/mat/Downloads/NeoPod-Fosi-DAP-Neo-Custom-Firmware/src` and the companion
implementation in this repository. **No firmware files were changed.** This is a
handoff for the firmware agent.

## 1. M4A voice tags: small, low-risk change

### Findings

- The v4 tag enum and library fields already exist:
  - `src/library/include/library/track_tags.h`: `TAG_NARRATOR`, `TAG_SERIES`,
    `TAG_SERIES_PART`, `TAG_VOLUME`.
  - `src/library/track_fields.c` already maps them to `LibraryTrack`
    (`narrator`, `series`, `series_part`, `volume`); the two numbers are capped
    with `capped_u16(track_fields_number(...))`.
- The only missing piece for MP4/M4A is the atom table in
  `src/library/tags_mp4.c:26-41`. It currently lists only title, artist, album
  artist, album, genre, date, disc and track.
- The existing `read_item()` / `read_value()` path handles literal `ilst` atoms.
  Dapsync writes `mvnm`, `mvin` and `volm` as literal four-character atoms, so no
  freeform `----` parser is required.
- Dapsync writes narrator as `©wrt` (Composer), series as `mvnm`, series part as
  `mvin` and volume as `volm`. Verified against mutagen output.
- **Important:** `mvin` and `volm` are written as UTF-8 decimal strings, not
  `trkn`-style binary numbers. `read_value()`'s `numeric=true` path reads a
  `be16` at `value + 2`, which is wrong for these atoms. Add them as
  `numeric=false` and let `track_fields_number()` do the conversion.

### Suggested patch

In `src/library/tags_mp4.c`, extend `ITEMS[]`:

```c
{"\xa9wrt", TAG_NARRATOR,    false},
{"mvnm",    TAG_SERIES,      false},
{"mvin",    TAG_SERIES_PART, false},
{"volm",    TAG_VOLUME,      false},
```

Also add `{"m4b", TAG_FORMAT_MP4}` next to `m4a` in
`src/library/track_tags.c:12-16` if `.m4b` files should be recognised by the
tagging layer. Confirm the audio HAL actually decodes the container before
treating `.m4b` as playable.

No `library.db` format change is needed. `series_part` and `volume` are stored
in EMDB v4 but are not displayed by the current UI; adding display is optional.

For MP3 parity, map ID3 `TPRO` to `TAG_VOLUME` in `tags_id3.c`. Do **not** use
`TXXX`: the firmware maps every `TXXX` frame to Title.

## 2. Embedded chapters: new feature, use a sidecar

### Findings

- There is no embedded chapter reader today. No `chpl`, `CHAP`, `CTOC`, `chpl`
  or `CHAPTER###` support exists in the firmware sources.
- Current chapter model:
  - A chapter is one ordered child track in a book folder.
  - `folder.track_count` is the chapter count.
  - `spoken_chapter_track()` maps chapter index → track index.
  - `/.echo/bookmarks.bin` is `EMBK`, 16-byte records with `key`, `track_key`,
    `position_ms`, `chapter` and flags; no chapter timestamps are stored.
  - `PlayerListStart` (`src/app/player.h:63-68`) has a queue position but no
    start offset, so playback cannot begin inside a file.
- EMDB v4's 128-byte header is already full: an 8-byte prefix plus 10 × 12-byte
  section entries. Adding a section means bumping to v5 and updating both
  firmware and every builder. A separate sidecar is cleaner and keeps v4
  compatibility.

### Companion output already implemented

Dapsync now writes `/.echo/chapters.bin` **only when embedded chapters are
found**; a stale file is removed when no chapters remain. Current firmware
ignores it, so this is backwards compatible.

The companion reads Nero/QuickTime `chpl` markers from `.m4a`/`.m4b` files at:

- `moov/udta/chpl` (what FFmpeg writes),
- `moov/udta/meta/ilst/chpl` (optionally wrapped in a `data` atom),
- `trak/udta/chpl` (fallback).

`chpl` timestamps are 100 ns units (`/10_000_000` for seconds). FFmpeg writes a
four-byte version/flags field, four reserved bytes and a **one-byte** count;
the companion also accepts a four-byte count variant. Only atom headers and the
small `chpl` payload are read, so large M4B audio data is not loaded.

### `chapters.bin` format (EMCH v1)

All integers are little-endian. The file may be padded by the card writer; use
the header fields to find the logical end, **not** the file size.

| Offset | Size | Type | Meaning |
|---|---:|---|---|
| 0 | 4 | `char[4]` | `EMCH` |
| 4 | 2 | `u16` | version = 1 |
| 6 | 2 | `u16` | header size = 20 |
| 8 | 4 | `u32` | record size = 16 |
| 12 | 4 | `u32` | chapter count |
| 16 | 4 | `u32` | total title-string bytes |
| 20 | 16 × count | records | see below |
| 20 + 16 × count | strings_size | UTF-8 | NUL-terminated titles |
| next 4 | 4 | `u32` | FNV-1a checksum of everything before it |

Record layout:

| Offset | Size | Type | Meaning |
|---|---:|---|---|
| 0 | 2 | `u16` | EMDB track index (same order as `library.db`) |
| 2 | 2 | `u16` | chapter index within that track |
| 4 | 4 | `u32` | chapter start, milliseconds from track start |
| 8 | 4 | `u32` | chapter duration, milliseconds |
| 12 | 4 | `u32` | absolute title offset in `chapters.bin` |

Validation: magic, version, both size fields, record table bounds, title offsets
inside the string area, and trailing FNV-1a. Reject the file and fall back to the
existing folder/chapter model if any check fails.

Reference implementation: `neopod_companion/chapters.py` (`parse_chpl`,
`read_chapters`, `encode`, `decode`) and `tests/test_chapters.py`.

### Suggested firmware implementation order

1. **Reader** — add `/.echo/chapters.bin` decode with the checks above. Keep it
   optional; absence means today's behaviour. Cache the decoded table in memory.
2. **Lookup** — given a track index and playback position, find the matching
   sidecar record by start/duration. Add helpers analogous to
   `spoken_chapter_track()` that return `(chapter index, start_ms)` instead of
   only a track.
3. **Playback** — extend `PlayerListStart` (or the player's resume callback)
   with a start offset. When resuming an embedded chapter, seek to its
   `start_ms`. Keep `bookmarks.bin` compatible: `position_ms` can remain an
   absolute position within the track, while `chapter` indexes the sidecar.
4. **UI** — when a sidecar record exists for the current position, show its
   title and `Chapter n of N`; otherwise use `folder.track_count` and ordered
   tracks as today. Add previous/next chapter actions that seek within the same
   file.
5. **Browse/resume** — use the sidecar count when a book has one file with
   embedded chapters; keep the existing `folder.track_count` path as fallback.
6. **Tests** — golden EMCH file, checksum and truncation rejection, one-file /
   many-chapter resume, chapter-relative seek, stale-file fallback, and a
   regression that a card with no `chapters.bin` behaves exactly as before.

### Scope and compatibility notes

- The sidecar is independent of the fingerprint scope in `scan.bin`; `.echo` is
  already skipped by the card fingerprint.
- Prefer keeping the existing `EMBK` record size and flags. If a new flag is
  needed to mark embedded chapters, add it without changing the 16-byte record.
- Dapsync still treats content type as path-derived (`Audiobooks`, `Audiobook`,
  `Podcasts`, `Podcast`, plus `Spoken`/`Books` for the audiobook fingerprint
  scope). Tags do not affect type.
- Dapsync now indexes `.m4b` alongside `.m4a`; only enable it in the firmware if
  the decoder supports that suffix.
