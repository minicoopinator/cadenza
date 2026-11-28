import { Database, FolderPlus, LibraryBig, RefreshCw, Search, ScanLine } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { VirtualTable, type Column } from "../components/VirtualTable";
import { Button, Chip, Empty, Glass, formatBytes, formatDuration } from "../components/ui";
import { core } from "../lib/core";
import { toPlayable } from "../lib/playable";
import { useStore } from "../lib/store";
import type { Track } from "../lib/types";

const PAGE_SIZE = 100;

export function LibraryPage() {
  const { roots, stats, refreshRoots, refreshStats, startActivity, appendLog, finishActivity,
    setQueue } = useStore();
  const [rootId, setRootId] = useState<number | null>(null);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("path");
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState<Track[]>([]);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [newPath, setNewPath] = useState("");
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    if (rootId === null && roots.length) setRootId(roots[0].id);
    if (rootId !== null && !roots.some((root) => root.id === rootId)) setRootId(roots[0]?.id ?? null);
  }, [roots, rootId]);

  useEffect(() => {
    const timer = window.setTimeout(() => { setQuery(search); setPage(1); }, 220);
    return () => window.clearTimeout(timer);
  }, [search]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const result = await core.query({
        q: query, root_id: rootId ?? undefined, sort, page, page_size: PAGE_SIZE,
      });
      setRows(result.items);
      setTotal(result.total);
      setHasMore(result.has_more);
      setSelected(new Set());
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setLoading(false);
    }
  }, [query, rootId, sort, page, revision]);

  useEffect(() => { void load(); }, [load]);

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
    const id = startActivity({ title: "Scanning library", detail: "Only changed files are parsed", root: roots.find((r) => r.id === rootId)?.path ?? "all roots" });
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

  const columns = useMemo<Column<Track>[]>(() => [
    { key: "title", header: "Title", width: "2.2fr", render: (row) => row.title || row.relative },
    { key: "artist", header: "Artist", width: "1.4fr", render: (row) => row.artist },
    { key: "album", header: "Album", width: "1.4fr", render: (row) => row.album },
    { key: "genre", header: "Genre", width: "1fr", render: (row) => row.genre },
    { key: "year", header: "Year", width: "70px", render: (row) => row.year || "—" },
    { key: "duration", header: "Time", width: "70px", align: "right", render: (row) => formatDuration(row.duration_ms ?? 0) },
  ], []);

  return (
    <Glass className="flex h-full flex-col gap-3 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-0">
          <h1 className="flex items-center gap-2 text-[18px] font-semibold"><LibraryBig className="size-5 text-accent-hi" />Library</h1>
          <p className="text-[12px] text-muted">Persistent catalog · incremental scans · instant search</p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
            <input value={search} onChange={(event) => setSearch(event.target.value)}
              placeholder="Search title, artist, album…" aria-label="Search library"
              className="w-[250px] rounded-xl border border-white/10 bg-white/[.05] py-2 pl-8 pr-3 text-[12.5px] outline-none placeholder:text-faint focus:border-accent-hi/60" />
          </div>
          <select value={sort} onChange={(event) => { setSort(event.target.value); setPage(1); }} aria-label="Sort"
            className="cursor-pointer rounded-xl border border-white/10 bg-white/[.05] px-2.5 py-2 text-[12.5px] outline-none">
            <option value="path">Path</option><option value="title">Title</option>
            <option value="artist">Artist</option><option value="album">Album</option>
            <option value="year">Year</option><option value="recent">Recently changed</option>
          </select>
          <select value={rootId ?? ""} onChange={(event) => { setRootId(Number(event.target.value) || null); setPage(1); }} aria-label="Library root"
            className="cursor-pointer rounded-xl border border-white/10 bg-white/[.05] px-2.5 py-2 text-[12.5px] outline-none">
            <option value="">All roots</option>
            {roots.map((root) => <option key={root.id} value={root.id}>{root.label || root.path}</option>)}
          </select>
          <Button icon={<ScanLine className="size-4" />} variant="primary" onClick={() => void scan()}>Scan</Button>
        </div>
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

      <div className="flex min-h-0 flex-1 flex-col rounded-xl border border-white/[.08]">
        {loading && <div className="px-3 py-1.5 text-[11px] text-accent-hi">Loading {total.toLocaleString()} matches…</div>}
        <VirtualTable rows={rows} columns={columns} rowId={(row) => row.path}
          selected={selected} onSelect={setSelected}
          onActivate={(row) => setQueue(rows.map((item) => toPlayable(item, item.root_path)),
            rows.findIndex((item) => item.path === row.path))}
          empty={roots.length === 0 ? (
            <Empty icon={<Database className="size-6" />} title="No library folders yet"
              hint="Add a folder above, then scan it. Cadenza parses only new or changed files." />
          ) : (
            <Empty icon={<Search className="size-6" />} title="No matching tracks"
              hint="Try a different search or add another library folder." />
          )} />
      </div>

      <div className="flex items-center gap-3 text-[11.5px] text-muted">
        <span>{total.toLocaleString()} track{total === 1 ? "" : "s"}</span>
        <span>{selected.size ? `${selected.size} selected` : ""}</span>
        <span className="ml-auto">{formatBytes(rows.reduce((sum, row) => sum + (row.size ?? 0), 0))} on this page</span>
        <button type="button" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}
          className="cursor-pointer rounded-lg px-2 py-1 hover:bg-white/10 disabled:opacity-30">Previous</button>
        <span>Page {page}</span>
        <button type="button" disabled={!hasMore} onClick={() => setPage((value) => value + 1)}
          className="cursor-pointer rounded-lg px-2 py-1 hover:bg-white/10 disabled:opacity-30">Next</button>
        <button type="button" title="Reload" onClick={() => void refreshStats()}
          className="cursor-pointer rounded-lg p-1 hover:bg-white/10"><RefreshCw className="size-3.5" /></button>
      </div>
    </Glass>
  );
}
