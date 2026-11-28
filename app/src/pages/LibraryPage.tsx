import {
  CaptionsOff, ChevronRight, Columns3, Database, Disc3, FolderPlus, FolderTree,
  ImageOff, LibraryBig, ListMusic, RefreshCw, ScanLine, Search, SlidersHorizontal,
  Sparkles, UserRound, X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { Inspector } from "../components/Inspector";
import { GroupGrid, GroupList, LikeButton, RatingStars, SectionHeader } from "../components/LibraryCards";
import { VirtualTable, type Column } from "../components/VirtualTable";
import { Button, Chip, Empty, Glass, ViewToggle, formatBytes, formatDuration } from "../components/ui";
import { useTrackCovers } from "../lib/covers";
import { core } from "../lib/core";
import { toPlayable } from "../lib/playable";
import { useStore } from "../lib/store";
import type { LibraryFolders, LibraryGroup, LibraryHighlights, LetterCount, Track } from "../lib/types";
import { useViewMode } from "../lib/view";

type View = "tracks" | "folders" | "artists" | "albums" | "discover";
type GroupKind = "artists" | "albums";
interface GroupFilter { artist?: string; album?: string; album_artist?: string }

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

function groupId(kind: GroupKind, group: LibraryGroup): string {
  return `${kind}:${group.artist}:${group.name}`;
}

function loadJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) as T : fallback;
  } catch {
    return fallback;
  }
}

function saveJson(key: string, value: unknown) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* unavailable */ }
}

function CompactTrackList({ tracks, onPlay, onLike, onSelect }: {
  tracks: Track[];
  onPlay: (track: Track) => void;
  onLike: (track: Track, liked: boolean | null) => void;
  onSelect?: (track: Track) => void;
}) {
  return (
    <div className="divide-y divide-white/[.05]">
      {tracks.map((track) => (
        <div key={track.path}
          onClick={() => onSelect?.(track)}
          className={`group flex items-center gap-2 py-1.5 text-[12px] ${onSelect ? "cursor-pointer rounded-md px-1 hover:bg-white/[.05]" : ""}`}>
          <button type="button" aria-label={`Play ${track.title}`}
            onClick={(event) => { event.stopPropagation(); onPlay(track); }}
            className="grid size-6 shrink-0 cursor-pointer place-items-center rounded-md bg-white/[.06] text-muted transition hover:bg-accent/40 hover:text-text">
            <ListMusic className="size-3" />
          </button>
          <div className="min-w-0 flex-1">
            <div className="truncate">{track.title || track.relative.split("/").pop()}</div>
            <div className="truncate text-[11px] text-muted">{track.artist} · {track.album}</div>
          </div>
          <span className="shrink-0 text-[11px] tabular-nums text-faint">{formatDuration(track.duration_ms ?? 0)}</span>
          <LikeButton liked={track.liked} onSet={(value) => onLike(track, value)}
            label={track.title || track.relative.split("/").pop() || "track"} />
        </div>
      ))}
      {tracks.length === 0 && <div className="py-3 text-center text-[11.5px] text-faint">Nothing here yet.</div>}
    </div>
  );
}

