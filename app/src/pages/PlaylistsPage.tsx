import {
  DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors, type DragEndEvent,
} from "@dnd-kit/core";
import {
  SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { AnimatePresence, motion } from "framer-motion";
import { GripVertical, ImageIcon, ListMusic, Music2, Plus, Save, Search, Shuffle, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import clsx from "clsx";
import { DirectoryTree } from "../components/DirectoryTree";
import { PlaylistArtDialog } from "../components/PlaylistArtDialog";
import { Button, ConfirmDialog, Empty, Glass, formatDuration } from "../components/ui";
import { core, CoreError } from "../lib/core";
import { useStore } from "../lib/store";
import type { Track } from "../lib/types";

interface MixItem { id: string; path: string | null; label: string; sub: string; raw?: string }
let counter = 0;
const uid = () => `m${++counter}`;

function Row({ item, index, onRemove }: { item: MixItem; index: number; onRemove: () => void }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: item.id });
  return (
    <div
      ref={setNodeRef} style={{ transform: CSS.Transform.toString(transform), transition }}
      className={clsx("group flex items-center gap-2 rounded-xl px-2 py-2 transition-colors", isDragging ? "z-10 bg-accent/40 shadow-2xl" : "hover:bg-white/[.07]")}
    >
      <button {...attributes} {...listeners} aria-label="Drag to reorder" className="cursor-grab touch-none text-faint hover:text-text active:cursor-grabbing"><GripVertical className="size-4" /></button>
      <span className="w-6 text-right text-[11.5px] tabular-nums text-faint">{index + 1}</span>
      <div className="min-w-0 flex-1">
        <div className={clsx("truncate text-[13px] font-medium", item.path === null && "text-warn")}>{item.path === null ? `Missing: ${item.raw}` : item.label}</div>
        {item.path !== null && <div className="truncate text-[11.5px] text-muted">{item.sub}</div>}
      </div>
      <button onClick={onRemove} aria-label="Remove" className="cursor-pointer rounded-lg p-1 text-faint opacity-0 transition hover:bg-white/10 hover:text-text group-hover:opacity-100 focus-visible:opacity-100"><X className="size-4" /></button>
    </div>
  );
}

