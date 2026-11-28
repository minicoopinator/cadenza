import * as Dialog from "@radix-ui/react-dialog";
import clsx from "clsx";
import {
  AudioLines, Braces, Disc3, ExternalLink, GripVertical, Heart, ImagePlus, Info, PanelRightClose,
  PanelRightOpen, PenLine, Plus, Save, Sparkles, Trash2, UserRound, X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { toast } from "sonner";
import { useCoverPicker } from "../lib/cover";
import { useTrackCovers } from "../lib/covers";
import { core } from "../lib/core";
import { useStore, type ActivityStatus, type InspectorTab } from "../lib/store";
import {
  type AlbumDetail, type AlbumMetadata, type ArtistMetadata, type CoverCurrentInfo,
  type FieldDefinition, type FieldRegistry, type LyricsImportTrack, type LyricsInfo,
  type LyricsMode, type LibraryGroup, type LrclibResult, type FilenameParseRow,
  type RawChange, type RawFormat, type RawFrameRow, type RawPreviewRow,
  type RenamePreviewRow, type Root, type Track,
} from "../lib/types";
import { AlbumMetadataDialog } from "./AlbumMetadataDialog";
import { LikeButton, RatingStars, formatWhen } from "./LibraryCards";
import { LyricsPreviewDialog } from "./LyricsPreviewDialog";
import { Button, formatBytes, formatDuration } from "./ui";

const TABS: Array<{ id: InspectorTab; label: string; icon: typeof Info }> = [
  { id: "details", label: "Details", icon: Info },
  { id: "album", label: "Album", icon: Disc3 },
  { id: "artist", label: "Artist", icon: UserRound },
  { id: "tags", label: "Tags", icon: Save },
  { id: "raw", label: "Custom", icon: Braces },
  { id: "name", label: "Name", icon: PenLine },
  { id: "art", label: "Art", icon: ImagePlus },
  { id: "lyrics", label: "Lyrics", icon: AudioLines },
  { id: "taste", label: "Taste", icon: Heart },
];

type TagDraft = Record<string, string>;
type WritableTrack = Pick<Track, "path" | "relative" | "root_path">;
interface WriteActions {
  startActivity: (entry: { title: string; detail: string; root: string }) => string;
  appendLog: (id: string, line: string) => void;
  finishActivity: (id: string, status: ActivityStatus) => void;
  refreshStats: () => Promise<void>;
}

function fieldText(value: string | string[] | undefined): string {
  return Array.isArray(value) ? value.join("; ") : (value ?? "");
}

/** Only values shared by every selected track pre-fill the draft; the rest read ‹mixed›. */
function draftFromTags(rows: Array<{ tags: Record<string, string> }>, fields: FieldDefinition[]):
  { draft: TagDraft; mixed: Set<string> } {
  const draft: TagDraft = {};
  const mixed = new Set<string>();
  for (const field of fields) {
    if (!field.writable) continue;
    const values = rows.map((row) => row.tags[field.name] ?? "");
    if (values.length && values.every((value) => value === values[0])) draft[field.name] = values[0];
    else { draft[field.name] = ""; mixed.add(field.name); }
  }
  return { draft, mixed };
}

function allWritable(registry: FieldRegistry | null): FieldDefinition[] {
  return registry ? registry.groups.flatMap((group) => group.fields).filter((field) => field.writable) : [];
}

function groupFromTrack(track: Track, count: number): LibraryGroup {
  return {
    name: track.album || track.title, artist: track.album_artist || track.artist,
    track_count: count, album_count: 1, liked_count: 0, play_count: 0, skip_count: 0,
    last_played_ns: track.last_played_ns, added_ns: null, cover_path: null,
    cover_relative: track.relative, sample_path: track.path, relative: track.relative,
  };
}

interface PanelProps {
  tracks: Track[];
  root: Root | null;
  registry: FieldRegistry | null;
  tagRows: Array<{ path: string; tags: Record<string, string> }>;
  onChanged: () => void;
}

/** One previewed, backed-up write across several roots. */
async function writeTagFields(
  tracks: WritableTrack[], root: Root | null, fields: TagDraft, title: string,
  actions: WriteActions, onChanged: () => void,
): Promise<number> {
  const byRoot = new Map<string, Record<string, TagDraft>>();
  for (const track of tracks) {
    const rootPath = track.root_path || root?.path;
    if (!rootPath || !track.relative) continue;
    const rootChanges = byRoot.get(rootPath) ?? {};
    rootChanges[track.relative] = { ...(rootChanges[track.relative] ?? {}), ...fields };
    byRoot.set(rootPath, rootChanges);
  }
  if (!byRoot.size) return 0;
  const id = actions.startActivity({
    title, detail: `${tracks.length} track(s) · ${Object.keys(fields).length} field(s)`,
    root: root?.path ?? "all roots",
  });
  try {
    let changed = 0;
    for (const [rootPath, changes] of byRoot) {
      const result = await core.applyEdits(rootPath, changes, null, false, false, {});
      changed += result.changed.length;
    }
    actions.finishActivity(id, "done");
    await actions.refreshStats();
    onChanged();
    return changed;
  } catch (error) {
    actions.appendLog(id, (error as Error).message);
    actions.finishActivity(id, "error");
    throw error;
  }
}

function DetailsPanel({ tracks, root }: PanelProps) {
  const { stats } = useStore();
  if (!tracks.length) {
    return (
      <div className="space-y-2 text-[12px] text-muted">
        <p>Select tracks in the library to inspect them here.</p>
        <div className="rounded-xl border border-white/[.08] bg-white/[.03] p-3">
          <div className="text-[11px] uppercase tracking-wide text-faint">Catalog</div>
          <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-[12px]">
            <span>{Number(stats?.tracks ?? 0).toLocaleString()} tracks</span>
            <span>{Number(stats?.artists ?? 0).toLocaleString()} artists</span>
            <span>{Number(stats?.albums ?? 0).toLocaleString()} albums</span>
            <span>{formatDuration(Number(stats?.duration_ms ?? 0))}</span>
          </div>
          {root && <div className="mt-1 truncate text-[11px] text-faint">{root.path}</div>}
        </div>
      </div>
    );
  }
  if (tracks.length > 1) {
    const artists = new Set(tracks.map((track) => track.artist).filter(Boolean));
    const albums = new Set(tracks.map((track) => track.album).filter(Boolean));
    const genres = new Set(tracks.map((track) => track.genre).filter(Boolean));
    const size = tracks.reduce((sum, track) => sum + (track.size ?? 0), 0);
    return (
      <div className="space-y-2 text-[12px]">
        <div className="rounded-xl border border-white/[.08] bg-white/[.03] p-3">
          <div className="grid grid-cols-2 gap-2">
            <div><div className="text-[11px] text-faint">Selected</div><div className="font-semibold">{tracks.length}</div></div>
            <div><div className="text-[11px] text-faint">Duration</div><div className="font-semibold">{formatDuration(tracks.reduce((sum, t) => sum + (t.duration_ms ?? 0), 0))}</div></div>
            <div><div className="text-[11px] text-faint">Artists</div><div className="font-semibold">{artists.size}</div></div>
            <div><div className="text-[11px] text-faint">Albums</div><div className="font-semibold">{albums.size}</div></div>
          </div>
        </div>
        <div className="rounded-xl border border-white/[.08] bg-white/[.03] p-3 text-muted">
          <div className="mb-1 text-[11px] uppercase tracking-wide text-faint">Genres</div>
          <div className="flex flex-wrap gap-1">{[...genres].slice(0, 12).map((genre) =>
            <span key={genre} className="rounded-md bg-white/[.07] px-1.5 py-0.5 text-[11px]">{genre}</span>)}</div>
        </div>
        <div className="text-[11px] text-faint">{formatBytes(size)} on disk</div>
      </div>
    );
  }
  const track = tracks[0];
  const rows: Array<[string, string]> = [
    ["Title", track.title], ["Artist", track.artist], ["Album artist", track.album_artist],
    ["Album", track.album], ["Genre", track.genre], ["Year", track.year ? String(track.year) : "—"],
    ["Track", track.track_no ? String(track.track_no) : "—"], ["Disc", track.disc_no ? String(track.disc_no) : "—"],
    ["Codec", track.codec], ["Bitrate", track.bitrate ? `${track.bitrate} kb/s` : "—"],
    ["Sample rate", track.sample_rate ? `${track.sample_rate / 1000} kHz` : "—"],
    ["Channels", track.channels ? String(track.channels) : "—"],
    ["Plays", String(track.play_count)], ["Skips", String(track.skip_count)],
    ["Last played", formatWhen(track.last_played_ns)], ["Size", formatBytes(track.size)],
  ];
  return (
    <div className="space-y-3 text-[12px]">
      <div className="truncate rounded-xl border border-white/[.08] bg-white/[.03] p-3 text-[12.5px] font-semibold" title={track.path}>
        {track.title || track.relative.split("/").pop()}
      </div>
      <div className="divide-y divide-white/[.05] rounded-xl border border-white/[.08]">
        {rows.map(([label, value]) => (
          <div key={label} className="flex items-start gap-2 px-3 py-1.5">
            <span className="w-[88px] shrink-0 text-[11px] text-faint">{label}</span>
            <span className="min-w-0 flex-1 truncate" title={value}>{value || "—"}</span>
          </div>
        ))}
      </div>
      <div className="truncate text-[11px] text-faint" title={track.path}>{track.path}</div>
    </div>
  );
}

function TagsPanel({ tracks, root, registry, tagRows, onChanged }: PanelProps) {
  const actions = useStore();
  const fields = useMemo(() => allWritable(registry), [registry]);
  const [draft, setDraft] = useState<TagDraft>({});
  const [mixed, setMixed] = useState<Set<string>>(new Set());
  const [dirty, setDirty] = useState<Set<string>>(new Set());
  const [search, setSearch] = useState("");
  const selectionKey = [...tagRows.map((row) => row.path), ...tracks.map((track) => String(track.mtime_ns))].join("|");

  useEffect(() => {
    const next = draftFromTags(tagRows, fields);
    setDraft(next.draft);
    setMixed(next.mixed);
    setDirty(new Set());
  }, [selectionKey, fields]);

  const apply = async () => {
    if (!tracks.length || !dirty.size) return;
    const changes = Object.fromEntries([...dirty].map((field) => [field, draft[field] ?? ""]));
    try {
      const changed = await writeTagFields(tracks, root, changes, "Applying tag edits", actions, onChanged);
      toast.success(`Updated ${changed} track(s) · backup saved`);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  if (!tracks.length) return <p className="text-[12px] text-muted">Select tracks to edit their tags.</p>;
  if (!registry) return <p className="text-[12px] text-muted">Loading the field registry…</p>;
  const needle = search.trim().toLowerCase();
  return (
    <div className="space-y-2.5">
      <div className="rounded-lg border border-accent-hi/30 bg-accent/15 px-2.5 py-1.5 text-[11px] text-muted">
        {tracks.length === 1 ? "One track selected" : `Editing ${tracks.length} tracks`}. Only changed fields are written; every batch has a backup and undo.
      </div>
      <input value={search} onChange={(event) => setSearch(event.target.value)}
        placeholder="Find a field…" aria-label="Find a tag field"
        className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12px] outline-none placeholder:text-faint focus:border-accent-hi/60" />
      {registry.groups.map((group) => {
        const visible = group.fields.filter((field) => field.writable &&
          (!needle || field.label.toLowerCase().includes(needle) || field.name.includes(needle)));
        if (!visible.length) return null;
        return (
          <section key={group.key} className="rounded-xl border border-white/[.08]">
            <div className="border-b border-white/[.06] px-2.5 py-1 text-[10px] uppercase tracking-wide text-faint">{group.label}</div>
            <div className="space-y-1.5 p-2.5">
              {visible.map((field) => (
                <label key={field.name} className="block">
                  <span className="mb-0.5 flex items-center gap-1.5 text-[11px] text-muted">
                    {field.label}
                    {field.multi && <span className="text-[9px] text-faint">multi</span>}
                    {mixed.has(field.name) && !dirty.has(field.name) && <span className="rounded bg-white/10 px-1 text-[9px] text-muted">mixed</span>}
                    {dirty.has(field.name) && <span className="rounded bg-warn/20 px-1 text-[9px] text-warn">changed</span>}
                  </span>
                  <input value={draft[field.name] ?? ""}
                    placeholder={mixed.has(field.name) && !dirty.has(field.name) ? "‹mixed›" : tracks.length > 1 ? "same value for all" : ""}
                    onChange={(event) => {
                      setDraft((value) => ({ ...value, [field.name]: event.target.value }));
                      setDirty((value) => new Set(value).add(field.name));
                    }}
                    className={clsx("w-full rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12.5px] outline-none placeholder:text-faint focus:border-accent-hi/60",
                      dirty.has(field.name) && "border-warn/40")} />
                </label>
              ))}
            </div>
          </section>
        );
      })}
      <div className="flex gap-2 pt-1">
        <Button variant="primary" className="flex-1" disabled={!dirty.size} icon={<Save className="size-4" />} onClick={() => void apply()}>Apply</Button>
        <Button onClick={() => {
          const next = draftFromTags(tagRows, fields);
          setDraft(next.draft); setMixed(next.mixed); setDirty(new Set());
        }}>Reset</Button>
      </div>
    </div>
  );
}

const RAW_KINDS: Record<RawFormat, string[]> = {
  id3: ["TXXX", "WXXX"],
  mp4: ["freeform"],
  vorbis: ["comment"],
  ape: ["item"],
  asf: ["attribute"],
};
const SUFFIX_FORMAT: Record<string, RawFormat> = {
  mp3: "id3", m4a: "mp4", mp4: "mp4", m4b: "mp4", aac: "mp4",
  flac: "vorbis", ogg: "vorbis", oga: "vorbis", opus: "vorbis", ape: "ape", wma: "asf",
};

function formatForTrack(track: Track): RawFormat | null {
  return SUFFIX_FORMAT[(track.relative || "").split(".").pop()?.toLowerCase() ?? ""] ?? null;
}

function splitRawValues(text: string): string[] {
  return text.split(/[;\n]/).map((value) => value.trim()).filter(Boolean);
}

function rawLabel(frame: RawChange): string {
  const values = frame.values.length ? frame.values.join("; ") : "(delete)";
  return `${frame.kind}:${frame.key} = ${values}`;
}

interface RawDraftRow {
  id: string;
  format: RawFormat;
  kind: string;
  key: string;
  values: string;
  remove: boolean;
  existing: boolean;
}

interface RawPreviewEntry {
  root: string;
  row: RawPreviewRow;
}

/** Custom, non-registry frames: validated, previewed and backed up like every other write. */
function RawPanel({ tracks, root, onChanged }: PanelProps) {
  const actions = useStore();
  const [rows, setRows] = useState<RawFrameRow[]>([]);
  const [draft, setDraft] = useState<RawDraftRow[]>([]);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  const [preview, setPreview] = useState<RawPreviewEntry[] | null>(null);
  const selectionKey = tracks.map((track) =>
    `${track.root_path || root?.path}:${track.relative}:${track.mtime_ns ?? ""}`).join("|");

  useEffect(() => {
    let alive = true;
    setRows([]);
    const byRoot = new Map<string, string[]>();
    for (const track of tracks.slice(0, 200)) {
      const rootPath = track.root_path || root?.path;
      if (!rootPath || !track.relative) continue;
      byRoot.set(rootPath, [...(byRoot.get(rootPath) ?? []), track.relative]);
    }
    void Promise.all([...byRoot].map(async ([rootPath, relatives]) => {
      const items = await core.rawFramesRead(rootPath, relatives);
      return items.map((item) => ({ ...item, path: `${rootPath}/${item.path}` }));
    })).then((groups) => { if (alive) setRows(groups.flat()); })
      .catch((error) => toast.error((error as Error).message));
    return () => { alive = false; };
  }, [selectionKey, version]);

  const rowsKey = rows.map((row) => `${row.path}:${row.frames.map(
    (frame) => `${frame.format}/${frame.kind}/${frame.key}/${frame.values.join(",")}`).join(";")}`).join("|");
  useEffect(() => {
    const unique = new Map<string, RawDraftRow>();
    for (const row of rows) {
      for (const frame of row.frames) {
        const id = `${frame.format}|${frame.kind}|${frame.key}`;
        if (!unique.has(id)) unique.set(id, {
          id, format: frame.format as RawFormat, kind: frame.kind, key: frame.key,
          values: frame.values.join("; "), remove: false, existing: true,
        });
      }
    }
    setDraft([...unique.values()]);
    setDirty(false);
  }, [rowsKey]);

  const update = (id: string, patch: Partial<RawDraftRow>) => {
    setDraft((current) => current.map((row) => row.id === id ? { ...row, ...patch } : row));
    setDirty(true);
  };

  const changesByRoot = () => {
    const byRoot = new Map<string, Record<string, RawChange[]>>();
    for (const track of tracks) {
      const rootPath = track.root_path || root?.path;
      const format = formatForTrack(track);
      if (!rootPath || !track.relative || !format) continue;
      const operations = draft.filter((row) => row.format === format).map((row) => ({
        format: row.format, kind: row.kind, key: row.key.trim(),
        values: row.remove ? [] : splitRawValues(row.values),
      } as RawChange)).filter((operation) => operation.key);
      if (!operations.length) continue;
      const rootChanges = byRoot.get(rootPath) ?? {};
      rootChanges[track.relative] = [...(rootChanges[track.relative] ?? []), ...operations];
      byRoot.set(rootPath, rootChanges);
    }
    return byRoot;
  };

  const askPreview = async () => {
    const byRoot = changesByRoot();
    if (!byRoot.size) { toast.error("Add or change a custom frame first."); return; }
    setBusy(true);
    try {
      const groups = await Promise.all([...byRoot].map(async ([rootPath, changes]) => {
        const result = await core.rawFramesPreview(rootPath, changes);
        return result.items.map((row) => ({ root: rootPath, row }));
      }));
      setPreview(groups.flat());
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
    if (!preview) return;
    const byRoot = changesByRoot();
    const id = actions.startActivity({
      title: "Applying custom frame edits",
      detail: `${tracks.length} track(s) · ${draft.length} frame(s)`,
      root: root?.path ?? "all roots",
    });
    setBusy(true);
    try {
      let changed = 0;
      const problems: string[] = [];
      for (const [rootPath, changes] of byRoot) {
        const result = await core.applyEdits(rootPath, {}, null, false, false, { raw_changes: changes });
        changed += result.changed.length;
        for (const [path, reason] of Object.entries(result.skipped)) problems.push(`${path}: ${reason}`);
      }
      actions.finishActivity(id, problems.length ? "error" : "done");
      if (problems.length) actions.appendLog(id, problems.join("\n"));
      await actions.refreshStats();
      onChanged();
      setPreview(null);
      setVersion((value) => value + 1);
      toast.success(`Updated ${changed} track(s) · backup saved`);
    } catch (error) {
      actions.appendLog(id, (error as Error).message);
      actions.finishActivity(id, "error");
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (!tracks.length) return <p className="text-[12px] text-muted">Select tracks to inspect their custom frames.</p>;
  const invalidPreview = !!preview?.some(({ row }) => !!row.error || !row.planned.length);
  const defaultFormat = formatForTrack(tracks[0]) ?? "id3";
  return (
    <div className="space-y-2.5">
      <div className="rounded-lg border border-accent-hi/30 bg-accent/15 px-2.5 py-1.5 text-[11px] text-muted">
        User-defined TXXX, WXXX, MP4 freeform, Vorbis, APE and ASF text frames. Known fields stay in Tags;
        every write is previewed, backed up and undoable.
      </div>
      {preview && (
        <Dialog.Root open onOpenChange={(open) => { if (!open) setPreview(null); }}>
          <Dialog.Portal>
            <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm" />
            <Dialog.Content className="glass modal-panel fixed left-1/2 top-1/2 z-50 flex max-h-[80vh] w-[min(560px,94vw)] -translate-x-1/2 -translate-y-1/2 flex-col gap-2 p-5 focus:outline-none">
              <Dialog.Title className="text-[15px] font-semibold">Review custom frame changes</Dialog.Title>
              <Dialog.Description className="text-[11px] text-muted">
                Only the planned frames below are written. Each root gets its own backup and undo record.
              </Dialog.Description>
              <div className="scroll min-h-0 flex-1 space-y-1.5 overflow-y-auto">
                {preview.map(({ root: frameRoot, row }) => (
                  <section key={`${frameRoot}:${row.path}`} className="rounded-lg border border-white/[.08] bg-white/[.03] p-2.5">
                    <div className="truncate text-[11px] text-faint" title={`${frameRoot}/${row.path}`}>{frameRoot}/{row.path}</div>
                    {row.error && <div className="mt-1 text-[11px] text-bad">{row.error}</div>}
                    <div className="mt-1 text-[11px] text-muted">Current: {row.current.length ? row.current.map(rawLabel).join(" · ") : "none"}</div>
                    <div className="mt-0.5 text-[11px]">Planned: {row.planned.length ? row.planned.map(rawLabel).join(" · ") : "none"}</div>
                  </section>
                ))}
              </div>
              <div className="flex justify-end gap-2 pt-1">
                <Button onClick={() => setPreview(null)}>Cancel</Button>
                <Button variant="primary" disabled={invalidPreview || busy} loading={busy}
                  onClick={() => void confirm()}>Apply frames</Button>
              </div>
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      )}
      <div className="flex items-center justify-between">
        <span className="text-[11px] uppercase tracking-wide text-faint">Custom frames</span>
        <Button size="sm" icon={<Plus className="size-3.5" />} onClick={() => {
          setDraft((current) => [...current, {
            id: `new-${Date.now()}-${current.length}`, format: defaultFormat,
            kind: RAW_KINDS[defaultFormat][0], key: "", values: "", remove: false, existing: false,
          }]);
          setDirty(true);
        }}>Add frame</Button>
      </div>
      {!draft.length && <p className="rounded-lg border border-white/[.08] p-3 text-[11px] text-faint">No custom text frames found.</p>}
      {draft.map((row) => (
        <section key={row.id} className="space-y-1.5 rounded-xl border border-white/[.08] p-2.5">
          {row.existing ? (
            <div className="flex items-center justify-between gap-2">
              <span className="truncate text-[11px] text-muted" title={row.key}>
                {row.format.toUpperCase()} · {row.kind} · {row.key}
              </span>
              <Button size="sm" variant={row.remove ? "subtle" : "danger"} icon={<Trash2 className="size-3.5" />}
                onClick={() => update(row.id, { remove: !row.remove })}>
                {row.remove ? "Keep" : "Remove"}
              </Button>
            </div>
          ) : (
            <div className="grid grid-cols-[1fr_1fr] gap-1.5">
              <select value={row.format} aria-label="Custom frame format"
                onChange={(event) => {
                  const format = event.target.value as RawFormat;
                  update(row.id, { format, kind: RAW_KINDS[format][0] });
                }}
                className="cursor-pointer rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 text-[11px]">
                {Object.keys(RAW_KINDS).map((format) => <option key={format} value={format}>{format.toUpperCase()}</option>)}
              </select>
              <select value={row.kind} aria-label="Custom frame type"
                onChange={(event) => update(row.id, { kind: event.target.value })}
                className="cursor-pointer rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 text-[11px]">
                {RAW_KINDS[row.format].map((kind) => <option key={kind} value={kind}>{kind}</option>)}
              </select>
              <input value={row.key} aria-label="Custom frame name" placeholder="Frame name"
                onChange={(event) => update(row.id, { key: event.target.value })}
                className="col-span-2 rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 text-[12px] outline-none placeholder:text-faint" />
              <Button size="sm" variant="subtle" className="col-span-2" icon={<X className="size-3.5" />}
                onClick={() => setDraft((current) => current.filter((item) => item.id !== row.id))}>Discard frame</Button>
            </div>
          )}
          {!row.remove && (
            <input value={row.values} aria-label="Custom frame values" placeholder="Values, separated by ;"
              onChange={(event) => update(row.id, { values: event.target.value })}
              className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 text-[12px] outline-none placeholder:text-faint" />
          )}
        </section>
      ))}
      <div className="flex gap-2 pt-1">
        <Button variant="primary" className="flex-1" disabled={!dirty || busy} loading={busy}
          icon={<Braces className="size-4" />} onClick={() => void askPreview()}>Preview & apply</Button>
        <Button onClick={() => { setVersion((value) => value + 1); setDirty(false); }}>Reset</Button>
      </div>
    </div>
  );
}

const NAME_TEMPLATE = "{artist}/{album}/{tracknumber:02d} - {title}";
const NAME_PATTERN = "{artist}/{album}/{tracknumber} - {title}";
const NAME_TOKENS = ["{artist}", "{album}", "{tracknumber:02d}", "{discnumber:02d}", "{date}", "{title}"];
const PARSE_TOKENS = ["{artist}", "{album}", "{tracknumber}", "{title}"];

interface NamePreviewEntry { root: string; row: RenamePreviewRow }
interface ParsePreviewEntry { root: string; row: FilenameParseRow }

/** Rename files from tags, or read tags back from filenames. Always previewed first. */
function NamePanel({ tracks, root, onChanged }: PanelProps) {
  const actions = useStore();
  const [mode, setMode] = useState<"rename" | "parse">("rename");
  const [template, setTemplate] = useState(NAME_TEMPLATE);
  const [pattern, setPattern] = useState(NAME_PATTERN);
  const [busy, setBusy] = useState(false);
  const [renamePreview, setRenamePreview] = useState<NamePreviewEntry[] | null>(null);
  const [parsePreview, setParsePreview] = useState<ParsePreviewEntry[] | null>(null);
  const selectionKey = tracks.map((track) =>
    `${track.root_path || root?.path}:${track.relative}:${track.mtime_ns ?? ""}`).join("|");

  useEffect(() => {
    setRenamePreview(null);
    setParsePreview(null);
  }, [selectionKey, mode]);

  const groupsByRoot = () => {
    const groups = new Map<string, string[]>();
    for (const track of tracks.slice(0, 200)) {
      const rootPath = track.root_path || root?.path;
      if (!rootPath || !track.relative) continue;
      groups.set(rootPath, [...(groups.get(rootPath) ?? []), track.relative]);
    }
    return groups;
  };

  const askPreview = async () => {
    if (!tracks.length) return;
    setBusy(true);
    try {
      const groups = groupsByRoot();
      if (mode === "rename") {
        const batches = await Promise.all([...groups].map(async ([rootPath, relatives]) => {
          const result = await core.renamePreview(rootPath, relatives, template);
          return result.items.map((row) => ({ root: rootPath, row }));
        }));
        setRenamePreview(batches.flat());
      } else {
        const batches = await Promise.all([...groups].map(async ([rootPath, relatives]) => {
          const result = await core.filenameParse(rootPath, relatives, pattern);
          return result.items.map((row) => ({ root: rootPath, row }));
        }));
        setParsePreview(batches.flat());
      }
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const confirmRename = async () => {
    if (!renamePreview) return;
    const moves = new Map<string, Record<string, string>>();
    for (const { root: rootPath, row } of renamePreview) {
      if (row.error || !row.planned) continue;
      const batch = moves.get(rootPath) ?? {};
      batch[row.path] = row.planned;
      moves.set(rootPath, batch);
    }
    if (!moves.size) return;
    const count = [...moves.values()].reduce((total, batch) => total + Object.keys(batch).length, 0);
    const id = actions.startActivity({
      title: "Renaming files", detail: `${count} file(s) · backup saved`,
      root: root?.path ?? "all roots",
    });
    setBusy(true);
    try {
      let moved = 0;
      const problems: string[] = [];
      for (const [rootPath, batch] of moves) {
        const result = await core.renameApply(rootPath, batch);
        moved += result.moved.length;
        for (const [path, reason] of Object.entries(result.skipped)) problems.push(`${path}: ${reason}`);
      }
      actions.finishActivity(id, problems.length ? "error" : "done");
      if (problems.length) actions.appendLog(id, problems.join("\n"));
      await actions.refreshStats();
      onChanged();
      setRenamePreview(null);
      toast.success(`Renamed ${moved} file(s) · backup saved`);
    } catch (error) {
      actions.appendLog(id, (error as Error).message);
      actions.finishActivity(id, "error");
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const confirmParse = async () => {
    if (!parsePreview) return;
    const changes = new Map<string, Record<string, Record<string, string | string[]>>>();
    for (const { root: rootPath, row } of parsePreview) {
      if (row.error || !Object.keys(row.planned).length) continue;
      const batch = changes.get(rootPath) ?? {};
      batch[row.path] = row.planned;
      changes.set(rootPath, batch);
    }
    if (!changes.size) return;
    const count = [...changes.values()].reduce((total, batch) => total + Object.keys(batch).length, 0);
    const id = actions.startActivity({
      title: "Parsing tags from filenames", detail: `${count} file(s) · backup saved`,
      root: root?.path ?? "all roots",
    });
    setBusy(true);
    try {
      let updated = 0;
      const problems: string[] = [];
      for (const [rootPath, batch] of changes) {
        const result = await core.applyEdits(rootPath, batch, null, false, false, {});
        updated += result.changed.length;
        for (const [path, reason] of Object.entries(result.skipped)) problems.push(`${path}: ${reason}`);
      }
      actions.finishActivity(id, problems.length ? "error" : "done");
      if (problems.length) actions.appendLog(id, problems.join("\n"));
      await actions.refreshStats();
      onChanged();
      setParsePreview(null);
      toast.success(`Parsed ${updated} file(s) · backup saved`);
    } catch (error) {
      actions.appendLog(id, (error as Error).message);
      actions.finishActivity(id, "error");
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (!tracks.length) {
    return <p className="text-[12px] text-muted">Select tracks to rename or parse their filenames.</p>;
  }
  const renameInvalid = !renamePreview?.length
    || renamePreview.some(({ row }) => !!row.error || !row.planned);
  const parseInvalid = !parsePreview?.length
    || parsePreview.some(({ row }) => !!row.error || !Object.keys(row.planned).length);
  const tokens = mode === "rename" ? NAME_TOKENS : PARSE_TOKENS;
  const input = mode === "rename" ? template : pattern;
  const setInput = mode === "rename" ? setTemplate : setPattern;

  return (
    <div className="space-y-2.5">
      <div className="rounded-lg border border-accent-hi/30 bg-accent/15 px-2.5 py-1.5 text-[11px] text-muted">
        Rename files from tags or read tags back from filenames. Use <code>/</code> for folders;
        the extension is preserved. Every batch is previewed, backed up and undoable.
      </div>
      <div className="flex gap-1" role="tablist" aria-label="Name tool mode">
        {(["rename", "parse"] as const).map((item) => (
          <button key={item} type="button" role="tab" aria-selected={mode === item}
            onClick={() => setMode(item)}
            className={clsx("flex-1 cursor-pointer rounded-lg px-2 py-1.5 text-[11px] transition",
              mode === item ? "bg-accent/30 text-text" : "text-muted hover:bg-white/[.06] hover:text-text")}>
            {item === "rename" ? "Rename from tags" : "Parse from filename"}
          </button>
        ))}
      </div>
      <label className="block space-y-1">
        <span className="text-[11px] uppercase tracking-wide text-faint">
          {mode === "rename" ? "Name template" : "Filename pattern"}
        </span>
        <input value={input} aria-label={mode === "rename" ? "Name template" : "Filename pattern"}
          onChange={(event) => setInput(event.target.value)}
          className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2 py-1.5 text-[12px] outline-none placeholder:text-faint" />
      </label>
      <div className="flex flex-wrap gap-1">
        {tokens.map((token) => (
          <button key={token} type="button" title={`Insert ${token}`} onClick={() => setInput(`${input}${token}`)}
            className="cursor-pointer rounded-md border border-white/[.08] px-1.5 py-0.5 font-mono text-[10px] text-muted hover:border-accent-hi/40 hover:text-text">
            {token}
          </button>
        ))}
      </div>
      {renamePreview && (
        <Dialog.Root open onOpenChange={(open) => { if (!open) setRenamePreview(null); }}>
          <Dialog.Portal>
            <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm" />
            <Dialog.Content className="glass modal-panel fixed left-1/2 top-1/2 z-50 flex max-h-[80vh] w-[min(560px,94vw)] -translate-x-1/2 -translate-y-1/2 flex-col gap-2 p-5 focus:outline-none">
              <Dialog.Title className="text-[15px] font-semibold">Review file renames</Dialog.Title>
              <Dialog.Description className="text-[11px] text-muted">
                Only error-free paths are moved. Each root gets one backup and one undo record.
              </Dialog.Description>
              <div className="scroll min-h-0 flex-1 space-y-1.5 overflow-y-auto">
                {renamePreview.map(({ root: itemRoot, row }, index) => (
                  <section key={`${itemRoot}:${row.path}:${index}`} className="rounded-lg border border-white/[.08] bg-white/[.03] p-2.5">
                    <div className="truncate text-[11px] text-faint" title={`${itemRoot}/${row.path}`}>{row.path}</div>
                    {row.error && <div className="mt-1 text-[11px] text-bad">{row.error}</div>}
                    <div className="mt-1 break-all text-[11px] text-muted">From: {row.current}</div>
                    <div className="mt-0.5 break-all text-[11px]">To: {row.planned ?? "—"}</div>
                  </section>
                ))}
              </div>
              <div className="flex justify-end gap-2 pt-1">
                <Button onClick={() => setRenamePreview(null)}>Cancel</Button>
                <Button variant="primary" disabled={renameInvalid || busy} loading={busy}
                  onClick={() => void confirmRename()}>Rename files</Button>
              </div>
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      )}
      {parsePreview && (
        <Dialog.Root open onOpenChange={(open) => { if (!open) setParsePreview(null); }}>
          <Dialog.Portal>
            <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm" />
            <Dialog.Content className="glass modal-panel fixed left-1/2 top-1/2 z-50 flex max-h-[80vh] w-[min(560px,94vw)] -translate-x-1/2 -translate-y-1/2 flex-col gap-2 p-5 focus:outline-none">
              <Dialog.Title className="text-[15px] font-semibold">Review parsed tags</Dialog.Title>
              <Dialog.Description className="text-[11px] text-muted">
                Only planned values are written through the normal tag editor pipeline.
              </Dialog.Description>
              <div className="scroll min-h-0 flex-1 space-y-1.5 overflow-y-auto">
                {parsePreview.map(({ row }, index) => (
                  <section key={`${row.path}:${index}`} className="rounded-lg border border-white/[.08] bg-white/[.03] p-2.5">
                    <div className="truncate text-[11px] text-faint" title={row.path}>{row.path}</div>
                    {row.error && <div className="mt-1 text-[11px] text-bad">{row.error}</div>}
                    {Object.entries(row.planned).map(([field, values]) => (
                      <div key={field} className="mt-1 text-[11px]">
                        <span className="text-muted">{field}: </span>
                        <span className="text-muted line-through">{row.current[field] || "—"}</span>
                        <span> → {values.join("; ")}</span>
                      </div>
                    ))}
                  </section>
                ))}
              </div>
              <div className="flex justify-end gap-2 pt-1">
                <Button onClick={() => setParsePreview(null)}>Cancel</Button>
                <Button variant="primary" disabled={parseInvalid || busy} loading={busy}
                  onClick={() => void confirmParse()}>Write tags</Button>
              </div>
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      )}
      <div className="flex gap-2 pt-1">
        <Button variant="primary" className="flex-1" disabled={busy} loading={busy}
          icon={<PenLine className="size-4" />} onClick={() => void askPreview()}>Preview & apply</Button>
        <Button onClick={() => { setRenamePreview(null); setParsePreview(null); }}>Reset</Button>
      </div>
    </div>
  );
}

const ALBUM_FIELD_NAMES = [
  "album", "albumartist", "artist", "genre", "date", "originaldate", "label", "publisher",
  "copyright", "releasecountry", "releasestatus", "releasetype", "media", "compilation",
  "mood", "language", "grouping", "albumsort", "artistsort", "albumartistsort", "barcode",
  "catalognumber", "mb_release_id", "mb_releasegroup_id", "discnumber", "disctotal",
];

function FieldEditor({ field, value, mixed, dirty, onChange }: {
  field: FieldDefinition; value: string; mixed: boolean; dirty: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <label className="block">
      <span className="mb-0.5 flex items-center gap-1.5 text-[11px] text-muted">
        {field.label}
        {mixed && !dirty && <span className="rounded bg-white/10 px-1 text-[9px] text-muted">mixed</span>}
        {dirty && <span className="rounded bg-warn/20 px-1 text-[9px] text-warn">changed</span>}
      </span>
      <input value={value} onChange={(event) => onChange(event.target.value)}
        placeholder={mixed && !dirty ? "‹mixed›" : ""}
        className={clsx("w-full rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12.5px] outline-none placeholder:text-faint focus:border-accent-hi/60",
          dirty && "border-warn/40")} />
    </label>
  );
}

/** Shared album values and a stepper for per-track overrides in the same workspace. */
function AlbumPanel({ tracks, root, registry, onChanged }: PanelProps) {
  const actions = useStore();
  const first = tracks.find((track) => track.album) ?? tracks[0] ?? null;
  const artist = first?.album_artist || first?.artist || "";
  const album = first?.album || "";
  const [detail, setDetail] = useState<AlbumDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const [sharedDraft, setSharedDraft] = useState<TagDraft>({});
  const [sharedDirty, setSharedDirty] = useState<Set<string>>(new Set());
  const [step, setStep] = useState(0);
  const [trackDraft, setTrackDraft] = useState<TagDraft>({});
  const [trackDirty, setTrackDirty] = useState<Set<string>>(new Set());

  const reload = async () => {
    if (!album) { setDetail(null); return; }
    setDetail(await core.albumDetail(artist, album, { library_kind: actions.libraryKind }));
  };

  useEffect(() => {
    let alive = true;
    setDetail(null); setStep(0);
    if (!album) return;
    setBusy(true);
    void core.albumDetail(artist, album, { library_kind: actions.libraryKind })
      .then((result) => { if (alive) setDetail(result); })
      .catch((error) => toast.error((error as Error).message))
      .finally(() => { if (alive) setBusy(false); });
    return () => { alive = false; };
  }, [artist, album, actions.libraryKind]);

  useEffect(() => {
    if (!detail || !registry) return;
    const initial: TagDraft = {};
    for (const field of allWritable(registry)) {
      initial[field.name] = fieldText(detail.shared[field.name]);
    }
    setSharedDraft(initial); setSharedDirty(new Set());
  }, [detail, registry]);

  const current = detail?.tracks[Math.min(step, Math.max(0, detail.tracks.length - 1))];
  useEffect(() => {
    if (!current || !registry) return;
    const initial: TagDraft = {};
    for (const field of allWritable(registry)) {
      initial[field.name] = fieldText(current.tags[field.name]);
    }
    setTrackDraft(initial); setTrackDirty(new Set());
  }, [current?.path, registry]);

  if (!tracks.length) return <p className="text-[12px] text-muted">Select an album to see its shared tags and tracks.</p>;
  if (!album) return <p className="text-[12px] text-muted">The selected tracks do not belong to a single album.</p>;
  if (!registry) return <p className="text-[12px] text-muted">Loading the field registry…</p>;
  const fields = allWritable(registry).filter((field) =>
    showAll || ALBUM_FIELD_NAMES.includes(field.name) || (detail?.shared[field.name] != null));

  const applyShared = async () => {
    if (!detail || !sharedDirty.size) return;
    const changes = Object.fromEntries([...sharedDirty].map((field) => [field, sharedDraft[field] ?? ""]));
    try {
      const changed = await writeTagFields(detail.tracks, root, changes, "Album-wide tag edit", actions, onChanged);
      toast.success(`Updated ${changed} track(s) · backup saved`);
      await reload();
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const applyTrack = async () => {
    if (!current || !trackDirty.size) return;
    const changes = Object.fromEntries([...trackDirty].map((field) => [field, trackDraft[field] ?? ""]));
    try {
      const changed = await writeTagFields([current], root, changes, "Track tag edit", actions, onChanged);
      toast.success(changed ? "Track updated · backup saved" : "Nothing changed");
      await reload();
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  return (
    <div className="space-y-3 text-[12px]">
      <div className="rounded-xl border border-white/[.08] bg-white/[.03] p-3">
        <div className="flex items-start gap-2">
          <Disc3 className="mt-0.5 size-4 shrink-0 text-muted" />
          <div className="min-w-0">
            <div className="truncate font-semibold" title={album}>{album}</div>
            <div className="truncate text-[11px] text-muted" title={artist}>{artist || "Unknown artist"}</div>
          </div>
        </div>
        <div className="mt-2 text-[11px] text-faint">
          {detail ? `${detail.tracks.length} track(s) · ${Object.keys(detail.shared).length} shared field(s)` : busy ? "Loading album…" : ""}
        </div>
        {album && (
          <Button size="sm" className="mt-2" icon={<ExternalLink className="size-3.5" />}
            onClick={() => actions.openProfile({ kind: "album", name: album, artist })}>
            Full album profile
          </Button>
        )}
      </div>
      <section className="space-y-1.5">
        <div className="flex items-center justify-between">
          <span className="text-[11px] uppercase tracking-wide text-faint">Apply to all tracks</span>
          <button type="button" onClick={() => setShowAll((value) => !value)}
            className="cursor-pointer text-[11px] text-muted underline-offset-2 hover:text-text hover:underline">
            {showAll ? "Common fields" : "All fields"}
          </button>
        </div>
        {fields.map((field) => (
          <FieldEditor key={field.name} field={field} value={sharedDraft[field.name] ?? ""}
            mixed={detail?.tracks.length ? detail.tracks.some((track) => !track.tags[field.name]) : false}
            dirty={sharedDirty.has(field.name)}
            onChange={(value) => {
              setSharedDraft((draft) => ({ ...draft, [field.name]: value }));
              setSharedDirty((dirty) => new Set(dirty).add(field.name));
            }} />
        ))}
        <Button variant="primary" disabled={!sharedDirty.size} icon={<Save className="size-4" />}
          onClick={() => void applyShared()}>Apply to album</Button>
      </section>
      <section className="space-y-1.5 border-t border-white/[.08] pt-3">
        <div className="flex items-center justify-between">
          <span className="text-[11px] uppercase tracking-wide text-faint">Fine-grained tracks</span>
          {detail && detail.tracks.length > 0 && (
            <span className="text-[11px] text-muted">{step + 1} / {detail.tracks.length}</span>
          )}
        </div>
        {current ? (
          <>
            <div className="truncate rounded-lg bg-white/[.05] px-2 py-1.5 text-[12px]" title={current.path}>
              {current.title || current.relative.split("/").pop()}
            </div>
            <div className="flex gap-2">
              <Button className="flex-1" disabled={step <= 0} onClick={() => setStep((value) => value - 1)}>Previous</Button>
              <Button className="flex-1" disabled={step >= detail!.tracks.length - 1} onClick={() => setStep((value) => value + 1)}>Next</Button>
            </div>
            {allWritable(registry).map((field) => (
              <FieldEditor key={field.name} field={field} value={trackDraft[field.name] ?? ""}
                mixed={false} dirty={trackDirty.has(field.name)}
                onChange={(value) => {
                  setTrackDraft((draft) => ({ ...draft, [field.name]: value }));
                  setTrackDirty((dirty) => new Set(dirty).add(field.name));
                }} />
            ))}
            <Button variant="primary" disabled={!trackDirty.size} icon={<Save className="size-4" />}
              onClick={() => void applyTrack()}>Apply to track</Button>
          </>
        ) : <p className="text-[11px] text-muted">{busy ? "Loading tracks…" : "No tracks found for this album."}</p>}
      </section>
    </div>
  );
}

/** Opt-in artist enhancement: facts stay in the metadata cache until explicitly written. */
function ArtistPanel({ tracks, root, registry, onChanged }: PanelProps) {
  const actions = useStore();
  const first = tracks[0] ?? null;
  const artist = first?.album_artist || first?.artist || "";
  const [metadata, setMetadata] = useState<ArtistMetadata | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setMetadata(null);
  }, [artist]);

  if (!tracks.length) return <p className="text-[12px] text-muted">Select an artist to see their profile and discography.</p>;
  if (!artist) return <p className="text-[12px] text-muted">The selected tracks have no artist tag.</p>;

  const lookup = async (refresh = false) => {
    setBusy(true);
    const id = actions.startActivity({
      title: refresh ? "Refreshing artist data" : "Fetching artist data",
      detail: artist, root: root?.path ?? "metadata cache",
    });
    try {
      setMetadata(await core.metadataArtist(artist, {
        refresh, onProgress: (line) => actions.appendLog(id, line),
      }));
      actions.finishActivity(id, "done");
      toast.success("Artist data cached with source links");
    } catch (error) {
      actions.appendLog(id, (error as Error).message);
      actions.finishActivity(id, "error");
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const writeId = async () => {
    const mbid = metadata?.facts.mbid;
    if (!mbid || !registry?.groups.some((group) => group.fields.some(
      (field) => field.name === "mb_artist_id" && field.writable))) return;
    try {
      const changed = await writeTagFields(tracks, root, { mb_artist_id: mbid },
        "Writing MusicBrainz artist ID", actions, onChanged);
      toast.success(`Wrote artist ID to ${changed} track(s) · backup saved`);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const facts = metadata?.facts ?? {};
  const visibleFacts = [
    ["Type", facts.type], ["Country", facts.country], ["Area", facts.area],
    ["Active", facts.begin ? `${facts.begin}${facts.end ? ` – ${facts.end}` : ""}` : ""],
    ["MusicBrainz ID", facts.mbid], ["Wikidata", facts.wikidata_id],
  ].filter((row): row is [string, string] => Boolean(row[1]));
  return (
    <div className="space-y-3 text-[12px]">
      <div className="flex items-start gap-2 rounded-xl border border-white/[.08] bg-white/[.03] p-3">
        <UserRound className="mt-0.5 size-4 shrink-0 text-muted" />
        <div className="min-w-0">
          <div className="truncate font-semibold" title={artist}>{artist}</div>
          <div className="text-[11px] text-muted">{tracks.length} track(s) in the work set</div>
        </div>
      </div>
      <div className="flex gap-2">
        <Button variant="primary" className="flex-1" disabled={busy} icon={<Sparkles className="size-4" />}
          onClick={() => void lookup(false)}>{metadata ? "Refresh" : "Fetch bio & discography"}</Button>
        {metadata?.facts.mbid && <Button onClick={() => void writeId()}>Write MBID</Button>}
        {artist && <Button icon={<ExternalLink className="size-3.5" />}
          onClick={() => actions.openProfile({ kind: "artist", name: artist })}>Full profile</Button>}
      </div>
      {!metadata && <p className="text-[11px] leading-relaxed text-faint">
        Lookups are opt-in. Data is cached locally with source and licence; nothing is written to your files until you choose an apply action.
      </p>}
      {metadata && (
        <>
          {metadata.images[0]?.data_url && (
            <img src={metadata.images[0].data_url} alt={`${artist} artist image`}
              className="h-28 w-full rounded-xl border border-white/[.08] object-cover" />
          )}
          {visibleFacts.length > 0 && (
            <div className="divide-y divide-white/[.05] rounded-xl border border-white/[.08]">
              {visibleFacts.map(([label, value]) => (
                <div key={label} className="flex gap-2 px-2.5 py-1.5">
                  <span className="w-[92px] shrink-0 text-[11px] text-faint">{label}</span>
                  <span className="min-w-0 flex-1 truncate" title={value}>{value}</span>
                </div>
              ))}
            </div>
          )}
          {facts.bio && (
            <div className="rounded-xl border border-white/[.08] p-2.5">
              <div className="mb-1 text-[11px] uppercase tracking-wide text-faint">
                Biography · {facts.bio_title || artist}
              </div>
              <p className="max-h-40 overflow-y-auto text-[12px] leading-relaxed text-muted">{facts.bio}</p>
            </div>
          )}
          <div className="rounded-xl border border-white/[.08] p-2.5">
            <div className="mb-1 text-[11px] uppercase tracking-wide text-faint">Discography</div>
            {metadata.discography.length ? (
              <div className="scroll max-h-48 space-y-1 overflow-y-auto">
                {metadata.discography.map((item) => (
                  <div key={`${item.mbid || item.title}-${item.year}`} className="flex items-baseline gap-2">
                    <span className="w-8 shrink-0 text-[11px] text-faint">{item.year}</span>
                    <span className="min-w-0 flex-1 truncate" title={item.title}>{item.title}</span>
                    <span className="text-[10px] text-faint">{item.type}</span>
                  </div>
                ))}
              </div>
            ) : <p className="text-[11px] text-muted">No release groups found.</p>}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {metadata.sources.map((source) => (
              <a key={`${source.source}-${source.url}`} href={source.url} target="_blank" rel="noreferrer"
                className="rounded-md bg-white/[.07] px-1.5 py-0.5 text-[10.5px] text-muted hover:text-text"
                title={`${source.attribution} · ${source.license}`}>
                {source.source} ↗
              </a>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

function ArtPanel({ tracks, root, onChanged }: PanelProps) {
  const { startActivity, appendLog, finishActivity, refreshStats } = useStore();
  const picker = useCoverPicker({ square_crop: true });
  const [embed, setEmbed] = useState(true);
  const [folder, setFolder] = useState(false);
  const [metaGroup, setMetaGroup] = useState<LibraryGroup | null>(null);
  const [metadata, setMetadata] = useState<AlbumMetadata | null>(null);
  const [metaBusy, setMetaBusy] = useState(false);
  const [coverInfo, setCoverInfo] = useState<CoverCurrentInfo | null>(null);
  const firstTrack = tracks[0];
  const coverRoot = firstTrack?.root_path || root?.path || "";
  useEffect(() => {
    let active = true;
    if (!firstTrack || !coverRoot) { setCoverInfo(null); return; }
    core.coverCurrent(coverRoot, firstTrack.path)
      .then((info) => { if (active) setCoverInfo(info); })
      .catch(() => { if (active) setCoverInfo(null); });
    return () => { active = false; };
  }, [firstTrack?.path, coverRoot]);
  const coverTracks = tracks.map((track) => ({
    path: track.path, title: track.title, artist: track.artist, album: track.album,
    relative: track.relative, root_path: track.root_path,
  }));
  const covers = useTrackCovers(coverTracks);
  const current = tracks.length ? covers[tracks[0].path] : null;
  const preview = picker.preview?.image || picker.source?.image_b64 || null;

  const fetchMetadata = async () => {
    const track = tracks[0];
    if (!track) return;
    setMetaGroup(groupFromTrack(track, tracks.length));
    setMetadata(null);
    setMetaBusy(true);
    const id = startActivity({
      title: "Fetching album metadata", detail: `${track.album_artist || track.artist} — ${track.album || track.title}`,
      root: "local metadata cache",
    });
    try {
      setMetadata(await core.metadataAlbum(track.album_artist || track.artist, track.album || track.title,
        { onProgress: (line) => appendLog(id, line) }));
      finishActivity(id, "done");
    } catch (error) {
      appendLog(id, (error as Error).message);
      finishActivity(id, "error");
      toast.error((error as Error).message);
    } finally {
      setMetaBusy(false);
    }
  };

  const apply = async () => {
    if (!picker.source || !tracks.length) return;
    const byRoot = new Map<string, Record<string, Record<string, string>>>();
    for (const track of tracks) {
      const rootPath = track.root_path || root?.path;
      if (!rootPath || !track.relative) continue;
      byRoot.set(rootPath, { ...(byRoot.get(rootPath) ?? {}), [track.relative]: {} });
    }
    const id = startActivity({ title: "Embedding cover art", detail: `${tracks.length} track(s)`, root: root?.path ?? "all roots" });
    try {
      let changed = 0;
      for (const [rootPath, changes] of byRoot) {
        const result = await core.applyEdits(rootPath, changes, picker.source, embed, folder, { square_crop: true });
        changed += result.changed.length;
      }
      finishActivity(id, "done");
      await refreshStats();
      picker.clear();
      onChanged();
      toast.success(`Cover written to ${changed} track(s) · backup saved`);
    } catch (error) {
      appendLog(id, (error as Error).message);
      finishActivity(id, "error");
      toast.error((error as Error).message);
    }
  };

  if (!tracks.length) return <p className="text-[12px] text-muted">Select tracks to manage their artwork.</p>;
  return (
    <div className="space-y-3">
      <div className="aspect-square w-full overflow-hidden rounded-xl border border-white/10 bg-white/[.04]">
        {(preview || current) ? (
          <img src={preview || current || undefined} alt="Album cover preview" className="size-full object-cover" />
        ) : (
          <div className="grid size-full place-items-center"><Disc3 className="size-10 text-faint" /></div>
        )}
      </div>
      {coverInfo && (
        <div className="flex flex-wrap items-center gap-1.5 text-[10.5px] text-faint">
          <span className="rounded-md bg-white/[.06] px-1.5 py-0.5">
            Active: {coverInfo.source === "embedded" ? "embedded art"
              : coverInfo.source === "folder" ? `folder art (${coverInfo.folder?.filename ?? "image"})`
                : "none"}
          </span>
          {coverInfo.embedded && <span>Embedded copy available</span>}
          {coverInfo.folder && coverInfo.source !== "folder" && (
            <span>Folder file: {coverInfo.folder.filename}</span>
          )}
          {coverInfo.active?.width && coverInfo.active?.height && (
            <span>{coverInfo.active.width} × {coverInfo.active.height}</span>
          )}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" icon={<ImagePlus className="size-3.5" />} onClick={() => void picker.pick()}>Choose image</Button>
        <Button size="sm" icon={<Sparkles className="size-3.5" />} disabled={metaBusy} onClick={() => void fetchMetadata()}>Fetch info &amp; art</Button>
      </div>
      <div className="flex gap-1 rounded-xl border border-white/[.08] bg-white/[.03] p-1 text-[11.5px]">
        <button type="button" aria-pressed={embed} onClick={() => setEmbed((value) => !value)}
          className={clsx("flex-1 cursor-pointer rounded-lg px-2 py-1.5", embed ? "bg-accent/35 text-text" : "text-muted hover:text-text")}>Embed</button>
        <button type="button" aria-pressed={folder} onClick={() => setFolder((value) => !value)}
          className={clsx("flex-1 cursor-pointer rounded-lg px-2 py-1.5", folder ? "bg-accent/35 text-text" : "text-muted hover:text-text")}>Folder file</button>
      </div>
      {!embed && !folder && <div className="text-[11px] text-warn">Choose at least one destination.</div>}
      <Button variant="primary" className="w-full" disabled={!picker.source || (!embed && !folder)}
        icon={<Save className="size-4" />} onClick={() => void apply()}>Write cover</Button>
      <p className="text-[11px] leading-relaxed text-faint">
        Fetched facts are cached with source and licence; the cover is written only when you choose it and click Write cover.
      </p>
      <AlbumMetadataDialog group={metaGroup} metadata={metadata} loading={metaBusy}
        onClose={() => { setMetaGroup(null); setMetadata(null); }}
        onApplyCover={(url) => { void picker.load({ image_b64: url }); setMetaGroup(null); }} />
    </div>
  );
}

function LyricsPanel({ tracks, root, onChanged }: PanelProps) {
  const { startActivity, appendLog, finishActivity, refreshStats } = useStore();
  const first = tracks.length === 1 ? tracks[0] : null;
  const [info, setInfo] = useState<LyricsInfo | null>(null);
  const [draft, setDraft] = useState("");
  const [mode, setMode] = useState<LyricsMode>("both");
  const [hit, setHit] = useState<LrclibResult | null>(null);
  const [busy, setBusy] = useState(false);

  const rootPathFor = (track: Track) => track.root_path || root?.path || "";
  const firstRoot = first ? rootPathFor(first) : "";

  useEffect(() => {
    let alive = true;
    setInfo(null); setDraft(""); setHit(null);
    if (!first || !firstRoot || !first.relative) return;
    void core.lyricsRead(firstRoot, first.relative).then((result) => {
      if (!alive) return;
      setInfo(result);
      setDraft(result.embedded || result.sidecar || "");
    }).catch((error) => toast.error((error as Error).message));
    return () => { alive = false; };
  }, [first?.path, first?.mtime_ns, firstRoot]);

  const save = async () => {
    if (!first || !firstRoot || !first.relative) return;
    try {
      const result = await core.lyricsApply(firstRoot, { [first.relative]: draft }, mode);
      toast.success(result.changed.length ? "Lyrics saved" : `Not saved: ${Object.values(result.skipped)[0] ?? "unsupported"}`);
      await refreshStats();
      onChanged();
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const fetch = async () => {
    if (!first || !firstRoot || !first.relative) return;
    setBusy(true);
    try {
      setHit(await core.lyricsFetch(firstRoot, first.relative));
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const fetchAll = async () => {
    if (!tracks.length) return;
    const byRoot = new Map<string, LyricsImportTrack[]>();
    for (const track of tracks) {
      const rootPath = rootPathFor(track);
      if (!rootPath || !track.relative) continue;
      const list = byRoot.get(rootPath) ?? [];
      list.push({ path: track.relative, title: track.title, artist: track.artist, album: track.album });
      byRoot.set(rootPath, list);
    }
    if (!byRoot.size) return;
    const id = startActivity({
      title: "Fetching lyrics", detail: `${tracks.length} work-set track(s) · only missing`,
      root: byRoot.size === 1 ? [...byRoot.keys()][0] : `${byRoot.size} roots`,
    });
    try {
      let applied = 0; let missing = 0; let failed = 0; let operation: string | null = null;
      for (const [rootPath, list] of byRoot) {
        const report = await core.lyricsImportAlbum(rootPath, list, mode,
          { onlyMissing: true, onProgress: (line) => appendLog(id, line) });
        applied += report.applied; missing += report.missing.length;
        failed += Object.keys(report.failed).length;
        operation = report.operation ?? operation;
      }
      finishActivity(id, "done", operation ?? undefined);
      await refreshStats();
      onChanged();
      toast.success(`Applied ${applied}, no match ${missing}, failed ${failed}`);
    } catch (error) {
      appendLog(id, (error as Error).message);
      finishActivity(id, "error");
      toast.error((error as Error).message);
    }
  };

  if (!tracks.length) return <p className="text-[12px] text-muted">Select a track to read or import lyrics.</p>;
  if (!first) {
    return (
      <div className="space-y-3 text-[12px] text-muted">
        <p>{tracks.length} tracks selected. Pick one track to edit its lyrics, or import missing lyrics for the whole album-level work set.</p>
        <Button variant="primary" className="w-full" icon={<AudioLines className="size-4" />} onClick={() => void fetchAll()}>
          Import missing lyrics (all tracks)
        </Button>
        <div className="flex items-center gap-2">
          <span className="text-[11px]">Save as</span>
          <select value={mode} onChange={(event) => setMode(event.target.value as LyricsMode)} aria-label="Lyrics save mode"
            className="cursor-pointer rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 text-[12px]">
            <option value="both">Both</option><option value="embed">Embedded</option><option value="lrc">.lrc file</option>
          </select>
        </div>
      </div>
    );
  }
  return (
    <div className="flex min-h-0 flex-col gap-2 text-[12px]">
      <div className="truncate font-semibold" title={first.title || first.relative}>{first.title || first.relative.split("/").pop()}</div>
      {info && (
        <div className="flex flex-wrap gap-1.5 text-[11px] text-muted">
          <span className="rounded-md bg-white/[.07] px-1.5 py-0.5">{info.embedded ? "embedded" : "no embedded"}</span>
          <span className="rounded-md bg-white/[.07] px-1.5 py-0.5">{info.has_sidecar ? ".lrc" : "no .lrc"}</span>
          {info.synced && <span className="rounded-md bg-white/[.07] px-1.5 py-0.5">synced</span>}
        </div>
      )}
      <textarea value={draft} onChange={(event) => setDraft(event.target.value)} aria-label="Lyrics text"
        placeholder="Paste plain or synced [00:12.40] lyrics here…"
        className="min-h-[240px] w-full flex-1 resize-none rounded-xl border border-white/10 bg-white/[.05] p-2.5 font-mono text-[12px] leading-relaxed outline-none placeholder:text-faint focus:border-accent-hi/60" />
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[11px] text-muted">Save as</span>
        <select value={mode} onChange={(event) => setMode(event.target.value as LyricsMode)} aria-label="Lyrics save mode"
          className="cursor-pointer rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 text-[12px]">
          <option value="both">Both</option><option value="embed">Embedded</option><option value="lrc">.lrc file</option>
        </select>
        <Button size="sm" variant="primary" icon={<Save className="size-3.5" />} onClick={() => void save()}>Save track lyrics</Button>
        <Button size="sm" disabled={busy} icon={<Sparkles className="size-3.5" />} onClick={() => void fetch()}>Fetch track</Button>
      </div>
      {tracks.length > 1 && (
        <Button className="w-full" disabled={busy} icon={<AudioLines className="size-4" />} onClick={() => void fetchAll()}>
          Import missing lyrics for all {tracks.length} tracks
        </Button>
      )}
      <p className="text-[11px] leading-relaxed text-faint">Lookups send track metadata to lrclib.net. Nothing is written until you save.</p>
      <LyricsPreviewDialog track={hit ? first : null} hit={hit} loading={busy}
        onClose={() => setHit(null)}
        onSave={(text) => { setDraft(text); setHit(null); toast.success("Loaded into editor — click Save to write"); }} />
    </div>
  );
}

function TastePanel({ tracks, root, onChanged }: PanelProps) {
  const { startActivity, appendLog, finishActivity, refreshStats } = useStore();
  const setLiked = async (track: Track, liked: boolean | null) => {
    try {
      await core.trackFeedback(track.path, liked === null ? { clear_liked: true } : { liked });
      onChanged();
    } catch (error) {
      toast.error((error as Error).message);
    }
  };
  const writeRating = async (value: number) => {
    if (!tracks.length) return;
    const byRoot = new Map<string, Record<string, Record<string, string>>>();
    for (const track of tracks) {
      const rootPath = track.root_path || root?.path;
      if (!rootPath || !track.relative) continue;
      byRoot.set(rootPath, { ...(byRoot.get(rootPath) ?? {}), [track.relative]: { rating: value ? String(value) : "" } });
    }
    const id = startActivity({ title: "Rating tracks", detail: `${tracks.length} track(s)`, root: root?.path ?? "all roots" });
    try {
      let changed = 0;
      for (const [rootPath, changes] of byRoot) {
        const result = await core.applyEdits(rootPath, changes, null, false, false, {});
        changed += result.changed.length;
      }
      finishActivity(id, "done");
      await refreshStats();
      onChanged();
      toast.success(`Rated ${changed} track(s) · backup saved`);
    } catch (error) {
      appendLog(id, (error as Error).message);
      finishActivity(id, "error");
      toast.error((error as Error).message);
    }
  };
  if (!tracks.length) return <p className="text-[12px] text-muted">Select tracks to record taste signals.</p>;
  const liked = tracks.filter((track) => track.liked === 1).length;
  const disliked = tracks.filter((track) => track.liked === 0).length;
  return (
    <div className="space-y-4 text-[12px]">
      <div className="rounded-xl border border-white/[.08] bg-white/[.03] p-3">
        <div className="mb-2 text-[11px] uppercase tracking-wide text-faint">Rating (written to tags)</div>
        <RatingStars value={null} onChange={(value) => void writeRating(value)} />
      </div>
      <div className="rounded-xl border border-white/[.08] bg-white/[.03] p-3">
        <div className="mb-2 text-[11px] uppercase tracking-wide text-faint">Like / dislike (catalog only)</div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => void Promise.all(tracks.map((track) => setLiked(track, true)))}>Like all</Button>
          <Button size="sm" onClick={() => void Promise.all(tracks.map((track) => setLiked(track, false)))}>Dislike all</Button>
          <Button size="sm" onClick={() => void Promise.all(tracks.map((track) => setLiked(track, null)))}>Clear</Button>
        </div>
        <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-muted">
          <span>{liked} liked</span><span>{disliked} disliked</span>
          <span>{tracks.length - liked - disliked} no opinion</span>
        </div>
      </div>
      <div className="divide-y divide-white/[.05] rounded-xl border border-white/[.08]">
        {tracks.slice(0, 12).map((track) => (
          <div key={track.path} className="flex items-center gap-2 px-2.5 py-1.5">
            <span className="min-w-0 flex-1 truncate" title={track.title}>{track.title || track.relative.split("/").pop()}</span>
            <span className="shrink-0 text-[11px] tabular-nums text-faint">{track.play_count} plays</span>
            <LikeButton liked={track.liked} onToggle={() => void setLiked(track, !track.liked)}
              label={`${track.liked ? "Unlike" : "Like"} ${track.title}`} />
          </div>
        ))}
      </div>
    </div>
  );
}

/** Contextual tool panel. The same component renders docked or as a detachable dialog. */
export function Inspector({ onChanged }: { onChanged: () => void }) {
  const {
    roots, rootId, selection, selectionTracks, libraryKind,
    inspectorTab, inspectorOpen, inspectorWidth, setInspectorTab, setInspectorOpen,
    setInspectorWidth, openProfile,
  } = useStore();
  const [detached, setDetached] = useState(false);
  const [panelWidth, setPanelWidth] = useState(inspectorWidth);
  const widthRef = useRef(panelWidth);
  widthRef.current = panelWidth;
  const [registry, setRegistry] = useState<FieldRegistry | null>(null);
  const [tagRows, setTagRows] = useState<Array<{ path: string; tags: Record<string, string> }>>([]);
  const root = roots.find((item) => item.id === rootId) ?? roots[0] ?? null;
  const tracks = selection.map((path) => selectionTracks[path]).filter(Boolean);
  const selectionKey = selection.join("|");

  useEffect(() => {
    let alive = true;
    setRegistry(null);
    void core.fieldRegistry(libraryKind)
      .then((result) => { if (alive) setRegistry(result); })
      .catch((error) => toast.error((error as Error).message));
    return () => { alive = false; };
  }, [libraryKind]);

  useEffect(() => {
    let alive = true;
    setTagRows([]);
    const byRoot = new Map<string, string[]>();
    for (const path of selection.slice(0, 200)) {
      const track = selectionTracks[path];
      const rootPath = track?.root_path || root?.path;
      if (!rootPath || !track?.relative) continue;
      const items = byRoot.get(rootPath) ?? [];
      items.push(track.relative);
      byRoot.set(rootPath, items);
    }
    void Promise.all([...byRoot].map(async ([rootPath, relatives]) => {
      const rows = await core.tagsRead(rootPath, relatives);
      return rows.map((row) => ({ path: `${rootPath}/${row.path}`, tags: row.tags }));
    })).then((groups) => {
      if (alive) setTagRows(groups.flat());
    }).catch((error) => toast.error((error as Error).message));
    return () => { alive = false; };
  }, [selectionKey, root?.path]);

  useEffect(() => setPanelWidth(inspectorWidth), [inspectorWidth]);

  const beginResize = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    const pointerStart = event.clientX;
    const widthStart = widthRef.current;
    const onMove = (move: PointerEvent) => {
      const next = Math.max(260, Math.min(620, widthStart + pointerStart - move.clientX));
      widthRef.current = next;
      setPanelWidth(next);
    };
    const onEnd = () => {
      document.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerup", onEnd);
      document.removeEventListener("pointercancel", onEnd);
      document.body.style.cursor = "";
      setInspectorWidth(widthRef.current);
    };
    document.addEventListener("pointermove", onMove);
    document.addEventListener("pointerup", onEnd);
    document.addEventListener("pointercancel", onEnd);
    document.body.style.cursor = "col-resize";
  };

  const contextTitle = tracks.length === 0
    ? "No selection"
    : tracks.length === 1
      ? (tracks[0].title || tracks[0].relative.split("/").pop() || "1 track selected")
      : `${tracks.length} tracks selected`;

  const props: PanelProps = { tracks, root, registry, tagRows, onChanged };
  const panel = () => (
    <>
      <div className="flex items-start gap-2 border-b border-white/[.08] pb-2">
        <div className="min-w-0 flex-1">
          <div className="text-[9.5px] font-semibold uppercase tracking-[.16em] text-faint">Inspector</div>
          <div className="truncate text-[12.5px] font-semibold" title={contextTitle}>{contextTitle}</div>
        </div>
        {tracks.length > 0 && (
          <button type="button" aria-label="Open track profile" title="Open full track profile"
            onClick={() => {
              const track = tracks[0];
              openProfile({ kind: "track", name: track.title || track.relative, path: track.path });
            }}
            className="cursor-pointer rounded-md p-1 text-muted transition hover:bg-white/10 hover:text-accent-hi">
            <ExternalLink className="size-4" />
          </button>
        )}
        {!detached && (
          <>
            <button type="button" aria-label="Hide inspector" title="Hide inspector"
              onClick={() => setInspectorOpen(false)}
              className="cursor-pointer rounded-md p-1 text-muted transition hover:bg-white/10 hover:text-text">
              <PanelRightClose className="size-4" />
            </button>
            <button type="button" aria-label="Detach inspector" title="Open in a larger window"
              onClick={() => setDetached(true)}
              className="cursor-pointer rounded-md p-1 text-muted transition hover:bg-white/10 hover:text-text">
              <PanelRightOpen className="size-4" />
            </button>
          </>
        )}
      </div>
      <div className="scroll flex gap-1 overflow-x-auto border-b border-white/[.08] pb-2" role="tablist" aria-label="Inspector tools">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button key={id} type="button" role="tab" aria-selected={inspectorTab === id} onClick={() => setInspectorTab(id)}
            className={clsx("flex shrink-0 cursor-pointer items-center gap-1.5 rounded-lg px-2 py-1.5 text-[11.5px] transition",
              inspectorTab === id ? "bg-accent/30 text-text" : "text-muted hover:bg-white/[.06] hover:text-text")}>
            <Icon className="size-3.5" />{label}
          </button>
        ))}
      </div>
      <div className="scroll min-h-0 flex-1 overflow-y-auto pt-1">
        {inspectorTab === "details" && <DetailsPanel {...props} />}
        {inspectorTab === "album" && <AlbumPanel {...props} />}
        {inspectorTab === "artist" && <ArtistPanel {...props} />}
        {inspectorTab === "tags" && <TagsPanel {...props} />}
        {inspectorTab === "raw" && <RawPanel {...props} />}
        {inspectorTab === "name" && <NamePanel {...props} />}
        {inspectorTab === "art" && <ArtPanel {...props} />}
        {inspectorTab === "lyrics" && <LyricsPanel {...props} />}
        {inspectorTab === "taste" && <TastePanel {...props} />}
      </div>
    </>
  );

  return (
    <>
      {inspectorOpen && !detached && (
        <div className="glass relative flex shrink-0 flex-col gap-2 overflow-hidden p-3"
          style={{ width: panelWidth, maxWidth: "60vw" }} aria-label="Inspector">
          <div role="separator" aria-orientation="vertical" aria-label="Resize inspector"
            title="Drag to resize · double-click to reset" onPointerDown={beginResize}
            onDoubleClick={() => { setPanelWidth(330); setInspectorWidth(330); }}
            className="group absolute inset-y-0 left-0 z-10 flex w-2 cursor-col-resize touch-none items-center justify-center">
            <GripVertical className="size-3 text-white/15 transition group-hover:text-accent-hi/80" />
          </div>
          {panel()}
        </div>
      )}
      {!inspectorOpen && (
        <button type="button" onClick={() => setInspectorOpen(true)}
          className="glass flex w-10 shrink-0 cursor-pointer flex-col items-center gap-2 py-3 text-muted hover:text-text"
          title="Show inspector tools" aria-label="Show inspector tools">
          <PanelRightOpen className="size-4" />
          <span className="text-[10px] [writing-mode:vertical-rl]">Tools</span>
        </button>
      )}
      <Dialog.Root open={detached} onOpenChange={(open) => { if (!open) setDetached(false); }}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-40 bg-black/55 backdrop-blur-sm" />
          <Dialog.Content className="glass modal-panel fixed left-1/2 top-1/2 z-50 flex max-h-[86vh] w-[min(560px,94vw)] -translate-x-1/2 -translate-y-1/2 flex-col gap-2 p-5 focus:outline-none">
            <Dialog.Title className="sr-only">Inspector</Dialog.Title>
            <button type="button" aria-label="Close detached inspector" onClick={() => setDetached(false)}
              className="absolute right-4 top-4 z-10 cursor-pointer rounded-lg p-1 text-muted hover:bg-white/10 hover:text-text">
              <X className="size-4" />
            </button>
            {panel()}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </>
  );
}
