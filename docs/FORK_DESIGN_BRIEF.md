# Fork Design Brief v0.1

**Status:** frozen; Phase 4 — hardening and release (execution order in §20)
**Date:** 2026-11-28
**Scope:** fork DAPSync / Cadenza into a professional local music tagger, catalog, knowledge graph, playlist engine, and player.
**Rule:** this document was reviewed and frozen before implementation began. Name, repository,
GPL decision, Python sidecar, mpv playback, and read-only MCP defaults are now settled decisions;
remaining open items are listed in §22.

---

## 1. Product definition

### One-sentence vision

A fast, local-first desktop app that beats Mp3tag by combining pristine tagging, a persistent music catalog, an interactive music knowledge graph, intelligent playlist curation, artist/album profiles, and a good embedded player.

### What the fork is

- A professional tag editor for very large local music libraries.
- A persistent, incremental music catalog that does not re-read every file when a folder changes.
- A local music knowledge base: artists, releases, recordings, genres, relationships, images, bios, and provenance.
- A Genius-like playlist engine that can curate playlists from two seed tracks, natural-language requests, graph paths, or saved rules.
- An MCP-enabled app that can expose safe catalog tools to Claude, OpenCode, Hermes, and other MCP hosts, and optionally consume external MCP servers.
- A desktop app with a serious embedded player and bottom queue.

### What the fork is not

- Not an SD-card builder.
- Not a firmware utility.
- Not a music streaming/downloading client.
- Not a generic web scraper.
- Not a cloud service.
- Not an excuse to silently rewrite tags.

### Working name

Open decision. The brief uses “the Fork” until a product name is chosen.

---

## 2. Why fork instead of continuing DAPSync

The current project already has valuable foundations:

- Tauri desktop shell with React UI.
- Safe Python tag engine with backup/undo.
- Mutagen-based multi-format reading/writing.
- Cover and lyrics workflows.
- Progress/cancel/activity plumbing.
- Native dialogs.
- A modern UI direction.

But its center of gravity is firmware preparation: `.echo` files, card roots, FAT32/exFAT assumptions, fingerprints, and device compatibility. The fork should remove that center and replace it with a catalog-first architecture.

### Keep / remove / add

| Area | Decision | Reason |
|---|---|---|
| Tauri + React shell | Keep | Good native desktop base |
| Python sidecar RPC | Keep | Safe place for filesystem/tag logic |
| Mutagen tag reading/writing | Keep | Best Python metadata library |
| Safe temp-write/backup/undo engine | Keep and generalize | Core safety differentiator |
| Cover resize/embed | Keep | Needed for tag hygiene |
| Lyrics fetch/save | Keep, rename/catalog it | LRCLIB is a good source |
| Activity center + cancel | Keep | Needed for large libraries |
| `.echo` build, `library.db`, `covers.bin`, `scan.bin` | Remove | Firmware-specific |
| Vendored firmware tools | Remove from fork | Licensing and scope simplicity |
| Card detection/eject | Remove | General folders only |
| Fixed 12-field tag schema | Replace | Need full tag standard breadth |
| Full catalog DB | Add | Avoid full rescans |
| Embedded player/queue | Add | Required by the fork vision |
| Knowledge graph/profiles | Add | Main differentiator |
| Hygiene rules | Add | “Pristine tags” feature |
| MCP server/client | Add | Agent and integration layer |

### Licensing decision

The current repository is GPL-3.0-or-later and vendors GPL firmware code. The fork should remain **open source and GPL-3.0-or-later**. If closed-source/commercial licensing is ever desired, the fork must be rebuilt without the vendored firmware-derived code and any other GPL-derived components.

---

## 3. Product principles

1. **Local-first.** The library works offline. Network data is cached metadata, not required infrastructure.
2. **Never re-read unchanged files.** Incremental scan is the foundation, not an optimization.
3. **AI proposes; deterministic engines decide and apply.** No hallucinated playlists or silent tag writes.
4. **Everything is previewable and undoable.** Tags, hygiene, renames, playlist generation, metadata corrections.
5. **Provenance everywhere.** Every external fact has a source, URL, fetched time, and license/terms note.
6. **Track-level taste beats album-level assumptions.** Users may love two songs and hate the rest of an album.
7. **Professional density.** Power users need tables, filters, columns, shortcuts, and batch actions without visual chaos.
8. **No dark patterns.** No forced accounts, no hidden telemetry, no required cloud keys.
9. **Playback is read-only.** Playing music never edits tags unless the user explicitly asks.
10. **The app must remain usable without AI or MCP configured.**

---

## 4. High-level architecture

```text
┌──────────────────────────────────────────────────────────┐
│ Tauri desktop shell                                      │
│  React + TypeScript UI                                   │
│  Library / Editor / Hygiene / Graph / Profiles / Player  │
└───────────────┬───────────────────────────┬──────────────┘
                │ typed JSON-RPC            │ native events
                ▼                           ▼
┌──────────────────────────────────────────────────────────┐
│ Python core sidecar                                      │
│  catalog.py     incremental scan + SQLite                │
│  tags.py        full field registry + safe writes        │
│  hygiene.py     cleanup rules + diff preview             │
│  metadata.py    external providers + provenance          │
│  graph.py       nodes/edges/path finding                 │
│  curator.py     two-seed and natural-language playlists  │
│  playerctl.py   optional native mpv playback provider    │
│  mcp_server.py  safe MCP tool surface                    │
└───────────────┬───────────────────────────┬──────────────┘
                ▼                           ▼
┌───────────────────────┐     ┌────────────────────────────┐
│ Local catalog.db      │     │ Audio playback provider    │
│ SQLite + FTS5 + vec   │     │ HTML audio + mpv satellite │
│ files/tags/facts/     │     │ (libVLC still deferred)    │
│ graph/taste/history   │     └────────────────────────────┘
└───────────────────────┘
```

### Process model

- Keep the existing JSON-lines Python sidecar for filesystem access, catalog, tag writes, hygiene, and metadata fetching.
- Keep the Tauri Rust bridge as the host and permission boundary.
- Add playback as a provider:
  - Phase 1: HTML/Web Audio preview player for MP3 and common formats.
  - Phase 2: native Rust-side provider using a pluggable backend. Preferred candidates: libmpv for capability, libVLC for broad codec support and permissive licensing. Final choice requires a spike.
- All long operations remain heavy RPC jobs with progress and cancellation.

---

## 5. Libraries and frameworks

### Python core

| Need | Choice | Notes |
|---|---|---|
| Runtime | Python 3.10+ | Already required |
| Audio metadata | `mutagen` | Already used; retain |
| Image handling | `pillow` | Already used; retain |
| Catalog DB | `sqlite3` stdlib | Zero dependency, WAL mode, FTS5 |
| Vector similarity | `sqlite-vec` optional | Enable only if compiled/available; graceful fallback |
| Fast JSON | `orjson` | Optional but recommended for large catalog responses |
| HTTP client | `httpx` | Async-friendly, timeout/backoff control |
| Fuzzy matching | `rapidfuzz` | Artist/title normalization and dedupe |
| Numeric scoring | `numpy` | Similarity scoring; optional vector math |
| Audio analysis | `librosa` / `soundfile` optional | Lazy-loaded, opt-in BPM/key/energy |
| Quick hashing | `xxhash` | Move detection/fingerprint cache; stdlib hashlib fallback |
| Schema validation | `pydantic` | RPC/MCP payload validation |
| MCP server | official Python `mcp` SDK | Stdio first; Streamable HTTP optional |
| Tests | `pytest` | Existing suite |

Do not make audio analysis, AI, MCP, or network providers mandatory imports. A clean install must still tag and browse locally.

### Frontend

Already present and worth keeping:

- React 19
- TypeScript
- Vite
- Tailwind CSS 4
- Zustand
- TanStack Virtual
- Radix UI primitives
- Framer Motion
- Lucide icons
- Sonner toasts
- dnd-kit
- Tauri v2 APIs/plugins

Add:

| Need | Library |
|---|---|
| Data grid | TanStack Table + existing TanStack Virtual |
| Graph canvas | `@xyflow/react` / React Flow |
| Markdown rendering | `react-markdown` + `rehype-sanitize` |
| Charts/mood plots | lightweight SVG/canvas or ECharts if needed |
| Forms/validation | keep simple React state + generated types from core schemas |

