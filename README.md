# DAPSync

DAPSync (the NeoPod Companion core) prepares an SD card for **NeoPod-based custom firmware** on
the Fosi Audio DAP Neo. It builds the player's library on your computer, so the player doesn't
have to scan on the device, and it gives you proper tools for tags, covers, playlists, lyrics and
card tidying.

> **Status: pre-release.** Everything below is tested on Linux against generated libraries
> (`python -m pytest`; the legacy Qt window is opt-in via `NEOPOD_TEST_GUI=1`).
> **Not yet tested on a real SD card, the real player, or on Windows/macOS.** Work on a copy of
> your library first and keep a backup of anything you care about.

Contents: [Features](#features) · [User guide](#user-guide) · [Planned features](#planned-and-proposed-features) · [Command line](#command-line) · [Installing and building](#installing-and-building) · [How it works](#how-it-works) · [Troubleshooting](#troubleshooting)

---

## Features

### Current

**Build** — creates the three files the player reads from the card's `.echo` folder,
plus an optional chapter sidecar: `library.db` (artists, albums, tracks, genres,
playlists), `covers.bin` (128×128 and 64×64 RGB565 art), `scan.bin` (a fingerprint that
lets the player skip its own scan) and `chapters.bin` (embedded audiobook chapters, for
future firmware).
- Uses NeoPod's own tools, vendored from the v4 firmware (GPL-3.0), so output matches the player:
  EMDB v4 track records are 34 bytes and carry narrator, series, series part and volume. Those
  fields are read from ID3, MP4, APE, ASF and Vorbis comments, so the player's narrator and series
  shelves work for audiobooks and podcasts.
- Top-level `Audiobooks`, `Audiobook`, `Podcasts` and `Podcast` folders are indexed separately from
  music, matching the firmware's voice shelves. `Spoken` and `Books` are additionally included in
  the audiobook-only fingerprint scope.
- `scan.bin` is the firmware's 36-byte `MESC` record: fingerprint, firmware version string and a
  scope byte (full card or audiobook folders only). The card's existing version is kept; new cards
  use `NeoPod v1.8.2`. Both the version and scope can be set in **Advanced** or on the command line.
- `covers.bin` uses the stamped EMCV layout validated by the firmware reader (16-byte header,
  8-byte entries, 4-byte stamps, 40,960-byte art records).
- Embedded `chpl` chapter markers in `.m4a` and `.m4b` files are indexed and written to
  `.echo/chapters.bin` (EMCH v1), keyed by EMDB track index. `.m4b` files are indexed too.
  **Current firmware ignores this file** and still treats each track in a book folder as one
  chapter; see [the firmware handoff](docs/firmware-m4a-chapters-handoff.md) for the reader
  and playback plan. Stale sidecars are removed when no embedded chapters are found.
- **Review** shows a preflight report: readiness blockers and warnings, tracks added/changed/removed
  since the last successful build, estimated output sizes and free space — all without writing to
  the card.
- **Dry run** shows what would be written without touching the card.
- **Check** tells you whether the player would rescan (does the stored fingerprint still match?).
- **Transactional**: outputs are staged and fsynced, then swapped in together; if a swap fails, the
  previous `.echo` files are rolled back. Symlinked `.echo` folders or output files are refused.
- **Incremental**: tags are cached per file and cover renders per image, so a rebuild after a
  small change takes about a second instead of tens of seconds. Output is identical to an
  uncached build.
- Reports tracks, albums, artists, playlists, covers, embedded chapters, albums with no art,
  unreadable files and playlist entries that don't resolve.
- Shows free space and warns about unsupported file systems.

**Playlists and mixtapes** — build `.m3u8` playlists from *any* tracks.
- Search the whole library, add tracks (select, Shift-click a range, double-click), drag to
  reorder, save.
- Open and edit existing playlists; replacing one backs the old version up first.
- Entries that point at missing files are flagged.
- Give a playlist its own **Art**: paste an image (including one generated elsewhere), choose
  or drop a file, or generate one with a local OpenAI-compatible image server. Artwork is
  stored on this computer and packed into `covers.bin` at Build time.

**Tags & covers** — edit tags and album art for one track or many at once.
- Fields: title, artist, album artist, album, genre, year, disc, track, plus narrator, series,
  series part and volume for audiobooks and podcasts. Voice fields are written format-natively
  (ID3 `TCOM`/`MVNM`/`MVIN`/`TPRO`, MP4, Vorbis, APE and ASF equivalents). ID3 `TPRO` is used for
  volume because the firmware maps every `TXXX` frame to Title; the firmware itself does not read
  volume, so it only appears in companion-built libraries.
- Multi-select shows shared values and marks differing ones "multiple values"; only fields you
  change are written. **Bulk tools** set or clear one field across the selection, or copy the shared
  tags from the first track, as one backup and one undo.
- Cover art: drop or choose an image. A **device view** shows exactly what the player will
  display (centre-cropped, dithered to RGB565). Embed in the files, write `cover.jpg` into each
  album folder, or both.
- Formats: MP3, FLAC, M4A/M4B for tags and embedded art. Ogg, WMA and APE tags can also be edited,
  but art must go in a folder cover.
- Switch between a folder list and an album grid with cover thumbnails; the **Grid** button cycles
  between 3 and 4 columns. Track selections contain only tracks — selecting a range never adds the
  artist/album folder rows.
- **Safe by design:** each file is edited as a hidden temporary copy, verified by re-reading
  (tags, audio stream, embedded art), then swapped in. Originals are backed up on your computer,
  outside the card. **Undo** restores them.

**Lyrics** — edit plain or synced (LRC) lyrics per track.
- Save embedded in the file (ID3 USLT, Vorbis LYRICS, MP4 ©lyr), as a `.lrc` file beside the
  song, or both. `.lrc` works for every format; embedding for MP3, FLAC and M4A.
- Tracks are grouped by album (in track order); each album shows its track count and how many
  tracks have lyrics. Switch between a grouped list and an album grid with cover thumbnails
  (**Grid** cycles between 3 and 4 columns). Click the **+** on an album to select it, select
  several albums, then use **Import lyrics** in the sidebar to look them all up at once.
- Backed up and undoable like tag edits.
- **Fetch from LRCLIB** using the track's tags and duration; the result is shown for review before
  you save it. This is opt-in and sends metadata to lrclib.net.
- **Import lyrics** looks up every selected track (one album or many) and saves the matches as one
  undoable operation, with a progress line and Cancel while it runs. Tracks with no match or a
  failed lookup are left untouched and reported afterwards.
- **The player firmware doesn't display lyrics yet** (`.lrc` is "todo" on NeoPod's roadmap).
  Lyrics are stored in standard places so they work once it does, and in other players now.