export function LibraryPage() {
  const {
    roots, stats, refreshRoots, refreshStats, startActivity, appendLog, finishActivity,
    setQueue, rootId, setRootId, libraryKind, setLibraryKind, selection, selectionTracks,
    setSelection, clearSelection, syncSelection, setInspectorTab, openProfile,
  } = useStore();
  const cards = useViewMode("cadenza-library-cards");
  const [view, setView] = useState<View>("tracks");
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
  const [groupSelection, setGroupSelection] = useState<Set<string>>(new Set());
  const [groupFilter, setGroupFilter] = useState<GroupFilter | null>(null);
  const [likedOnly, setLikedOnly] = useState(false);
  const [dislikedOnly, setDislikedOnly] = useState(false);
  const [coverOnly, setCoverOnly] = useState(false);
  const [lyricsOnly, setLyricsOnly] = useState(false);
  const [ratingMin, setRatingMin] = useState<number | null>(null);
  const [minPlays, setMinPlays] = useState<number | null>(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [newPath, setNewPath] = useState("");
  const [revision, setRevision] = useState(0);
  const [hiddenColumns, setHiddenColumns] = useState<Set<string>>(() =>
    new Set(loadJson<string[]>("cadenza-library-hidden-columns", [])));
  const [columnWidths, setColumnWidths] = useState<Record<string, number>>(() =>
    loadJson<Record<string, number>>("cadenza-library-column-widths", {}));
  const [columnsOpen, setColumnsOpen] = useState(false);
  const [sortDir, setSortDir] = useState<"asc" | "desc" | undefined>(undefined);
  const columnsRef = useRef<HTMLDivElement>(null);

  const visibleRoots = useMemo(() => roots.filter((item) => item.kind === libraryKind), [roots, libraryKind]);
  const root = visibleRoots.find((item) => item.id === rootId) ?? visibleRoots[0] ?? null;
  const grouped = view === "artists" || view === "albums";
  const paged = view === "tracks" || view === "folders" || grouped;
  const selected = useMemo(() => new Set(selection), [selection]);
  const selectedTracks = useMemo(() => selection
    .map((path) => selectionTracks[path])
    .filter((track): track is Track => Boolean(track)), [selection, selectionTracks]);
  const tableVisible = view === "tracks" || view === "folders";

  useEffect(() => saveJson("cadenza-library-hidden-columns", [...hiddenColumns]), [hiddenColumns]);
  useEffect(() => saveJson("cadenza-library-column-widths", columnWidths), [columnWidths]);
  useEffect(() => {
    if (!columnsOpen) return;
    const onDown = (event: PointerEvent) => {
      if (!columnsRef.current?.contains(event.target as Node)) setColumnsOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [columnsOpen]);

  useEffect(() => {
    if (rootId !== null && visibleRoots.length && !visibleRoots.some((item) => item.id === rootId)) setRootId(null);
  }, [visibleRoots, rootId, setRootId]);

  useEffect(() => { setFolderPath(null); }, [rootId]);

  useEffect(() => {
    setSort(grouped ? "name" : "path");
    setSortDir(undefined);
    setPage(1);
    setInitial(null);
  }, [view, grouped]);

  useEffect(() => {
    const timer = window.setTimeout(() => { setQuery(search); setPage(1); }, 220);
    return () => window.clearTimeout(timer);
  }, [search]);

  const filters = useMemo<Record<string, unknown>>(() => ({
    q: query || undefined,
    library_kind: libraryKind,
    root_id: rootId ?? undefined,
    liked: likedOnly ? true : undefined,
    disliked: dislikedOnly ? true : undefined,
    has_cover: coverOnly ? true : undefined,
    has_lyrics: lyricsOnly ? true : undefined,
    rating_min: ratingMin ?? undefined,
    min_plays: minPlays ?? undefined,
    ...(view === "tracks" && groupFilter ? groupFilter : {}),
  }), [query, libraryKind, rootId, likedOnly, dislikedOnly, coverOnly, lyricsOnly,
    ratingMin, minPlays, groupFilter, view]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      if (view === "tracks" || view === "folders") {
        const result = await core.query({
          ...filters, sort, page, page_size: PAGE_SIZE,
          ...(sortDir ? { sort_dir: sortDir } : {}),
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
  }, [view, grouped, filters, sort, sortDir, page, initial, folderPath, revision]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!grouped) syncSelection(rows);
  }, [rows, grouped, syncSelection]);

  const coverTracks = useMemo(() => rows.map((row) => ({
    path: row.path, title: row.title, artist: row.artist, album: row.album,
    relative: row.relative, root_path: row.root_path,
  })), [rows]);
  const covers = useTrackCovers(coverTracks);

  const queueTracks = useCallback((items: Track[], index = 0) => {
    setQueue(items.map((item) => toPlayable(item, item.root_path)), index);
  }, [setQueue]);

  const queueGroup = useCallback(async (group: LibraryGroup, kind: GroupKind) => {
    const params = { root_id: rootId ?? undefined, page_size: 1000, sort: "album" };
    let result = await core.query({
      ...params, ...(kind === "artists" ? { artist: group.name } : { album: group.name, artist: group.artist }),
    });
    if (!result.total && kind === "artists") {
      result = await core.query({ ...params, album_artist: group.name });
    }
    if (!result.items.length) { toast.info("No tracks found for this group"); return; }
    queueTracks(result.items);
  }, [rootId, queueTracks]);

  const selectGroup = useCallback(async (group: LibraryGroup, kind: GroupKind) => {
    setGroupSelection(new Set([groupId(kind, group)]));
    const params = { root_id: rootId ?? undefined, page_size: 1000, sort: "album" };
    let result = await core.query({
      ...params, ...(kind === "artists" ? { artist: group.name } : { album: group.name, artist: group.artist }),
    });
    let filter: GroupFilter = kind === "artists" ? { artist: group.name } : { artist: group.artist, album: group.name };
    if (!result.total && kind === "artists") {
      result = await core.query({ ...params, album_artist: group.name });
      filter = { album_artist: group.name };
    }
    if (!result.items.length) { toast.info("No tracks found for this group"); return; }
    setSelection(result.items);
    setGroupFilter(filter);
    setSearch("");
    setQuery("");
    setSort("album");
    setSortDir(undefined);
    setPage(1);
    setView("tracks");
    toast.info(`${result.total} track(s) from “${group.name}” added to the work set`);
  }, [rootId, setSelection]);

  const inspectGroup = useCallback(async (group: LibraryGroup, kind: GroupKind) => {
    await selectGroup(group, kind);
    setInspectorTab("art");
  }, [selectGroup, setInspectorTab]);

  const setLiked = useCallback(async (track: Track, liked: boolean | null) => {
    try {
      await core.trackFeedback(track.path, liked === null
        ? { clear_liked: true } : { liked });
      const next = { ...track, liked: liked === null ? null : liked ? 1 : 0 };
      setRows((current) => current.map((row) => row.path === track.path ? next : row));
      syncSelection([next]);
      setRevision((value) => value + 1);
    } catch (error) {
      toast.error((error as Error).message);
    }
  }, [syncSelection]);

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
    const id = startActivity({ title: "Rating tracks", detail: `${targets.length} track(s)`, root: rootPathLabel(rootId, root?.path) });
    try {
      let changed = 0;
      for (const [rootPath, changes] of byRoot) {
        const result = await core.applyEdits(rootPath, changes, null, false, false, {});
        changed += result.changed.length;
      }
      finishActivity(id, "done");
      if (changed) {
        toast.success(`Rated ${changed} track${changed === 1 ? "" : "s"} · backup saved`);
        await refreshStats();
        setRevision((value) => value + 1);
      } else {
        toast.error("No files were rated");
      }
    } catch (error) {
      appendLog(id, (error as Error).message);
      finishActivity(id, "error");
      toast.error((error as Error).message);
    }
  }, [root?.path, rootId, startActivity, appendLog, finishActivity, refreshStats]);

  const addRoot = async () => {
    const path = newPath.trim();
    if (!path) return;
    try {
      await core.rootAdd(path, undefined, libraryKind);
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
      root: rootPathLabel(rootId, root?.path),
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

  const onChanged = useCallback(async () => {
    await refreshStats();
    setRevision((value) => value + 1);
  }, [refreshStats]);

  const columnDefs = useMemo<Array<Column<Track> & { sortKey: string }>>(() => [
    {
      key: "title", header: "Title", width: "2.2fr", sortKey: "title",
      render: (row) => (
        <div className="flex min-w-0 items-center gap-2">
          {covers[row.path] && <img src={covers[row.path] ?? undefined} alt="" className="size-7 shrink-0 rounded object-cover" />}
          <span className="truncate">{row.title || row.relative.split("/").pop()}</span>
          {!row.has_cover && (
            <span title="No cover art" aria-label="No cover art"
              className="grid size-4 shrink-0 place-items-center rounded-full border border-white/10 bg-white/[.06] text-faint">
              <ImageOff className="size-2.5" />
            </span>
          )}
          {!row.has_lyrics && (
            <span title="No lyrics" aria-label="No lyrics"
              className="grid size-4 shrink-0 place-items-center rounded-full border border-white/10 bg-white/[.06] text-faint">
              <CaptionsOff className="size-2.5" />
            </span>
          )}
        </div>
      ),
    },
    { key: "artist", header: "Artist", width: "1.2fr", sortKey: "artist", render: (row) => row.artist },
    { key: "album", header: "Album", width: "1.3fr", sortKey: "album", render: (row) => row.album },
    { key: "genre", header: "Genre", width: "1fr", sortKey: "genre", render: (row) => row.genre },
    { key: "year", header: "Year", width: "64px", sortKey: "year", render: (row) => row.year || "—" },
    {
      key: "rating", header: "Rating", width: "88px", sortKey: "rating",
      render: (row) => <RatingStars value={row.rating} onChange={(value) => void writeRatings([row], value)} />,
    },
    {
      key: "liked", header: "Taste", width: "72px", sortKey: "likes",
      render: (row) => <LikeButton liked={row.liked} onSet={(value) => void setLiked(row, value)}
        label={row.title || row.relative.split("/").pop() || "track"} />,
    },
    {
      key: "time", header: "Time", width: "68px", align: "right", sortKey: "duration",
      render: (row) => formatDuration(row.duration_ms ?? 0),
    },
  ], [covers, setLiked, writeRatings]);
  const trackColumns = useMemo(() => columnDefs.filter((column) => !hiddenColumns.has(column.key)),
    [columnDefs, hiddenColumns]);

  const sortColumn = (key: string) => {
    if (sort === key) setSortDir((direction) => direction === "asc" ? "desc" : "asc");
    else { setSort(key); setSortDir("asc"); }
    setPage(1);
  };
  const resizeColumn = (key: string, width: number) => {
    setColumnWidths((current) => current[key] === width ? current : { ...current, [key]: width });
  };
  const toggleColumn = (key: string) => {
    setHiddenColumns((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else if (current.size >= columnDefs.length - 1) {
        toast.error("Keep at least one column visible");
        return current;
      } else next.add(key);
      return next;
    });
  };
  const resetColumns = () => {
    setHiddenColumns(new Set());
    setColumnWidths({});
    setColumnsOpen(false);
    toast.success("Column layout reset");
  };

  const selectRows = useCallback((next: Set<string>) => {
    setSelection(rows.filter((row) => next.has(row.path)));
    setGroupSelection(new Set());
  }, [rows, setSelection]);

  const trackTable = (empty: ReactNode) => (
    <VirtualTable rows={rows} columns={trackColumns} rowId={(row) => row.path}
      selected={selected} onSelect={selectRows}
      onActivate={(row) => queueTracks(rows, rows.findIndex((item) => item.path === row.path))}
      sort={sortDir ? { key: sort, direction: sortDir } : undefined} onSort={sortColumn}
      columnWidths={columnWidths} onColumnResize={resizeColumn}
      empty={empty} />
  );

  const totalCount = grouped ? groupTotal : total;
  const letterCounts = new Map(letters.map((item) => [item.letter, item.count]));
  const activeFilters = [likedOnly, dislikedOnly, coverOnly, lyricsOnly,
    ratingMin !== null, minPlays !== null].filter(Boolean).length;
  const hasFilter = Boolean(query || initial || groupFilter || activeFilters);
  const clearFilters = () => {
    setLikedOnly(false); setDislikedOnly(false); setCoverOnly(false); setLyricsOnly(false);
    setRatingMin(null); setMinPlays(null); setGroupFilter(null); setInitial(null); setPage(1);
  };
  const sorts = grouped ? GROUP_SORTS : TRACK_SORTS;
  const breadcrumbs = folderPath && root?.path && folderPath.startsWith(root.path)
    ? folderPath.slice(root.path.length).split(/[\\/]/).filter(Boolean) : [];

  return (
    <div className="flex h-full min-h-0 gap-3">
      <Glass className="flex min-w-0 flex-1 flex-col gap-3 overflow-hidden p-4">
        <div className="flex flex-wrap items-center gap-2">
          <div className="min-w-0">
            <h1 className="flex items-center gap-2 text-[18px] font-semibold"><LibraryBig className="size-5 text-accent-hi" />Library workspace</h1>
            <p className="hidden text-[12px] text-muted 2xl:block">One work set · contextual tools · incremental scans</p>
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <div aria-label="Library type" className="flex rounded-xl border border-white/10 bg-white/[.03] p-0.5">
              {(["music", "audiobook"] as const).map((kind) => (
                <button key={kind} type="button" aria-pressed={libraryKind === kind}
                  onClick={() => { if (kind !== libraryKind) { clearSelection(); setLibraryKind(kind); setPage(1); } }}
                  className={`cursor-pointer rounded-lg px-2.5 py-1.5 text-[11.5px] transition ${libraryKind === kind
                    ? "bg-accent/35 text-text" : "text-muted hover:bg-white/[.06] hover:text-text"}`}>
                  {kind === "music" ? "Music" : "Audiobooks"}
                </button>
              ))}
            </div>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
              <input value={search} onChange={(event) => setSearch(event.target.value)}
                placeholder={grouped ? "Search artists or albums…" : "Search title, artist, album…"}
                aria-label="Search library"
                className="w-[150px] rounded-xl border border-white/10 bg-white/[.05] py-2 pl-8 pr-3 text-[12.5px] outline-none placeholder:text-faint focus:border-accent-hi/60 2xl:w-[230px]" />
            </div>
            {paged && (
              <select value={sort} onChange={(event) => {
                setSort(event.target.value); setSortDir(undefined); setPage(1);
              }} aria-label="Sort"
                className="cursor-pointer rounded-xl border border-white/10 bg-white/[.05] px-2.5 py-2 text-[12.5px] outline-none">
                {sorts.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            )}
            <Button icon={<ScanLine className="size-4" />} variant="primary" onClick={() => void scan()}>Scan</Button>
          </div>
        </div>

        <div>
          <div className="flex flex-wrap items-center gap-1 rounded-xl border border-white/[.08] bg-white/[.025] p-1">
            {VIEWS.map(({ id, label, icon: Icon }) => (
              <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}
                aria-label={label} title={label}
                className={`flex cursor-pointer items-center gap-1 rounded-lg px-2 py-1.5 text-[11.5px] transition ${view === id
                  ? "bg-accent/30 text-text" : "text-muted hover:bg-white/[.06] hover:text-text"}`}>
                <Icon className="size-3.5" /><span className="hidden 2xl:inline">{label}</span>
              </button>
            ))}
            <span className="mx-1 h-4 w-px bg-white/10" aria-hidden="true" />
            {([
              ["Liked", likedOnly, () => { setLikedOnly((value) => !value); setDislikedOnly(false); }],
              ["Disliked", dislikedOnly, () => { setDislikedOnly((value) => !value); setLikedOnly(false); }],
              ["Covers", coverOnly, () => setCoverOnly((value) => !value)],
              ["Lyrics", lyricsOnly, () => setLyricsOnly((value) => !value)],
            ] as Array<[string, boolean, () => void]>).map(([label, active, toggle]) => (
              <button key={label} type="button" aria-pressed={active} onClick={() => { toggle(); setPage(1); }}
                className={`cursor-pointer rounded-lg px-2 py-1.5 text-[11.5px] ${active ? "bg-accent/35 text-text" : "text-muted hover:bg-white/[.06] hover:text-text"}`}>
                {label}
              </button>
            ))}
            <select value={rootId ?? ""} onChange={(event) => { setRootId(Number(event.target.value) || null); setPage(1); }}
              aria-label="Library root"
              className="ml-auto max-w-[150px] cursor-pointer rounded-lg border border-white/10 bg-white/[.05] px-2 py-1.5 text-[11.5px] outline-none">
              <option value="">All roots</option>
              {visibleRoots.map((item) => <option key={item.id} value={item.id}>{item.label || item.path}</option>)}
            </select>
          </div>
          <div className="mt-2 flex items-center gap-1">
            <input value={newPath} onChange={(event) => setNewPath(event.target.value)}
              onKeyDown={(event) => { if (event.key === "Enter") void addRoot(); }}
              placeholder={libraryKind === "music" ? "Add a music folder" : "Add an audiobook folder"} aria-label="New library folder"
              className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/[.05] px-2 py-1.5 text-[11.5px] outline-none placeholder:text-faint focus:border-accent-hi/60" />
            <Button size="sm" onClick={() => void browse()}>Browse</Button>
            <Button size="sm" variant="primary" icon={<FolderPlus className="size-3.5" />} onClick={() => void addRoot()}>Add</Button>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
          <Chip label="Tracks" value={Number(stats?.tracks ?? 0).toLocaleString()} />
          <Chip label="Artists" value={Number(stats?.artists ?? 0).toLocaleString()} />
          <Chip label="Albums" value={Number(stats?.albums ?? 0).toLocaleString()} />
          <Chip label="Duration" value={formatDuration(Number(stats?.duration_ms ?? 0))} />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={() => setFiltersOpen((open) => !open)} icon={<SlidersHorizontal className="size-3.5" />}>
            Filters{activeFilters ? ` · ${activeFilters}` : ""}
          </Button>
          {tableVisible && (
            <div ref={columnsRef} className="relative">
              <Button size="sm" aria-pressed={columnsOpen} icon={<Columns3 className="size-3.5" />}
                onClick={() => setColumnsOpen((open) => !open)}>
                Columns{hiddenColumns.size ? ` · ${columnDefs.length - hiddenColumns.size}` : ""}
              </Button>
              {columnsOpen && (
                <div className="absolute right-0 top-full z-30 mt-1 w-48 rounded-xl border border-white/10 bg-[#1b1e25]/95 p-2 shadow-2xl backdrop-blur-xl">
                  <div className="mb-1 px-1.5 text-[10px] font-semibold uppercase tracking-wide text-faint">Visible columns</div>
                  {columnDefs.map((column) => (
                    <label key={column.key}
                      className="flex cursor-pointer items-center gap-2 rounded-lg px-1.5 py-1 text-[11.5px] text-muted transition hover:bg-white/[.07] hover:text-text">
                      <input type="checkbox" checked={!hiddenColumns.has(column.key)}
                        onChange={() => toggleColumn(column.key)} className="accent-current" />
                      {column.header}
                    </label>
                  ))}
                  <button type="button" onClick={resetColumns}
                    className="mt-1 w-full cursor-pointer rounded-lg border-t border-white/[.08] px-1.5 pt-2 text-left text-[11px] text-faint hover:text-text">
                    Reset layout
                  </button>
                </div>
              )}
            </div>
          )}
          {hasFilter && <Button size="sm" variant="subtle" icon={<X className="size-3.5" />} onClick={clearFilters}>Clear</Button>}
          {groupFilter && view === "tracks" && (
            <span className="rounded-lg border border-accent-hi/25 bg-accent/15 px-2 py-1 text-[11.5px] text-muted">
              Group: {[groupFilter.artist, groupFilter.album, groupFilter.album_artist].filter(Boolean).join(" — ")}
            </span>
          )}
          {(grouped || view === "discover") && (
            <div className="ml-auto flex items-center gap-2">
              <span className="text-[11px] text-muted">Grid</span>
              <ViewToggle value={cards.view} columns={cards.columns} onChange={cards.setView} onCycleColumns={cards.cycleColumns} />
            </div>
          )}
        </div>

        {selectedTracks.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-accent-hi/25 bg-accent/10 px-3 py-1.5">
            <span className="mr-1 text-[11.5px] font-semibold text-text">{selectedTracks.length} in work set</span>
            <Button size="sm" onClick={() => setInspectorTab("tags")}>Tags</Button>
            <Button size="sm" onClick={() => setInspectorTab("art")}>Art</Button>
            <Button size="sm" onClick={() => setInspectorTab("lyrics")}>Lyrics</Button>
            <Button size="sm" onClick={() => setInspectorTab("taste")}>Taste</Button>
            <Button size="sm" variant="subtle" onClick={clearSelection}>Clear</Button>
          </div>
        )}

        {filtersOpen && (
          <div className="flex flex-wrap items-center gap-2 rounded-xl border border-white/[.08] bg-white/[.025] p-2.5">
            <button type="button" aria-pressed={likedOnly} onClick={() => { setLikedOnly((value) => !value); setDislikedOnly(false); setPage(1); }}
              className={`cursor-pointer rounded-lg px-2.5 py-1 text-[11.5px] ${likedOnly ? "bg-pink-500/25 text-pink-300" : "bg-white/[.06] text-muted hover:text-text"}`}>Liked only</button>
            <button type="button" aria-pressed={dislikedOnly} onClick={() => { setDislikedOnly((value) => !value); setLikedOnly(false); setPage(1); }}
              className={`cursor-pointer rounded-lg px-2.5 py-1 text-[11.5px] ${dislikedOnly ? "bg-red-500/25 text-red-300" : "bg-white/[.06] text-muted hover:text-text"}`}>Disliked only</button>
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
            <div className="flex w-[250px] shrink-0 flex-col rounded-xl border border-white/[.08] bg-white/[.02]">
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
                selected={groupSelection}
                onSelect={(id) => {
                  const group = groups.find((item) => groupId(view, item) === id);
                  if (group) void selectGroup(group, view);
                }}
                onActivate={(group) => void queueGroup(group, view)}
                onProfile={(group) => openProfile(view === "albums"
                  ? { kind: "album", name: group.name, artist: group.artist }
                  : { kind: "artist", name: group.name })}
                onMetadata={view === "albums" ? (group) => void inspectGroup(group, "albums") : undefined} />
            ) : (
              <GroupList groups={groups} kind={view}
                selected={groupSelection}
                onSelect={(id) => {
                  const group = groups.find((item) => groupId(view, item) === id);
                  if (group) void selectGroup(group, view);
                }}
                onActivate={(group) => void queueGroup(group, view)}
                onProfile={(group) => openProfile(view === "albums"
                  ? { kind: "album", name: group.name, artist: group.artist }
                  : { kind: "artist", name: group.name })}
                onMetadata={view === "albums" ? (group) => void inspectGroup(group, "albums") : undefined} />
            )}
          </div>
        )}

        {view === "discover" && (
          <div className="scroll min-h-0 flex-1 space-y-3 overflow-y-auto p-1">
            <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
              <SectionHeader icon={<Disc3 className="size-4" />} title="Latest added albums"
                detail="Click once to load into the work set; double-click to play" />
              <div className="flex h-[320px] flex-col">
                <GroupGrid groups={highlights?.latest_albums ?? []} kind="albums" columns={cards.columns}
                  selected={groupSelection}
                  onSelect={(id) => {
                    const group = (highlights?.latest_albums ?? []).find((item) => groupId("albums", item) === id);
                    if (group) void inspectGroup(group, "albums");
                  }}
                  onActivate={(group) => void queueGroup(group, "albums")}
                  onProfile={(group) => openProfile({ kind: "album", name: group.name, artist: group.artist })}
                  onMetadata={(group) => void inspectGroup(group, "albums")} />
              </div>
            </section>
            <div className="grid gap-3 lg:grid-cols-2">
              <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                <SectionHeader icon={<Sparkles className="size-4" />} title="Most played" detail="Taste signals stay local" />
                <CompactTrackList tracks={highlights?.most_played ?? []}
                  onPlay={(track) => queueTracks([track])}
                  onLike={(track, liked) => void setLiked(track, liked)}
                  onSelect={(track) => { setSelection([track]); setInspectorTab("details"); }} />
              </section>
              <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                <SectionHeader icon={<RefreshCw className="size-4" />} title="Recently played" detail="Your listening history" />
                <CompactTrackList tracks={highlights?.recently_played ?? []}
                  onPlay={(track) => queueTracks([track])}
                  onLike={(track, liked) => void setLiked(track, liked)}
                  onSelect={(track) => { setSelection([track]); setInspectorTab("details"); }} />
              </section>
            </div>
          </div>
        )}

        {paged && (
          <div className="flex flex-wrap items-center gap-3 text-[11.5px] text-muted">
            <span>{totalCount.toLocaleString()} {grouped ? (totalCount === 1 ? view.slice(0, -1) : view) : (totalCount === 1 ? "track" : "tracks")}</span>
            {selected.size > 0 && <span>{selected.size} in work set</span>}
            {tableVisible && (
              <>
                <button type="button" disabled={!rows.length}
                  onClick={() => selectRows(new Set(rows.map((row) => row.path)))}
                  className="cursor-pointer rounded-lg px-2 py-1 text-[11px] text-accent-hi hover:bg-white/10 disabled:opacity-30">
                  Select page
                </button>
                <span className="text-[10.5px] text-faint">Shift-click range · Ctrl-click add · Ctrl+A all</span>
              </>
            )}
            {!grouped && <span className="ml-auto">{formatBytes(rows.reduce((sum, row) => sum + (row.size ?? 0), 0))} on this page</span>}
            <button type="button" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}
              className={`cursor-pointer rounded-lg px-2 py-1 hover:bg-white/10 disabled:opacity-30 ${grouped && !selected.size ? "ml-auto" : ""}`}>Previous</button>
            <span>Page {page}</span>
            <button type="button" disabled={!hasMore} onClick={() => setPage((value) => value + 1)}
              className="cursor-pointer rounded-lg px-2 py-1 hover:bg-white/10 disabled:opacity-30">Next</button>
            <button type="button" title="Reload" onClick={() => void onChanged()}
              className="cursor-pointer rounded-lg p-1 hover:bg-white/10"><RefreshCw className="size-3.5" /></button>
          </div>
        )}
      </Glass>

      <Inspector onChanged={() => void onChanged()} />
    </div>
  );
}

function rootPathLabel(rootId: number | null, fallback?: string): string {
  return rootId && fallback ? fallback : "all roots";
}
