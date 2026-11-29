# Cadenza

Cadenza is a local-first music tagger with a persistent catalog, safe bulk editing, lyrics and
playlist tools, and a small built-in player. It is a fork of DAPSync with the SD-card/firmware
machinery removed and a catalog-first architecture in its place.

> **Status: early development (Phase 4).** The catalog, registry-driven full field editor, safe tag
> engine, hygiene tools, local and external MCP, player (including native mpv), grouped library
> browsing, standalone artist/album/track profiles with provenance, the taste-driven curation studio,
> Batch Desk, and the knowledge graph / Music Map all have passing automated tests and browser smoke
> coverage. Work on a copy of a library first and keep backups of anything you care about.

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

- A shared field registry drives the scanner, writer, CLI, MCP and Inspector: ~70 canonical fields
  across Identity, People, Album & release, Numbers & dates, Identifiers, Credits, Content, Spoken
  word, Technical and ReplayGain groups. Multi-value fields, numeric validation and per-format
  native keys (ID3 frames, Xiph/Vorbis comments, MP4 atoms including `trkn`/`disk` pairs and
  freeform atoms, APE and ASF) are defined in one place, so a field that can be read can also be
  written. Read-only fields such as `year` (derived from date), `playcount` (catalog-only) and
  `lyrics` (dedicated Lyrics panel) are visibly marked as such.
- **Music and audiobook libraries are separate.** Each root has a kind, switchable with
  `cadenza root kind <id> music|audiobook` or the library-kind toggle. Music libraries show narrator,
  author, series, volume, chapter and podcast fields only where relevant — never in music mode;
  audiobook libraries hide music-only analytics such as ISRC, barcode, MusicBrainz recording IDs,
  AcoustID, ReplayGain, BPM and DJ fields. Queries, stats, folders, groups, letters and highlights
  are all scoped to the selected library kind.
- Every write works on a hidden temporary copy: tags and the audio stream are re-read and verified
  before the file is swapped in. The original is backed up in the Cadenza data directory, outside
  the music folders, and each batch can be undone from the activity center.
- The Inspector's **Tags** panel shows registry-grouped fields for the current work set with mixed
  value markers, reset and multi-value support. The **Album** panel reads shared album values
  (album, album artist, date, genre, label, and more), applies them to the whole album in one
  undoable pass, and steps through fine-grained per-track values; the **Artist** panel shows cached
  facts with explicit fetch/enhance actions.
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
- Import lyrics at **album level (all tracks)** or for an **individual track**; the Inspector's
  Lyrics panel labels which scope it is applying to. Missing lyrics and imported batches are
  reported per track and are undoable.

### Opt-in artist, release metadata and cover art

- Album cards have **Fetch info & art**: a one-off lookup on MusicBrainz and the Cover Art Archive.
  Nothing is fetched automatically during scans, and results are cached locally with a visible
  freshness policy.
- The Inspector's **Artist** panel can fetch an artist identity (MusicBrainz), a short biography
  (Wikipedia), a Wikidata ID and a release-group discography, all cached with source links, license
  notes and fetch time. Select an artist to see facts and releases; enhancement never rewrites tags
  without a separate explicit edit.
- The preview dialog shows release facts, source links, license notes and cover attribution. The
  cover is embedded only when you click **Use cover on this album**, through the normal backup/undo
  pipeline. Cached facts never silently overwrite your tags.

### Playlists and player

- Build `.m3u8` playlists by searching the catalog, adding tracks, reordering and saving. Existing
  playlists can be reopened and edited; entries pointing at missing files are flagged.
- **Curation studio:** pick one or two seed tracks, choose a mode and adjust
  familiarity/adventure/hotness, then generate a deterministic draft with explanation chips. Hard
  constraints (artist cap, year range, exclude live/covers) hold without any AI; pin, swap, exclude
  and regenerate before playing or saving. The optional prompt parser runs locally and proposes only
  rules and a name — never file IDs or a track order. The frozen hotness policy uses local recent
  plays only: no chart fetching, scraping or injected chart sources.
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

### Music Map

- The **Music Map** builds a local graph from tags, albums, genres, playlists and your own links.
  Local edges are deterministic; MusicBrainz relationships and Wikidata influences are only read
  from the local cache after an explicit, attributed refresh. Nothing here writes tags.
- Expand a node on the canvas, pin useful hubs, hide a misleading edge, or add a user link with a
  local note. Every edge shows its relation, source, evidence, confidence and fetch date; hidden
  edges stay hidden through rebuilds and searches.
- BFS degree buckets and weighted best-path search support **only my library**, **known graph** and
  **mixed** modes. Six Degrees returns several edge-disjoint paths with reason chips, step-by-step
  explanations, and a local-track draft you can play, reorder, remove from, or save as a playlist.

### Hygiene and activity

- The Hygiene page previews OS metadata, temporary files, rip logs, orphan `.lrc` files and empty
  folders. Its **Tag frames** tab previews download sources, website links, downloader names,
  promotional text and empty custom frames across the whole library. Nothing is deleted outright:
  selected items are backed up and can be restored.
