import { ImagePlus, Search, Tags, Undo2, Wand2, X } from "lucide-react";
import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import clsx from "clsx";
import { AlbumGrid } from "../components/AlbumGrid";
import { DirectoryTree } from "../components/DirectoryTree";
import { Button, Chip, ConfirmDialog, Empty, Glass, Switch, ViewToggle, formatBytes } from "../components/ui";
import { albumRepresentatives, groupByAlbum } from "../lib/albums";
import { core } from "../lib/core";
import { useCoverPicker } from "../lib/cover";
import { useStore } from "../lib/store";
import { useAlbumCovers } from "../lib/useAlbumCovers";
import { useViewMode } from "../lib/view";
import { TAG_FIELDS, type CoverCurrentInfo, type CoverImageInfo, type TagField, type TagRow } from "../lib/types";

const LABEL: Record<TagField, string> = {
  title: "Title", artist: "Artist", albumartist: "Album artist", album: "Album",
  genre: "Genre", date: "Year", discnumber: "Disc", tracknumber: "Track",
  narrator: "Narrator", series: "Series", series_part: "Series part", volume: "Volume",
};

type ContentKind = "music" | "audiobook" | "podcast";
const CONTENT_PREFIXES: Record<Exclude<ContentKind, "music">, string[]> = {
  audiobook: ["audiobooks/", "audiobook/"],
  podcast: ["podcasts/", "podcast/"],
};
function contentKind(path: string): ContentKind {
  const relative = path.replace(/^\/+/, "").toLowerCase();
  for (const kind of ["audiobook", "podcast"] as const) {
    if (CONTENT_PREFIXES[kind].some((prefix) => relative.startsWith(prefix))) return kind;
  }
  return "music";
}
const KIND_LABEL: Record<ContentKind, string> = { music: "Music", audiobook: "Audiobook", podcast: "Podcast" };
const blank = Object.fromEntries(TAG_FIELDS.map((f) => [f, ""])) as Record<TagField, string>;

function Tile({ title, src, note, children, active }: { title: string; src: string | null; note?: string; children?: React.ReactNode; active?: boolean }) {
  return (
    <div className={clsx("flex-1 rounded-2xl border bg-white/[.045] p-3 transition", active ? "border-accent-hi/70 shadow-[0_0_0_4px_rgba(82,145,240,.18)]" : "border-white/[.09]")}>
      <div className="mb-2 text-[11.5px] text-muted">{title}</div>
      <div className="relative grid aspect-square place-items-center overflow-hidden rounded-xl bg-black/30">
        {src ? <img src={src} alt="" className="size-full object-cover" style={title.includes("device") ? { imageRendering: "pixelated" } : undefined} draggable={false} /> : children}
      </div>
      {note && <div className="mt-2 truncate text-[11.5px] text-muted">{note}</div>}
    </div>
  );
}

const COVER_PRESETS = [
  { id: "dap", label: "DAP Neo (128×128)", max_side: 128, square_crop: true },
  { id: "500", label: "Balanced (500px)", max_side: 500, square_crop: false },
  { id: "1000", label: "Max (1000px)", max_side: 1000, square_crop: false },
] as const;

function fmtDims(info: CoverImageInfo | null | undefined): string {
  if (!info) return "None";
  const dims = info.width && info.height ? `${info.width}×${info.height}` : "Unknown size";
  return `${dims} · ${formatBytes(info.bytes)}`;
}

// Fields that make sense to set on many tracks at once. Title and track numbers are
// deliberately excluded: setting those across a selection would flatten an album.
const BULK_FIELDS = ["albumartist", "album", "genre", "date", "narrator", "series", "series_part", "volume"] as const;
type BulkField = (typeof BULK_FIELDS)[number];
const isNumericField = (field: BulkField) => field === "series_part" || field === "volume";