export function PlaylistsPage() {
  const { card, library, libraryLoading, loadLibrary, invalidate } = useStore();
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [mix, setMix] = useState<MixItem[]>([]);
  const [name, setName] = useState("");
  const [folder, setFolder] = useState("Playlists");
  const [opened, setOpened] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [artOpen, setArtOpen] = useState(false);
  const [artUrl, setArtUrl] = useState<string | null>(null);
  const search = useRef<HTMLInputElement>(null);

  useEffect(() => { if (card) loadLibrary().catch((e) => toast.error((e as Error).message)); }, [card, loadLibrary]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); search.current?.focus(); } };
    window.addEventListener("keydown", onKey); return () => window.removeEventListener("keydown", onKey);
  }, []);
  const loadArt = useCallback(async () => {
    if (!card || !name.trim()) { setArtUrl(null); return; }
    try {
      const result = await core.playlistArtGet(card, name.trim());
      setArtUrl(result.image);
    } catch { setArtUrl(null); }
  }, [card, name]);
  useEffect(() => {
    const timer = window.setTimeout(() => void loadArt(), 150);
    return () => window.clearTimeout(timer);
  }, [loadArt]);

  const byPath = useMemo(() => new Map((library?.tracks ?? []).map((t) => [t.path, t])), [library]);
  const shown = useMemo(() => {
    const q = query.toLowerCase().trim();
    const tracks = library?.tracks ?? [];
    if (!q) return tracks;
    return tracks.filter((t) => `${t.title} ${t.artist} ${t.album} ${t.genre} ${t.path}`.toLowerCase().includes(q));
  }, [library, query]);

  const item = useCallback((t: Track): MixItem => ({ id: uid(), path: t.path, label: t.title || t.path, sub: `${t.artist} · ${t.album}` }), []);
  const add = (tracks: Track[]) => { if (tracks.length) setMix((m) => [...m, ...tracks.map(item)]); };
  const addSelected = () => add(shown.filter((t) => selected.has(t.path)));
  const addAll = () => { if (shown.length > 500) { if (!window.confirm(`Add all ${shown.length} tracks?`)) return; } add(shown); };

  const openExisting = (relative: string) => {
    setOpened(relative);
    const file = library?.playlists.find((p) => p.relative === relative);
    if (!file) { setMix([]); setName(""); setFolder("Playlists"); return; }
    setName(file.name);
    const dir = relative.includes("/") ? relative.slice(0, relative.lastIndexOf("/")) : "";
    setFolder(dir);
    setMix([
      ...file.tracks.map((p) => { const t = byPath.get(p); return t ? item(t) : { id: uid(), path: p, label: p, sub: "" }; }),
      ...file.missing.map((raw) => ({ id: uid(), path: null, label: "", sub: "", raw })),
    ]);
  };

  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }), useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }));
  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (over && active.id !== over.id) setMix((m) => arrayMove(m, m.findIndex((i) => i.id === active.id), m.findIndex((i) => i.id === over.id)));
  };

  const save = async (overwrite: boolean) => {
    const paths = mix.map((m) => m.path).filter((p): p is string => p !== null);
    setSaving(true);
    try {
      const r = await core.savePlaylist(card, name.trim(), paths, folder, overwrite);
      toast.success(`Saved ${r.file} — ${r.count} tracks`, { description: "Run Build to include it on the card." });
      invalidate(); await loadLibrary(true);
      setOpened(`${folder ? folder + "/" : ""}${r.file}`);
    } catch (e) {
      if (e instanceof CoreError && e.code === "exists") setConfirm(true); else toast.error((e as Error).message);
    } finally { setSaving(false); }
  };

  const total = mix.reduce((s, m) => s + (m.path ? (byPath.get(m.path)?.duration_ms ?? 0) : 0), 0);
  const missing = mix.filter((m) => m.path === null).length;

  return (
    <div className="flex h-full min-h-0 gap-4">
      <Glass className="flex min-w-0 flex-1 flex-col p-5">
        <div className="mb-3 flex items-baseline justify-between">
          <h1 className="text-[22px] font-semibold">Library</h1>
          <span className="text-[12px] text-muted">{library ? `${shown.length.toLocaleString()} of ${library.tracks.length.toLocaleString()} tracks` : ""}</span>
        </div>
        <div className="relative mb-3">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
          <input ref={search} className="input !pl-9" placeholder="Search title, artist, album or genre" value={query} onChange={(e) => setQuery(e.target.value)} />
          <span className="kbd absolute right-3 top-1/2 -translate-y-1/2">Ctrl K</span>
        </div>
        {!card ? <Empty icon={<ListMusic className="size-6" />} title="Choose a card first" hint="Pick your SD card above to load its library." /> :
          libraryLoading && !library ? (
            <div className="flex flex-col gap-2">{Array.from({ length: 9 }, (_, i) => <div key={i} className="skeleton h-9" />)}</div>
          ) : (
            <DirectoryTree
              items={shown}
              getPath={(t) => t.path}
              selected={selected}
              onSelect={setSelected}
              onActivate={(t) => add([t])}
              onAddFolder={(paths) => add(paths.map((p) => byPath.get(p)).filter((t): t is Track => !!t))}
              forceExpand={query.trim().length > 0}
              renderLabel={(t, filename) => (
                <>
                  <span className="font-medium">{t.title || filename}</span>
                  {t.artist && <span className="ml-2 text-[11.5px] text-muted">{t.artist}</span>}
                </>
              )}
              renderMeta={(t) => <span className="tabular-nums">{formatDuration(t.duration_ms)}</span>}
              empty={<Empty icon={<Music2 className="size-6" />} title={library?.tracks.length ? "No matches" : "No music found"} hint={library?.tracks.length ? "Try a different search." : "Nothing indexable was found on this card."} />}
            />
          )}
        <div className="mt-3 flex items-center gap-2.5">
          <Button variant="primary" disabled={selected.size === 0} icon={<Plus className="size-4" />} onClick={addSelected}>Add selected{selected.size > 0 && ` (${selected.size})`}</Button>
          <Button disabled={shown.length === 0} onClick={addAll}>Add all shown</Button>
          <span className="ml-auto text-[12px] text-faint">Double-click or press Enter to add</span>
        </div>
      </Glass>

      <Glass className="flex w-[400px] shrink-0 flex-col p-5">
        <h1 className="mb-3 text-[22px] font-semibold">Playlist</h1>
        <div className="mb-2.5 flex items-center gap-2">
          <select className="input min-w-0 cursor-pointer" value={opened} onChange={(e) => openExisting(e.target.value)}>
            <option value="">New playlist</option>
            {library?.playlists.map((p) => (
              <option key={p.relative} value={p.relative}>{p.name} ({p.tracks.length}){p.missing.length ? ` · ${p.missing.length} missing` : ""}</option>
            ))}
          </select>
          {artUrl && <img src={artUrl} alt="Playlist artwork" className="size-9 shrink-0 rounded-lg object-cover" />}
        </div>
        <div className="mb-3 flex gap-2">
          <input className="input min-w-0 flex-1" placeholder="Playlist name, e.g. Road trip mixtape" value={name} onChange={(e) => setName(e.target.value)} />
          <Button size="sm" disabled={!card || !name.trim()} icon={<ImageIcon className="size-3.5" />}
            onClick={() => setArtOpen(true)}>Art</Button>
        </div>
        <div className="glass-inset scroll min-h-0 flex-1 overflow-y-auto p-1.5">
          {mix.length === 0 ? (
            <Empty icon={<ListMusic className="size-6" />} title="Build a mixtape" hint="Add tracks from anywhere in your library, then drag to put them in order." />
          ) : (
            <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
              <SortableContext items={mix.map((m) => m.id)} strategy={verticalListSortingStrategy}>
                <AnimatePresence initial={false}>
                  {mix.map((m, i) => (
                    <motion.div key={m.id} layout="position" initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, height: 0 }}>
                      <Row item={m} index={i} onRemove={() => setMix((x) => x.filter((y) => y.id !== m.id))} />
                    </motion.div>
                  ))}
                </AnimatePresence>
              </SortableContext>
            </DndContext>
          )}
        </div>
        <div className="mt-3 flex items-center justify-between text-[12px] text-muted">
          <span>{mix.length} tracks{total > 0 && ` · ${formatDuration(total)}`}</span>
          <span className="flex gap-1">
            <Button size="sm" variant="subtle" icon={<Shuffle className="size-3.5" />} disabled={mix.length < 2} onClick={() => setMix((m) => [...m].sort(() => Math.random() - 0.5))}>Shuffle</Button>
            <Button size="sm" variant="subtle" icon={<Trash2 className="size-3.5" />} disabled={mix.length === 0} onClick={() => setMix([])}>Clear</Button>
          </span>
        </div>
        {missing > 0 && <p className="mt-1 text-[12px] text-warn">{missing} missing {missing === 1 ? "entry" : "entries"} will be dropped when you save.</p>}
        <Button className="mt-3" variant="primary" size="lg" loading={saving} disabled={!card || !name.trim() || mix.every((m) => m.path === null)} icon={<Save className="size-[18px]" />} onClick={() => save(false)}>Save .m3u8</Button>
      </Glass>
      <ConfirmDialog
        open={confirm} onOpenChange={setConfirm} title="Replace existing playlist?" confirm="Replace"
        body={<>“{name.trim()}.m3u8” already exists. The old version is backed up on this computer first.</>}
        onConfirm={() => void save(true)}
      />
      <PlaylistArtDialog
        open={artOpen} onOpenChange={setArtOpen} card={card} name={name}
        onChanged={() => void loadArt()}
      />
    </div>
  );
}