- Long operations (scans, imports, bulk edits, cleanup) report progress and can be cancelled from
  the Activity center, which also lists undoable operations.

### Batch Desk

The **Batch Desk** page follows Scope → Job → Preview → Run → Review. Scope comes from catalog
filters or the Library work set and is grouped by library root and kind. Jobs use the same writable
registry fields, support multi-values and clearing, and are validated before any file is touched.
The preview shows current → planned values per file; a run writes through the backup/undo pipeline,
and every operation is available for undo in Review and Activity.

### MCP

Install the optional extra (`pip install -e '.[mcp]'`) and point an MCP host at the local stdio
server:

```json
{ "command": "/absolute/path/to/python", "args": ["-m", "cadenza", "mcp"] }
```

The server exposes read-only catalog, search, playlist, hygiene preview, bounded profile and graph
neighbour/path/explain tools. Write tools only return a proposal id; the change happens after you
approve it in **Settings → Model Context Protocol**, using the normal backup/undo system. Graph
writes, metadata refreshes, playlist drafts and alias corrections follow the same approval path and
are recorded with an undo operation. Every call, including the connecting host name, is recorded in
the local audit trail with secret-shaped arguments masked. Host identity is informational and never
grants write access.

Cadenza can also connect to **external MCP servers** from the same panel. Servers start disabled;
tools are cached only when you explicitly refresh them, and disabling a server removes its tools from
the registry view immediately. Stdio and Streamable HTTP transports are supported, with per-server
allow/deny lists. Secrets must be `{env:NAME}` placeholders resolved only at connection time;
exports and UI displays mask anything secret-shaped. External tools may call read operations, but
all writes still queue the same local approval, audit and undo records. Agent workflows for alias
normalisation, bounded profile summaries/cache refreshes and seeded playlist drafts use deterministic
local rules: no file IDs, tag values or final track order are taken from a model.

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

1. Open **Library** and add a music folder in the workspace toolbar, then press **Scan**. Roots,
   view tabs and quick filters live in that one toolbar at every window size; the A–Z bar and
   grid/list controls stay with the results. The only left column is the app navigation sidebar.
2. Search and double-click a track to play it. Switch between Tracks, Folders, Artists, Albums and
   Discover without losing your selected tracks: the **work set** persists across the workspace.
   Group cards load their tracks into the work set on a single click; double-click plays them.
   Toggle **Music / Audiobooks** in the workspace header to switch library kind; fields and all views follow it.
3. Use the **Inspector** on the right for Details, Album, Artist, Tags, Art, Lyrics and Taste; drag
   its left divider to resize it (double-click resets) or detach it into a larger dialog. The
   collapsed sidebar is 54px wide. Tags show a `mixed` marker for fields that
   differ across the work set, and only fields you change are written. Album shows shared values and
   a per-track stepper; Artist fetches and caches external facts on request. Artwork and lyrics are
   previewed with attribution or LRCLIB source before an explicit write. **Batch Desk** previews
   bulk jobs before writing, **Playlists** builds `.m3u8` files and **Hygiene** previews clutter and
   tag-frame cleanup; all batch operations appear in **Activity**.
4. Keyboard flow: **Ctrl/Cmd+1–6** switches pages (Library, Batch Desk, Playlists, Hygiene,
   Settings, About), **Ctrl/Cmd+B** collapses the sidebar, and `I` / `E` / `C` / `L` / `T` open the
   Inspector's Details / Tags / Art / Lyrics / Taste tabs. The table supports arrow keys, Shift/Ctrl
   selection and Enter to play.
5. The core writes its catalog and backups to `~/.cadenza` (override with `CADENZA_HOME`); the
   exact catalog path is shown in Settings and in `cadenza ping`.

For UI work without Rust, run `npm run bridge` and `npm run dev` in two terminals in `app/`, then
open <http://localhost:1420>.

---

## Command line

The same core is available without the desktop app:

```
python -m cadenza root add /path/to/music                 # --kind music|audiobook
python -m cadenza root list
python -m cadenza root kind 1 audiobook
python -m cadenza scan --verbose
python -m cadenza stats
python -m cadenza query "Abbey Road" --limit 20 --sort album

python -m cadenza tags show /path/to/music --filter beatles
python -m cadenza tags set /path/to/music "Artist/Album/01 - Song.mp3" --genre Rock --date 1969
python -m cadenza cover set /path/to/music "Artist/Album/01 - Song.mp3" --image art.png --folder
python -m cadenza undo

python -m cadenza backup export --path catalog-backup.zip
python -m cadenza backup info catalog-backup.zip
python -m cadenza backup restore catalog-backup.zip --root-map /old/music=/new/music

python -m cadenza playlist new /path/to/music "Jazz" --genre Jazz
python -m cadenza playlist validate /path/to/music
python -m cadenza serve                  # JSON-lines RPC used by the desktop app
```

`--database PATH` selects a different catalog file. `python -m cadenza --help` lists everything.

---