**Cleanup** — find and remove clutter from the card.
- Finds OS metadata (`.DS_Store`, `Thumbs.db`, `._*`, `.Trashes`…), leftover temp files, rip
  logs / `.nfo` / `.url` / `.cue` files, `.lrc` files with no matching song, and empty folders.
- Preview first, untick anything you want to keep. Nothing is deleted outright: items move to a
  backup on your computer and **Undo** restores them, folders included.
- Never lists music, covers, playlists, the player's `.echo` folder or Windows' System Volume
  Information.

**The app itself**
- Tauri 2 desktop app with a glass interface (real blur; Mica/acrylic on Windows, vibrancy on
  macOS, CSS fallback on Linux).
- Card picker with detection of removable drives, file-system check, and remembered selection.
  It can unmount the exact mounted card you selected, but never formats or repairs a card: use
  your operating system's disk utility for that.
- **Activity center** keeps build, lyrics-import and edit progress, logs and Cancel controls even
  when you switch pages, and offers a history of undoable operations filtered to the selected card.
- **Settings** page for theme, build defaults, activity log length, clearing the local cache and
  undoing the last edit on the selected card.
- **About** page with links to Fosi Audio's DAP Neo product page, Fosi Audio and the NeoPod
  firmware, version info and notices (independent project, not endorsed by Fosi Audio). It falls
  back to a text wordmark and generic player illustration if the images in `app/public/brand/`
  are removed; replace those samples with artwork you are licensed to redistribute.
