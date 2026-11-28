import {
  AudioLines, ChevronRight, Database, Disc3, FolderPlus, FolderTree, LibraryBig,
  ListMusic, RefreshCw, ScanLine, Search, SlidersHorizontal, Sparkles, UserRound, X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { AlbumMetadataDialog } from "../components/AlbumMetadataDialog";
import { GroupGrid, GroupList, LikeButton, RatingStars, SectionHeader } from "../components/LibraryCards";
import { LyricsPreviewDialog } from "../components/LyricsPreviewDialog";
import { VirtualTable, type Column } from "../components/VirtualTable";
import { Button, Chip, Empty, Glass, ViewToggle, formatBytes, formatDuration } from "../components/ui";
import { useTrackCovers } from "../lib/covers";
import { core } from "../lib/core";
import { toPlayable } from "../lib/playable";
import { useStore } from "../lib/store";
import type {
  AlbumMetadata, LibraryFolders, LibraryGroup, LibraryHighlights, LetterCount,
  LrclibResult, Track,
} from "../lib/types";
import { useViewMode } from "../lib/view";

type View = "tracks" | "folders" | "artists" | "albums" | "discover";

const PAGE_SIZE = 100;
const GROUP_PAGE_SIZE = 48;
const LETTERS = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("");
const VIEWS: Array<{ id: View; label: string; icon: typeof ListMusic }> = [
  { id: "tracks", label: "Tracks", icon: ListMusic },
  { id: "folders", label: "Folders", icon: FolderTree },
  { id: "artists", label: "Artists", icon: UserRound },
  { id: "albums", label: "Albums", icon: Disc3 },
  { id: "discover", label: "Discover", icon: Sparkles },
];
const TRACK_SORTS: Array<[string, string]> = [
  ["path", "Path"], ["title", "Title"], ["artist", "Artist"], ["album", "Album"],
  ["year", "Year"], ["rating", "Rating"], ["likes", "Likes"], ["plays", "Most played"],
  ["played", "Recently played"], ["added", "Recently added"], ["recent", "Recently changed"],
];
const GROUP_SORTS: Array<[string, string]> = [
  ["name", "Name"], ["tracks", "Tracks"], ["albums", "Albums"], ["liked", "Likes"],
  ["plays", "Most played"], ["played", "Recently played"], ["added", "Recently added"],
];

function CompactTrackList({ tracks, onPlay, onLike }: {
  tracks: Track[];
  onPlay: (track: Track) => void;
  onLike: (track: Track) => void;
}) {
  return (
    <div className="divide-y divide-white/[.05]">
      {tracks.map((track) => (
        <div key={track.path} className="group flex items-center gap-2 py-1.5 text-[12px]">
          <button type="button" aria-label={`Play ${track.title}`} onClick={() => onPlay(track)}
            className="grid size-6 shrink-0 cursor-pointer place-items-center rounded-md bg-white/[.06] text-muted transition hover:bg-accent/40 hover:text-text">
            <ListMusic className="size-3" />
          </button>
          <div className="min-w-0 flex-1">
            <div className="truncate">{track.title || track.relative.split("/").pop()}</div>
            <div className="truncate text-[11px] text-muted">{track.artist} · {track.album}</div>
          </div>
          <span className="shrink-0 text-[11px] tabular-nums text-faint">{formatDuration(track.duration_ms ?? 0)}</span>
          <LikeButton liked={track.liked} onToggle={() => onLike(track)} label={`Like ${track.title}`} />
        </div>
      ))}
      {tracks.length === 0 && <div className="py-3 text-center text-[11.5px] text-faint">Nothing here yet.</div>}
    </div>
  );
}

export function LibraryPage() {
  const { roots, stats, refreshRoots, refreshStats, startActivity, appendLog, finishActivity,
    setQueue } = useStore();
  const cards = useViewMode("cadenza-library-cards");
  const [view, setView] = useState<View>("tracks");
  const [rootId, setRootId] = useState<number | null>(null);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("path");
  const [page, setPage] = useState(1);
  const [initial, setInitial] = useState<string | null>(null);
  const [rows, setRows] = useState<Track[]>([]);
  const [groups, setGroups] = useState<LibraryGroup[]>([]);
  const [letters, setLetters] = useState<LetterCount[]>([]);
  const [folders, setFolders] = useState<LibraryFolders | null>(null);
  const [folderPath, setFolderPath] = useState<string | null>(null);
  const [highlights, setHighlights] = useState<LibraryHighlights | null>(null);
  const [total, setTotal] = useState(0);
  const [groupTotal, setGroupTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [likedOnly, setLikedOnly] = useState(false);
  const [coverOnly, setCoverOnly] = useState(false);
  const [lyricsOnly, setLyricsOnly] = useState(false);
  const [ratingMin, setRatingMin] = useState<number | null>(null);
  const [minPlays, setMinPlays] = useState<number | null>(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [newPath, setNewPath] = useState("");
  const [revision, setRevision] = useState(0);
  const [metaGroup, setMetaGroup] = useState<LibraryGroup | null>(null);
  const [metadata, setMetadata] = useState<AlbumMetadata | null>(null);
  const [metaBusy, setMetaBusy] = useState(false);
  const [lyricsTrack, setLyricsTrack] = useState<Track | null>(null);
  const [lyricsHit, setLyricsHit] = useState<LrclibResult | null>(null);
  const [lyricsBusy, setLyricsBusy] = useState(false);

  const root = roots.find((item) => item.id === rootId) ?? roots[0] ?? null;
  const grouped = view === "artists" || view === "albums";
  const paged = view === "tracks" || view === "folders" || grouped;

  useEffect(() => {
    if (rootId === null && roots.length) setRootId(roots[0].id);
    if (rootId !== null && !roots.some((item) => item.id === rootId)) setRootId(roots[0]?.id ?? null);
  }, [roots, rootId]);

  useEffect(() => { setFolderPath(null); }, [rootId]);

  useEffect(() => {
    setSort(grouped ? "name" : "path");
    setPage(1);
    setInitial(null);
    setSelected(new Set());
  }, [view, grouped]);

  useEffect(() => {
    const timer = window.setTimeout(() => { setQuery(search); setPage(1); }, 220);
    return () => window.clearTimeout(timer);
  }, [search]);

  const filters = useMemo<Record<string, unknown>>(() => ({
    q: query || undefined,
    root_id: rootId ?? undefined,
    liked: likedOnly ? true : undefined,
    has_cover: coverOnly ? true : undefined,
    has_lyrics: lyricsOnly ? true : undefined,
    rating_min: ratingMin ?? undefined,
    min_plays: minPlays ?? undefined,
  }), [query, rootId, likedOnly, coverOnly, lyricsOnly, ratingMin, minPlays]);

  const load = useCallback(async () => {
    setLoading(true);
    setSelected(new Set());
    try {
      if (view === "tracks" || view === "folders") {
        const result = await core.query({
          ...filters, sort, page, page_size: PAGE_SIZE,
          ...(view === "folders" && folderPath ? { folder: folderPath } : {}),
        });
        setRows(result.items);
        setTotal(result.total);
        setHasMore(result.has_more);
      }
      if (view === "folders") {
        setFolders(await core.libraryFolders({
          ...filters, ...(folderPath ? { folder: folderPath } : {}),
        }));
      }
      if (grouped) {
        const [result, available] = await Promise.all([
          core.libraryGroups(view, { ...filters, sort, page, page_size: GROUP_PAGE_SIZE, initial: initial ?? undefined }),
          core.libraryLetters(view, filters),
        ]);
        setGroups(result.items);
        setGroupTotal(result.total);
        setHasMore(result.has_more);
        setLetters(available.items);
      }
      if (view === "discover") setHighlights(await core.libraryHighlights(12));
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setLoading(false);
    }
  }, [view, grouped, filters, sort, page, initial, folderPath, revision]);

  useEffect(() => { void load(); }, [load]);

  const coverTracks = useMemo(() => rows.map((row) => ({
    path: row.path, title: row.title, artist: row.artist, album: row.album,
    relative: row.relative, root_path: row.root_path,
  })), [rows]);
  const covers = useTrackCovers(coverTracks);

  const queueTracks = useCallback((items: Track[], index = 0) => {
    setQueue(items.map((item) => toPlayable(item, item.root_path)), index);
  }, [setQueue]);

  const queueGroup = useCallback(async (group: LibraryGroup) => {
    const params = { root_id: rootId ?? undefined, page_size: 1000, sort: "album" };
    let result = await core.query({
      ...params, ...(view === "artists" ? { artist: group.name } : { album: group.name, artist: group.artist }),
    });
    if (!result.total && view === "artists") {
      result = await core.query({ ...params, album_artist: group.name });
    }
    if (!result.items.length) { toast.info("No tracks found for this group"); return; }
    queueTracks(result.items);
  }, [rootId, view, queueTracks]);

  const setLiked = useCallback(async (track: Track, liked: boolean) => {
    try {
      await core.trackFeedback(track.path, { liked });
      setRows((current) => current.map((row) => row.path === track.path ? { ...row, liked: liked ? 1 : 0 } : row));
      setRevision((value) => value + 1);
    } catch (error) {
      toast.error((error as Error).message);
    }
  }, []);

  const bulkLiked = async (liked: boolean) => {
    const targets = rows.filter((row) => selected.has(row.path));
    if (!targets.length) return;
    try {
      await Promise.all(targets.map((track) => core.trackFeedback(track.path, { liked })));
      toast.success(`${liked ? "Liked" : "Unliked"} ${targets.length} track${targets.length === 1 ? "" : "s"}`);
      setRevision((value) => value + 1);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const writeRatings = useCallback(async (targets: Track[], value: number) => {
    if (!targets.length) return;
    const byRoot = new Map<string, Record<string, Record<string, string>>>();
    for (const track of targets) {
      const rootPath = track.root_path || root?.path;
      if (!rootPath || !track.relative) continue;
      const changes = byRoot.get(rootPath) ?? {};
      changes[track.relative] = { ...(changes[track.relative] ?? {}), rating: value ? String(value) : "" };
      byRoot.set(rootPath, changes);
    }
    let changed = 0;
    try {
      for (const [rootPath, changes] of byRoot) {
        const result = await core.applyEdits(rootPath, changes, null, false, false, {});
        changed += result.changed.length;
      }
      if (changed) {
        toast.success(`Rated ${changed} track${changed === 1 ? "" : "s"} · backup saved`);
        await refreshStats();
        setRevision((value) => value + 1);
      } else {
        toast.error("No files were rated");
      }
    } catch (error) {
      toast.error((error as Error).message);
    }
  }, [root?.path, refreshStats]);

  const fetchLyrics = async () => {
    const track = rows.find((row) => selected.has(row.path));
    const rootPath = track?.root_path || root?.path;
    if (!track || !rootPath || !track.relative) return;
    setLyricsTrack(track);
    setLyricsHit(null);
    setLyricsBusy(true);
    try {
      setLyricsHit(await core.lyricsFetch(rootPath, track.relative));
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setLyricsBusy(false);
    }
  };

  const saveLyrics = async (text: string) => {
    const rootPath = lyricsTrack?.root_path || root?.path;
    if (!lyricsTrack || !rootPath || !lyricsTrack.relative) return;
    try {
      const result = await core.lyricsApply(rootPath, { [lyricsTrack.relative]: text }, "both");
      toast.success(result.changed.length ? "Lyrics saved to track" : "Lyrics could not be saved");
      await refreshStats();
      setRevision((value) => value + 1);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const fetchMetadata = async (group: LibraryGroup) => {
    setMetaGroup(group);
    setMetadata(null);
    setMetaBusy(true);
    const id = startActivity({
      title: "Fetching album metadata", detail: `${group.artist} — ${group.name}`,
      root: "local metadata cache",
    });
    try {
      setMetadata(await core.metadataAlbum(group.artist, group.name, {
        onProgress: (line) => appendLog(id, line),
      }));
      finishActivity(id, "done");
    } catch (error) {
      appendLog(id, (error as Error).message);
      finishActivity(id, "error");
      toast.error((error as Error).message);
    } finally {
      setMetaBusy(false);
    }
  };

  const applyMetadataCover = async (dataUrl: string) => {
    if (!metaGroup) return;
    const params = { root_id: rootId ?? undefined, page_size: 1000 };
    let found = await core.query({ ...params, album: metaGroup.name, artist: metaGroup.artist });
    if (!found.total) {
      found = await core.query({ ...params, album: metaGroup.name, album_artist: metaGroup.artist });
    }
    if (!found.items.length) { toast.error("No catalogued tracks found for this album"); return; }
    const rootPath = found.items[0].root_path || root?.path;
    if (!rootPath) return;
    const changes = Object.fromEntries(found.items.map((track) => [track.relative, {}]));
    try {
      const result = await core.applyEdits(rootPath, changes, { image_b64: dataUrl }, true, false, { square_crop: true });
      toast.success(`Embedded credited cover art on ${result.changed.length} track${result.changed.length === 1 ? "" : "s"} · backup saved`);
      await refreshStats();
      setRevision((value) => value + 1);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const addRoot = async () => {
    const path = newPath.trim();
    if (!path) return;
    try {
      await core.rootAdd(path);
      setNewPath("");
      await refreshRoots();
      toast.success("Library folder added");
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const browse = async () => {
    if (!("__TAURI_INTERNALS__" in window)) {
      toast.info("Type a folder path in browser mode");
      return;
    }
    const { open } = await import("@tauri-apps/plugin-dialog");
    const picked = await open({ directory: true, multiple: false });
    if (typeof picked === "string") setNewPath(picked);
  };

  const scan = async () => {
    const id = startActivity({
      title: "Scanning library", detail: "Only changed files are parsed",
      root: root?.path ?? "all roots",
    });
    try {
      const report = await core.scan(rootId ? { root_id: rootId } : {}, (line) => appendLog(id, line));
      finishActivity(id, "done");
      await Promise.all([refreshRoots(), refreshStats()]);
      setRevision((value) => value + 1);
      toast.success(`Parsed ${report.parsed}, reused ${report.reused}, missing ${report.missing}`);
    } catch (error) {
      appendLog(id, (error as Error).message);
      finishActivity(id, "error");
      toast.error((error as Error).message);
    }
  };

  const trackColumns = useMemo<Column<Track>[]>(() => [
    {
      key: "title", header: "Title", width: "2.2fr",
      render: (row) => (
        <div className="flex min-w-0 items-center gap-2">
          {covers[row.path] && <img src={covers[row.path] ?? undefined} alt="" className="size-7 shrink-0 rounded object-cover" />}
          <span className="truncate">{row.title || row.relative.split("/").pop()}</span>
        </div>
      ),
    },
    { key: "artist", header: "Artist", width: "1.2fr", render: (row) => row.artist },
    { key: "album", header: "Album", width: "1.3fr", render: (row) => row.album },
    { key: "genre", header: "Genre", width: "1fr", render: (row) => row.genre },
    { key: "year", header: "Year", width: "64px", render: (row) => row.year || "—" },
    {
      key: "rating", header: "Rating", width: "88px",
      render: (row) => <RatingStars value={row.rating} onChange={(value) => void writeRatings([row], value)} />,
    },
    {
      key: "liked", header: "Like", width: "44px",
      render: (row) => <LikeButton liked={row.liked} onToggle={() => void setLiked(row, !row.liked)}
        label={`${row.liked ? "Unlike" : "Like"} ${row.title}`} />,
    },
    { key: "time", header: "Time", width: "68px", align: "right", render: (row) => formatDuration(row.duration_ms ?? 0) },
  ], [covers, setLiked, writeRatings]);

  const trackTable = (empty: ReactNode) => (
    <VirtualTable rows={rows} columns={trackColumns} rowId={(row) => row.path}
      selected={selected} onSelect={setSelected}
      onActivate={(row) => queueTracks(rows, rows.findIndex((item) => item.path === row.path))}
      empty={empty} />
  );

  const selectedTracks = rows.filter((row) => selected.has(row.path));
  const totalCount = paged ? total : groupTotal;
  const letterCounts = new Map(letters.map((item) => [item.letter, item.count]));
  const activeFilters = [likedOnly, coverOnly, lyricsOnly, ratingMin !== null, minPlays !== null]
    .filter(Boolean).length;
  const hasFilter = Boolean(query || initial || activeFilters);
  const clearFilters = () => {
    setLikedOnly(false); setCoverOnly(false); setLyricsOnly(false);
    setRatingMin(null); setMinPlays(null); setInitial(null); setPage(1);
  };
  const sorts = grouped ? GROUP_SORTS : TRACK_SORTS;

  const breadcrumbs = folderPath && root?.path && folderPath.startsWith(root.path)
    ? folderPath.slice(root.path.length).split(/[\\/]/).filter(Boolean) : [];

  return (
    <Glass className="flex h-full min-h-0 flex-col gap-3 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-0">
          <h1 className="flex items-center gap-2 text-[18px] font-semibold"><LibraryBig className="size-5 text-accent-hi" />Library</h1>
          <p className="text-[12px] text-muted">Persistent catalog · grouped browsing · incremental scans</p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
            <input value={search} onChange={(event) => setSearch(event.target.value)}
              placeholder={grouped ? "Search artists or albums…" : "Search title, artist, album…"}
              aria-label="Search library"
              className="w-[230px] rounded-xl border border-white/10 bg-white/[.05] py-2 pl-8 pr-3 text-[12.5px] outline-none placeholder:text-faint focus:border-accent-hi/60" />
          </div>
          {paged && (
            <select value={sort} onChange={(event) => { setSort(event.target.value); setPage(1); }} aria-label="Sort"
              className="cursor-pointer rounded-xl border border-white/10 bg-white/[.05] px-2.5 py-2 text-[12.5px] outline-none">
              {sorts.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          )}
          <select value={rootId ?? ""} onChange={(event) => { setRootId(Number(event.target.value) || null); setPage(1); }} aria-label="Library root"
            className="cursor-pointer rounded-xl border border-white/10 bg-white/[.05] px-2.5 py-2 text-[12.5px] outline-none">
            <option value="">All roots</option>
            {roots.map((item) => <option key={item.id} value={item.id}>{item.label || item.path}</option>)}
          </select>
          <Button icon={<ScanLine className="size-4" />} variant="primary" onClick={() => void scan()}>Scan</Button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1 rounded-xl border border-white/[.08] bg-white/[.025] p-1">
        {VIEWS.map(({ id, label, icon: Icon }) => (
          <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}
            className={`flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12px] transition ${view === id
              ? "bg-accent/30 text-text shadow-[inset_0_0_0_1px_rgba(255,255,255,.08)]"
              : "text-muted hover:bg-white/[.06] hover:text-text"}`}>
            <Icon className="size-3.5" />{label}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Chip label="Tracks" value={Number(stats?.tracks ?? 0).toLocaleString()} />
        <Chip label="Artists" value={Number(stats?.artists ?? 0).toLocaleString()} />
        <Chip label="Albums" value={Number(stats?.albums ?? 0).toLocaleString()} />
        <Chip label="Duration" value={formatDuration(Number(stats?.duration_ms ?? 0))} />
      </div>

      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-white/[.08] bg-white/[.03] px-3 py-2">
        <FolderPlus className="size-4 shrink-0 text-muted" />
        <input value={newPath} onChange={(event) => setNewPath(event.target.value)}
          onKeyDown={(event) => { if (event.key === "Enter") void addRoot(); }}
          placeholder="Add a music folder to the catalog" aria-label="New library folder"
          className="min-w-[180px] flex-1 bg-transparent text-[12.5px] outline-none placeholder:text-faint" />
        <Button size="sm" onClick={() => void browse()}>Browse…</Button>
        <Button size="sm" variant="primary" onClick={() => void addRoot()} icon={<FolderPlus className="size-3.5" />}>Add folder</Button>
      </div>

      {(grouped || view === "discover") && (
        <div className="flex items-center gap-2">
          <span className="text-[11px] text-muted">{view === "discover" ? "Grid width" : "Group view"}</span>
          <ViewToggle value={cards.view} columns={cards.columns} onChange={cards.setView} onCycleColumns={cards.cycleColumns} />
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={() => setFiltersOpen((open) => !open)} icon={<SlidersHorizontal className="size-3.5" />}>
          Filters{activeFilters ? ` · ${activeFilters}` : ""}
        </Button>
        {hasFilter && <Button size="sm" variant="subtle" icon={<X className="size-3.5" />} onClick={clearFilters}>Clear</Button>}
        {selectedTracks.length > 0 && (
          <>
            <span className="text-[11.5px] text-muted">{selectedTracks.length} track{selectedTracks.length === 1 ? "" : "s"} selected</span>
            <Button size="sm" onClick={() => void bulkLiked(true)}>Like selected</Button>
            <Button size="sm" onClick={() => void bulkLiked(false)}>Unlike selected</Button>
            <span className="text-[11px] text-muted">Rate selected</span>
            <RatingStars value={null} onChange={(value) => void writeRatings(selectedTracks, value)} />
            <Button size="sm" disabled={selectedTracks.length !== 1 || lyricsBusy}
              icon={<AudioLines className="size-3.5" />} onClick={() => void fetchLyrics()}>Fetch lyrics</Button>
          </>
        )}
      </div>

      {filtersOpen && (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-white/[.08] bg-white/[.025] p-2.5">
          <button type="button" aria-pressed={likedOnly} onClick={() => { setLikedOnly((value) => !value); setPage(1); }}
            className={`cursor-pointer rounded-lg px-2.5 py-1 text-[11.5px] ${likedOnly ? "bg-pink-500/25 text-pink-300" : "bg-white/[.06] text-muted hover:text-text"}`}>Liked only</button>
          <button type="button" aria-pressed={coverOnly} onClick={() => { setCoverOnly((value) => !value); setPage(1); }}
            className={`cursor-pointer rounded-lg px-2.5 py-1 text-[11.5px] ${coverOnly ? "bg-accent/35 text-text" : "bg-white/[.06] text-muted hover:text-text"}`}>Has cover</button>
          <button type="button" aria-pressed={lyricsOnly} onClick={() => { setLyricsOnly((value) => !value); setPage(1); }}
            className={`cursor-pointer rounded-lg px-2.5 py-1 text-[11.5px] ${lyricsOnly ? "bg-accent/35 text-text" : "bg-white/[.06] text-muted hover:text-text"}`}>Has lyrics</button>
          <label className="flex items-center gap-1.5 text-[11.5px] text-muted">Rating ≥
            <input type="number" min={0} max={5} step={0.5} value={ratingMin ?? ""}
              onChange={(event) => { setRatingMin(event.target.value === "" ? null : Number(event.target.value)); setPage(1); }}
              className="w-16 rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 text-[12px] outline-none" />
          </label>
          <label className="flex items-center gap-1.5 text-[11.5px] text-muted">Plays ≥
            <input type="number" min={0} value={minPlays ?? ""}
              onChange={(event) => { setMinPlays(event.target.value === "" ? null : Number(event.target.value)); setPage(1); }}
              className="w-16 rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 text-[12px] outline-none" />
          </label>
        </div>
      )}

      {loading && <div className="text-[11px] text-accent-hi">Loading {totalCount.toLocaleString()} matches…</div>}

      {view === "tracks" && (
        <div className="flex min-h-0 flex-1 flex-col rounded-xl border border-white/[.08]">
          {trackTable(roots.length === 0 ? (
            <Empty icon={<Database className="size-6" />} title="No library folders yet"
              hint="Add a folder above, then scan it. Cadenza parses only new or changed files." />
          ) : (
            <Empty icon={<Search className="size-6" />} title="No matching tracks"
              hint="Try a different search, clear a filter, or add another library folder." />
          ))}
        </div>
      )}

      {view === "folders" && (
        <div className="flex min-h-0 flex-1 gap-3">
          <div className="flex w-[280px] shrink-0 flex-col rounded-xl border border-white/[.08] bg-white/[.02]">
            <div className="flex flex-wrap items-center gap-1 border-b border-white/[.08] px-2.5 py-2 text-[11.5px]">
              <button type="button" onClick={() => setFolderPath(null)}
                className="cursor-pointer rounded px-1 py-0.5 text-muted hover:bg-white/10 hover:text-text">
                {root?.label || "All roots"}
              </button>
              {breadcrumbs.map((part, index) => (
                <span key={`${part}-${index}`} className="flex items-center gap-1">
                  <ChevronRight className="size-3 text-faint" />
                  <button type="button"
                    onClick={() => setFolderPath(`${root?.path}/${breadcrumbs.slice(0, index + 1).join("/")}`)}
                    className="cursor-pointer rounded px-1 py-0.5 text-muted hover:bg-white/10 hover:text-text">{part}</button>
                </span>
              ))}
            </div>
            {folders?.current && (
              <div className="border-b border-white/[.08] px-3 py-2 text-[11px] text-muted">
                {folders.current.direct_tracks} tracks here · {folders.current.folders} subfolders
              </div>
            )}
            <div className="scroll min-h-0 flex-1 overflow-y-auto p-2">
              {(folders?.folders ?? []).map((folder) => (
                <button key={folder.path} type="button" onClick={() => { setFolderPath(folder.path); setPage(1); }}
                  className="mb-1 flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-2 text-left text-[12.5px] transition hover:bg-white/[.07]">
                  <FolderTree className="size-3.5 shrink-0 text-accent-hi" />
                  <span className="min-w-0 flex-1 truncate" title={folder.path}>{folder.name}</span>
                  <span className="shrink-0 text-[11px] tabular-nums text-faint">{folder.tracks}</span>
                </button>
              ))}
              {folders?.folders.length === 0 && (
                <div className="p-3 text-center text-[11.5px] text-faint">No subfolders at this level.</div>
              )}
            </div>
          </div>
          <div className="flex min-w-0 flex-1 flex-col rounded-xl border border-white/[.08]">
            {trackTable(<Empty icon={<FolderTree className="size-6" />} title={folderPath ? "No tracks in this folder" : "Choose a folder"}
              hint="Open a folder on the left to show its tracks." />)}
          </div>
        </div>
      )}

      {grouped && (
        <div className="flex min-h-0 flex-1 flex-col gap-2">
          <div className="scroll flex flex-wrap items-center gap-1 rounded-xl border border-white/[.08] bg-white/[.025] px-2 py-1.5">
            <span className="mr-1 text-[10.5px] font-semibold uppercase tracking-wide text-muted">A–Z</span>
            {LETTERS.map((letter) => {
              const count = letterCounts.get(letter) ?? 0;
              return (
                <button key={letter} type="button" disabled={!count} title={`${count} entries`}
                  aria-pressed={initial === letter}
                  onClick={() => { setInitial((value) => value === letter ? null : letter); setPage(1); }}
                  className={`size-6 shrink-0 cursor-pointer rounded-md text-[11px] font-semibold transition disabled:cursor-default disabled:opacity-25 ${initial === letter
                    ? "bg-accent/40 text-text" : "text-muted hover:bg-white/10 hover:text-text"}`}>
                  {letter}
                </button>
              );
            })}
            {initial && <button type="button" onClick={() => { setInitial(null); setPage(1); }}
              className="ml-1 cursor-pointer rounded px-2 py-1 text-[11px] text-muted hover:bg-white/10 hover:text-text">All</button>}
          </div>
          {cards.view === "grid" ? (
            <GroupGrid groups={groups} kind={view} columns={cards.columns}
              selected={selected} onSelect={(id) => setSelected(new Set([id]))}
              onActivate={(group) => void queueGroup(group)}
              onMetadata={view === "albums" ? (group) => void fetchMetadata(group) : undefined} />
          ) : (
            <GroupList groups={groups} kind={view}
              selected={selected} onSelect={(id) => setSelected(new Set([id]))}
              onActivate={(group) => void queueGroup(group)}
              onMetadata={view === "albums" ? (group) => void fetchMetadata(group) : undefined} />
          )}
        </div>
      )}

      {view === "discover" && (
        <div className="scroll min-h-0 flex-1 space-y-3 overflow-y-auto p-1">
          <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
            <SectionHeader icon={<Disc3 className="size-4" />} title="Latest added albums"
              detail="By first catalog entry, newest first" />
            <div className="flex h-[320px] flex-col">
              <GroupGrid groups={highlights?.latest_albums ?? []} kind="albums" columns={cards.columns}
                selected={new Set()} onSelect={() => {}} onActivate={(group) => void queueGroup(group)}
                onMetadata={(group) => void fetchMetadata(group)} />
            </div>
          </section>
          <div className="grid gap-3 lg:grid-cols-2">
            <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
              <SectionHeader icon={<Sparkles className="size-4" />} title="Most played" detail="Taste signals stay local" />
              <CompactTrackList tracks={highlights?.most_played ?? []}
                onPlay={(track) => queueTracks([track])}
                onLike={(track) => void setLiked(track, !track.liked)} />
            </section>
            <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
              <SectionHeader icon={<RefreshCw className="size-4" />} title="Recently played" detail="Your listening history" />
              <CompactTrackList tracks={highlights?.recently_played ?? []}
                onPlay={(track) => queueTracks([track])}
                onLike={(track) => void setLiked(track, !track.liked)} />
            </section>
          </div>
        </div>
      )}

      {paged && (
        <div className="flex flex-wrap items-center gap-3 text-[11.5px] text-muted">
          <span>{totalCount.toLocaleString()} {grouped ? (totalCount === 1 ? view.slice(0, -1) : view) : (totalCount === 1 ? "track" : "tracks")}</span>
          {selected.size > 0 && <span>{selected.size} selected</span>}
          <span className="ml-auto">{formatBytes(rows.reduce((sum, row) => sum + (row.size ?? 0), 0))} on this page</span>
          <button type="button" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}
            className="cursor-pointer rounded-lg px-2 py-1 hover:bg-white/10 disabled:opacity-30">Previous</button>
          <span>Page {page}</span>
          <button type="button" disabled={!hasMore} onClick={() => setPage((value) => value + 1)}
            className="cursor-pointer rounded-lg px-2 py-1 hover:bg-white/10 disabled:opacity-30">Next</button>
          <button type="button" title="Reload" onClick={() => void refreshStats()}
            className="cursor-pointer rounded-lg p-1 hover:bg-white/10"><RefreshCw className="size-3.5" /></button>
        </div>
      )}

      <AlbumMetadataDialog group={metaGroup} metadata={metadata} loading={metaBusy}
        onClose={() => { setMetaGroup(null); setMetadata(null); }} onApplyCover={(url) => void applyMetadataCover(url)} />
      <LyricsPreviewDialog track={lyricsTrack} hit={lyricsHit} loading={lyricsBusy}
        onClose={() => { setLyricsTrack(null); setLyricsHit(null); }} onSave={(text) => void saveLyrics(text)} />
    </Glass>
  );
}