## Architecture

- **`cadenza/` (Python)** — SQLite catalog, incremental scanner and FTS search (`catalog.py`),
  shared canonical field registry (`fields.py`), format-aware multi-value tag reader (`tag_io.py`),
  safe tag/cover edit engine (`editor.py`), lyrics (`lyrics.py`), playlists (`playlists.py`),
  hygiene (`cleanup.py`), profiles and cached provenance (`profiles.py`), deterministic playlist
  curation (`curator.py`), opt-in artist/release metadata (`metadata.py`), path safety (`paths.py`),
  and a JSON-lines RPC server (`rpc.py`).
- **`app/src-tauri/` (Rust)** — Tauri 2 shell. Starts the core as a sidecar, relays requests and
  progress events, and provides native dialogs and window effects.
- **`app/src/` (React + TypeScript)** — typed RPC client, store and pages. No direct filesystem
  access from the UI.
- **Data directory** — `~/.cadenza` or `$CADENZA_HOME`: `catalog.sqlite3` (WAL), `backups/`
  (one folder per operation with a manifest), `exports/` (portable catalog archives) and
  `crash.log`. Backups are never written into a music folder.

The registry is the single source of truth: format aliases are generated from it, `tag_values` stores
every value (including multi-values) for queries and edits, and the UI asks the core for registry
fields filtered by library kind. Lyrics remain a dedicated engine so a generic bulk clear cannot
erase an embedded or sidecar lyric.

---

## Roadmap

The full ordering and acceptance criteria live in [docs/FORK_DESIGN_BRIEF.md](docs/FORK_DESIGN_BRIEF.md).
Landed so far: catalog foundation, pristine-tag hygiene, local MCP server with approval flow,
two-player playback (HTML audio and optional mpv), grouped library browsing with taste signals,
the shared full-field registry with music/audiobook separation, standalone artist/album/track
profiles with cached provenance, opt-in metadata with provenance, the deterministic curation studio,
the Batch Desk with scope insights, the Music Map with sourced edges and playable paths, and the
external MCP client with agent workflows and audited, undoable writes. M10 hardening is complete:
cover detection/backfill, compilation credits, explicit dislike, profile layout/links and Music Map
readability were fixed, with cross-platform CI, installer smoke tests and documented performance
baselines. M11 has started with raw/custom text-frame editing: the Inspector now reads, previews,
backs up and undo-writes user-defined TXXX, WXXX, MP4 freeform, Vorbis, APE and ASF frames, while
known fields stay in the Tags panel. The Name panel adds template-based file renaming and
filename-to-tag parsing with the same read-only preview, collision checks, backup and one-step
undo; renames update catalog rows in place so likes, play counts and graph identity survive.
The Hygiene page now includes saved local regex rules and a deterministic garbage-score filter:
each rule proposes a value change that is always shown as a read-only diff before it is written
through the normal tag editor, with one backup and one undo per batch. Opt-in Last.fm, Discogs and
AcoustID adapters are off by default: keys are `{env:NAME}` placeholders only, lookups are explicit
and cached with full provenance, and any tag change is previewed as a diff before an approved write.
A portable backup format is now available in Settings and on the CLI: it exports allow-listed catalog
rows and cached images as a versioned zip, masks any literal secret, previews before an explicit
restore, supports root remapping and never touches music files. A synthetic 100k-track benchmark
now measures the path walk, first scan, incremental rescan and paged queries against the M2 targets.
The chart/hotness policy is frozen to local recent plays, so the M11 technical backlog is complete.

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
from Linux. The `Build installers` workflow produces unsigned Linux x64, macOS arm64 and Windows
x64 artifacts when tagged with `v*`. The `CI` workflow runs Python and frontend checks on Linux,
macOS and Windows for pushes and pull requests.

After a local build, validate the bundle and frozen core with:

```
python scripts/smoke_installer.py \
  --bundle-dir app/src-tauri/target/<target>/release/bundle \
  --sidecar app/src-tauri/binaries/cadenza-core-<target>
```

---

## Tests

```
python -m pytest -q
npm --prefix app run typecheck && npm --prefix app run build
cargo check --manifest-path app/src-tauri/Cargo.toml   # after scripts/build_core.py
python scripts/perf_report.py --tracks 200             # see docs/PERFORMANCE.md
python scripts/perf_report.py --tracks 100000 --generator synthetic --no-graph
```

The Python suite generates small MP3 fixtures with `ffmpeg`, Mutagen and Pillow. It includes
regression checks that no firmware paths or vendored device modules remain in the runtime, plus a
60-track end-to-end scan/query/graph regression. UI testing uses the real library at
`/run/media/mat/500GB/Albums` added as a catalog root, not mock files.

---

## License and safety

GPL-3.0-or-later. Cadenza is an independent fork of DAPSync and is not affiliated with any audio
hardware maker. Do not use it to scrape copyrighted lyrics or audio, and do not point it at a
library you cannot afford to replace. Every write is backed up and every batch is undoable from
the Activity center or with `python -m cadenza undo`.