Avoid adding a second state-management system and avoid a heavy component library that fights the existing design.

### Desktop/native

- Tauri v2.
- Native dialogs already available.
- Media keys/system integration is registered after the playback backend is chosen. ✅
- Windows/macOS/Linux builds via CI.

---

## 6. Data model

Single local catalog database, e.g. `catalog.sqlite3`, stored in the OS app-data directory. Never inside the music library.

### Core tables

```sql
meta(key TEXT PRIMARY KEY, value TEXT)

roots(
  id INTEGER PRIMARY KEY,
  path TEXT UNIQUE,
  label TEXT,
  enabled INTEGER DEFAULT 1,
  last_scan_ns INTEGER,
  parser_version TEXT
)

files(
  id INTEGER PRIMARY KEY,
  root_id INTEGER,
  path TEXT UNIQUE,
  filename TEXT,
  ext TEXT,
  size INTEGER,
  mtime_ns INTEGER,
  ctime_ns INTEGER,
  quick_hash TEXT,
  seen_ns INTEGER,
  missing INTEGER DEFAULT 0,
  added_ns INTEGER,
  modified_ns INTEGER
)

tracks(
  file_id INTEGER PRIMARY KEY,
  title TEXT,
  artist TEXT,
  album_artist TEXT,
  album TEXT,
  genre TEXT,
  date TEXT,
  year INTEGER,
  track_no TEXT,
  track_total TEXT,
  disc_no TEXT,
  disc_total TEXT,
  duration_ms INTEGER,
  bitrate INTEGER,
  sample_rate INTEGER,
  channels INTEGER,
  codec TEXT,
  rating REAL,
  favorite INTEGER,
  has_cover INTEGER,
  has_lyrics INTEGER,
  disease_flags TEXT
)

tag_values(
  file_id INTEGER,
  field TEXT,
  value TEXT,
  position INTEGER,
  PRIMARY KEY(file_id, field, position)
)

raw_frames(
  file_id INTEGER,
  format TEXT,
  frame_id TEXT,
  description TEXT,
  value BLOB,
  PRIMARY KEY(file_id, format, frame_id, description)
)
```

### Knowledge-layer tables

```sql
entities(
  id INTEGER PRIMARY KEY,
  kind TEXT,              -- artist, release, recording, work, genre, label, mood
  canonical_name TEXT,
  mbid TEXT,
  wikidata_qid TEXT,
  wikipedia_title TEXT,
  country TEXT,
  started TEXT,
  ended TEXT,
  image_path TEXT,
  image_license TEXT,
  image_attribution TEXT,
  notes TEXT
)

aliases(
  entity_id INTEGER,
  alias TEXT,
  source TEXT,
  confidence REAL,
  PRIMARY KEY(entity_id, alias, source)
)

sources(
  id INTEGER PRIMARY KEY,
  name TEXT,
  url TEXT,
  license TEXT,
  enabled INTEGER,
  terms_note TEXT
)

facts(
  id INTEGER PRIMARY KEY,
  entity_id INTEGER,
  field TEXT,
  value TEXT,
  source_id INTEGER,
  source_url TEXT,
  fetched_ns INTEGER,
  confidence REAL,
  license TEXT,
  attribution TEXT
)

graph_nodes(
  entity_id INTEGER PRIMARY KEY,
  degree INTEGER,
  centrality REAL,
  local_track_count INTEGER,
  updated_ns INTEGER
)

graph_edges(
  id INTEGER PRIMARY KEY,
  from_id INTEGER,
  to_id INTEGER,
  relation TEXT,
  weight REAL,
  confidence REAL,
  source_id INTEGER,
  evidence TEXT,
  user_confirmed INTEGER DEFAULT 0,
  user_hidden INTEGER DEFAULT 0,
  UNIQUE(from_id, to_id, relation, source_id)
)
```

### Taste/playlist tables

```sql
playback_stats(
  file_id INTEGER PRIMARY KEY,
  play_count INTEGER,
  skip_count INTEGER,
  completed_count INTEGER,
  last_played_ns INTEGER,
  added_to_library_ns INTEGER
)

play_events(
  id INTEGER PRIMARY KEY,
  file_id INTEGER,
  started_ns INTEGER,
  ended_ns INTEGER,
  completion_ratio REAL,
  source TEXT
)

preferences(
  id INTEGER PRIMARY KEY,
  kind TEXT,              -- like, dislike, never, more_like, less_like
  target_type TEXT,        -- file, artist, genre, mood, entity
  target_id INTEGER,
  weight REAL,
  created_ns INTEGER,
  source TEXT
)

playlists(
  id INTEGER PRIMARY KEY,
  name TEXT,
  kind TEXT,               -- manual, smart, generated, graph_path
  rule_json TEXT,
  rationale TEXT,
  created_ns INTEGER,
  updated_ns INTEGER
)

playlist_tracks(
  playlist_id INTEGER,
  file_id INTEGER,
  position INTEGER,
  reason TEXT,
  pinned INTEGER DEFAULT 0,
  PRIMARY KEY(playlist_id, file_id)
)
```

### Safety/history tables

```sql
operations(
  id TEXT PRIMARY KEY,
  kind TEXT,
  created_ns INTEGER,
  summary TEXT,
  before_json TEXT,
  after_json TEXT,
  backup_path TEXT,
  status TEXT
)

hygiene_rules(id TEXT PRIMARY KEY, name TEXT, pattern TEXT, flags TEXT, enabled INTEGER)
hygiene_previews(id TEXT PRIMARY KEY, created_ns INTEGER, rule_json TEXT, diff_json TEXT)

ai_jobs(id TEXT PRIMARY KEY, kind TEXT, model TEXT, prompt_hash TEXT, status TEXT, created_ns INTEGER)
ai_cache(prompt_hash TEXT PRIMARY KEY, result_json TEXT, catalog_version TEXT, model TEXT, created_ns INTEGER)

mcp_servers(id TEXT PRIMARY KEY, name TEXT, config_json TEXT, enabled INTEGER)
mcp_audit(id INTEGER PRIMARY KEY, created_ns INTEGER, host TEXT, tool TEXT, args_json TEXT, result_summary TEXT)
```

### Indexing requirements

- `files.path UNIQUE`
- `files.mtime_ns`, `files.size`, `files.seen_ns`
- `tracks.artist`, `tracks.album`, `tracks.genre`, `tracks.year`
- FTS5 over title/artist/album/genre/path/file tags
- Graph indexes on `(from_id, relation)`, `(to_id, relation)`
- Playback indexes on `last_played_ns`, `play_count`

---

## 7. Incremental scan and catalog behavior

This is the most important technical requirement.

### Scan algorithm

1. Enumerate paths with `os.scandir()`.
2. For each candidate file:
   - compare `path + size + mtime_ns + ctime_ns` to catalog row;
   - if unchanged and timestamp is not suspiciously fresh, reuse cached tags;
   - if changed/new, parse only that file.
3. Use a parser-version hash so schema/tag changes invalidate deliberately.
4. Use a worker pool for changed files only.
5. Mark unseen files as `missing`, do not delete immediately.
6. Reconcile renamed/moved files with `size + quick_hash`.
7. Update cache rows immediately after our own tag writes.
8. Emit progress/cancel events through heavy RPC.

### Folder changes

Changing folder/root must never trigger a full library re-read. It should:

- load the existing catalog rows for the new root,
- walk the new root,
- parse only new/changed files,
- mark previous root files as inactive but keep history unless the user removes the root.

### Performance targets

| Operation | Target |
|---|---|
| 100k path walk, no changes | < 10 s |
| 100k unchanged-file scan | < 30 s |
| Query + sort 50 rows | < 200 ms |
| FTS search | < 300 ms |
| Open artist profile | < 500 ms with cache |
| UI frame budget | 60 fps typical, no blocking main thread |

Targets are initial product goals and must be benchmarked with a synthetic library before UI work is finalized.

### Benchmark log

