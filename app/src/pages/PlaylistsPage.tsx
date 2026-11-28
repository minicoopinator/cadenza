import { ChevronDown, ChevronUp, ListMusic, Play, Plus, Save, Search, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { VirtualTable, type Column } from "../components/VirtualTable";
import { Button, ConfirmDialog, Empty, Glass, formatDuration } from "../components/ui";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import type { LibraryData, PlaylistSummary } from "../lib/types";

type TrackRow = LibraryData["tracks"][number];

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

  const shown = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    const tracks = data?.tracks ?? [];
    if (!needle) return tracks;
    return tracks.filter((track) => `${track.title} ${track.artist} ${track.album} ${track.genre ?? ""}`.toLowerCase().includes(needle));
  }, [data, filter]);

  const columns = useMemo<Column<TrackRow>[]>(() => [
    { key: "title", header: "Title", width: "1.8fr", render: (row) => row.title || row.path },
    { key: "artist", header: "Artist", width: "1.2fr", render: (row) => row.artist },
    { key: "album", header: "Album", width: "1.4fr", render: (row) => row.album },
    { key: "duration", header: "Time", width: "70px", align: "right", render: (row) => formatDuration(row.duration_ms ?? 0) },
  ], []);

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

  const openPlaylist = (playlist: PlaylistSummary) => {
    setOpen(playlist);
    setName(playlist.name);
    const byPath = new Map((data?.tracks ?? []).map((track) => [track.path, track]));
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
    if (!draft.length) return;
    setQueue(draft.map((track) => ({
      path: track.path, title: track.title, artist: track.artist, album: track.album,
      duration_ms: track.duration_ms, has_cover: 0, liked: null,
    })), 0);
    toast.success(`Queued ${draft.length} track(s)`);
  };

  if (!root) {
    return <Glass className="grid h-full place-items-center"><Empty icon={<ListMusic className="size-6" />}
      title="Add a library folder first" hint="Scan a folder on the Library page, then build playlists here." /></Glass>;
  }

  return (
    <Glass className="flex h-full flex-col gap-3 p-4">
      <div className="flex items-center gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-[18px] font-semibold"><ListMusic className="size-5 text-accent-hi" />Playlists</h1>
          <p className="text-[12px] text-muted">Build .m3u8 playlists from your catalog</p>
        </div>
        <div className="ml-auto text-[11.5px] text-muted">{busy ? "Loading catalog…" : `${data?.tracks.length ?? 0} tracks · ${data?.playlists.length ?? 0} playlists`}</div>
      </div>

      <div className="flex min-h-0 flex-1 gap-3">
        <div className="flex w-[240px] shrink-0 flex-col gap-2 rounded-xl border border-white/[.08] bg-white/[.025] p-2.5">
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

        <div className="flex min-w-0 flex-1 flex-col gap-2 rounded-xl border border-white/[.08]">
          <div className="flex items-center gap-2 px-2 pt-2">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
              <input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Search the catalog…" aria-label="Search catalog"
                className="w-full rounded-xl border border-white/10 bg-white/[.05] py-2 pl-8 pr-3 text-[12.5px] outline-none placeholder:text-faint focus:border-accent-hi/60" />
            </div>
            <Button size="sm" disabled={!selected.size} icon={<Plus className="size-3.5" />}
              onClick={() => add(shown.filter((row) => selected.has(row.path)))}>Add selected</Button>
          </div>
          <VirtualTable rows={shown} columns={columns} rowId={(row) => row.path} selected={selected} onSelect={setSelected}
            onActivate={(row) => add([row])}
            empty={<Empty icon={<Search className="size-6" />} title="No tracks" hint="Scan your library first." />} />
        </div>

        <div className="flex w-[300px] shrink-0 flex-col gap-2 rounded-xl border border-white/[.08] bg-white/[.025] p-3">
          <div className="flex items-center gap-2">
            <div className="text-[13px] font-semibold">Queue</div>
            <span className="text-[11px] text-muted">{draft.length} track{draft.length === 1 ? "" : "s"}</span>
            <Button size="sm" className="ml-auto" disabled={!draft.length} icon={<Play className="size-3.5" />} onClick={play}>Play</Button>
          </div>
          <div className="scroll min-h-0 flex-1 space-y-1 overflow-y-auto">
            {draft.length ? draft.map((track, index) => (
              <div key={`${track.path}-${index}`} className="group flex items-center gap-1 rounded-lg bg-white/[.045] px-1.5 py-1">
                <span className="w-4 shrink-0 text-[10px] tabular-nums text-faint">{index + 1}</span>
                <span className="min-w-0 flex-1 truncate text-[11.5px]" title={track.path}>{track.title || track.path}</span>
                <button type="button" aria-label="Move up" disabled={index === 0} onClick={() => move(index, -1)}
                  className="cursor-pointer rounded p-0.5 text-muted hover:bg-white/10 hover:text-text disabled:opacity-25"><ChevronUp className="size-3" /></button>
                <button type="button" aria-label="Move down" disabled={index === draft.length - 1} onClick={() => move(index, 1)}
                  className="cursor-pointer rounded p-0.5 text-muted hover:bg-white/10 hover:text-text disabled:opacity-25"><ChevronDown className="size-3" /></button>
                <button type="button" aria-label="Remove track" onClick={() => setDraft((value) => value.filter((_, i) => i !== index))}
                  className="cursor-pointer rounded p-0.5 text-muted hover:bg-white/10 hover:text-bad"><Trash2 className="size-3" /></button>
              </div>
            )) : <div className="py-6 text-center text-[11.5px] text-faint">Add tracks from the catalog</div>}
          </div>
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
            onClick={() => void save(open?.relative === `Playlists/${name}.m3u8`)}>Save playlist</Button>
        </div>
      </div>

      <ConfirmDialog open={confirmReplace} onOpenChange={setConfirmReplace} title="Replace playlist?"
        body={`“${name}” already exists. The old version is backed up before it is replaced.`}
        confirm="Replace" danger onConfirm={() => void save(true)} />
    </Glass>
  );
}
