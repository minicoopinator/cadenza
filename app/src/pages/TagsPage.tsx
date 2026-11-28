import {
  Disc3, Heart, ImagePlus, ListMusic, RotateCcw, Save, Search, WandSparkles, X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { GroupGrid, GroupList, LikeButton, RatingStars } from "../components/LibraryCards";
import { VirtualTable, type Column } from "../components/VirtualTable";
import { Button, Empty, Glass, ViewToggle, formatDuration } from "../components/ui";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import {
  TAG_FIELDS, TAG_LABELS, type TagField, type Track,
} from "../lib/types";
import type { LibraryGroup } from "../lib/types";
import { useViewMode } from "../lib/view";

type View = "tracks" | "artists" | "albums";
const PAGE_SIZE = 100;
const GROUP_SIZE = 48;
const LABEL: Record<string, string> = TAG_LABELS;

function tagsFromTrack(track: Track): Record<TagField, string> {
  return {
    title: track.title, artist: track.artist, albumartist: track.album_artist,
    album: track.album, genre: track.genre, date: track.date,
    discnumber: track.disc_no ? String(track.disc_no) : "",
    tracknumber: track.track_no ? String(track.track_no) : "",
    narrator: "", series: "", series_part: "", volume: "",
    rating: track.rating != null ? String(track.rating) : "",
  };
}

export function TagsPage() {
  const { roots, refreshStats, startActivity, appendLog, finishActivity } = useStore();
  const cards = useViewMode("cadenza-tags-groups");
  const [view, setView] = useState<View>("tracks");
  const [rootId, setRootId] = useState<number | null>(null);
  const [rows, setRows] = useState<Track[]>([]);
  const [groups, setGroups] = useState<LibraryGroup[]>([]);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [groupFilter, setGroupFilter] = useState<{ artist?: string; album?: string } | null>(null);
  const [sort, setSort] = useState("path");
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [draft, setDraft] = useState<Partial<Record<TagField, string>>>({});
  const [dirty, setDirty] = useState<Set<TagField>>(new Set());
  const [cover, setCover] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [revision, setRevision] = useState(0);

  const root = roots.find((item) => item.id === rootId) ?? roots[0] ?? null;
  const grouped = view !== "tracks";

  useEffect(() => {
    if (rootId === null && roots.length) setRootId(roots[0].id);
    if (rootId !== null && !roots.some((item) => item.id === rootId)) setRootId(roots[0]?.id ?? null);
  }, [roots, rootId]);

  useEffect(() => {
    setSort(grouped ? "name" : "path");
    setPage(1);
    setSelected(new Set());
  }, [view, grouped]);

  useEffect(() => {
    const timer = window.setTimeout(() => { setQuery(search); setPage(1); }, 220);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    if (!root && roots.length === 0) return;
    const params: Record<string, unknown> = {
      q: query || undefined, root_id: rootId ?? undefined, sort, page,
      ...(grouped ? { page_size: GROUP_SIZE } : {
        page_size: PAGE_SIZE, ...(groupFilter ?? {}),
      }),
    };
    let alive = true;
    setLoading(true);
    const request = grouped ? core.libraryGroups(view, params) : core.query(params);
    request.then((result) => {
      if (!alive) return;
      if ("kind" in result) {
        setGroups(result.items);
        setTotal(result.total);
        setHasMore(result.has_more);
      } else {
        setRows(result.items);
        setTotal(result.total);
        setHasMore(result.has_more);
      }
      setLoading(false);
    }).catch((error) => {
      if (alive) { toast.error((error as Error).message); setLoading(false); }
    });
    return () => { alive = false; };
  }, [root?.path, rootId, query, groupFilter, sort, page, view, grouped, revision, roots.length]);

  useEffect(() => {
    const first = rows.find((row) => selected.has(row.relative));
    setDraft(first ? tagsFromTrack(first) : {});
    setDirty(new Set());
    setCover(null);
  }, [rows, selected]);

  const setLiked = async (track: Track, liked: boolean) => {
    try {
      await core.trackFeedback(track.path, { liked });
      setRows((current) => current.map((row) => row.path === track.path ? { ...row, liked: liked ? 1 : 0 } : row));
      setRevision((value) => value + 1);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const columns = useMemo<Column<Track>[]>(() => [
    { key: "title", header: "Title", width: "1.8fr", render: (row) => row.title || row.relative.split("/").pop() },
    { key: "artist", header: "Artist", width: "1.2fr", render: (row) => row.artist },
    { key: "album", header: "Album", width: "1.3fr", render: (row) => row.album },
    { key: "genre", header: "Genre", width: "1fr", render: (row) => row.genre },
    { key: "year", header: "Year", width: "64px", render: (row) => row.year || "—" },
    { key: "rating", header: "Rating", width: "82px", render: (row) => <RatingStars value={row.rating} /> },
    {
      key: "liked", header: "Like", width: "44px",
      render: (row) => <LikeButton liked={row.liked} onToggle={() => void setLiked(row, !row.liked)} />,
    },
    { key: "time", header: "Time", width: "68px", align: "right", render: (row) => formatDuration(row.duration_ms ?? 0) },
  ], []);

  const apply = async () => {
    if (!root || selected.size === 0) return;
    const changes: Record<string, Record<string, string>> = {};
    const fields = Object.fromEntries([...dirty].map((field) => [field, draft[field] ?? ""]));
    if (!dirty.size && !cover) return;
    for (const relative of selected) changes[relative] = fields;
    const id = startActivity({ title: "Applying tag edits", detail: `${selected.size} track(s)`, root: root.path });
    try {
      const result = await core.applyEdits(root.path, changes,
        cover ? { image_b64: cover } : null, Boolean(cover), false, {},
      );
      appendLog(id, `Changed ${result.changed.length}, skipped ${Object.keys(result.skipped).length}`);
      finishActivity(id, "done", result.operation);
      await refreshStats();
      setRevision((value) => value + 1);
      toast.success(`Updated ${result.changed.length} track(s) · backup saved`);
    } catch (error) {
      appendLog(id, (error as Error).message);
      finishActivity(id, "error");
      toast.error((error as Error).message);
    }
  };

  const bulkLiked = async (liked: boolean) => {
    const targets = rows.filter((row) => selected.has(row.relative));
    if (!targets.length) return;
    try {
      await Promise.all(targets.map((track) => core.trackFeedback(track.path, { liked })));
      toast.success(`${liked ? "Liked" : "Unliked"} ${targets.length} track(s)`);
      setRevision((value) => value + 1);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const revert = useCallback(() => {
    const first = rows.find((row) => selected.has(row.relative));
    setDraft(first ? tagsFromTrack(first) : {});
    setDirty(new Set());
    setCover(null);
  }, [rows, selected]);

  const pickCover = (file: File | undefined) => {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setCover(String(reader.result));
    reader.readAsDataURL(file);
  };

  const openGroup = async (group: LibraryGroup, kind: "artists" | "albums") => {
    const filter = kind === "artists" ? { artist: group.name } : { artist: group.artist, album: group.name };
    setGroupFilter(filter);
    setSearch("");
    setQuery("");
    setSort("album");
    setPage(1);
    setView("tracks");
    try {
      const result = await core.query({ ...filter, root_id: rootId ?? undefined, page_size: 1000 });
      setSelected(new Set(result.items.map((track) => track.relative)));
      toast.info(`${result.total} track(s) from “${group.name}” selected`);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  if (!root) {
    return <Glass className="grid h-full place-items-center"><Empty icon={<WandSparkles className="size-6" />}
      title="Add a library folder first" hint="Scan a folder on the Library page, then come back to edit tags." /></Glass>;
  }

  return (
    <Glass className="flex h-full min-h-0 flex-col gap-3 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-[18px] font-semibold"><WandSparkles className="size-5 text-accent-hi" />Tag editor</h1>
          <p className="text-[12px] text-muted">Backed up and verified before every write</p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <select value={root.id} onChange={(event) => setRootId(Number(event.target.value))} aria-label="Library root"
            className="cursor-pointer rounded-xl border border-white/10 bg-white/[.05] px-2.5 py-2 text-[12.5px]">
            {roots.map((item) => <option key={item.id} value={item.id}>{item.label || item.path}</option>)}
          </select>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
            <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Filter tracks…" aria-label="Filter tracks"
              className="w-[200px] rounded-xl border border-white/10 bg-white/[.05] py-2 pl-8 pr-3 text-[12.5px] outline-none placeholder:text-faint" />
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1 rounded-xl border border-white/[.08] bg-white/[.025] p-1">
        {([
          { id: "tracks", label: "Tracks", icon: ListMusic },
          { id: "artists", label: "Artists", icon: WandSparkles },
          { id: "albums", label: "Albums", icon: Disc3 },
        ] as Array<{ id: View; label: string; icon: typeof ListMusic }>).map(({ id, label, icon: Icon }) => (
          <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}
            className={`flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12px] transition ${view === id
              ? "bg-accent/30 text-text" : "text-muted hover:bg-white/[.06] hover:text-text"}`}>
            <Icon className="size-3.5" />{label}
          </button>
        ))}
        {grouped && <div className="ml-auto"><ViewToggle value={cards.view} columns={cards.columns}
          onChange={cards.setView} onCycleColumns={cards.cycleColumns} /></div>}
      </div>

      {!grouped && groupFilter && (
        <div className="flex items-center gap-2 rounded-xl border border-accent-hi/30 bg-accent/15 px-3 py-1.5 text-[11.5px]">
          <span className="text-muted">Group:</span>
          <span>{[groupFilter.artist, groupFilter.album].filter(Boolean).join(" — ")}</span>
          <button type="button" onClick={() => { setGroupFilter(null); setSelected(new Set()); setPage(1); }}
            className="ml-auto flex cursor-pointer items-center gap-1 rounded px-1.5 py-0.5 hover:bg-white/10">
            <X className="size-3" />Clear
          </button>
        </div>
      )}

      {loading && <div className="text-[11px] text-accent-hi">Loading {total.toLocaleString()} matches…</div>}

      <div className="flex min-h-0 flex-1 gap-3">
        <div className="flex min-w-0 flex-1 flex-col rounded-xl border border-white/[.08]">
          {!grouped && (
            <VirtualTable rows={rows} columns={columns} rowId={(row) => row.relative}
              selected={selected} onSelect={setSelected}
              empty={<Empty icon={<Search className="size-6" />} title="No tracks"
                hint={loading ? "Reading tags…" : "Scan your library or clear the group filter."} />} />
          )}
          {grouped && cards.view === "grid" && (
            <GroupGrid groups={groups} kind={view} columns={cards.columns}
              selected={selected} onSelect={(id) => setSelected(new Set([id]))}
              onActivate={(group) => void openGroup(group, view)} />
          )}
          {grouped && cards.view === "list" && (
            <GroupList groups={groups} kind={view}
              selected={selected} onSelect={(id) => setSelected(new Set([id]))}
              onActivate={(group) => void openGroup(group, view)} />
          )}
        </div>

        <div className="scroll flex w-[320px] shrink-0 flex-col gap-2 overflow-y-auto rounded-xl border border-white/[.08] bg-white/[.025] p-3">
          <div className="text-[13px] font-semibold">Edit {selected.size || "no"} track{selected.size === 1 ? "" : "s"}</div>
          {TAG_FIELDS.map((field) => (
            <label key={field} className="block">
              <span className="mb-0.5 block text-[11px] text-muted">{LABEL[field]}</span>
              <input value={draft[field] ?? ""} disabled={!selected.size || grouped}
                onChange={(event) => {
                  setDraft((value) => ({ ...value, [field]: event.target.value }));
                  setDirty((value) => new Set(value).add(field));
                }}
                className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12.5px] outline-none focus:border-accent-hi/60 disabled:opacity-40" />
            </label>
          ))}
          <label className="mt-1 block cursor-pointer rounded-lg border border-dashed border-white/15 px-2.5 py-2 text-center text-[12px] text-muted hover:border-accent-hi/60 hover:text-text">
            <ImagePlus className="mr-1 inline size-3.5" />{cover ? "Cover chosen" : "Choose cover image"}
            <input type="file" accept="image/*" className="hidden" disabled={grouped}
              onChange={(event) => pickCover(event.target.files?.[0])} />
          </label>
          {cover && <img src={cover} alt="Selected cover" className="h-24 w-full rounded-lg object-cover" />}
          <div className="mt-1 flex gap-2">
            <Button variant="primary" icon={<Save className="size-4" />}
              disabled={grouped || !selected.size || (!dirty.size && !cover)} onClick={() => void apply()}>Apply</Button>
            <Button icon={<RotateCcw className="size-4" />} onClick={revert}>Reset</Button>
          </div>
          <div className="mt-2 flex flex-wrap gap-2 border-t border-white/[.08] pt-2">
            <Button size="sm" icon={<Heart className="size-3.5" />} disabled={grouped || !selected.size}
              onClick={() => void bulkLiked(true)}>Like</Button>
            <Button size="sm" disabled={grouped || !selected.size} onClick={() => void bulkLiked(false)}>Unlike</Button>
          </div>
          <p className="text-[10.5px] leading-relaxed text-faint">
            Ratings are written to the file with backup and undo. Likes stay in the local catalog.
          </p>
        </div>
      </div>

      {!grouped && (
        <div className="flex flex-wrap items-center gap-3 text-[11.5px] text-muted">
          <span>{total.toLocaleString()} tracks</span>
          <span>{selected.size ? `${selected.size} selected` : ""}</span>
          <select value={sort} onChange={(event) => { setSort(event.target.value); setPage(1); }} aria-label="Sort"
            className="cursor-pointer rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 text-[11.5px]">
            <option value="path">Path</option><option value="title">Title</option>
            <option value="artist">Artist</option><option value="album">Album</option>
            <option value="rating">Rating</option><option value="likes">Likes</option>
            <option value="plays">Most played</option><option value="added">Recently added</option>
          </select>
          <div className="ml-auto flex items-center gap-2">
            <button type="button" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}
              className="cursor-pointer rounded-lg px-2 py-1 hover:bg-white/10 disabled:opacity-30">Previous</button>
            <span>Page {page}</span>
            <button type="button" disabled={!hasMore} onClick={() => setPage((value) => value + 1)}
              className="cursor-pointer rounded-lg px-2 py-1 hover:bg-white/10 disabled:opacity-30">Next</button>
          </div>
        </div>
      )}
    </Glass>
  );
}