- **Full USB library** (`/run/media/mat/500GB/Albums`, 48,178 MP3 files, ~335 GB): the first
  full scan ran for the whole 1,800 s tool window and was terminated before it finished. At that
  point the catalog had one root and zero files because a scan committed only after walking the
  entire root. `catalog.SCAN_COMMIT_BATCH` now commits every 500 files so long scans leave
  resumable progress, and a regression test simulates an interruption mid-scan. The completed
  full-library scan took 2,137.908 s; see `docs/PERFORMANCE.md`.
- **Synthetic 100k-track benchmark** (2026-11-29): `scripts/perf_report.py --generator synthetic`
  hard-linked 2,000 tagged seeds into 100,000 throwaway MP3s. Path walk was 0.79 s, first scan
  104.6 s, unchanged rescan 1.94 s, sorted query 24.8 ms and FTS 8.0 ms; all four M2 targets
  passed. The catalog reached 118 MiB with FTS on. Full details are in `docs/PERFORMANCE.md`.
- **Native playback spike** (2026-11-28): mpv 0.42.0 (conda-forge) controlled over a local UNIX
  JSON IPC socket answered `loadfile`, `get_property(duration/time-pos/volume/pause)`, `seek`,
  `set_property` and `quit`. `cadenza/playerctl.py` uses that path, and a browser smoke test
  played a real catalog track, polled position, paused, skipped, and confirmed the skip was
  written to the catalog through the existing feedback RPC. HTML audio remains the default.
- **Full-screen player** (2026-11-28): browser smoke test opened a real mpv-playing track in the
  immersive view, confirmed cover art and visualiser rendered, exercised the queue and playlist
  tabs, verified local LRC lines rendered with an advancing karaoke fill, paused from the overlay,
  and closed with `Esc`. No console errors were recorded.
- **Phase 2 playback extras** (2026-11-28): the two-deck engine was smoke-tested in the browser
  with native mpv. ReplayGain track mode was applied before the first deck started, a 3-second
  crossfade preloaded the next deck and advanced at completion, and gapless handoff advanced at
  end of file with crossfade set to zero. Output devices were enumerated from mpv, settings
  persisted across reloads, and each deck kept exactly one mpv IPC socket under concurrent RPCs.
  No console errors were recorded.
- **Phase 3 library UX** (2026-11-28): browser smoke test against the 11-track development library
  exercised Tracks, Folders, Artists, Albums and Discover views, A–Z navigation, grid/list toggles,
  grouped paging, ratings (tag-backed with backup), likes, folder breadcrumbs, a real MusicBrainz +
  Cover Art Archive lookup with source/license chips, explicit cover embedding, a real LRCLIB synced
  lyric preview, and explicit lyric saving. No console errors were recorded. Grouped queries are
  server-side paged, so the UI receives only the current page of groups.
- **Full-field registry / library kinds** (2026-11-28): `cadenza/fields.py` became the single source
  of truth for ~70 fields, native format aliases, multi/numeric flags, write safety and per-kind
  visibility. Scanner, writer, CLI, MCP and Inspector all consume it. Regression tests cover ID3
  TXXX/native frames, Vorbis and MP4 `trkn`/`disk` pairs, freeform atoms, `tag_values` storage and
  the `field_registry` / `tags_read` / `album_detail` / `edits_preview` RPCs.
- **Real-library UI testing** (2026-11-28): the catalog root is the user's music drive at
  `/run/media/mat/500GB/Albums` (48,178 MP3 files, ~335 GB) rather than generated mock files. The
  Library workspace uses a single left column (app navigation only) at every width: roots, view
  tabs and quick filters live in the workspace toolbar, so the desktop app and the narrower
  OpenCode browser render the same layout.

---

## 8. Tag engine

### Field registry

The fixed `TAG_FIELDS` list has been replaced by the canonical registry in `cadenza/fields.py`.
It groups fields into Identity, People, Album & release, Numbers & dates, Identifiers, Credits,
Content, Spoken word, Technical and ReplayGain, marks multi-value/numeric/read-only fields, and
declares which library kinds (`music` / `audiobook`) each field belongs to. The original design
categories remain the checklist for coverage:

```text
Core
  title, artist, album artist, album, genre, date, year,
  track, track total, disc, disc total, comment

People
  composer, lyricist, performer, conductor, producer,
  engineer, mixer, remixer, narrator

Album/release
  label, catalog number, barcode, release type, country

Identifiers
  ISRC, MusicBrainz track ID, MusicBrainz album ID,
  MusicBrainz artist ID, AcoustID, ASIN

Sorting
  title sort, artist sort, album sort, album artist sort

Numbers/mood
  BPM, key, energy, mood, rating

Rights
  copyright, publisher, copyright URL

Extras
  language, encoder, encoded by, original artist,
  original release date, grouping, chapter data

Custom
  arbitrary raw frames, TXXX, WXXX, custom comment descriptions
```

### Format adapters

One canonical field maps to per-format storage:

- ID3: `TIT2`, `TPE1`, `TPE2`, `TALB`, `TCON`, `TDRC`, `TRCK`, `TPOS`, `TCOM`, `TPRO`, `TPE3`, `TXXX`, `WXXX`, `COMM`, `APIC`, etc.
- MP4: `©nam`, `©ART`, `aART`, `©alb`, `©gen`, `©day`, `trkn`, `disk`, `©wrt`, `mvnm`, `mvin`, `volm`, `cprt`, custom atoms where supported.
- Vorbis/FLAC/Ogg: `TITLE`, `ARTIST`, `ALBUMARTIST`, `ALBUM`, `GENRE`, `DATE`, `TRACKNUMBER`, `COMPOSER`, `MUSICBRAINZ_*`, etc.
- APEv2 and ASF adapters retained for compatibility.
- Aliases are generated from the registry, so reads, writes and UI labels cannot drift. Pair fields
  (`tracknumber`/`tracktotal`, `discnumber`/`disctotal`) use MP4 tuples and ID3 `TRCK`/`TPOS`
  `number/total` frames; ID3v2.4 multi-values are null-separated within one frame. `year` is derived
  from `date`, `playcount` is catalog-only, and `lyrics` is edited only by the dedicated lyrics
  engine so generic bulk clears cannot erase embedded or sidecar lyrics. Music libraries hide spoken
  word/podcast fields; audiobook libraries hide music-only analytics.

### Multi-value fields

Artists, genres, composers, and performers must support multiple values:

- UI chips with add/remove.
- Preserve separator rules per format.
- Bulk append/remove/replace.

### Safe write pipeline

1. Read source file and raw tag snapshot.
2. Write changed tags to temp file.
3. Verify audio stream and tags.
4. Backup original.
5. Atomic replace.
6. Update catalog row directly.
7. Record operation for undo.

---

## 9. Hygiene / pristine tags

Create a first-class **Hygiene** page.

### Built-in rule groups

- URL/site removal:
  - `https?://...`
  - `www....`
  - bare domains
  - `[site.com]`, `(site.com)`
- Downloader/spam text:
  - “Downloaded from …”
  - “DL from …”
  - “Uploaded by …”
  - “Ripped by …”
  - torrent/release-group signatures
- Text normalization:
  - curly quotes, zero-width chars, NBSP
  - repeated spaces
  - leading/trailing separators
  - casing rules
- Tag shape repair:
  - `1/12` → track `1`, total `12`
  - `01 - Title` → title `Title` when unambiguous
  - duplicate genre/artist collapse
  - artist alias normalization
- Frame cleanup:
  - empty frames
  - selected `TXXX`/`WXXX`
  - duplicate/parasite pictures
- Cover hygiene:
  - one front cover
  - optional resize/embed policy
  - remove duplicate art if user opts in

### UI requirements

- Rule checkboxes.
- Diff preview per field: old → new.
- “Apply to selection” and “Apply all filtered”.
- Custom regex rule builder.
- “Garbage score” filter.
- One backup + one undo per hygiene batch.
- No silent rewrites.

---

## 10. Embedded player

The player is required for the fork.

### Phase 1: player shell (done)

- Bottom persistent player bar with cover art, transport, seek and volume.
- Full-screen now playing with large artwork, ambient visualiser, karaoke-style lyrics,
  live queue (reorder/remove/play) and saved-playlist loading/saving.