- Keyboard: **Ctrl/Cmd+1–7** switch pages, **Ctrl/Cmd+K** searches on Tags & covers.
- Command-line interface for scripting (see [Command line](#command-line)).

### Limits to know about

- Not tested on real hardware yet; format parity follows the v4 firmware sources (if the library
  version, fingerprint record or cover layout changes, the vendored tools must be updated again).
- Lyrics, Cleanup and the Tauri-specific parts (native dialogs, drag-drop, window effects) have
  only been exercised in a browser against the real core, not inside the packaged app.
- Windows installers can be produced by the **Windows build** GitHub Actions workflow, but they
  are not code-signed and have not been smoke-tested on a real Windows machine. macOS builds
  haven't been made yet.
- Lyrics and Cleanup have no command-line equivalent yet.

---

## User guide

### First run

1. Insert the SD card (or point the app at a folder of music for testing).
2. At the top, click **Choose** and pick the card's root, or select it from the detected drives.
   The app shows the file system and which player files already exist.
3. Use the pages in the sidebar. The dot at the bottom left shows whether the core is connected.

The golden rule: **edit first, Build last, then eject safely.** The player only sees changes
after a Build.

### Build

1. Open **Build** (Ctrl+1).
2. Leave library, covers and fingerprint ticked (the defaults).
3. Optional: **Review** to see blockers, warnings and what changed since the last build; **Dry run**
   to see the report without writing; **Check** to see if a rebuild is even needed.
4. Click **Build library**. Progress and logs appear in **Activity** (and in the global activity
   centre, where the task can be cancelled even if you switch pages).
5. Read the report: albums without art and unreadable files are the things worth fixing, using
   Tags & covers. A **Chapters** count means `chapters.bin` was written for future firmware;
   today's player still plays one chapter per track.
6. Eject the card safely and put it in the player.

*Advanced* holds the cache options (ignore or rebuild it), **Plain folder** (build into an
ordinary folder for testing — don't use it on a real card), and the `scan.bin` version and scope.
Leave **Firmware version** blank to keep the version already on the card; a new card uses
`NeoPod v1.8.2`. **Fingerprint scope** is normally **Full card**; choose **Audiobook folders only**
only if the player is configured for that scope.

### Playlists and mixtapes

1. Open **Playlists** (Ctrl+2). The library appears on one side, your playlists on the other.
2. For a **mixtape**, search for songs, select them (click, Shift-click, Ctrl-click) and press
   **Add selected**, or double-click a song. Drag tracks in the playlist to reorder them.
3. Type a name and press **Save .m3u8**. If the name exists you'll be asked before replacing it;
   the old version is backed up.
4. Select a saved playlist to open and edit it. Entries marked missing point at files that
   aren't on the card.
5. For cover art, press **Art** beside the playlist name. Paste an image generated elsewhere
   (for example in Gemini), drop/choose a file, or connect to a local image server (LM Studio,
   etc.), fetch its models, pick one, edit the prompt and press **Generate**. Accept with
   **Save artwork**, then Build.

Rebuild afterwards so the player's library includes the playlist. Current firmware shows album
art only; the playlist key and firmware work needed to display playlist art and add albums and
playlists to Recently Played are in
[docs/firmware-playlist-art-handoff.md](docs/firmware-playlist-art-handoff.md).

### Tags & covers

1. Open **Tags & covers** (Ctrl+3). Search (Ctrl+K), then select one or more tracks.
2. Edit fields on the right. With several tracks selected, an empty box labelled "multiple
   values" means they differ; leave it alone to keep each track's own value, or type to set them
   all. Clear a field you changed to remove that tag.
3. For art, drop an image on the right-hand tile or click **Drop or choose**. Compare the
   **Current** tile with **New · device view**. Choose **Embed in the files** and/or **Write
   cover.jpg**.
4. Press **Apply to selection**, confirm, done. A message appears with **Undo**.

Tip: select a whole album (click the first track, Shift-click the last) to fix its genre, year
and cover in one go. **Bulk tools** in the edit panel can set or clear one field on the whole
selection, or copy narrator/series/album and other shared tags from the first track; each batch
gets its own undo.

### Lyrics

1. Open **Lyrics** (Ctrl+4). Tracks are grouped by album; expand an album and select a track.
2. Paste lyrics. Plain text and synced lines like `[00:12.40] First line` are both fine; the
   app tells you which it sees.
3. Choose where to save: **Both**, **Embedded**, or **.lrc file**.
4. Press **Save lyrics**. Use **Undo** to revert.

For a whole album, choose **Import lyrics** in its header. You can also click the **+** on one or
more album cards (or select individual tracks) and use **Import lyrics** in the sidebar to import
every selected track in one operation. It fetches from LRCLIB using the selected save mode and
shows a summary (saved / not found / skipped) when it finishes. Use **Undo** to revert the whole
import. To clear lyrics for one track, open it, empty the text box and save.

### Cleanup

1. Open **Cleanup** (Ctrl+5). The card is scanned automatically.
2. Use the category chips to narrow the list; everything is pre-selected, so untick or use
   **Select none** and tick only what you want gone.
3. Press **Clean up** and confirm. The summary shows space freed, with **Undo** if you change
   your mind.

### Undo and backups

Every change to your files (tags, covers, lyrics, cleanup, replaced playlists) is backed up
first in `~/.neopod-companion/backups` on your computer, never on the card. Each toast's **Undo**
button restores that exact batch. The plain **Undo** button, the Settings page and the activity
centre's **History** tab target the latest edit *for the selected card*, so work on another card
can't be undone by accident. Undo repeatedly to go further back; backups are removed once undone.

### Tips

- Rebuilds are quick after the first one; don't be afraid to Build often.
- Fix "albums without art" from the Build report using Tags & covers, then Build again.
- If the player still rescans, run **Check**: files modified on another computer after the
  build change the fingerprint.

---

## Planned and proposed features

Nothing here is built. Rough priority within each group; the first group is about trust, not
features.

### Verification (before anything else)
- Run and test as a packaged Tauri app: native dialogs, drag-drop, sidecar start-up.
- Test against a real SD card and the real DAP Neo, starting from a copy of a real library.
- Code-sign the Windows installer, and build and notarize a macOS installer.

### Library and tag tools
- More bulk tag tools: rename from filename patterns, title-case fixes, genre normalisation,
  fill album artist from artist.
- **Duplicate and problem finder:** duplicate tracks, missing covers, inconsistent artist
  spellings, unreadable files (review list, no automatic removal).
- **Smart playlists:** rules such as "recently added", "genre is Jazz and year before 1980",
  "no lyrics yet", regenerated at Build.
- **Editing audiobook/podcast type or bookmarks** in the app. Narrator, series, series part and
  volume are editable and indexed in the v4 library; content type is derived from the top-level
  folder and shown read-only. Bookmarks remain firmware-managed.
- **Firmware support for `chapters.bin`:** the companion already parses embedded M4A/M4B chapters,
  but the player still treats each track in a book folder as one chapter. The reader and playback
  plan is in [docs/firmware-m4a-chapters-handoff.md](docs/firmware-m4a-chapters-handoff.md).
- **Firmware support for playlist art and richer Recently Played:** playlist art is already
  written into `covers.bin` under a namespaced key, but the player currently draws only album
  art and stores only recent tracks. The lookup, list-row renderer and typed-recents plan is in
  [docs/firmware-playlist-art-handoff.md](docs/firmware-playlist-art-handoff.md).

### Online helpers (opt-in, since they send metadata out)
- **Cover search** from MusicBrainz / Cover Art Archive, with preview before applying.

### Card and device
- **Card-change and safe-eject handling:** detect removal or swaps, warn before closing
  mid-write.
- **Backup and restore** of playlists, edits and settings, with a one-click card rescue.
- **Device config sync:** edit player settings (EQ, theme, sort order) on the PC and write them
  to the card.
- **Version check** between companion and firmware so mismatches give a clear message.
- **Device profiles** if other NeoPod-based players are supported later.

### Firmware-side (separate project)
- **Lyrics display** on the player (`.lrc` reader and screen layout). This is what makes the
  Lyrics page pay off on the device.
- **M4A voice tags and embedded chapters** — see
  [docs/firmware-m4a-chapters-handoff.md](docs/firmware-m4a-chapters-handoff.md). The companion
  side is done; the firmware agent needs the MP4 atom mappings and the `chapters.bin` reader.

### App polish
- Configurable backup location, cache size reporting, reduce-transparency option.
- Accessibility pass: focus order, screen-reader labels, high-contrast mode.
- "Copy diagnostics" and a log viewer for bug reports.
- CI running tests and Tauri builds on macOS and Linux (Windows installers are already built by
  the **Windows build** workflow).
- Auto-update via Tauri's updater (needs a signing key and a host for releases).
- Command-line equivalents for Lyrics and Cleanup.
- Retire the old Qt window.

---

## Command line

The same core is available without the app:

```
python -m neopod_companion inspect E:\
python -m neopod_companion sync E:\             # library.db + covers.bin + scan.bin (+ chapters.bin)
python -m neopod_companion sync E:\ --no-cache  # ignore the cache (--rebuild-cache discards it)
python -m neopod_companion check E:\            # will the player rescan?

python -m neopod_companion playlist new E:\ "Jazz" --genre Jazz    # --replace to overwrite
python -m neopod_companion playlist validate E:\

python -m neopod_companion tags show E:\ --filter beatles
python -m neopod_companion tags set E:\ --where-album "Abbey Road" --genre Rock --date 1969
python -m neopod_companion cover set E:\ --where-album "Abbey Road" --image art.png --folder
python -m neopod_companion undo                 # undo the last edit
python -m neopod_companion undo 20261128-...    # undo a specific backup/operation ID
```

`sync` also takes `--dry-run`, `--no-covers`, `--covers-only`, `--no-fingerprint` and
`--allow-folder` (plain folders, testing only). `sync` and `check` both accept
`--firmware-version` (default: keep the card's version, or `NeoPod v1.8.2` for a new card) and
`--scope full|audiobook-only`.
`python -m neopod_companion serve` runs the JSON-lines service the desktop app uses.

---

## Installing and building

Requirements: Python 3.10+ with `pillow` and `mutagen`; for release builds also `pyinstaller`.
For the desktop app you also need Node 20+, Rust (stable) and the Tauri system libraries
(WebKitGTK on Linux, WebView2/MSVC on Windows). Building an MSI additionally needs Windows'
VBSCRIPT optional feature; the Windows workflow enables it automatically.

From the project root:

```
pip install pillow mutagen pyinstaller  # core, command line and frozen sidecar
cd app && npm install && cd ..
python scripts/build_core.py            # freeze the core into src-tauri/binaries/
cd app
npm run tauri dev                       # development: runs `python -m neopod_companion serve` on Windows
npm run tauri build                     # installer for this operating system
```

`scripts/build_core.py` is cross-platform; `scripts/build-core.sh` is a POSIX wrapper, and
`app/scripts/build-core.sh` delegates to it for older instructions. On Windows PowerShell, from
the project root:

```powershell
py -3 -m pip install pillow mutagen pyinstaller
cd app
npm install
npm run tauri dev

# Release installer:
cd ..
py -3 scripts/build_core.py
cd app
npm run tauri build
```

The script writes `neopod-core-<rustc-host-triple>.exe` on Windows, which is what Tauri's
`externalBin` expects. To build without a Windows machine, run the **Windows build** workflow in
GitHub Actions manually (or push a `v*` tag). It uploads unsigned `.msi` and NSIS `.exe`
installers as the `DAPSync-windows-x64` artifact.

UI work without Rust: run `npm run bridge` in one terminal and `npm run dev` in another, then
open http://localhost:1420.

Tests: `python -m pytest` from the project root. They generate small MP3 fixtures with `ffmpeg`,
`mutagen` and Pillow. Set `NEOPOD_TEST_GUI=1` to opt into the legacy Qt window test (also needs
`PySide6-Essentials`); it is skipped in a normal run.

The older Qt window (`python -m neopod_companion gui`, needs `PySide6-Essentials`) still works
but is superseded by the Tauri app.

### Release checks

Before calling a build release-ready:

1. Freeze the core for this host with `python scripts/build_core.py` (or `sh scripts/build-core.sh`),
   then check the sidecar replies:
   `printf '{"id":1,"method":"ping","params":{}}\n' | app/src-tauri/binaries/neopod-core-<target-triple>[.exe] serve`.
2. Run the tests and `cd app && npm run typecheck && npm run tauri build`.
3. On a **copy** of a real library, pick the card root, confirm the file system, build with all
   three outputs, and run **Check**.
4. Eject safely, put the card in the player and confirm it does not rescan, then check a few
   albums, covers and playlists on the device. Repeat with FAT32 and exFAT cards.
5. Smoke-test native dialogs, drag-and-drop and window effects in the packaged app on each
   operating system you ship.

---

## How it works

- **Core (Python):** build, cache, tag/cover/lyrics editing, MP4 chapter parsing, playlists,
  cleanup, all in `neopod_companion/`. NeoPod's `library_index.py`, `cover_export.py`,
  `echo_sync.py` and `tag_skim.py` are vendored in `neopod_companion/vendor/` (with the
  companion's v4 voice-tag and `.m4b` extensions).
- **Desktop shell (Tauri 2 + Rust):** starts the core as a sidecar and relays JSON-lines
  requests and progress events; adds native dialogs, drag-drop and window effects.
- **Interface (React, TypeScript, Tailwind):** in `app/src/`.
- **Data on your computer** (`~/.neopod-companion/`, or `NEOPOD_COMPANION_HOME`): `backups/`,
  `cache/`, `crash.log` (old Qt window).
- **Cache details:** tags keyed by path + size + modified time; covers by image hash; cleared
  automatically if any vendored tool (`library_index.py`, `tag_skim.py`, `cover_export.py`,
  `echo_sync.py`) changes. Files modified in the last few seconds are always re-read because FAT
  timestamps are coarse.

## Troubleshooting

- **"Core offline":** the Python core didn't start. In development check Python and
  `PYTHONPATH`; in a release build, run `scripts/build_core.py` (or `scripts/build-core.sh`)
  before `tauri build`.
- **Player still rescans:** run Check on Build; make sure you Built after your last change and
  didn't edit the card elsewhere afterwards.
- **Card not detected:** use **Choose** and pick its root folder.
- **A file was skipped when editing:** the message shows why (unsupported format, unreadable
  file). Nothing was changed for that file.
- **Something went wrong in an edit:** press **Undo**; backups are in
  `~/.neopod-companion/backups`.

## Licence

GPL-3.0-or-later, as the vendored NeoPod code requires.
