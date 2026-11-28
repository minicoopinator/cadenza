# Cadenza

Cadenza is a local-first music tagger with a persistent catalog, safe bulk editing, lyrics and
playlist tools, and a small built-in player. It is a fork of DAPSync with the SD-card/firmware
machinery removed and a catalog-first architecture in its place.

> **Status: early development (Phase 3).** The catalog, safe tag engine, hygiene tools, MCP server,
> player (including native mpv), and grouped library browsing all have passing automated tests and
> browser smoke coverage. The knowledge graph, taste-driven playlist studio, and full artist pages
> described in the [design brief](docs/FORK_DESIGN_BRIEF.md) are still to come. Work on a copy of a
> library first and keep backups of anything you care about.

Contents: [Features](#features) · [Getting started](#getting-started) · [Command line](#command-line) ·
[Architecture](#architecture) · [Roadmap](#roadmap) · [Building](#building) · [Tests](#tests) ·
[License and safety](#license-and-safety)

---

## Features

### Persistent catalog with incremental scans

- Add music folders as **library roots**. Cadenza stores tracks in SQLite (with FTS5 when your
  SQLite build supports it), so searching a large library does not re-read the files.
- A scan compares each file's path, size, modified time, creation time and the parser version.
  **Adding 20 files to a 60,000-track library parses 20 files, not 60,000.** Changed files are
  re-read; files that disappeared are marked missing instead of being deleted from history.
- Search across title, artist, album and filename with paging and sorting. Track rows include
  genre, year, track/disc numbers, duration, bitrate, cover/lyrics flags and taste signals.
- The Library page has five view modes: a dense **Tracks** table, a **Folders** tree with breadcrumbs,
  **Artists** and **Albums** grids/lists with cover art, and **Discover** with latest added albums,
  most played and recently played. Grouped views have A–Z navigation and server-side paging, so
  large libraries never load every row into the browser.
- Filters cover liked, has cover, has lyrics, minimum rating and minimum plays, plus free-text
  search and library-root selection. Sorts include added, plays, recently played, rating and likes.
- Track feedback (plays, skips, likes/favorites) is stored in the catalog and survives tag
  refreshes, ready for taste-aware recommendations. Likes can be set, unset, or cleared back to
  “no opinion” without touching files. Ratings are tag-backed, so they survive a full rescan.

### Tags and artwork

- Edit title, artist, album artist, album, genre, date, disc/track numbers, plus narrator, series,
  series part and volume for spoken-word libraries. Values can be multi-valued and are read from
  ID3, Vorbis comments, MP4 atoms, APE and ASF where Mutagen supports them.
- Every write works on a hidden temporary copy: tags and the audio stream are re-read and verified
  before the file is swapped in. The original is backed up in the Cadenza data directory, outside
  the music folders, and each batch can be undone from the activity center.
- Multi-select bulk edits apply one field change to many tracks in one undoable operation. The Tag
  editor can be opened from an artist or album card to select that whole group at once.
- Ratings (0–5) are written to the file with a backup, and can be set from the library table or in
  a bulk edit. Like/unlike is a catalog-only signal and never rewrites a file.
- Cover art can be embedded, written as `cover.jpg` beside the audio, or both. A square preview
  shows the artwork before it is saved. Existing covers can be resized in one batch.

### Lyrics

- Read and write embedded lyrics (ID3 USLT, Vorbis `LYRICS`, MP4 `©lyr`) and `.lrc` sidecars,
  in plain or synced form. Choose embedded, sidecar or both.
- Optional, opt-in lookup on [LRCLIB](https://lrclib.net) for one track or for every track missing
  lyrics. Results are shown in a preview dialog before anything is saved; lookups send only the
  metadata needed to find a match. The Library page's **Fetch lyrics** action opens the same preview
  for the selected track.
- Missing lyrics and imported batches are reported per track and are undoable.

### Opt-in release metadata and cover art

- Album cards have **Fetch info & art**: a one-off lookup on MusicBrainz and the Cover Art Archive.
  Nothing is fetched automatically during scans, and results are cached locally with a visible
  freshness policy.
- The preview dialog shows release facts, source links, license notes and cover attribution. The
  cover is embedded only when you click **Use cover on this album**, through the normal backup/undo
  pipeline. Cached facts never silently overwrite your tags.

### Playlists and player

- Build `.m3u8` playlists by searching the catalog, adding tracks, reordering and saving. Existing
  playlists can be reopened and edited; entries pointing at missing files are flagged.
- A bottom player bar queues tracks from the library or a playlist and records plays, skips and
  likes back into the catalog. It has two providers: the platform's HTML audio element (default),
  and an optional native mpv satellite for formats the browser cannot decode. Enable mpv in
  **Settings → Playback engine**; point `CADENZA_MPV` at the executable if it is not on `PATH`.
  mpv only decodes audio: metadata, progress and listening history stay in the catalog. Seeking,
  volume and pause work through the same transport-independent controls.
- Both providers use two decks, so a track can be prepared while the current one finishes. Enable
  **Gapless handoff** for a seamless switch or set a **Crossfade** length (0–12 seconds) to overlap
  them. ReplayGain reads the file's own track/album tags with adjustable preamp, fallback and clip
  protection; Cadenza never writes these values back to your music. **Output device** lists the
  sinks exposed by the browser or mpv. **Media keys** maps play/pause, next, previous and stop in
  the desktop app; browser dev uses the Media Session API instead.
- Click the artwork or **Open full screen** for an immersive player: large cover art, an ambient
  visualiser, progressive karaoke-style lyrics from local embedded/LRC text, and tabs for the live
  queue and saved playlists. Reorder or remove queue entries, load a saved `.m3u8`, or save the
  current queue. `Esc` closes, `Space` toggles playback and the arrow keys seek 10 seconds.

### Hygiene and activity

- The Hygiene page previews OS metadata, temporary files, rip logs, orphan `.lrc` files and empty
  folders. Its **Tag frames** tab previews download sources, website links, downloader names,
  promotional text and empty custom frames across the whole library. Nothing is deleted outright:
  selected items are backed up and can be restored.
- Long operations (scans, imports, bulk edits, cleanup) report progress and can be cancelled from
  the Activity center, which also lists undoable operations.

### MCP

Install the optional extra (`pip install -e '.[mcp]'`) and point an MCP host at the local stdio
server:

```json
{ "command": "/absolute/path/to/python", "args": ["-m", "cadenza", "mcp"] }
```

The server exposes read-only catalog, search, playlist and hygiene preview tools. Write tools only
return a proposal id; the change happens after you approve it in **Settings → Model Context
Protocol**, using the normal backup/undo system. Every call, including the connecting host name,
is recorded in the local audit trail. Host identity is informational and never grants write access.

### Safety by default

- No silent tag writes: every batch is previewed or explicitly requested and has a backup.
- No firmware files, card detection, FAT/exFAT assumptions or device fetchers are part of the core.
- No required cloud service or AI API. An optional OpenAI-compatible local image server can be
  configured in Settings; generated images are never applied without review.

---

## Getting started

Requirements: Python 3.10+ with `pillow` and `mutagen`; for the desktop app, Node 20+, Rust stable
and the Tauri system libraries (WebView2/MSVC on Windows, WebKitGTK on Linux).

```
pip install pillow mutagen
cd app && npm install && cd ..
npm run tauri dev --prefix app        # or: cd app && npm run tauri dev
```

In development the Rust shell starts `python -m cadenza serve` from the repo. In a packaged build
it starts the frozen `cadenza-core` sidecar.

1. Open **Library**, type or browse to a folder of music and press **Add folder**, then **Scan**.
2. Search and double-click a track to play it. Use the Library's view tabs to switch between
   tracks, folders, artist/album grids and Discover; **Ctrl/Cmd+1–7** switches pages and
   **Ctrl/Cmd+B** collapses the sidebar.
3. Use **Tags** for bulk edits and artwork (including opening an artist or album card to select all
   of its tracks), **Lyrics** for lyrics, **Playlists** to build `.m3u8` files, and **Hygiene** to
   preview clutter. All batch operations appear in **Activity**. Album cards can fetch release facts
   and cover art on request; embed the cover only after reviewing its source and attribution.
4. The core writes its catalog and backups to `~/.cadenza` (override with `CADENZA_HOME`); the
   exact catalog path is shown in Settings and in `cadenza ping`.

For UI work without Rust, run `npm run bridge` and `npm run dev` in two terminals in `app/`, then
open <http://localhost:1420>.

---

## Command line

The same core is available without the desktop app:

```
python -m cadenza root add /path/to/music
python -m cadenza root list
python -m cadenza scan --verbose
python -m cadenza stats
python -m cadenza query "Abbey Road" --limit 20 --sort album

python -m cadenza tags show /path/to/music --filter beatles
python -m cadenza tags set /path/to/music "Artist/Album/01 - Song.mp3" --genre Rock --date 1969
python -m cadenza cover set /path/to/music "Artist/Album/01 - Song.mp3" --image art.png --folder
python -m cadenza undo

python -m cadenza playlist new /path/to/music "Jazz" --genre Jazz
python -m cadenza playlist validate /path/to/music
python -m cadenza serve                  # JSON-lines RPC used by the desktop app
```

`--database PATH` selects a different catalog file. `python -m cadenza --help` lists everything.

---

## Architecture

- **`cadenza/` (Python)** — SQLite catalog, incremental scanner and FTS search (`catalog.py`),
  format-aware multi-value tag reader (`tag_io.py`), safe tag/cover edit engine (`editor.py`),
  lyrics (`lyrics.py`), playlists (`playlists.py`), hygiene (`cleanup.py`), opt-in release metadata
  with provenance (`metadata.py`), path safety (`paths.py`), and a JSON-lines RPC server (`rpc.py`).
- **`app/src-tauri/` (Rust)** — Tauri 2 shell. Starts the core as a sidecar, relays requests and
  progress events, and provides native dialogs and window effects.
- **`app/src/` (React + TypeScript)** — typed RPC client, store and pages. No direct filesystem
  access from the UI.
- **Data directory** — `~/.cadenza` or `$CADENZA_HOME`: `catalog.sqlite3` (WAL), `backups/`
  (one folder per operation with a manifest), `crash.log`. Backups are never written into a music
  folder.

Multi-value fields and format quirks are being consolidated into a canonical field registry with
format adapters; the current editor field set is intentionally conservative until that work lands.

---

## Roadmap

The full ordering and acceptance criteria live in [docs/FORK_DESIGN_BRIEF.md](docs/FORK_DESIGN_BRIEF.md).
Landed so far: catalog foundation, pristine-tag hygiene, local MCP server with approval flow,
two-player playback (HTML audio and optional mpv), and grouped library browsing with taste signals
and opt-in metadata. Next:

1. Canonical field registry and raw-frame/multi-value editing, rename and parse-from-filename.
2. Full artist/album/track pages with attributed metadata from open sources (MusicBrainz, Wikidata,
   Wikipedia, Wikimedia Commons, Cover Art Archive, LRCLIB).
3. Taste learning and two-seed playlist curation with chart/hotness signals, graph paths and
   smart playlists.
4. MCP client and external agent/provider configuration.
5. Three-degrees/full mind-map views and the knowledge-graph explorer.

AI suggestions are always proposals; a deterministic engine applies only what the user approves.

---

## Building

```
pip install pillow mutagen pyinstaller
python scripts/build_core.py            # writes app/src-tauri/binaries/cadenza-core-<host-triple>
cd app && npm run tauri build
```

`scripts/build_core.py` uses the host Python and the host Rust target triple. **Windows installers
must be built on Windows or in Windows CI** — PyInstaller cannot cross-compile a Windows `.exe`
from Linux. The `Windows build` GitHub workflow produces an unsigned `Cadenza-windows-x64`
artifact when tagged with `v*`.

---

## Tests

```
python -m pytest -q
npm --prefix app run typecheck && npm --prefix app run build
cargo check --manifest-path app/src-tauri/Cargo.toml   # after scripts/build_core.py
```

The Python suite generates small MP3/FLAC fixtures with `ffmpeg`, Mutagen and Pillow. It includes
regression checks that no firmware paths or vendored device modules remain in the runtime.

---

## License and safety

GPL-3.0-or-later. Cadenza is an independent fork of DAPSync and is not affiliated with any audio
hardware maker. Do not use it to scrape copyrighted lyrics or audio, and do not point it at a
library you cannot afford to replace. Every write is backed up and every batch is undoable from
the Activity center or with `python -m cadenza undo`.