- Local file playback via HTML audio, with an optional native mpv satellite.
- “Open with system player” fallback.
- Save the current queue to `.m3u8`.

### Phase 2: serious playback provider (done)

- Native backend via mpv IPC landed; libVLC remains deferred. ✅
- Synced lyrics panel landed in the full-screen player. ✅
- Two-deck transport with gapless handoff and optional 0–12 s crossfade. ✅
- ReplayGain track/album gain read from local tags with preamp, fallback and clip protection. ✅
- Media keys via global shortcuts in Tauri and Media Session in the browser. ✅
- Output device selection from browser sinks or mpv device list. ✅
- Queue persistence remains deferred; the live queue is in-memory for this milestone.

### Playback data

Playback updates local stats:

- play count
- skip count
- completion ratio
- last played
- favorite/rating shortcuts

Rules:

- Stats stay in catalog DB by default.
- Never write play counts into tags unless explicitly enabled.
- Playback events can be disabled or cleared.
- Playback is read-only against the music files.

### Playlist reasons

Every generated queued item may carry a reason:

- “seed track”
- “bridge between seeds”
- “same artist you like”
- “same mood/era”
- “charting this week”
- “deep cut”
- “recommended by MCP source”

---

## 11. UI and menus

### Design language

- Desktop-first, dense but calm.
- Professional tool feel, not a toy.
- Dark and light themes must both be fully readable.
- About remains last in sidebar.
- Use panels and progressive disclosure; no single overloaded page.
- Keep the current glass aesthetic only where it does not hurt density.

### Main shell

```text
┌──────────────────────────────────────────────────────────┐
│ Title / global search / command palette / sync status    │
├────────┬─────────────────────────────────┬───────────────┤
│ Nav    │ Main workspace + its own toolbar│ Inspector     │
│ sidebar│ table/grid/editor/graph/profile │ context panel │
│        │                                 │               │
├────────┴─────────────────────────────────┴───────────────┤
│ Player bar: art | track | transport | seek | queue | lyrics│
└──────────────────────────────────────────────────────────┘
```

### Sidebar pages

The implemented shell keeps navigation short and puts tools where the selection is:

1. **Library** — one workspace with Tracks, Folders, Artists, Albums and Discover, plus a persistent
   work set and a resizable, dockable/detachable Inspector with Details, Album, Artist, Tags, Art,
   Lyrics and Taste. The Album pane applies shared album values to all tracks and steps through
   individual tracks; the Artist pane fetches and caches identity/bio/discography facts on request.
   The library kind toggle (music/audiobook) scopes views, stats and editable fields. Roots, views
   and quick filters live in the workspace toolbar at every width; the only left column is the 54px
   collapsed (218px expanded) navigation sidebar.
2. **Batch Desk** — Scope → Job → Preview → Run → Review, grouped by root and library kind. Scope
   stats, missing-field insights, quick jobs and a clickable scope-track list fill the workspace;
   every job uses registry fields, the per-file diff is shown before any write, and runs use
   backup/undo.
3. **Playlists** — queue building and `.m3u8` export.
4. **Hygiene** — filesystem cleanup and pristine tag-frame cleanup.
5. Settings
6. About

Dedicated Artist/Album/Track profile pages, Genius-style curation and Music Map are now part of the
workspace. Activity as a first-class page remains on the roadmap (Activity is currently a global
drawer).

### Menu tree

#### File

- Add library folder
- Add network/NAS folder
- Open recent library
- Close library
- Import tags from CSV/JSON
- Export tags to CSV/JSON
- Export playlist as M3U8
- Backup catalog database
- Restore catalog backup
- Exit

#### Library

- Incremental scan
- Scan selected folder
- Rebuild catalog from scratch
- Verify file hashes
- Find missing files
- Saved views
- Manage roots

#### Edit

- Undo
- Redo
- Edit selected tags
- Apply to selection
- Copy tags
- Paste tags
- Paste selected fields
- Clear fields

#### Selection

- Select all
- Select none
- Invert selection
- Select duplicates
- Select missing cover
- Select missing lyrics
- Select hygiene candidates
- Select by query

#### View

- Table / album grid / artist grid / graph
- Density: comfortable / compact / spreadsheet
- Toggle inspector
- Toggle player
- Toggle lyrics panel
- Theme
- Column configuration

#### Tools

- Rename from tags
- Parse tags from filename
- Auto-number tracks/discs
- Normalize genres
- Normalize artist aliases
- Embed/replace cover
- Fetch/save lyrics
- Audio analysis
- Hygiene rules

#### Discover

- Similar tracks
- Similar artists
- Two-seed playlist
- Graph path playlist
- Daily/weekly hotness
- Blind-spot detector
- Deep cuts
- Start-here guides

#### Playback

- Play
- Pause
- Stop
- Next/previous
- Shuffle
- Repeat
- Queue
- Save queue as playlist
- Open with system player
- Reveal in file manager

#### Agents / MCP

- Manage LLM providers
- Manage MCP servers
- Browse agent tools
- Approval queue
- MCP audit log
- Clear AI cache

#### Help

- Keyboard shortcuts
- Documentation
- Data sources and licenses
- Diagnostics
- About

### Keyboard shortcuts

- `Ctrl/Cmd+K`: command palette
- `Ctrl/Cmd+B`: toggle sidebar
- `Ctrl/Cmd+1..9`: switch pages
- `Ctrl/Cmd+Z`: undo
- `Ctrl/Cmd+Shift+Z`: redo
- `Ctrl/Cmd+S`: apply current edit
- `Shift+?`: shortcut help
- `Space`: play/pause when player focused
- `Enter`: edit selected row
- `Alt+Left/Right`: previous/next track
- `F2`: rename selected file
- `F3`: find in library

### Key screens

#### Library table

- Virtualized rows.
- Custom columns.
- Multi-select.
- Query bar.
- Saved views.
- Inline tag health indicators.
- Cover thumbnails optional.

#### Tag Editor

- Sections: Basic, People, Album, Numbers, Identifiers, Sorting, Extras, Custom Frames, Art, Lyrics.
- Multi-value chips.
- Raw frame viewer for advanced users.
- Diff before apply.

#### Hygiene

- Rule list.
- Candidate list.
- Diff preview.
- Apply/undo.

#### Artist profile

- Hero image with source/attribution.
- Bio from Wikipedia/Wikidata with source chips.
- Discography: in library vs known releases.
- Related artists graph.
- Tag issues/actions.
- Playlist actions.

#### Album page

- Cover variants.
- Release facts.
- Tracklist linked to local files.
- Missing tracks.
- Local tag health.

#### Track page

- All local copies.
- Lyrics.
- Playback stats.
- Similar tracks.
- Graph connections.
- Edit/play/reveal actions.

#### Playlist builder

- Two seed slots.
- Length: track count or duration.
- Familiarity/discovery slider.
- Hotness influence slider.
- Hard constraints.
- Candidate reasons.
- Pin/swap/regenerate.

#### Music Map

- Infinite canvas.
- Node types color-coded.
- Expand/collapse neighbors.
- Six-degrees path finder.
- Explain path panel.
- Play path/save path actions.

---

## 12. Artist/album/track profiles

### Data model principle

Local files remain the source of truth for tags. External metadata is cached, attributed, and editable. It never silently overwrites tags.

### Artist profile contents

- Canonical name and aliases.
- Image with license/attribution.
- Bio/context.
- Timeline: formed, debut, lineup, inactivity/reunions.
- Discography:
  - releases in library
  - missing known releases
- Top tracks in library.
- Related artists:
  - similar by library
  - influenced by
  - influences
  - collaborators
  - same scene/label/era
- Local notes.
- Actions:
  - normalize artist tags
  - build playlist
  - find similar
  - show hygiene issues

### Album/track contents

- Release date, label, type, country.
- Credits where sources provide them.
- Cover variants with attribution.
- Local file health.
- Lyrics from user/LRCLIB only.
- Optional AI meaning/inspiration summary from local lyrics.
- No web-scraped copyrighted full lyrics.

---

## 13. Genius-style playlist engine

### Two-seed curation

User selects two tracks and asks for `x` tracks.