export function TagsPage() {
  const {
    card, tagRows, tagsLoading, loadTags, invalidate, undoOperation, undoLastForCard,
    startActivity, finishActivity,
  } = useStore();
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<"all" | ContentKind>("all");
  const { view, setView, columns, cycleColumns } = useViewMode("tags-view");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [values, setValues] = useState<Record<TagField, string>>(blank);
  const [mixed, setMixed] = useState<Set<TagField>>(new Set());
  const [dirty, setDirty] = useState<Set<TagField>>(new Set());
  const [current, setCurrent] = useState<CoverCurrentInfo | null>(null);
  const [presetId, setPresetId] = useState<(typeof COVER_PRESETS)[number]["id"]>("dap");
  const [embed, setEmbed] = useState(true);
  const [folder, setFolder] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [applying, setApplying] = useState(false);
  const [bulkField, setBulkField] = useState<BulkField>("narrator");
  const [bulkValue, setBulkValue] = useState("");
  const [bulkBusy, setBulkBusy] = useState(false);
  const preset = useMemo(() => COVER_PRESETS.find((p) => p.id === presetId) ?? COVER_PRESETS[0], [presetId]);
  const coverOpts = useMemo(() => ({ max_side: preset.max_side, square_crop: preset.square_crop }), [preset]);
  const cover = useCoverPicker(coverOpts);
  const search = useRef<HTMLInputElement>(null);

  useEffect(() => { if (card) loadTags().catch((e) => toast.error((e as Error).message)); }, [card, loadTags]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); search.current?.focus(); } };
    window.addEventListener("keydown", onKey); return () => window.removeEventListener("keydown", onKey);
  }, []);

  const rows = useMemo(() => {
    const q = query.toLowerCase().trim();
    const all = tagRows ?? [];
    return all.filter((r) => {
      if (kind !== "all" && contentKind(r.path) !== kind) return false;
      return !q || `${r.path} ${Object.values(r.tags).join(" ")}`.toLowerCase().includes(q);
    });
  }, [tagRows, query, kind]);
  const byPath = useMemo(() => new Map((tagRows ?? []).map((r) => [r.path, r])), [tagRows]);
  const picked: TagRow[] = useMemo(() => [...selected].map((p) => byPath.get(p)).filter((r): r is TagRow => !!r), [selected, byPath]);
  const albums = useMemo(() => groupByAlbum(rows), [rows]);
  const representatives = useMemo(() => albumRepresentatives(albums), [albums]);
  const covers = useAlbumCovers(card, representatives, view === "grid");
  const gridAlbums = useMemo(() => albums.map((group) => ({
    key: group.key,
    title: group.album,
    subtitle: group.artist,
    tracks: group.tracks,
    cover: covers[group.tracks[0]?.path ?? ""] ?? null,
  })), [albums, covers]);

  // Fill the form from the selection: a shared value is shown, differing values leave it blank.
  useEffect(() => {
    const next = { ...blank }; const m = new Set<TagField>();
    for (const f of TAG_FIELDS) {
      const distinct = new Set(picked.map((r) => r.tags[f]));
      if (distinct.size === 1) next[f] = [...distinct][0]; else if (distinct.size > 1) m.add(f);
    }
    setValues(next); setMixed(m); setDirty(new Set());
  }, [picked]);

  // Current art of the first selected track (ignore stale answers).
  const firstPath = picked[0]?.path;
  useEffect(() => {
    setCurrent(null);
    if (!firstPath) return;
    let alive = true;
    const t = setTimeout(() => core.coverCurrent(card, firstPath).then((r) => alive && setCurrent(r)).catch(() => {}), 120);
    return () => { alive = false; clearTimeout(t); };
  }, [firstPath, card]);

  const edit = (f: TagField, v: string) => { setValues((x) => ({ ...x, [f]: v })); setDirty((d) => new Set(d).add(f)); };
  const hasChange = dirty.size > 0 || !!cover.source;

  // Record every batch in the activity centre, including its exact undo ID.
  const recordEdit = (title: string, detail: string, operation: string) => {
    const id = startActivity(title, { detail, card });
    finishActivity(id, "done", { operation, detail });
  };

  const undo = async (operation?: string) => {
    try {
      const restored = operation ? await undoOperation(operation) : await undoLastForCard();
      toast.success(`Restored ${restored} file${restored === 1 ? "" : "s"}`);
      cover.clear(); invalidate(); await loadTags(true);
    } catch (e) { toast.error((e as Error).message); }
  };

  const apply = async () => {
    setApplying(true);
    try {
      const edits = Object.fromEntries([...dirty].map((f) => [f, values[f].trim()]));
      const changes = Object.fromEntries(picked.map((r) => [r.path, edits]));
      const isResizeCurrent = !!cover.source?.track && !cover.source?.image_path && !cover.source?.image_b64;
      const r = await core.applyEdits(
        card,
        changes,
        isResizeCurrent ? null : cover.source,
        embed,
        folder,
        { ...coverOpts, resize_current: isResizeCurrent },
      );
      const skipped = Object.keys(r.skipped).length;
      recordEdit("Tag edit", `${r.changed.length} track${r.changed.length === 1 ? "" : "s"} changed`, r.operation);
      toast.success(`Changed ${r.changed.length} file${r.changed.length === 1 ? "" : "s"}${r.covers_written.length ? ` · ${r.covers_written.length} folder cover` : ""}`, {
        description: skipped ? `${skipped} skipped — ${Object.values(r.skipped)[0]}` : "Backed up first. Run Build so the player sees it.",
        action: { label: "Undo", onClick: () => void undo(r.operation) },
      });
      cover.clear(); invalidate(); await loadTags(true);
    } catch (e) { toast.error((e as Error).message); } finally { setApplying(false); }
  };

  // One apply_edits call for the whole selection means one backup and one undo.
  const bulkApply = async (fields: Record<string, string>, what: string) => {
    if (!picked.length) return;
    setBulkBusy(true);
    try {
      const changes = Object.fromEntries(picked.map((r) => [r.path, fields]));
      const r = await core.applyEdits(card, changes, null, false, false);
      const skipped = Object.keys(r.skipped).length;
      recordEdit(what, `${r.changed.length} track${r.changed.length === 1 ? "" : "s"}`, r.operation);
      toast.success(`${what}: ${r.changed.length} track${r.changed.length === 1 ? "" : "s"}`, {
        description: skipped ? `${skipped} skipped — ${Object.values(r.skipped)[0]}` : "One backup for the whole batch.",
        action: { label: "Undo", onClick: () => void undo(r.operation) },
      });
      invalidate(); await loadTags(true);
    } catch (e) { toast.error((e as Error).message); } finally { setBulkBusy(false); }
  };

  const copyShared = () => {
    const first = picked[0];
    if (!first) return;
    const fields: Record<string, string> = {};
    for (const f of BULK_FIELDS) if (first.tags[f]) fields[f] = first.tags[f];
    if (!Object.keys(fields).length) return toast.info("The first track has no shared tags to copy");
    void bulkApply(fields, "Copied tags from first track");
  };

  const field = (f: TagField, span = "") => {
    const numeric = f === "series_part" || f === "volume";
    return (
      <input
        key={f} className={clsx("input", span)} value={values[f]} disabled={picked.length === 0}
        type={numeric ? "number" : "text"} min={numeric ? 0 : undefined} max={numeric ? 65535 : undefined}
        placeholder={mixed.has(f) ? `${LABEL[f]} · multiple values` : LABEL[f]} aria-label={LABEL[f]}
        onChange={(e) => edit(f, e.target.value)}
      />
    );
  };

  return (
    <div className="flex h-full min-h-0 gap-4">
      <Glass className="flex min-w-0 flex-1 flex-col p-5">
        <div className="mb-3 flex items-center justify-between gap-3">
          <h1 className="text-[22px] font-semibold">Tags &amp; covers</h1>
          <div className="flex items-center gap-3">
            <span className="text-[12px] text-muted">{tagRows ? `${rows.length.toLocaleString()} tracks${selected.size ? ` · ${selected.size} selected` : ""}` : ""}</span>
            <ViewToggle value={view} columns={columns} onChange={setView} onCycleColumns={cycleColumns} />
          </div>
        </div>
        <div className="relative mb-3">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
          <input ref={search} className="input !pl-9 !pr-24" placeholder="Search tags, narrator, series or path" value={query} onChange={(e) => setQuery(e.target.value)} />
          <select
            aria-label="Content type"
            className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg border border-white/[.10] bg-[#20232b] px-2 py-1 text-[11.5px] text-muted"
            value={kind}
            onChange={(e) => setKind(e.target.value as "all" | ContentKind)}
          >
            <option value="all">All types</option>
            <option value="music">Music</option>
            <option value="audiobook">Audiobooks</option>
            <option value="podcast">Podcasts</option>
          </select>
        </div>
        {!card ? <Empty icon={<Tags className="size-6" />} title="Choose a card first" hint="Pick your SD card above to edit its tags." /> :
          tagsLoading && !tagRows ? <div className="flex flex-col gap-2">{Array.from({ length: 9 }, (_, i) => <div key={i} className="skeleton h-9" />)}</div> :
            view === "list" ? (
              <DirectoryTree
                items={rows}
                getPath={(r) => r.path}
                selected={selected}
                onSelect={setSelected}
                forceExpand={query.trim().length > 0}
                renderLabel={(r, filename) => (
                  <>
                    <span className="font-medium">{r.tags.title || filename}</span>
                    {r.tags.artist && <span className="ml-2 text-[11.5px] text-muted">{r.tags.artist}</span>}
                    {contentKind(r.path) !== "music" && (
                      <span className="ml-2 rounded-md bg-accent/15 px-1.5 py-0.5 text-[10px] text-accent-hi">
                        {KIND_LABEL[contentKind(r.path)]}
                      </span>
                    )}
                  </>
                )}
                renderMeta={(r) => (
                  <span>
                    {[r.tags.album, r.tags.narrator, r.tags.series, r.tags.genre, r.tags.date.slice(0, 4)].filter(Boolean).join(" · ")}
                  </span>
                )}
                empty={<Empty icon={<Tags className="size-6" />} title={tagRows?.length ? "No matches" : "No music found"} hint={tagRows?.length ? "Try a different search." : undefined} />}
              />
            ) : (
              <AlbumGrid
                albums={gridAlbums}
                columns={columns}
                getPath={(r) => r.path}
                selected={selected}
                onSelect={setSelected}
                renderTrack={(r) => (
                  <>
                    <span className="font-medium">{r.tags.title || r.path.split("/").pop()}</span>
                    {r.tags.artist && <span className="ml-1.5 text-faint">— {r.tags.artist}</span>}
                    {contentKind(r.path) !== "music" && (
                      <span className="ml-1.5 text-[10px] text-accent-hi">{KIND_LABEL[contentKind(r.path)]}</span>
                    )}
                  </>
                )}
                renderTrackMeta={(r) => r.tags.series_part || r.tags.volume || r.tags.tracknumber
                  ? <span className="shrink-0 tabular-nums text-faint">
                      {[r.tags.series_part && `Part ${r.tags.series_part}`,
                        r.tags.volume && `Vol ${r.tags.volume}`, r.tags.tracknumber].filter(Boolean).join(" · ")}
                    </span> : null}
                empty={<Empty icon={<Tags className="size-6" />} title={tagRows?.length ? "No matches" : "No music found"} hint={tagRows?.length ? "Try a different search." : undefined} />}
              />
            )}
        <div className="mt-3 text-[12px] text-faint">
          {view === "list"
            ? "Click to select · Shift-click for a range · Ctrl-click to add · Ctrl+A for all"
            : "Click a track to select · click the badge to select the whole album · Ctrl-click to add"}
        </div>
      </Glass>

      <Glass className="flex w-[420px] shrink-0 flex-col">
        <div className="scroll flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-5">
          <div className="flex items-baseline justify-between">
            <h2 className="text-[15px] font-semibold">Edit selection</h2>
            <span className="text-[12px] text-muted">{picked.length === 0 ? "Select tracks" : `${picked.length} track${picked.length === 1 ? "" : "s"}`}</span>
          </div>
          <div className="grid grid-cols-3 gap-2">
            {field("title", "col-span-3")}{field("artist", "col-span-3")}{field("albumartist", "col-span-3")}
            {field("album", "col-span-2")}{field("genre")}
            {field("date")}{field("discnumber")}{field("tracknumber")}
          </div>
          <div className="mt-1 text-[12px] font-medium text-muted">Audiobook &amp; podcast</div>
          <div className="grid grid-cols-3 gap-2">
            {field("narrator", "col-span-3")}{field("series", "col-span-3")}
            {field("series_part")}{field("volume")}
          </div>
          <p className="text-[11.5px] text-muted">Only fields you change are written. Clear a field and apply to remove it. Content type comes from the folder path.</p>

          <details className="rounded-xl border border-white/10 bg-white/[.04] px-3.5 py-3">
            <summary className="cursor-pointer text-[12.5px] font-medium text-muted">Bulk tools · {picked.length} selected</summary>
            <div className="mt-3 flex gap-2">
              <select aria-label="Bulk field" value={bulkField}
                onChange={(e) => { setBulkField(e.target.value as BulkField); setBulkValue(""); }}
                className="input w-[130px] cursor-pointer !py-1.5 text-[12px]">
                {BULK_FIELDS.map((f) => <option key={f} value={f}>{LABEL[f]}</option>)}
              </select>
              <input className="input min-w-0 flex-1 !py-1.5 text-[12px]" value={bulkValue}
                type={isNumericField(bulkField) ? "number" : "text"}
                min={isNumericField(bulkField) ? 0 : undefined} max={isNumericField(bulkField) ? 65535 : undefined}
                placeholder={isNumericField(bulkField) ? "0–65535" : `Set ${LABEL[bulkField]} on all selected`}
                aria-label={`New ${LABEL[bulkField]} for all selected tracks`}
                onChange={(e) => setBulkValue(e.target.value)} />
            </div>
            <div className="mt-2 flex flex-wrap gap-2">
              <Button size="sm" variant="subtle" loading={bulkBusy} disabled={!picked.length || !bulkValue.trim()}
                onClick={() => void bulkApply({ [bulkField]: bulkValue.trim() }, `Set ${LABEL[bulkField]}`)}>
                Set on {picked.length || "—"}
              </Button>
              <Button size="sm" variant="subtle" loading={bulkBusy} disabled={!picked.length}
                onClick={() => void bulkApply({ [bulkField]: "" }, `Cleared ${LABEL[bulkField]}`)}>
                Clear field
              </Button>
              <Button size="sm" variant="subtle" disabled={bulkBusy || picked.length < 2} onClick={copyShared}>
                Copy shared from first
              </Button>
            </div>
            <p className="mt-2 text-[11px] text-faint">All bulk actions are one backup and one undo. “Copy shared” skips title and track numbers.</p>
          </details>

          <div className="mt-1 flex gap-3">
            <Tile title="Current" src={current?.image ?? null} note={picked.length ? (current?.active ? fmtDims(current.active) : "no art") : undefined}>
              <span className="text-[12px] text-faint">No art</span>
            </Tile>
            <Tile
              title="New · device view"
              src={cover.preview?.device ?? null}
              active={cover.hover}
              note={cover.preview
                ? `${cover.preview.prepared_width ?? cover.preview.size}×${cover.preview.prepared_height ?? cover.preview.size}${cover.preview.prepared_bytes ? ` · ${formatBytes(cover.preview.prepared_bytes)}` : ""}`
                : undefined}
            >
              <button onClick={() => void cover.pick()} className="flex size-full cursor-pointer flex-col items-center justify-center gap-1.5 text-muted transition hover:text-text">
                <ImagePlus className="size-6" /><span className="text-[12px]">{cover.busy ? "Loading…" : "Drop or choose"}</span>
              </button>
              <AnimatePresence>
                {cover.source && (
                  <motion.button initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={cover.clear} aria-label="Remove new cover"
                    className="absolute right-1.5 top-1.5 grid size-6 cursor-pointer place-items-center rounded-full bg-black/60 text-white hover:bg-black/80"><X className="size-3.5" /></motion.button>
                )}
              </AnimatePresence>
            </Tile>
          </div>
          {current && picked.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              <Chip label="cover.jpg" value={current.has_cover_jpg && current.folder ? fmtDims(current.folder) : current.folder ? `${current.folder.filename} (${fmtDims(current.folder)})` : "Missing"} tone={current.has_cover_jpg ? "good" : undefined} />
              <Chip label="Embedded" value={fmtDims(current.embedded)} tone={current.embedded ? "good" : undefined} />
            </div>
          )}
          <div className="flex items-center gap-2">
            <select
              aria-label="Cover output size"
              className="input flex-1 cursor-pointer !py-1.5 text-[12px]"
              value={presetId}
              onChange={(e) => {
                const next = COVER_PRESETS.find((p) => p.id === e.target.value) ?? COVER_PRESETS[0];
                setPresetId(next.id);
                if (cover.source) void cover.reload({ max_side: next.max_side, square_crop: next.square_crop });
              }}
            >
              {COVER_PRESETS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select>
            {current?.image && firstPath && (
              <Button size="sm" variant="subtle" icon={<Wand2 className="size-3.5" />} onClick={() => void cover.load({ path: card, track: firstPath }, coverOpts)}>
                Resize current
              </Button>
            )}
          </div>
          {cover.preview && <Button size="sm" variant="subtle" icon={<Wand2 className="size-3.5" />} onClick={() => void cover.pick()}>Choose a different image</Button>}
          <div className="divide-y divide-white/[.07]">
            <Switch title="Embed in the files" detail="MP3, FLAC and M4A" checked={embed} onChange={setEmbed} />
            <Switch title="Write cover.jpg" detail="In each album folder" checked={folder} onChange={setFolder} />
          </div>
        </div>
        <div className="flex gap-2.5 border-t border-white/[.08] p-4">
          <Button className="flex-1" variant="primary" size="lg" loading={applying} disabled={picked.length === 0 || !hasChange} onClick={() => setConfirm(true)}>Apply to selection</Button>
          <Button size="lg" icon={<Undo2 className="size-4" />} onClick={() => void undo()}>Undo</Button>
        </div>
      </Glass>

      <ConfirmDialog
        open={confirm} onOpenChange={setConfirm} title={`Write changes to ${picked.length} file${picked.length === 1 ? "" : "s"}?`} confirm="Apply"
        body={<>
          {dirty.size > 0 && <div>Fields: {[...dirty].map((f) => LABEL[f]).join(", ")}.</div>}
          {cover.source && <div>New cover {embed && "embedded"}{embed && folder && " and "}{folder && "written as cover.jpg"}.</div>}
          <div className="mt-2">Originals are backed up on this computer and can be undone.</div>
        </>}
        onConfirm={() => void apply()}
      />
    </div>
  );
}
