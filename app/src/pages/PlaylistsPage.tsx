import {
  ArrowLeftRight, ChevronDown, ChevronUp, ListMusic, Pin, Play, Plus, RefreshCw,
  Save, Search, Sparkles, Trash2, WandSparkles, X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { VirtualTable, type Column } from "../components/VirtualTable";
import { Button, ConfirmDialog, Empty, Glass, formatDuration } from "../components/ui";
import { core } from "../lib/core";
import { toPlayable } from "../lib/playable";
import { useStore } from "../lib/store";
import {
  DEFAULT_CURATE_CONSTRAINTS,
  type CurateChip, type CurateConstraints, type CuratedItem,
  type CuratorMode, type HotnessPolicy, type LibraryData, type PlaylistSummary,
} from "../lib/types";

type TrackRow = LibraryData["tracks"][number];
type ChipTone = CurateChip["tone"];
const CHIP_COLOR: Record<ChipTone, string> = {
  good: "text-good", warn: "text-warn", bad: "text-bad", info: "text-muted",
};

function curatedRow(item: CuratedItem): TrackRow {
  return {
    path: item.path, title: item.title, artist: item.artist, album: item.album,
    album_artist: item.artist, genre: "", year: item.year,
    disc: null, number: null, duration_ms: item.duration_ms,
  };
}

export function PlaylistsPage() {
  const { roots, setQueue } = useStore();
  const root = roots[0] ?? null;
  const [data, setData] = useState<LibraryData | null>(null);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [draft, setDraft] = useState<TrackRow[]>([]);
  const [name, setName] = useState("");
  const [folder, setFolder] = useState("Playlists");
  const [open, setOpen] = useState<PlaylistSummary | null>(null);
  const [confirmReplace, setConfirmReplace] = useState(false);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);

  const [tab, setTab] = useState<"manual" | "studio">("manual");
  const [modes, setModes] = useState<CuratorMode[]>([]);
  const [hotnessPolicy, setHotnessPolicy] = useState<HotnessPolicy | null>(null);
  const [mode, setMode] = useState("two_seed");
  const [seeds, setSeeds] = useState<string[]>([]);
  const [seedSlot, setSeedSlot] = useState<0 | 1>(0);
  const [length, setLength] = useState(24);
  const [familiarity, setFamiliarity] = useState(0.55);
  const [adventure, setAdventure] = useState(0.4);
  const [hotness, setHotness] = useState(0.2);
  const [constraints, setConstraints] = useState<CurateConstraints>({ ...DEFAULT_CURATE_CONSTRAINTS });
  const [prompt, setPrompt] = useState("");
  const [promptNotes, setPromptNotes] = useState<string[]>([]);
  const [curating, setCurating] = useState(false);
  const [progress, setProgress] = useState("");
  const [warnings, setWarnings] = useState<string[]>([]);
  const [explanations, setExplanations] = useState<Record<string, CuratedItem>>({});
  const [pinned, setPinned] = useState<string[]>([]);
  const [excluded, setExcluded] = useState<string[]>([]);
  const requestRef = useRef<number | null>(null);

  const load = useCallback(async () => {
    if (!root) return;
    setBusy(true);
    try {
      setData(await core.library(root.path));
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  }, [root]);

  useEffect(() => { void load(); }, [load, revision]);

  useEffect(() => {
    let active = true;
    core.curatorModes().then((result) => {
      if (active) setModes(result.items);
    }).catch(() => undefined);
    core.curatorHotnessPolicy().then((result) => {
      if (active) setHotnessPolicy(result);
    }).catch(() => undefined);
    return () => { active = false; };
  }, []);

  const shown = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    const tracks = data?.tracks ?? [];
    if (!needle) return tracks;
    return tracks.filter((track) =>
      `${track.title} ${track.artist} ${track.album} ${track.genre ?? ""}`.toLowerCase().includes(needle));
  }, [data, filter]);

  const byPath = useMemo(() => new Map((data?.tracks ?? []).map((track) => [track.path, track])), [data]);
  const seedRows = seeds.map((path) => byPath.get(path));
  const needsTwoSeeds = mode === "two_seed" || mode === "genre_bridge";
  const ready = seeds.filter(Boolean).length >= (needsTwoSeeds ? 2 : 1);

  const columns = useMemo<Column<TrackRow>[]>(() => [
    { key: "title", header: "Title", width: "1.8fr", render: (row) => row.title || row.path },
    { key: "artist", header: "Artist", width: "1.2fr", render: (row) => row.artist },
    { key: "album", header: "Album", width: "1.4fr", render: (row) => row.album },
    { key: "duration", header: "Time", width: "70px", align: "right", render: (row) => formatDuration(row.duration_ms ?? 0) },
  ], []);

  const studioColumns = useMemo<Column<TrackRow>[]>(() => [
    { key: "seed", header: "Seed", width: "62px", render: (row) => (
      <span className="flex gap-1">
        {(["A", "B"] as const).map((label, index) => (
          <button key={label} type="button" aria-label={`Use as seed ${label}`} title={`Use as seed ${label}`}
            onClick={() => setSeed(row.path, index as 0 | 1)}
            className={`size-5 cursor-pointer rounded border text-[10px] font-bold transition ${
              seeds[index] === row.path ? "border-accent-hi bg-accent/40 text-text" : "border-white/15 text-faint hover:border-accent-hi hover:text-text"}`}>
            {label}
          </button>
        ))}
      </span>
    ) },
    { key: "title", header: "Title", width: "1.8fr", render: (row) => row.title || row.path },
    { key: "artist", header: "Artist", width: "1.1fr", render: (row) => row.artist },
    { key: "duration", header: "Time", width: "64px", align: "right", render: (row) => formatDuration(row.duration_ms ?? 0) },
  ], [seeds]);

  const add = (tracks: TrackRow[]) => {
    const existing = new Set(draft.map((track) => track.path));
    const extra = tracks.filter((track) => !existing.has(track.path));
    if (extra.length) setDraft((value) => [...value, ...extra]);
  };

  const move = (index: number, delta: number) => {
    setDraft((value) => {
      const target = index + delta;
      if (target < 0 || target >= value.length) return value;
      const next = [...value];
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
  };

  const setSeed = (path: string, slot: 0 | 1) => {
    setSeeds((current) => {
      const next = [...current];
      if (next[slot] === path) next[slot] = "";
      else next[slot] = path;
      if (next[slot] && next[1 - slot] === path) next[1 - slot] = "";
      return next.filter((value) => Boolean(value));
    });
    setSeedSlot(slot === 0 ? 1 : 0);
  };

  const openPlaylist = (playlist: PlaylistSummary) => {
    setTab("manual");
    setOpen(playlist);
    setName(playlist.name);
    setExplanations({});
    setDraft(playlist.tracks.map((path) => byPath.get(path) ?? {
      path, title: path.split("/").pop() ?? path, artist: "", album: "", album_artist: "", genre: "",
      year: null, disc: null, number: null, duration_ms: null,
    }));
  };

  const save = async (overwrite: boolean) => {
    if (!root || !name.trim() || !draft.length) return;
    try {
      const result = await core.savePlaylist(root.path, name.trim(), draft.map((track) => track.path), folder, overwrite);
      toast.success(`Saved ${result.count} track(s) to ${result.file}`);
      setRevision((value) => value + 1);
    } catch (error) {
      if ((error as { code?: string }).code === "exists") setConfirmReplace(true);
      else toast.error((error as Error).message);
    }
  };

  const play = () => {
    if (!draft.length || !root) return;
    setQueue(draft.map((track) => toPlayable(track, root.path)), 0);
    toast.success(`Queued ${draft.length} track(s)`);
  };

  const parsePrompt = async () => {
    try {
      const result = await core.curatorParsePrompt(prompt);
      setConstraints(result.constraints);
      if (result.length) setLength(result.length);
      if (result.name) setName(result.name);
      setPromptNotes(result.notes);
      toast.success("Local rules applied — no tracks were chosen by the parser");
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const curate = async () => {
    if (!ready) {
      toast.error(needsTwoSeeds ? "Choose two seed tracks first" : "Choose at least one seed track");
      return;
    }
    setCurating(true);
    setProgress("Starting…");
    try {
      const result = await core.curatePlaylist({
        mode, seed_paths: seeds, length, familiarity, adventure, hotness, constraints,
        pinned, excluded, name: name.trim(),
      }, setProgress, (id) => { requestRef.current = id; });
      setDraft(result.items.map(curatedRow));
      setExplanations(Object.fromEntries(result.items.map((item) => [item.path, item])));
      setName(result.name);
      setWarnings(result.warnings);
      setOpen(null);
      toast.success(`Curated ${result.items.length} track(s) — review before saving`);
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setCurating(false);
      setProgress("");
      requestRef.current = null;
    }
  };

  const togglePin = (path: string) => {
    setPinned((current) => current.includes(path) ? current.filter((item) => item !== path) : [...current, path]);
    setExplanations((current) => {
      const item = current[path];
      return item ? { ...current, [path]: { ...item, chips: item.chips.some((chip) => chip.label === "Pinned")
        ? item.chips.filter((chip) => chip.label !== "Pinned")
        : [{ label: "Pinned", tone: "good" }, ...item.chips] } } : current;
    });
  };

  const drop = (path: string) => {
    setExcluded((current) => current.includes(path) ? current : [...current, path]);
    setDraft((current) => current.filter((track) => track.path !== path));
    setPinned((current) => current.filter((item) => item !== path));
  };

  const resetStudio = () => {
    setPinned([]); setExcluded([]); setWarnings([]); setPromptNotes([]);
    setConstraints({ ...DEFAULT_CURATE_CONSTRAINTS });
    setExplanations({}); setDraft([]);
    if (requestRef.current) void core.cancel(requestRef.current);
  };

  if (!root) {
    return <Glass className="grid h-full place-items-center"><Empty icon={<ListMusic className="size-6" />}
      title="Add a library folder first" hint="Scan a folder on the Library page, then build playlists here." /></Glass>;
  }

  const expectedRelative = `${folder.trim() || "Playlists"}/${name.trim()}.m3u8`;
  const overwrite = open?.relative === expectedRelative;

  return (
    <Glass className="flex h-full flex-col gap-3 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-[18px] font-semibold"><ListMusic className="size-5 text-accent-hi" />Playlists</h1>
          <p className="text-[12px] text-muted">Build .m3u8 playlists from your catalog</p>
        </div>
        <div className="ml-2 flex rounded-xl border border-white/10 bg-white/[.04] p-0.5">
          {([["manual", "Manual"], ["studio", "Curation studio"]] as const).map(([id, label]) => (
            <button key={id} type="button" onClick={() => setTab(id)}
              className={`cursor-pointer rounded-lg px-3 py-1.5 text-[12px] font-semibold transition ${tab === id ? "bg-accent/40 text-text" : "text-muted hover:text-text"}`}>
              {label}
            </button>
          ))}
        </div>
        <div className="ml-auto text-[11.5px] text-muted">{busy ? "Loading catalog…" : `${data?.tracks.length ?? 0} tracks · ${data?.playlists.length ?? 0} playlists`}</div>
      </div>

      <div className="flex min-h-0 flex-1 gap-3">
        <div className="flex w-[210px] shrink-0 flex-col gap-2 rounded-xl border border-white/[.08] bg-white/[.025] p-2.5">
          <div className="px-1 text-[12px] font-semibold">Saved playlists</div>
          <div className="scroll min-h-0 flex-1 space-y-1 overflow-y-auto">
            {data?.playlists.length ? data.playlists.map((playlist) => (
              <button key={playlist.relative} type="button" onClick={() => openPlaylist(playlist)}
                className={`flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-2 text-left text-[12.5px] transition ${open?.relative === playlist.relative ? "bg-accent/30 text-text" : "text-muted hover:bg-white/[.07] hover:text-text"}`}>
                <ListMusic className="size-3.5 shrink-0" />
                <span className="min-w-0 flex-1 truncate">{playlist.name}</span>
                <span className="shrink-0 text-[10.5px] tabular-nums text-faint">{playlist.tracks.length}</span>
              </button>
            )) : <div className="px-2 py-4 text-center text-[11.5px] text-faint">No playlists yet</div>}
          </div>
          {open?.missing.length ? (
            <div className="sunken rounded-lg border p-2 text-[11px] text-warn">
              {open.missing.length} missing file{open.missing.length === 1 ? "" : "s"} in “{open.name}”
            </div>
          ) : null}
        </div>

        <div className="flex min-w-0 flex-1 flex-col gap-2">
          {tab === "studio" ? (
            <div className="scroll max-h-[55%] shrink-0 space-y-2.5 overflow-y-auto rounded-xl border border-white/[.08] bg-white/[.025] p-3">
              <div className="flex items-center gap-2">
                <Sparkles className="size-4 text-accent-hi" />
                <span className="text-[13px] font-semibold">Curation studio</span>
                <span className="text-[11px] text-muted">deterministic · local only</span>
                <Button size="sm" variant="ghost" className="ml-auto" icon={<RefreshCw className="size-3.5" />}
                  onClick={resetStudio}>Reset</Button>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <label className="block">
                  <span className="mb-0.5 block text-[11px] text-muted">Mode</span>
                  <select value={mode} onChange={(event) => setMode(event.target.value)}
                    className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2 py-1.5 text-[12px] outline-none focus:border-accent-hi/60">
                    {(modes.length ? modes : [{ id: mode, label: mode }]).map((item) => (
                      <option key={item.id} value={item.id}>{item.label}</option>
                    ))}
                  </select>
                </label>
                <label className="block">
                  <span className="mb-0.5 block text-[11px] text-muted">Tracks</span>
                  <input type="number" min={1} max={200} value={length}
                    onChange={(event) => setLength(Number(event.target.value))}
                    className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2 py-1.5 text-[12px] tabular-nums outline-none focus:border-accent-hi/60" />
                </label>
              </div>

              <div>
                <span className="mb-1 block text-[11px] text-muted">Seeds — pick from the catalog below</span>
                <div className="grid grid-cols-2 gap-2">
                  {[0, 1].map((slot) => {
                    const row = seedRows[slot];
                    return (
                      <button key={slot} type="button" onClick={() => setSeedSlot(slot as 0 | 1)}
                        className={`flex min-w-0 items-center gap-1.5 rounded-lg border px-2 py-1.5 text-left transition ${
                          seedSlot === slot ? "border-accent-hi/70 bg-accent/15" : "border-white/10 bg-white/[.03]"}`}>
                        <span className="shrink-0 rounded bg-white/10 px-1 text-[10px] font-bold">{slot === 0 ? "A" : "B"}</span>
                        <span className="min-w-0 flex-1 truncate text-[11.5px]">{row ? `${row.title || row.path} · ${row.artist}` : "Empty"}</span>
                        {row ? <span role="button" tabIndex={0} aria-label={`Clear seed ${slot === 0 ? "A" : "B"}`}
                          onClick={(event) => { event.stopPropagation(); setSeeds((current) => current.filter((_, index) => index !== slot && Boolean(current[index]))); }}
                          onKeyDown={(event) => { if (event.key === "Enter") setSeeds((current) => current.filter((_, index) => index !== slot && Boolean(current[index]))); }}
                          className="cursor-pointer rounded p-0.5 text-muted hover:text-bad"><X className="size-3" /></span> : null}
                      </button>
                    );
                  })}
                </div>
              </div>

              {([
                ["Familiarity", familiarity, setFamiliarity],
                ["Adventure", adventure, setAdventure],
                ["Hotness", hotness, setHotness],
              ] as const).map(([label, value, setter]) => (
                <label key={label} className="flex items-center gap-2">
                  <span className="w-[78px] shrink-0 text-[11.5px] text-muted">{label}</span>
                  <input type="range" min={0} max={100} value={Math.round(value * 100)}
                    aria-label={label}
                    onChange={(event) => setter(Number(event.target.value) / 100)}
                    className="h-1.5 min-w-0 flex-1 cursor-pointer accent-accent" />
                  <span className="w-8 shrink-0 text-right text-[11px] tabular-nums text-muted">{Math.round(value * 100)}%</span>
                </label>
              ))}

              <div className="-mt-1 text-[10.5px] text-faint"
                title={hotnessPolicy?.rules.join("\n") ?? "Local recent plays only"}>
                {hotnessPolicy?.summary ?? "Hotness uses local recent plays; external charts are disabled."}
              </div>

              <div className="grid grid-cols-4 gap-2">
                <label className="block">
                  <span className="mb-0.5 block text-[11px] text-muted">Genre</span>
                  <input value={constraints.genre} onChange={(event) => setConstraints({ ...constraints, genre: event.target.value })}
                    placeholder="any" className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2 py-1.5 text-[11.5px] outline-none focus:border-accent-hi/60" />
                </label>
                <label className="block">
                  <span className="mb-0.5 block text-[11px] text-muted">Mood tag</span>
                  <input value={constraints.mood} onChange={(event) => setConstraints({ ...constraints, mood: event.target.value })}
                    placeholder="any" className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2 py-1.5 text-[11.5px] outline-none focus:border-accent-hi/60" />
                </label>
                <label className="block">
                  <span className="mb-0.5 block text-[11px] text-muted">Year from</span>
                  <input type="number" value={constraints.year_min ?? ""}
                    onChange={(event) => setConstraints({ ...constraints, year_min: event.target.value ? Number(event.target.value) : null })}
                    placeholder="any" className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2 py-1.5 text-[11.5px] tabular-nums outline-none focus:border-accent-hi/60" />
                </label>
                <label className="block">
                  <span className="mb-0.5 block text-[11px] text-muted">Year to</span>
                  <input type="number" value={constraints.year_max ?? ""}
                    onChange={(event) => setConstraints({ ...constraints, year_max: event.target.value ? Number(event.target.value) : null })}
                    placeholder="any" className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2 py-1.5 text-[11.5px] tabular-nums outline-none focus:border-accent-hi/60" />
                </label>
              </div>

              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11.5px]">
                <label className="flex items-center gap-1">
                  <input type="checkbox" checked={constraints.exclude_live}
                    onChange={(event) => setConstraints({ ...constraints, exclude_live: event.target.checked })}
                    className="cursor-pointer accent-accent" /> Exclude live
                </label>
                <label className="flex items-center gap-1">
                  <input type="checkbox" checked={constraints.exclude_covers}
                    onChange={(event) => setConstraints({ ...constraints, exclude_covers: event.target.checked })}
                    className="cursor-pointer accent-accent" /> Exclude covers
                </label>
                <label className="flex items-center gap-1">
                  <input type="checkbox" checked={constraints.only_library}
                    onChange={(event) => setConstraints({ ...constraints, only_library: event.target.checked })}
                    className="cursor-pointer accent-accent" /> Library only
                </label>
                <label className="flex items-center gap-1">
                  Max/artist
                  <input type="number" min={1} max={50} value={constraints.max_per_artist}
                    onChange={(event) => setConstraints({ ...constraints, max_per_artist: Number(event.target.value) })}
                    className="w-12 rounded border border-white/10 bg-white/[.05] px-1 py-0.5 text-[11px] tabular-nums outline-none" />
                </label>
              </div>

              <div className="flex items-center gap-2">
                <div className="relative flex-1">
                  <WandSparkles className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
                  <input value={prompt} onChange={(event) => setPrompt(event.target.value)}
                    onKeyDown={(event) => { if (event.key === "Enter") void parsePrompt(); }}
                    placeholder="Optional: “moody 70s rock, no live, at most 2 per artist”"
                    aria-label="Curation request"
                    className="w-full rounded-lg border border-white/10 bg-white/[.05] py-1.5 pl-8 pr-2 text-[11.5px] outline-none placeholder:text-faint focus:border-accent-hi/60" />
                </div>
                <Button size="sm" disabled={!prompt.trim()} onClick={() => void parsePrompt()}>Parse rules</Button>
              </div>
              {promptNotes.length ? (
                <div className="sunken space-y-0.5 rounded-lg border p-2 text-[11px] text-muted">
                  <span className="font-semibold text-text">Local proposal (no tracks chosen):</span>
                  {promptNotes.map((note, index) => <div key={`${index}-${note}`}>· {note}</div>)}
                </div>
              ) : null}
              {warnings.length ? (
                <div className="space-y-0.5 text-[11px] text-warn">
                  {warnings.map((warning) => <div key={warning}>{warning}</div>)}
                </div>
              ) : null}

              <div className="flex items-center gap-2">
                <Button size="sm" variant="primary" disabled={!ready || curating} icon={<Sparkles className="size-3.5" />}
                  onClick={() => void curate()}>{curating ? "Curating…" : "Generate draft"}</Button>
                {curating ? (
                  <Button size="sm" icon={<X className="size-3.5" />} onClick={() => {
                    if (requestRef.current) void core.cancel(requestRef.current);
                  }}>Stop</Button>
                ) : null}
                <span className="truncate text-[11px] text-muted">{progress || `${pinned.length} pinned · ${excluded.length} excluded`}</span>
              </div>
            </div>
          ) : null}

          <div className="flex min-h-0 flex-1 flex-col gap-2 rounded-xl border border-white/[.08]">
            <div className="flex items-center gap-2 px-2 pt-2">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
                <input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Search the catalog…" aria-label="Search catalog"
                  className="w-full rounded-xl border border-white/10 bg-white/[.05] py-2 pl-8 pr-3 text-[12.5px] outline-none placeholder:text-faint focus:border-accent-hi/60" />
              </div>
              {tab === "manual" ? (
                <Button size="sm" disabled={!selected.size} icon={<Plus className="size-3.5" />}
                  onClick={() => add(shown.filter((row) => selected.has(row.path)))}>Add selected</Button>
              ) : (
                <span className="shrink-0 text-[11px] text-muted">Click A/B to set seeds</span>
              )}
            </div>
            <VirtualTable rows={shown} columns={tab === "studio" ? studioColumns : columns} rowId={(row) => row.path}
              selected={selected} onSelect={setSelected}
              onActivate={(row) => tab === "manual" ? add([row]) : setSeed(row.path, seedSlot)}
              empty={<Empty icon={<Search className="size-6" />} title="No tracks" hint="Scan your library first." />} />
          </div>
        </div>

        <div className="flex w-[320px] shrink-0 flex-col gap-2 rounded-xl border border-white/[.08] bg-white/[.025] p-3">
          <div className="flex items-center gap-2">
            <div className="text-[13px] font-semibold">{tab === "studio" ? "Curated draft" : "Queue"}</div>
            <span className="text-[11px] text-muted">{draft.length} track{draft.length === 1 ? "" : "s"}</span>
            <Button size="sm" className="ml-auto" disabled={!draft.length} icon={<Play className="size-3.5" />} onClick={play}>Play</Button>
          </div>
          <div className="scroll min-h-0 flex-1 space-y-1 overflow-y-auto">
            {draft.length ? draft.map((track, index) => {
              const detail = explanations[track.path];
              return (
                <div key={`${track.path}-${index}`} className="group rounded-lg bg-white/[.045] px-1.5 py-1">
                  <div className="flex items-center gap-1">
                    <span className="w-4 shrink-0 text-[10px] tabular-nums text-faint">{index + 1}</span>
                    <span className="min-w-0 flex-1 truncate text-[11.5px]" title={track.path}>{track.title || track.path}</span>
                    {tab === "studio" ? (
                      <button type="button" aria-label={pinned.includes(track.path) ? "Unpin track" : "Pin track"}
                        title={pinned.includes(track.path) ? "Unpin" : "Pin in next generation"}
                        onClick={() => togglePin(track.path)}
                        className={`cursor-pointer rounded p-0.5 hover:bg-white/10 ${pinned.includes(track.path) ? "text-accent-hi" : "text-muted"}`}>
                        <Pin className="size-3" />
                      </button>
                    ) : null}
                    <button type="button" aria-label="Swap up" title="Swap with previous" disabled={index === 0} onClick={() => move(index, -1)}
                      className="cursor-pointer rounded p-0.5 text-muted hover:bg-white/10 hover:text-text disabled:opacity-25"><ChevronUp className="size-3" /></button>
                    <button type="button" aria-label="Swap down" title="Swap with next" disabled={index === draft.length - 1} onClick={() => move(index, 1)}
                      className="cursor-pointer rounded p-0.5 text-muted hover:bg-white/10 hover:text-text disabled:opacity-25"><ChevronDown className="size-3" /></button>
                    <button type="button" aria-label="Remove track" title={tab === "studio" ? "Exclude from regeneration" : "Remove"}
                      onClick={() => tab === "studio" ? drop(track.path) : setDraft((value) => value.filter((_, i) => i !== index))}
                      className="cursor-pointer rounded p-0.5 text-muted hover:bg-white/10 hover:text-bad"><Trash2 className="size-3" /></button>
                  </div>
                  {tab === "studio" && detail ? (
                    <div className="mt-0.5 flex flex-wrap items-center gap-1 pl-5 text-[10px] text-muted">
                      <span className="tabular-nums text-faint">{detail.score.toFixed(2)}</span>
                      {detail.chips.map((chip) => (
                        <span key={chip.label} title={detail.reason} className={`rounded border border-white/[.08] px-1 ${CHIP_COLOR[chip.tone]}`}>
                          {chip.label}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </div>
              );
            }) : <div className="py-6 text-center text-[11.5px] text-faint">
              {tab === "studio" ? "Choose seeds and generate a draft" : "Add tracks from the catalog"}
            </div>}
          </div>
          {tab === "studio" && draft.length ? (
            <div className="flex items-center gap-2 text-[11px] text-muted">
              <ArrowLeftRight className="size-3" /> Reorder or pin any track, then regenerate to keep your choices.
            </div>
          ) : null}
          <label className="block">
            <span className="mb-0.5 block text-[11px] text-muted">Playlist name</span>
            <input value={name} onChange={(event) => setName(event.target.value)} placeholder="My mixtape"
              className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12.5px] outline-none focus:border-accent-hi/60" />
          </label>
          <label className="block">
            <span className="mb-0.5 block text-[11px] text-muted">Save into folder</span>
            <input value={folder} onChange={(event) => setFolder(event.target.value)}
              className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12.5px] outline-none focus:border-accent-hi/60" />
          </label>
          <Button variant="primary" disabled={!name.trim() || !draft.length} icon={<Save className="size-4" />}
            onClick={() => void save(overwrite)}>Save playlist</Button>
        </div>
      </div>

      <ConfirmDialog open={confirmReplace} onOpenChange={setConfirmReplace} title="Replace playlist?"
        body={`“${name}” already exists. The old version is backed up before it is replaced.`}
        confirm="Replace" danger onConfirm={() => void save(true)} />
    </Glass>
  );
}
