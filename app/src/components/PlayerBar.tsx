import clsx from "clsx";
import { Disc3, Heart, ListMusic, Maximize2, Pause, Play, SkipBack, SkipForward, Volume2, VolumeX } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { toast } from "sonner";
import { useTrackCovers } from "../lib/covers";
import { core } from "../lib/core";
import { registerAudioElement, useStore } from "../lib/store";

const stamp = (seconds: number) => {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
};

const fill = (value: number, max: number) => ({
  ["--fill" as string]: `${max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0}%`,
}) as CSSProperties;

export function PlayerBar() {
  const {
    queue, currentIndex, playToken, playing, position, duration, volume, repeat, settings, nativeAvailable,
    setPlaying, setProgress, setVolume, seek, next, previous, playAt,
    setFullscreen, setQueueOpen, setNativeAvailable,
  } = useStore();
  const audio = useRef<HTMLAudioElement>(null);
  const eofHandled = useRef(false);
  const [src, setSrc] = useState("");
  const [nativeReady, setNativeReady] = useState(false);
  const track = currentIndex >= 0 ? queue[currentIndex] : null;
  const covers = useTrackCovers(track ? [track] : []);
  const cover = track ? covers[track.path] : null;
  const native = settings.playback === "native";

  const feedback = useCallback((signals: {
    played?: boolean; skipped?: boolean; liked?: boolean | null; favorite?: boolean;
  }) => {
    if (!track) return;
    void core.trackFeedback(track.path, signals).catch(() => {});
  }, [track?.path]);

  const advance = useCallback((natural: boolean) => {
    if (!track) return;
    if (natural) feedback({ played: true });
    if (natural && repeat === "one") playAt(currentIndex);
    else next();
  }, [track, feedback, repeat, currentIndex, playAt, next]);

  useEffect(() => {
    registerAudioElement(audio.current);
    return () => registerAudioElement(null);
  }, []);

  useEffect(() => {
    let alive = true;
    void core.playerStatus()
      .then((state) => { if (alive) setNativeAvailable(state.available); })
      .catch(() => {});
    return () => { alive = false; };
  }, [setNativeAvailable]);

  // One provider owns playback. mpv receives local paths; HTML audio gets an asset URL.
  useEffect(() => {
    let alive = true;
    eofHandled.current = false;
    setNativeReady(false);
    setProgress(0, 0);
    if (!track) {
      setSrc("");
      if (native) void core.playerStop().catch(() => {});
      return () => { alive = false; };
    }
    if (native) {
      void core.playerPlay(track.path)
        .then((state) => {
          if (!alive) { void core.playerStop().catch(() => {}); return; }
          setNativeReady(true);
          setProgress(state.position || 0, state.duration || 0);
        })
        .catch((error: Error) => {
          if (!alive) return;
          toast.error(`Native playback unavailable: ${error.message}`);
          setPlaying(false);
        });
      return () => { alive = false; void core.playerStop().catch(() => {}); };
    }
    if ("__TAURI_INTERNALS__" in window) {
      void import("@tauri-apps/api/core").then(({ convertFileSrc }) => {
        if (alive) setSrc(convertFileSrc(track.path));
      }).catch(() => { if (alive) setSrc(track.path); });
    } else {
      setSrc(track.path);
    }
    return () => { alive = false; };
  }, [track?.path, playToken, native, setProgress, setPlaying]);

  useEffect(() => {
    if (native) {
      if (nativeReady) void core.playerPause(!playing).catch(() => {});
      return;
    }
    const element = audio.current;
    if (!element) return;
    if (playing && src) void element.play().catch(() => setPlaying(false));
    else element.pause();
  }, [playing, src, native, nativeReady, setPlaying]);

  // mpv reports progress and EOF over JSON IPC; HTML audio uses element events below.
  useEffect(() => {
    if (!native || !playing || !nativeReady) return;
    let alive = true;
    const timer = window.setInterval(() => {
      void core.playerStatus().then((state) => {
        if (!alive) return;
        setProgress(state.position || 0, state.duration || 0);
        const ended = state.events.some((event) => event.event === "end-file" && event.reason === "eof");
        if (ended && !eofHandled.current) {
          eofHandled.current = true;
          advance(true);
        }
      }).catch(() => {});
    }, 300);
    return () => { alive = false; window.clearInterval(timer); };
  }, [native, playing, nativeReady, setProgress, advance]);

  return (
    <div className="player-bar glass flex h-[84px] shrink-0 items-center gap-3 rounded-2xl px-3.5">
      <audio ref={audio} src={src || undefined} preload="metadata"
        onEnded={() => advance(true)}
        onTimeUpdate={(event) => setProgress(event.currentTarget.currentTime, event.currentTarget.duration || duration)}
        onLoadedMetadata={(event) => setProgress(event.currentTarget.currentTime, event.currentTarget.duration || 0)}
        onError={() => { if (src) { toast.error("This file cannot be decoded by the browser. Try the mpv provider."); setPlaying(false); } }} />

      <button type="button" aria-label="Open full screen" title="Open full screen player"
        onClick={() => { setQueueOpen(false); setFullscreen(true); }}
        className="group relative grid size-[52px] shrink-0 place-items-center overflow-hidden rounded-xl bg-white/[.06] text-accent-hi">
        {cover ? <img src={cover} alt="" className="size-full object-cover" /> :
          track?.has_cover ? <Disc3 className="size-6" /> : <ListMusic className="size-6" />}
        <span className="absolute inset-0 grid place-items-center bg-black/55 opacity-0 transition group-hover:opacity-100">
          <Maximize2 className="size-4 text-white" />
        </span>
      </button>

      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <div className="truncate text-[13.5px] font-semibold">{track?.title ?? "Nothing playing"}</div>
          {native && (
            <span className={clsx("shrink-0 rounded px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide",
              nativeAvailable ? "bg-good/15 text-good" : "bg-bad/15 text-bad")}
              title={nativeAvailable ? "Native mpv provider" : "mpv is not installed; playback will fail"}>
              mpv
            </span>
          )}
        </div>
        <div className="truncate text-[11.5px] text-muted">
          {track ? `${track.artist} · ${track.album}` : "Double-click a track in the library to play it"}
        </div>
        <input type="range" min={0} max={Math.max(1, duration)} step={0.5}
          value={Math.min(position, Math.max(1, duration))} aria-label="Seek"
          onChange={(event) => seek(Number(event.target.value))}
          style={fill(position, duration)}
          className="player-range mt-1.5 w-full" />
      </div>

      <div className="flex shrink-0 items-center gap-0.5">
        <button type="button" aria-label="Like" title="Like this track"
          onClick={() => { feedback({ liked: track?.liked !== 1 }); toast.success("Taste saved"); }}
          className={clsx("grid size-9 cursor-pointer place-items-center rounded-lg transition hover:bg-white/10",
            track?.liked === 1 ? "text-pink-400" : "text-muted")}>
          <Heart className={clsx("size-4", track?.liked === 1 && "fill-current")} />
        </button>
        <button type="button" aria-label="Previous" disabled={currentIndex <= 0}
          onClick={previous} className="control-icon" >
          <SkipBack className="size-4" />
        </button>
        <button type="button" aria-label={playing ? "Pause" : "Play"} onClick={() => setPlaying(!playing)}
          className="mx-1 grid size-10 cursor-pointer place-items-center rounded-full bg-gradient-to-b from-accent-hi to-accent text-white shadow-[0_8px_24px_-8px_rgba(34,96,208,.9)] transition hover:brightness-110 active:scale-95">
          {playing ? <Pause className="size-4" /> : <Play className="size-4 translate-x-[1px]" />}
        </button>
        <button type="button" aria-label="Skip" disabled={!track}
          onClick={() => { feedback({ skipped: true }); next(); }}
          className="control-icon">
          <SkipForward className="size-4" />
        </button>
        <button type="button" aria-label="Queue" title="Open queue"
          onClick={() => { setQueueOpen(true); setFullscreen(true); }}
          className="control-icon relative">
          <ListMusic className="size-4" />
          {queue.length > 0 && <span className="absolute right-0.5 top-0.5 size-1.5 rounded-full bg-accent-hi" />}
        </button>
      </div>

      <div className="hidden shrink-0 items-center gap-2 lg:flex">
        {volume === 0 ? <VolumeX className="size-4 text-muted" /> : <Volume2 className="size-4 text-muted" />}
        <input type="range" min={0} max={1} step={0.01} value={volume} aria-label="Volume"
          onChange={(event) => setVolume(Number(event.target.value))}
          style={fill(volume, 1)} className="player-range w-20" />
      </div>
      <div className="w-[88px] shrink-0 text-right text-[11px] tabular-nums text-faint">
        {stamp(position)}{duration ? ` / ${stamp(duration)}` : ""}
      </div>
    </div>
  );
}