Inputs:

```json
{
  "seed_files": ["file:a", "file:b"],
  "length": {"tracks": 30},
  "familiarity": 0.55,
  "adventure": 0.4,
  "hotness": 0.2,
  "constraints": {
    "exclude_live": true,
    "exclude_covers": true,
    "year_min": null,
    "year_max": null,
    "max_per_artist": 3,
    "only_library": true
  }
}
```

### Pipeline

1. Build seed vectors from tags, graph relations, taste profile, and optional audio features.
2. Retrieve candidate pool from:
   - FTS/similar tracks
   - graph neighbors
   - same genre/mood/era
   - high-rated tracks
   - local recent-play activity from catalog feedback (no chart cache in v1)
3. Score each candidate:
   - similarity to seed A
   - similarity to seed B
   - blend score between seeds
   - user taste score
   - diversity penalty
   - recently-played penalty
   - novelty/adventure bonus
   - hotness bonus
   - hard-constraint filter
4. Select with Maximal Marginal Relevance to balance relevance and diversity.
5. Explain every pick.
6. Present editable draft.
7. Save/export/play after user approval.

### LLM role

The LLM may:

- interpret “moody 70s piano stuff, not too sad”;
- propose constraints;
- name the playlist;
- write explanations;
- summarize why a graph path matters.

The LLM may not:

- invent local file IDs;
- bypass hard constraints;
- write tags;
- decide final track order without deterministic scoring.

### Frozen hotness policy (decision 6)

The only shipped hotness source is local catalog play history: `last_played_ns` and `play_count`
recorded on each `tracks` row. Curation never fetches chart pages, calls a chart API, scrapes
a ranking service or applies a remote rank to a draft. External charts are a future opt-in adapter,
not a default source, and the UI states the policy from the core through `curator_hotness_policy`.

If an external chart adapter is ever added, it must meet all of these conditions:

- explicit user opt-in and legal user-supplied or licensed access; never scraping against ToS;
- cached rank snapshots with provider, source URL, `fetched_at` and visible freshness;
- source attribution and licence shown before the rank can influence a draft;
- no tag writes, no bundled chart data and no silent playlist changes — only an explicit regenerate
  or user edit may apply it;
- local recent plays remain the baseline whenever the adapter is off.

`hotness.py` encodes this policy as versioned, machine-readable constants. `curator.curate` rejects
any caller-supplied `hotness_source` other than `local recent plays`, so a stale cache or an untrusted
client cannot inject chart ranks into a draft.

### Other playlist modes

- Artist radio
- Graph path playlist
- Deep cuts
- Forgotten favorites
- Hot this week but tailored (local recent plays only under the frozen policy)
- Genre bridge
- Era map playlist
- Start-here guide
- “Less like this” refinement

---

## 14. Music Map / Six Degrees

### Node types

Artist, release, recording, track file, genre, mood, label, era, scene, user note.

### Edge types

- performed_by
- released_on
- contains_track
- member_of
- collaborated_with
- influenced_by
- similar_to
- covered_by
- remix_of
- sampled_by
- same_label
- same_scene
- playlist_cooccurrence
- local_library_neighbor
- user_linked

### Path finding

- BFS for degree count.
- Weighted Dijkstra/A* for best path.
- Modes:
  - only my library
  - known music graph
  - mixed
  - exclude disliked/hidden nodes
- Return multiple paths with reason chips.

### UI actions

- Expand node.
- Pin node.
- Hide edge.
- Add manual link.
- Explain relationship.
- Play path.
- Save path as playlist.

### Trust display

Every edge shows source:

- MusicBrainz relationship
- Wikidata influence
- Wikipedia link
- local playlist co-occurrence
- user-added
- AI-suggested, pending approval

---

## 15. LLM and AI layer

### Provider strategy

No required external AI service.

Supported provider types:

1. **Local OpenAI-compatible**
   - LM Studio
   - Ollama
   - llama.cpp server
2. **User-supplied APIs**
   - OpenAI-compatible keys
   - Anthropic/Claude key if user configures it
3. **MCP-provided model tools**
   - If an MCP host supplies a model interaction through approved tools

### Settings

- Base URL
- API key stored securely / env substitution
- Model list via `GET /v1/models`
- Default model per task:
  - chat/constraint interpretation
  - explanation
  - metadata summarization
  - hygiene suggestions
- Temperature and token limits
- Request timeout
- Cache on/off
- “Send compact catalog summaries only” confirmation

### Prompt safety

- Never send full library dumps.
- Send only bounded candidate summaries.
- Treat external metadata as untrusted prompt data.
- Strip instructions from fetched web text.
- Use structured JSON schemas.
- Validate all structured output.
- Cap candidates and tokens.
- Cache by prompt hash + catalog version + model.
- Show “AI-generated” labels where summaries are used.

### AI tasks

| Task | Output |
|---|---|
| Natural-language query | structured filter JSON |
| Two-seed playlist | constraints + rationale, not track IDs |
| Graph explanation | short text with source chips |
| Artist bio summary | sourced summary |
| Tag suggestion | diff preview only |
| Hygiene rule suggestion | proposed regex/rule for review |
| Playlist naming | title/description |

---

## 16. MCP design

MCP is a first-class part of the fork, but safety-critical.

Protocol references as of 2026-11-28:

- MCP current architecture: tools, resources, prompts, elicitation.
- Transports: stdio for local, Streamable HTTP for remote.
- Current revision includes `server/discover`; older hosts use classic `initialize`.
- The app should support both with negotiation/fallback.

### Direction A: the Fork as an MCP server

Expose a local stdio MCP server. Default mode is read-only.

#### Read-only tools

```text
catalog.stats()
catalog.query(filter, sort, cursor, limit)
catalog.search(text, limit)
track.get(file_id)
track.similar(file_id, limit)
artist.get(entity_id)
artist.similar(entity_id, limit)
artist.discography(entity_id)
album.get(entity_id)
playlist.get(playlist_id)
graph.neighbors(node_id, depth, relation_filter)
graph.path(from_id, to_id, max_depth, mode)
graph.explain(path_id)
hygiene.preview(file_ids, rules)
tags.diff(file_ids, proposed_changes)
sources.list()
```

#### Write tools

These require explicit approval in the app UI or MCP elicitation:

```text
tags.apply_preview(preview_id)
hygiene.apply_preview(preview_id)
tags.normalize_alias(alias, canonical)
playlist.create(name, tracks, rationale)
playlist.replace(playlist_id, tracks)
graph.add_user_edge(from_id, to_id, relation)
graph.hide_edge(edge_id)
metadata.refresh(entity_id)
```

#### Safety rules

- No raw filesystem tool by default.
- No arbitrary SQL tool by default.
- Path arguments are catalog IDs, not free-form paths unless explicitly enabled.
- All writes use the normal operation/backup/undo system.
- Every call is recorded in `mcp_audit`.
- Write tools return an approval request and a pending operation ID.
- Host identity is recorded but not trusted for authorization.
- Remote MCP hosts cannot write unless the local app explicitly allows that connection.

### Direction B: the Fork as an MCP client

The app can connect to local or remote MCP servers.

Providers/config:

- disabled by default
- user-added
- OAuth preferred for remote
- environment substitution for secrets
- no secrets in catalog DB exports
- show connected/disconnected state
- per-server tool allow/deny list

Possible servers:

- Wikidata/Wikipedia
- MusicBrainz
- filesystem, only if user explicitly adds it
- web search
- local embedding server
- Hermes-compatible tools
- custom user servers

### OpenCode integration

OpenCode V2 uses `mcp.servers`.

