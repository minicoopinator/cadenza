import clsx from "clsx";
import { motion } from "framer-motion";
import {
  ArrowDown, ArrowUp, AudioLines, Disc3, ExternalLink, FolderOpen, Heart,
  ListMusic, Loader2, Mic2, Music2, Pause, Play, Repeat, Repeat1, Save,
  Shuffle, SkipBack, SkipForward, Trash2, Volume2, VolumeX, X,
} from "lucide-react";
import {
  useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode,
} from "react";
import { toast } from "sonner";
import { useTrackCovers } from "../lib/covers";
import { core } from "../lib/core";
import { activeLine } from "../lib/lyrics";
import { toPlayable } from "../lib/playable";
import { useStore } from "../lib/store";
import type { LibraryData, PlaylistSummary } from "../lib/types";
import { useLyrics } from "../lib/useLyrics";
import { Button, Empty } from "./ui";
import { Visualizer } from "./Visualizer";

type Panel = "lyrics" | "queue" | "playlists";

const stamp = (seconds: number) => {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
};

const fill = (value: number, max: number) => ({
  ["--fill" as string]: `${max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0}%`,
}) as CSSProperties;

export function NowPlaying() {
  const {
    fullscreen, setFullscreen, queue, currentIndex, playing, position, duration, volume,
    repeat, shuffle, settings, roots, queueOpen, setQueueOpen, setPlaying,
    setVolume, seek, next, previous, playAt, removeAt, moveTrack, clearQueue,
    toggleShuffle, cycleRepeat, setQueue,
  } = useStore();
  const track = currentIndex >= 0 ? queue[currentIndex] : null;
  const covers = useTrackCovers(queue);
  const cover = track ? covers[track.path] : null;
  const lyrics = useLyrics(track);
  const active = activeLine(lyrics.lines, position);
  const activeRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const root = roots[0] ?? null;
  const native = settings.playback === "native";

  const [panel, setPanel] = useState<Panel>("lyrics");
  const [playlists, setPlaylists] = useState<PlaylistSummary[]>([]);
  const [playlistTracks, setPlaylistTracks] = useState<LibraryData["tracks"]>([]);
  const [playlistName, setPlaylistName] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (fullscreen) {
      setPanel(queueOpen ? "queue" : "lyrics");
      closeRef.current?.focus();
    }
  }, [fullscreen, queueOpen]);

  useEffect(() => {
    if (!fullscreen) return;
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (event.key === "Escape") {
        event.preventDefault();
        setFullscreen(false);
        setQueueOpen(false);
        return;
      }
      if (target?.closest("input, textarea, select, button, [contenteditable='true'], [role='switch']")) return;
      if (event.key === " ") {
        event.preventDefault();
        setPlaying(!playing);
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        seek(Math.min(duration || position + 10, position + 10));
      } else if (event.key === "ArrowLeft") {
        event.preventDefault();
        seek(Math.max(0, position - 10));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [fullscreen, playing, position, duration, setFullscreen, setQueueOpen, setPlaying, seek]);

  useEffect(() => {
    if (panel !== "lyrics" || active < 0) return;
    activeRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [active, panel]);

  useEffect(() => {
    if (!fullscreen || panel !== "playlists" || !root) return;
    let alive = true;
    void core.library(root.path)
      .then((data) => { if (alive) { setPlaylists(data.playlists); setPlaylistTracks(data.tracks); } })
      .catch(() => { if (alive) { setPlaylists([]); setPlaylistTracks([]); } });
    return () => { alive = false; };
  }, [fullscreen, panel, root?.path]);

  const feedback = useCallback((signals: {
    played?: boolean; skipped?: boolean; liked?: boolean | null; favorite?: boolean;
  }) => {
    if (!track) return;
    void core.trackFeedback(track.path, signals).catch(() => {});
  }, [track?.path]);

  const openExternal = async () => {
    if (!track) return;
    try {
      await core.playerOpenExternal(track.path);
      toast.success("Opened in the system player");
    } catch (error) {
      toast.error(`Could not open the system player: ${(error as Error).message}`);
    }
  };

  const loadPlaylist = (playlist: PlaylistSummary) => {
    if (!root) return;
    const byPath = new Map(playlistTracks.map((item) => [item.path, item]));
    const loaded = playlist.tracks.map((path) => {
      const row = byPath.get(path);
      return row ? toPlayable(row, root.path) : toPlayable({
        path, title: path.split(/[\\/]/).pop() ?? path, artist: "", album: "", duration_ms: null,
      }, root.path);
    });
    if (!loaded.length) { toast.error("This playlist has no playable tracks"); return; }
    setQueue(loaded, 0);
    setPanel("queue");
    toast.success(`Queued “${playlist.name}” · ${loaded.length} track${loaded.length === 1 ? "" : "s"}`);
  };

  const saveQueue = async () => {
    if (!root || !playlistName.trim() || !queue.length) return;
    setSaving(true);
    try {
      const result = await core.savePlaylist(root.path, playlistName.trim(),
        queue.map((item) => item.path), "Playlists", false);
      toast.success(`Saved ${result.count} track(s) to ${result.file}`);
      setPlaylistName("");
      const data = await core.library(root.path);
      setPlaylists(data.playlists);
      setPlaylistTracks(data.tracks);
    } catch (error) {
      const issue = error as { code?: string; message?: string };
      toast.error(issue.code === "exists" ? "A playlist with that name already exists"
        : issue.message ?? "Could not save the playlist");
    } finally {
      setSaving(false);
    }
  };

  const tabs = useMemo<Array<{ id: Panel; label: string; icon: ReactNode; count?: number }>>(() => [
    { id: "lyrics", label: "Lyrics", icon: <Mic2 className="size-3.5" /> },
    { id: "queue", label: "Queue", icon: <ListMusic className="size-3.5" />, count: queue.length },
    { id: "playlists", label: "Playlists", icon: <FolderOpen className="size-3.5" />, count: playlists.length },
  ], [queue.length, playlists.length]);

  const repeatIcon = repeat === "one" ? <Repeat1 className="size-4" /> : <Repeat className="size-4" />;

  return (
    fullscreen && (
      <motion.div className="now-playing fixed inset-0 z-[60] overflow-hidden"
        initial={{ opacity: 0, scale: 1.015 }} animate={{ opacity: 1, scale: 1 }}
        transition={{ duration: 0.2 }} role="dialog" aria-label="Full screen now playing">
          <div className="now-backdrop" aria-hidden="true"
            style={cover ? { backgroundImage: `url("${cover}")` } : undefined} />
          <div className="now-scrim" aria-hidden="true" />

          <div className="relative z-10 flex h-full flex-col px-4 py-4 md:px-7 md:py-5">
            <header className="mb-3 flex shrink-0 items-center gap-3">
              <div className="grid size-9 place-items-center rounded-xl border border-white/10 bg-white/[.08] text-accent-hi">
                <Disc3 className="size-5" />
              </div>
              <div className="min-w-0">
                <div className="text-[9.5px] font-semibold uppercase tracking-[.22em] text-muted">Cadenza</div>
                <div className="text-[14px] font-semibold">Now playing</div>
              </div>
              {track && (
                <span className="ml-2 rounded-full border border-white/10 bg-white/[.06] px-2.5 py-1 text-[9.5px] font-semibold uppercase tracking-wider text-muted">
                  {native ? "mpv" : "html audio"}
                </span>
              )}
              <button ref={closeRef} type="button" aria-label="Close full screen" title="Close (Esc)"
                onClick={() => { setFullscreen(false); setQueueOpen(false); }}
                className="control-icon ml-auto">
                <X className="size-4" />
              </button>
            </header>

            <div className="grid min-h-0 flex-1 gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(340px,.78fr)]">
              <section className="flex min-h-0 flex-col items-center justify-center gap-3 overflow-y-auto scroll py-1">
                <div className="now-art relative aspect-square w-full max-w-[min(40vh,410px)] shrink-0 overflow-hidden rounded-[28px]">
                  {cover ? (
                    <img src={cover} alt={`${track?.album ?? "Album"} artwork`} className="size-full object-cover" />
                  ) : (
                    <div className="now-art-placeholder grid size-full place-items-center">
                      <Disc3 className="size-20 text-white/15" />
                    </div>
                  )}
                  <div className="pointer-events-none absolute inset-x-0 bottom-0 h-1/3 bg-gradient-to-t from-black/45 to-transparent" />
                </div>

                <Visualizer active={playing} seed={track?.path ?? "idle"} bars={72}
                  className="h-14 w-full max-w-[520px] shrink-0 opacity-90" />

                <div className="w-full max-w-[560px] shrink-0 text-center">
                  <h2 className="truncate text-[clamp(23px,2.7vw,32px)] font-semibold tracking-tight">
                    {track?.title ?? "Nothing playing"}
                  </h2>
                  <div className="mt-0.5 truncate text-[14px] text-muted">{track?.artist || "—"}</div>
                  <div className="mt-0.5 truncate text-[11.5px] text-faint">
                    {track ? `${track.album || "Unknown album"}${track.duration_ms ? ` · ${stamp(track.duration_ms / 1000)}` : ""}` : "Choose a track from the library"}
                  </div>
                </div>

                <div className="w-full max-w-[560px] shrink-0">
                  <input type="range" min={0} max={Math.max(1, duration)} step={0.5}
                    value={Math.min(position, Math.max(1, duration))} aria-label="Seek"
                    onChange={(event) => seek(Number(event.target.value))}
                    style={fill(position, duration)} className="player-range w-full" />
                  <div className="mt-1 flex justify-between text-[10.5px] tabular-nums text-faint">
                    <span>{stamp(position)}</span><span>-{stamp(Math.max(0, duration - position))}</span>
                  </div>
                </div>

                <div className="flex shrink-0 items-center justify-center gap-1.5">
                  <button type="button" aria-label="Shuffle" title="Shuffle" disabled={!track}
                    onClick={toggleShuffle}
                    className={clsx("control-icon", shuffle && "text-accent-hi")}>
                    <Shuffle className="size-4" />
                  </button>
                  <button type="button" aria-label="Previous" disabled={currentIndex <= 0}
                    onClick={previous} className="control-icon size-11">
                    <SkipBack className="size-5" />
                  </button>
                  <button type="button" aria-label={playing ? "Pause" : "Play"} disabled={!track}
                    onClick={() => setPlaying(!playing)}
                    className="mx-2 grid size-[62px] cursor-pointer place-items-center rounded-full bg-white text-[#11131a] shadow-[0_16px_44px_-14px_rgba(255,255,255,.55)] transition hover:scale-[1.04] active:scale-95 disabled:cursor-not-allowed disabled:opacity-40">
                    {playing ? <Pause className="size-6 fill-current" /> : <Play className="size-6 translate-x-[2px] fill-current" />}
                  </button>
                  <button type="button" aria-label="Next" disabled={!track}
                    onClick={() => { feedback({ skipped: true }); next(); }} className="control-icon size-11">
                    <SkipForward className="size-5" />
                  </button>
                  <button type="button" aria-label="Repeat" title={`Repeat: ${repeat}`} disabled={!track}
                    onClick={cycleRepeat}
                    className={clsx("control-icon", repeat !== "off" && "text-accent-hi")}>
                    {repeatIcon}
                  </button>
                </div>

                <div className="hidden w-full max-w-[560px] shrink-0 items-center justify-center gap-3 sm:flex">
                  <button type="button" aria-label="Like" title="Like this track" disabled={!track}
                    onClick={() => { feedback({ liked: track?.liked !== 1 }); toast.success("Taste saved"); }}
                    className={clsx("control-icon", track?.liked === 1 && "text-pink-400")}>
                    <Heart className={clsx("size-4", track?.liked === 1 && "fill-current")} />
                  </button>
                  <button type="button" aria-label="Open with system player" title="Open with system player"
                    disabled={!track} onClick={() => void openExternal()} className="control-icon">
                    <ExternalLink className="size-4" />
                  </button>
                  {volume === 0 ? <VolumeX className="size-4 text-muted" /> : <Volume2 className="size-4 text-muted" />}
                  <input type="range" min={0} max={1} step={0.01} value={volume} aria-label="Volume"
                    onChange={(event) => setVolume(Number(event.target.value))}
                    style={fill(volume, 1)} className="player-range w-32" />
                </div>
              </section>

              <aside className="now-panel glass flex min-h-0 flex-col overflow-hidden rounded-[24px]">
                <div className="flex shrink-0 items-center gap-1 border-b border-white/[.08] p-2">
                  {tabs.map((tab) => (
                    <button key={tab.id} type="button" aria-label={`${tab.label} panel`}
                      aria-pressed={panel === tab.id} onClick={() => setPanel(tab.id)}
                      className={clsx("now-tab flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-xl px-2 py-2 text-[11.5px] font-medium transition",
                        panel === tab.id ? "bg-white/[.13] text-text" : "text-muted hover:bg-white/[.06] hover:text-text")}>
                      {tab.icon}{tab.label}
                      {tab.count !== undefined && <span className="text-[10px] tabular-nums text-faint">{tab.count}</span>}
                    </button>
                  ))}
                </div>

                <div className="min-h-0 flex-1">
                  {panel === "lyrics" && (
                    <div className="scroll h-full overflow-y-auto px-5 py-4">
                      {lyrics.loading ? (
                        <div className="flex h-full items-center justify-center gap-2 text-[12px] text-muted">
                          <Loader2 className="size-4 animate-spin" /> Reading lyrics…
                        </div>
                      ) : lyrics.lines.length ? (
                        <>
                          <div className="mb-4 flex items-center gap-2 text-[9.5px] font-semibold uppercase tracking-[.16em] text-faint">
                            <Mic2 className="size-3.5" />
                            {lyrics.synced ? "Synced lyrics" : "Plain lyrics"} · {lyrics.lines.length} lines
                          </div>
                          <div className="space-y-1 pb-[35vh]">
                            {lyrics.lines.map((line, index) => {
                              const next = lyrics.lines[index + 1];
                              const span = next ? Math.max(0.15, next.time - line.time) : 4;
                              const current = index === active;
                              const percent = current
                                ? Math.min(100, Math.max(0, ((position - line.time) / span) * 100))
                                : index < active ? 100 : 0;
                              return (
                                <div key={`${index}-${line.text}`} ref={current ? activeRef : undefined}
                                  className={clsx("lyric-line", current && "lyric-active",
                                    Math.abs(index - active) > 3 && "lyric-dim")}
                                  style={current ? { ["--lyric-fill" as string]: `${percent}%` } as CSSProperties : undefined}>
                                  {line.text || "♪"}
                                </div>
                              );
                            })}
                          </div>
                        </>
                      ) : (
                        <Empty icon={<Music2 className="size-6" />} title="No lyrics for this track"
                          hint="Add embedded or .lrc lyrics on the Lyrics page and they appear here." />
                      )}
                    </div>
                  )}

                  {panel === "queue" && (
                    <div className="flex h-full flex-col">
                      <div className="flex shrink-0 items-center gap-2 border-b border-white/[.08] px-4 py-3">
                        <span className="text-[12.5px] font-semibold">Up next</span>
                        <span className="text-[10.5px] text-muted">{queue.length}</span>
                        <button type="button" onClick={clearQueue} disabled={!queue.length}
                          className="ml-auto cursor-pointer rounded-lg px-2 py-1 text-[11px] text-muted transition hover:bg-white/10 hover:text-text disabled:opacity-30">
                          Clear
                        </button>
                      </div>
                      <div className="scroll min-h-0 flex-1 overflow-y-auto p-2">
                        {queue.length ? queue.map((item, index) => {
                          const image = covers[item.path];
                          const current = index === currentIndex;
                          return (
                            <div key={`${item.path}-${index}`}
                              className={clsx("queue-row group", current && "queue-row-active")}>
                              <button type="button" onClick={() => playAt(index)}
                                className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 text-left">
                                <span className="grid w-5 shrink-0 place-items-center text-[10px] tabular-nums text-faint">
                                  {current && playing ? <AudioLines className="size-3.5 text-accent-hi" /> : index + 1}
                                </span>
                                <span className="grid size-9 shrink-0 place-items-center overflow-hidden rounded-lg bg-white/[.08] text-muted">
                                  {image ? <img src={image} alt="" className="size-full object-cover" />
                                    : <Music2 className="size-3.5" />}
                                </span>
                                <span className="min-w-0 flex-1">
                                  <span className={clsx("block truncate text-[12px] font-medium", current && "text-accent-hi")}>
                                    {item.title || item.path}
                                  </span>
                                  <span className="block truncate text-[10.5px] text-muted">{item.artist}</span>
                                </span>
                                <span className="shrink-0 text-[10px] tabular-nums text-faint">
                                  {stamp((item.duration_ms ?? 0) / 1000)}
                                </span>
                              </button>
                              <div className="ml-1 flex shrink-0 items-center opacity-0 transition group-hover:opacity-100 focus-within:opacity-100">
                                <button type="button" aria-label="Move up" disabled={index === 0}
                                  onClick={() => moveTrack(index, -1)} className="queue-action">
                                  <ArrowUp className="size-3" />
                                </button>
                                <button type="button" aria-label="Move down" disabled={index === queue.length - 1}
                                  onClick={() => moveTrack(index, 1)} className="queue-action">
                                  <ArrowDown className="size-3" />
                                </button>
                                <button type="button" aria-label="Remove from queue" onClick={() => removeAt(index)}
                                  className="queue-action hover:text-bad">
                                  <Trash2 className="size-3" />
                                </button>
                              </div>
                            </div>
                          );
                        }) : (
                          <Empty icon={<ListMusic className="size-6" />} title="The queue is empty"
                            hint="Double-click tracks in the library or load a saved playlist here." />
                        )}
                      </div>
                    </div>
                  )}

                  {panel === "playlists" && (
                    <div className="flex h-full flex-col">
                      <div className="flex shrink-0 items-center gap-2 border-b border-white/[.08] p-3">
                        <input value={playlistName} onChange={(event) => setPlaylistName(event.target.value)}
                          onKeyDown={(event) => { if (event.key === "Enter") void saveQueue(); }}
                          placeholder="Save this queue as…" aria-label="New playlist name"
                          className="input h-9 min-w-0 flex-1 py-1 text-[12px]" />
                        <Button size="sm" variant="primary" loading={saving}
                          disabled={!root || !playlistName.trim() || !queue.length}
                          icon={<Save className="size-3.5" />} onClick={() => void saveQueue()}>
                          Save
                        </Button>
                      </div>
                      <div className="scroll min-h-0 flex-1 overflow-y-auto p-2">
                        <div className="px-2 py-2 text-[9.5px] font-semibold uppercase tracking-[.16em] text-faint">
                          Saved playlists · {root?.label || root?.path || "no library"}
                        </div>
                        {playlists.length ? playlists.map((playlist) => (
                          <button key={playlist.relative} type="button" onClick={() => loadPlaylist(playlist)}
                            className="flex w-full cursor-pointer items-center gap-3 rounded-xl px-2.5 py-2.5 text-left transition hover:bg-white/[.08]">
                            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-white/[.08] text-accent-hi">
                              <ListMusic className="size-4" />
                            </span>
                            <span className="min-w-0 flex-1">
                              <span className="block truncate text-[12.5px] font-medium">{playlist.name}</span>
                              <span className="block truncate text-[10.5px] text-muted">
                                {playlist.tracks.length} track{playlist.tracks.length === 1 ? "" : "s"}
                                {playlist.missing.length ? ` · ${playlist.missing.length} missing` : ""}
                              </span>
                            </span>
                            <Play className="size-3.5 shrink-0 text-faint" />
                          </button>
                        )) : (
                          <Empty icon={<FolderOpen className="size-6" />} title="No saved playlists"
                            hint="Save the current queue, or build a playlist on the Playlists page." />
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </aside>
            </div>
          </div>
      </motion.div>
    )
  );
}