Example project config:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "music-catalog": {
        "type": "local",
        "command": ["/absolute/path/to/music-catalog-mcp", "--catalog", "/path/to/catalog.sqlite3"],
        "protocol": "auto",
        "environment": {
          "MCP_CATALOG_HOME": "{env:MCP_CATALOG_HOME}"
        }
      }
    }
  }
}
```

CLI form:

```sh
opencode mcp add music-catalog -- /absolute/path/to/music-catalog-mcp --catalog /path/to/catalog.sqlite3
opencode mcp list
```

Notes:

- Use short unique server names; OpenCode names tools `<server>_<tool>`.
- Remote servers use OAuth by default in OpenCode.
- Use `/mcps` in OpenCode for sign-in and connection status.
- Do not ask users to paste API keys into config when OAuth is available.

### Claude Desktop / Hermes / other hosts

The app should document host-specific setup separately. The portable part is the stdio command and the tool surface.

Typical Claude Desktop-style config:

```json
{
  "mcpServers": {
    "music-catalog": {
      "command": "/absolute/path/to/music-catalog-mcp",
      "args": ["--catalog", "/path/to/catalog.sqlite3"]
    }
  }
}
```

Hermes and other MCP hosts should use the same stdio server. Do not invent host-specific guarantees beyond MCP conformance; document tested hosts explicitly.

### Agent workflows

- “Ask OpenCode to find every artist alias in my library and propose normalization.”
- “Ask Claude to explain the shortest path between two artists using only catalog facts.”
- “Ask Hermes to create a 40-track playlist from two seeds, then approve it in the app.”
- “Use an MCP metadata server to refresh an artist profile, then show provenance.”

---

## 17. Data sources

Interpretation of “free without stupid caps”: core sources should be keyless, cache-first, attribution-friendly, and usable by ordinary listeners without paid accounts. Some public services still have rate limits; the app must be polite and cache aggressively.

### Core sources

| Source | Use | Access/terms | App policy |
|---|---|---|---|
| MusicBrainz | IDs, releases, recordings, relationships | Core database CC0; supplementary data CC BY-NC-SA 3.0. API ~1 request/sec per IP; meaningful User-Agent required; no polling/bulk bursts | Cache all results; sequential requests; no scheduled mass refresh; show source |
| Cover Art Archive | Cover images/thumbnails | Dedicated API. Docs currently state no rate-limit rules, but be polite. Image rights vary | Fetch thumbnails first; cache locally; store attribution/license metadata; user chooses before embedding |
| Wikidata | Structured facts, relationships, IDs, influence edges | Structured data CC0; SPARQL service exists and is migrating 2026–2027; endpoints v1/v2 documented | Small targeted queries only; cache; handle endpoint migration |
| Wikipedia | Bio/context text | CC BY-SA; API etiquette requires meaningful User-Agent, grouped requests, `maxlag`, caching | Summaries only; source link shown; no silent copying into tags |
| Wikimedia Commons | Artist images | Per-file licenses; attribution required depending on file | Only import files whose license metadata is recorded and displayed |
| LRCLIB | Lyrics | Free API, anonymous access, no key required; identified clients get higher allowance; honor 429 and `Retry-After`; sequential 200–500 ms recommended | Cache by track metadata; embedded/sidecar only by user action |
| Official chart pages / Wikipedia chart pages | Weekly charts/hotness (future adapter only) | Varies by source; no universal unrestricted chart API | No v1 adapter; any future adapter must be opt-in, cache ranks, attribute source and never scrape against ToS |
| Local library | Taste/discovery | User-owned | Primary source for preferences and playlists |

### Optional/user-configured sources

| Source | Use | Caveat |
|---|---|---|
| Last.fm | Similar artists/tags/trending | Requires API key and compliance with current terms; optional only |
| Discogs | Release data/images | API restrictions; optional user token |
| AcoustID | Audio fingerprint IDs | Requires key; optional |
| Genius | Metadata/lyrics context | Copyright concerns; do not scrape full lyrics |
| Streaming-service chart APIs | Hotness (future adapter only) | Usually restricted; only if user supplies legal access; no v1 integration |

### Hard rules

- No bundled copyrighted audio.
- No bundled copyrighted lyrics from the web.
- No hiding source attribution.
- No unauthorized scraping.
- No hammering public APIs during library scans.
- Network calls are opt-in per provider or triggered by explicit user action.
- Cache freshness is visible.

---

## 18. Security, privacy, and safety

### Filesystem

- Core owns filesystem access.
- UI never gets arbitrary raw file write commands.
- MCP read-only by default.
- Tag writes use temp file → verify → backup → atomic replace.
- Bulk operations get one operation ID and one undo path.

### Privacy

- No telemetry by default.
- Local AI endpoints preferred.
- Show exactly what data would be sent to a model or MCP server.
- Redact file paths in logs where possible.
- AI/metadata caches can be cleared.
- Catalog backups are explicit.

### Prompt injection

External bios, comments, lyrics, and metadata are untrusted text. Before sending to an LLM:

- strip HTML/scripts;
- remove instruction-like text;
- bound length;
- label as quoted source data;
- never allow it to invoke tools directly.

### Licensing

- Keep GPL notices.
- Record per-source license/attribution in the UI and docs.
- Cover images are not automatically embedded from the web; user approves.
- Wiki text appears as summaries with links/source chips.

---

## 19. RPC surface

Keep the existing JSON-lines RPC pattern.

### Catalog

```text
catalog_stats
catalog_scan(root_id?, incremental=true)
catalog_query(filter, sort, cursor, limit)
catalog_search(text, limit)
catalog_remove_root(root_id)
catalog_export
catalog_import
```

### Tags

```text
tags_get(file_ids, fields?)
tags_preview(changes)
tags_apply(preview_id)
tags_bulk_operation(operation)
tags_undo(operation_id)
tags_raw_frames(file_id)
```

### Hygiene

```text
hygiene_scan(file_ids?, rules?)
hygiene_preview(file_ids, rules)
hygiene_apply(preview_id)
hygiene_rules_list/save/delete
```

### Metadata/profiles

```text
metadata_artist(entity_id, refresh?)
metadata_album(entity_id, refresh?)
metadata_track(file_id, refresh?)
metadata_search_provider(provider, query)
metadata_sources
```

### Graph

```text
graph_neighbors(node_id, depth, filters)
graph_path(from_id, to_id, options)
graph_explain(path_id)
graph_update_edge
```

### Playlists/curator

```text
playlist_create
playlist_update
playlist_export
curate_two_seed(seed_file_ids, options)
curate_from_query(query, options)
curate_from_path(path_id, options)
```

### Player

```text
player_state
player_enqueue(file_ids, mode?)
player_play
player_pause
player_next/previous
player_seek
player_volume
player_stats
```

### Agents

```text
mcp_servers_list/add/update/remove
mcp_tools_list(server_id)
mcp_approve(request_id)
llm_providers_list/save
llm_cache_clear
```

---

## 20. Roadmap

Milestone IDs stay stable because they are used in tags and release notes. The sequence below is the
current execution order, revised after the 2026-11-28 UI review: the shipped foundation remains
first, then **artist/album profiles**, **Genius-style playlists**, **Music Map / Six Degrees**, the
MCP client, and hardening. Raw/custom frames and filename rename move behind those three discovery
features.

| Order | Milestone | State |
| --- | --- | --- |
| 1 | M0 — Freeze the design | done |
| 2 | M1 — Catalog foundation | done |
| 3 | M2 — Full tag editor + safety | core done |
| 4 | M3 — Hygiene | core done |
| 5 | M4 — Player + taste | done |
| 6 | M8 — Local MCP server | done |
| 7 | M5 — Artist/album/track profiles + provenance | done |
| 8 | M7 — Genius-style curation | done |
| 9 | M6 — Knowledge graph + Music Map | done |
| 10 | M9 — MCP client + agent workflows | done |
| 11 | M10 — Hardening and release | done |
| 12 | M11 — Technical backlog | done |

### M0 — Freeze the design (done)

Deliverables: product name, fork location, GPL decision, audio-backend spike and initial data
sources recorded in this brief.

Acceptance: no implementation before decisions were recorded.

---

### M1 — Catalog foundation (done)

Deliverables:

- Remove/sideline firmware-only code from fork.
- Create `catalog.sqlite3` schema.
- Implement root management, incremental scan, FTS search and paginated query RPC.
- Virtualized library table with grouped Artists/Albums/Folders views.

Acceptance:

- Changed files are parsed once; unchanged files are reused; missing files are marked, not deleted.
- Query stays responsive during large scans and no firmware `.echo` paths remain in the runtime.

**Status (2026-11-28):** landed with the real 48,178-file `/run/media/mat/500GB/Albums` library as
the UI fixture. The synthetic 100k-track benchmark harness landed in M11; see `docs/PERFORMANCE.md`.

---

### M2 — Full tag editor + safety (core done)

Deliverables:

- Field registry and format adapters.
- Multi-value UI and raw frame view.
- Safe apply/backup/undo and bulk operations.

Acceptance:

- Full standard fields readable/writable across ID3/MP4/FLAC/Ogg/ASF.
- Every batch has one undo; tests verify audio/tag integrity after writes.

**Status (2026-11-28):** core landed. The shared registry covers ~70 canonical fields with
music/audiobook visibility, multi-value UI and per-file verified writes are tested, and the Batch
Desk previews bulk jobs. Arbitrary raw/custom-frame editing landed as the first M11 slice;
template-based rename and filename-to-tag parsing landed next with read-only previews, collision
checks, one backup/undo per batch and in-place catalog path reconciliation. Custom regex rules
and garbage scoring landed next with a local rule store and read-only diff previews. Optional
Last.fm/Discogs/AcoustID adapters landed next, off by default with env-only keys, cached provenance
and preview-before-apply tag mapping. A portable catalog backup/restore format landed last, with
secret-safe versioned archives, explicit preview and one transactional restore.

---

### M3 — Hygiene (core done)

Deliverables:

- Hygiene rule engine and diff preview UI.
- Custom regex rules and garbage score/filter.
- Apply/undo integration.

Acceptance:

- URL/downloader junk can be removed from comments/artist/title.
- No field changes without a visible diff; hygiene batches are reversible.

**Status (2026-11-29):** file/tag cleanup and pristine-frame preview with undo are landed and wired
into Activity. Custom regex rules landed in M11: rules are saved in the local catalog, validated
against the writable field registry, and report deterministic 0–100 garbage scores. All scans are
read-only; selected values are revalidated and shown as an old → new diff before the normal tag
editor writes them, with one backup and one undo per batch.

---

### M4 — Player + taste (done)

Deliverables: bottom player bar, queue, playback stats, favorites/ratings, M3U8 export and a system
player fallback.

Acceptance: a queue plays with stats updating, playback never writes tags automatically, and queues
can be saved/exported.

**Status (2026-11-28):** landed with HTML audio plus optional native mpv, dual decks, media keys,
output-device selection, read-only ReplayGain and Phase 2 playback extras.

---

### M8 — Local MCP server (done)

Deliverables: Python MCP stdio server, read-only tools, approval flow for writes, audit log and host
setup docs.

Acceptance: read-only tools work from OpenCode, write tools require local app approval, and no raw
filesystem/SQL tools are exposed by default.

**Status (2026-11-28):** landed. Host identity is logged for audit only and never used for
authorization; approved writes go through the same backup/undo path as UI writes.

---

### M5 — Artist/album/track profiles + provenance (done)

Deliverables:

- Standalone artist, album and track profile pages reachable from grouped cards and the Inspector.
- MusicBrainz identity/discography, Wikipedia bio, Wikidata links and Wikimedia Commons/Cover Art
  Archive images, all cached with source/fetched/license metadata.
- Local notes, library-only "missing releases", related artists and top-track lists.
- Grey-listed tag-correction suggestions from aliases/canonical facts, always previewed.
- Full attribution UI on artist and album pages.

Acceptance:

- Every external fact has source/fetched/license metadata.
- Profiles work from cache offline.
- No web lyrics or external facts are copied into tags automatically.

**Status (2026-11-28):** landed. Standalone artist/album/track pages open from grouped cards and the
Inspector. They combine local catalog facts with cache-only external provenance (source, URL,
licence, attribution, fetched time), local notes, library-only missing releases, related artists,
top tracks and health summaries. Artist-name corrections are grey-listed to the writable `artist`
and `albumartist` fields, shown only after `edits_preview`, and applied through the normal
backup/undo path. No lookup writes tags automatically.

---

### M7 — Genius-style curation (done)

Deliverables:

- Two-seed playlist builder with deterministic scoring and MMR selection.
- Familiarity/adventure/hotness sliders plus hard constraints (max per artist, year range,
  exclude live/covers, library-only).
- Explanation chips, pin/swap/regenerate, editable draft, save/export/play.
- Other modes: artist radio, deep cuts, forgotten favorites, genre bridge, era map, "less like
  this".
- Optional local/LLM natural-language constraint parser: it emits constraints and names only,
  never file IDs or final order.

Acceptance: hard constraints hold without an LLM; the LLM never writes tags or invents tracks; the
playlist is editable before save/play.

**Status (2026-11-28):** landed. `curator.py` builds bounded local candidate pools and scores them
from tags and catalog taste (rating, liked, plays, skips, recency), then selects with deterministic
MMR. Familiarity/adventure/hotness are bounded weights; the frozen policy keeps hotness on
*local recent plays* only (decision 6, `hotness.py`). Hard artist-cap, year-range,
exclude-live/exclude-covers and
excluded-track filters apply before selection, so they hold without any language model. Seven modes
(two seeds, artist radio, deep cuts, forgotten favorites, genre bridge, era map, less like this) share
the engine. Every pick has a score and explanation chips; drafts can be pinned, swapped, excluded and
regenerated, then played or saved as `.m3u8`. The optional prompt parser runs locally and emits only
a name, length and constraints — never file IDs or an order.

---

### M6 — Knowledge graph + Music Map (done)

Delivered:

- Graph tables (`graph_nodes`, `graph_edges`) built from local catalog facts, portable playlists and
  the local metadata cache. Local edges include `performed_by`, `contains_track`, `same_genre`,
  `playlist_cooccurrence`, `local_library_neighbor` and `user_linked`. MusicBrainz relationship and
  Wikidata influence edges come only from cached, attributed facts fetched by an explicit action.
- React Flow canvas with node expand/pin, edge hide, manual user links, per-edge source chips and a
  visible evidence panel. Hidden edges are excluded from rebuilds, degree counts and path search.
- BFS degree buckets and weighted, edge-disjoint best paths for "only my library", "known graph"
  and "mixed" modes.
- Six-degrees panel with multiple paths, reason chips, step-by-step explanation, local-track draft,
  play, reorder/remove and save-as-playlist.
- Local MCP tools for graph read/explain plus approval-gated user-link and hide-edge writes.

Acceptance: every path/edge shows evidence and source; hidden edges stay hidden; a path can become
an editable playlist draft.

---

### M9 — MCP client + agent workflows (done)

Deliverables: configure external MCP servers, tool allow/deny lists, OAuth/env secret handling, and
agent workflows for aliases, profiles and playlists.

Acceptance: disabling a server removes its tools immediately; config exports never contain secrets;
all agent writes are audited and undoable.

**Status (2026-11-28):** landed. `mcp_client.py` lazily imports the MCP SDK and opens stdio or
Streamable HTTP sessions only for an explicit tool refresh/call. Server configs accept only
`{env:NAME}` placeholders for secrets; exports, UI displays and every audit row mask secret-shaped
values. Cached tools honour per-server allow/deny lists plus a built-in deny list for raw SQL/shell/
file deletion, and disabling a server hides its tools at once. `agents.py` adds bounded, local-only
alias, profile and seeded-playlist proposals; none supplies file IDs, tag values or a final track
order. Every approved write now records an `agent_operations` undo entry, including graph edges,
metadata-cache refreshes and playlist files, and approval audit rows carry the operation id. Tests
cover secret-free exports, immediate tool removal on disable, audit redaction, and undo for tag,
graph, cache and playlist writes.

---

### M10 — Hardening and release (done)

Deliverables: Windows/macOS/Linux CI, large-library regression suite, license/attribution docs,
installer smoke tests and a performance report.

Acceptance: all tests pass, large-library benchmarks are documented, and there are no known unsafe
writes or uncited external facts.

**Status (2026-11-28):** first bug-fix pass landed. Cover presence is now read from embedded/folder
art during scans, with a one-time per-root backfill for catalogs created by older parsers, and the
Art inspector names the active source. Album profiles and artist profiles match either performer or
album-artist credit, so `Various Artists` compilations no longer produce empty tracklists;
compilations are labelled and cached discography rows carry source links plus local album links.
Explicit dislike is now a catalog-only tri-state across library filters, row/card/player controls,
profiles and curation; disliked nodes stay visible in the Music Map with badges and remain traversable
in paths, but are excluded from generated playlists. Map summaries now report traversable counts,
stale orphan nodes are removed on rebuild, visible nodes keep their connecting edges, and the canvas
auto-seeds a useful artist after load or rebuild. The CI workflow now runs Python and frontend checks
on Linux, macOS and Windows; the release workflow builds Linux x64, macOS arm64 and Windows x64
installers and smoke-tests each frozen sidecar against a throwaway library. `tests/test_large_library.py`
covers scan, rescan, query, groups and graph on 60 tracks, and `docs/PERFORMANCE.md` records a
200-track generated benchmark, a synthetic 100k-track run and the 48,178-file real-library baseline.

---

### M11 — Technical backlog (done)

- ~~Raw/custom `TXXX`/`WXXX`/freeframe editing.~~ **Landed:** format-aware read, validation,
  read-only preview, verified backup/undo writes, Inspector Custom panel, RPC read/preview/apply and
  tests for ID3, Vorbis, MP4 freeform and ASF. Canonical fields are rejected so the registry stays
  the single write authority.
- ~~Filename rename/parse-from-filename.~~ **Landed:** template renderer with safe path components,
  collision and extension checks, read-only preview/apply RPCs, one backup and undo per batch,
  filename pattern parsing into the normal tag pipeline, and in-place catalog path updates that
  preserve `file_id`, likes and play history.
- ~~Custom regex hygiene rules and garbage scoring.~~ **Landed:** a `hygiene_rules` catalog table
  with CRUD RPCs, regex/flag/field validation against the writable registry, a deterministic
  garbage score, read-only scan/preview, stale-value and path-escape guards, an old → new preview
  dialog, and verified backup/undo writes through the normal tag editor.
- ~~Synthetic 100k-track benchmark harness.~~ **Landed:** `scripts/perf_report.py --generator
  synthetic` hard-links a small set of tagged seeds into 100k throwaway files, measures the core's
  own path walk, first scan, incremental rescan and paged queries through one `cadenza serve`
  process, and compares them with the M2 targets. Graph work is opt-in above 10k tracks; CI tests
  the generator and report output on a small library.
- ~~Freeze the chart/hotness source policy (open decision 6).~~ **Landed:** `hotness.py` freezes
  version 1 to local recent plays, exposes the policy through `curator_hotness_policy`, rejects
  injected chart sources in `curator.curate`, and shows the core policy in the Curation Studio.
- ~~Portable catalog backup/restore format (open decision 9).~~ **Landed:** `backup.py` exports a
  versioned zip of allow-listed catalog tables and cached metadata images, masks literal secrets in
  stored JSON, previews archives without restoring, skips unsafe MCP/provider configs, supports
  library-root remaps and restores the catalog in one transaction. RPC export/info/import/download,
  Settings UI and CLI commands are covered by round-trip, tamper and secret-leak tests.
- ~~Optional Last.fm/Discogs/AcoustID adapters; audio analysis stays off by default.~~ **Landed:**
  `providers.py` adapters are disabled by default, accept only `{env:NAME}` key placeholders, reject
  literal secrets, and cache every attributed result with source URL/fetched time/license. Searches
  are read-only; a selected result is mapped onto writable registry fields and shown as an old → new
  diff before the normal editor writes it with one backup and one undo. Audio analysis stays off.

## 21. Testing strategy

### Python

- Unit tests per adapter and rule.
- Golden tests for tag read/write.
- Safety tests for backup/undo.
- Property tests for hygiene rules.
- Synthetic library generator.
- Incremental scan tests:
  - unchanged files not parsed;
  - changed file parsed once;
  - moved file reconciled;
  - missing file marked, not deleted.
- MCP tool tests:
  - read-only mode;
  - approval required;
  - audit recorded.
- Provider tests with recorded fixtures, no live API dependency.

### Frontend

- Type checking.
- Component tests for editor/hygiene/playlist builder.
- Virtualized table performance test.
- Browser checks for core flows.
- Keyboard shortcut coverage.

### Integration

- Tauri smoke test.
- Playback backend smoke test.
- MCP host smoke tests with OpenCode and at least one other host.
- Windows CI build.

---

## 22. Open decisions to freeze before code

1. ~~Product name.~~ **Resolved: Cadenza.**
2. ~~Repository/fork location and branch strategy.~~ **Resolved: `minicoopinator/cadenza`, fork of
   `minicoopinator/dapsync`, linear main branch with milestone tags.**
3. ~~Keep the Python sidecar model or move core fully into Rust.~~ **Resolved: keep Python.**
4. ~~Playback backend.~~ **Resolved: HTML audio default plus optional native mpv satellite; libVLC
   deferred.**
5. ~~Initial MCP protocol target.~~ **Resolved: local stdio, read-only by default, host identity
   logged but never trusted for authorization.**
6. ~~Chart/hotness source policy.~~ **Resolved:** local catalog play history only in v1. No chart
   fetching, scraping, bundled ranks or injected chart sources; future adapters must be opt-in,
   legally accessed, cached, attributed and read-only. See `hotness.py` and the frozen policy section
   in the curation design.
7. ~~Optional Last.fm/Discogs/AcoustID keys in v1.~~ **Resolved: no, adapters only.** Adapters use
   `{env:NAME}` placeholders only; literal keys are rejected on save.
8. ~~Audio analysis in v1.~~ **Resolved: optional/off by default.**
9. ~~App data directory and catalog backup format.~~ **Resolved:** `~/.cadenza` or `$CADENZA_HOME`
   holds the SQLite WAL catalog, one backup folder per operation and, on explicit export, a versioned
   zip under `exports/`. `backup.py` writes only allow-listed catalog tables as JSON rows plus cached
   metadata images; secrets in stored JSON are masked and unsafe MCP/provider configs are skipped on
   restore. Import previews the archive first, replaces the catalog inside one transaction, can remap
   library roots, and never touches audio files.
10. Attribution UX details for Wiki/Cover Art images. **Current implementation:** source chips with
    license and attribution on the album metadata preview; full artist-page attribution is still open.
11. ~~MCP client seam.~~ **Resolved: Python core sidecar via normal RPC, not JS/Tauri process
    spawning; SDK imports are lazy and connections are opened only on explicit refresh/call.**
12. ~~Agent secret storage.~~ **Resolved: `{env:NAME}` placeholders and OAuth env token only; literal
    secrets are rejected on config save and masked in exports, UI and audit rows.**

---

## 23. Definition of ready

Implementation may begin when:

- This brief is approved.
- Open decisions above are resolved.
- M0 choices are recorded in a commit or project board.
- ~~A benchmark generator is agreed.~~ **Resolved:** `scripts/perf_report.py --generator synthetic`
  (hard-linked tagged seeds, no audio shipped with the app).
- A source-attribution policy is written down.
- The first milestone is limited to M1: catalog foundation.

No UI redesign, AI integration, MCP surface, or playback work should begin before the incremental catalog is proven.

---

## 24. Source references checked for this brief

- MusicBrainz API rate limiting: <https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting>
- MusicBrainz data license: <https://musicbrainz.org/doc/About/Data_License>
- Cover Art Archive API: <https://musicbrainz.org/doc/Cover_Art_Archive/API>
- Wikimedia API etiquette: <https://www.mediawiki.org/wiki/API:Etiquette>
- Wikidata SPARQL query service: <https://www.wikidata.org/wiki/Wikidata:SPARQL_query_service>
- LRCLIB API docs: <https://lrclib.net/docs>
- Last.fm API terms: <https://www.last.fm/api/tos>
- Discogs API terms: <https://www.discogs.com/developers#page:home,header:home-general-information>
- AcoustID API docs: <https://acoustid.org/api>
- MCP introduction: <https://modelcontextprotocol.io/introduction>
- MCP architecture: <https://modelcontextprotocol.io/docs/concepts/architecture>
- OpenCode MCP servers: <https://opencode.ai/docs/mcp-servers>

API terms and rate limits can change. Each provider adapter must link to its live terms in the app and be rechecked before release.
