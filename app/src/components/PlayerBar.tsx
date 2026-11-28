import clsx from "clsx";
import { Disc3, Heart, ListMusic, Pause, Play, SkipBack, SkipForward, Volume2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { core } from "../lib/core";
import { useStore } from "../lib/store";

const stamp = (seconds: number) => {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
};

export function PlayerBar() {
  const { queue, currentIndex, playing, setPlaying, next, previous, settings } = useStore();
  const audio = useRef<HTMLAudioElement>(null);
  const [position, setPosition] = useState(0);
  const [duration, setDuration] = useState(0);
  const [volume, setVolume] = useState(0.8);
  const track = currentIndex >= 0 ? queue[currentIndex] : null;
  const [src, setSrc] = useState("");
  const native = settings.playback === "native";
  const [nativeReady, setNativeReady] = useState(false);
  const [nativeAvailable, setNativeAvailable] = useState(false);

  const feedback = useCallback((signals: {
    played?: boolean; skipped?: boolean; liked?: boolean | null; favorite?: boolean;
  }) => {
    if (!track) return;
    void core.trackFeedback(track.path, signals).catch(() => {});
  }, [track?.path]);

  useEffect(() => {
    let alive = true;
    void core.playerStatus()
      .then((state) => { if (alive) setNativeAvailable(state.available); })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  // Provider switch: load the track through mpv, or resolve an asset URL for HTML audio.
  useEffect(() => {
    let alive = true;
    setNativeReady(false);
    setPosition(0);
    setDuration(0);
    if (!track) {
      setSrc("");
      if (native) void core.playerStop().catch(() => {});
      return () => { alive = false; };
    }
    if (native) {
      void core.playerPlay(track.path)
        .then(() => { if (alive) setNativeReady(true); })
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
  }, [track?.path, native, setPlaying]);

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

  // mpv emits progress over its IPC socket; poll it and turn EOF into a natural advance.
  useEffect(() => {
    if (!native || !playing || !nativeReady) return;
    const timer = window.setInterval(() => {
      void core.playerStatus().then((state) => {
        setPosition(state.position || 0);
        setDuration(state.duration || 0);
        if (state.events.some((event) => event.event === "end-file" && event.reason === "eof")) {
          feedback({ played: true });
          next();
        }
      }).catch(() => {});
    }, 400);
    return () => window.clearInterval(timer);
  }, [native, playing, nativeReady, feedback, next]);

  const onEnded = () => {
    feedback({ played: true });
    next();
  };

  const seek = (seconds: number) => {
    setPosition(seconds);
    if (native) void core.playerSeek(seconds).catch(() => {});
    else if (audio.current) audio.current.currentTime = seconds;
  };

  const changeVolume = (value: number) => {
    setVolume(value);
    if (native) void core.playerVolume(value).catch(() => {});
    else if (audio.current) audio.current.volume = value;
  };

  return (
    <div className="glass flex h-[76px] shrink-0 items-center gap-4 rounded-2xl px-4">
      <audio ref={audio} src={src || undefined} preload="metadata" onEnded={onEnded}
        onTimeUpdate={(event) => setPosition(event.currentTarget.currentTime)}
        onLoadedMetadata={(event) => setDuration(event.currentTarget.duration || 0)} />
      <div className="grid size-11 shrink-0 place-items-center rounded-xl bg-white/[.06] text-accent-hi">
        {track?.has_cover ? <Disc3 className="size-5" /> : <ListMusic className="size-5" />}
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <div className="truncate text-[13.5px] font-semibold">{track?.title ?? "Nothing playing"}</div>
          {native && (
            <span className={clsx("shrink-0 rounded px-1.5 py-0.5 text-[9px] uppercase tracking-wide",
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
          className="mt-1 h-1 w-full cursor-pointer accent-accent-hi" />
      </div>
      <div className="flex shrink-0 items-center gap-1">
        <button type="button" aria-label="Like" title="Like this track"
          onClick={() => { feedback({ liked: track?.liked !== 1 }); toast.success("Taste saved"); }}
          className={clsx("grid size-9 cursor-pointer place-items-center rounded-lg hover:bg-white/10",
            track?.liked === 1 ? "text-pink-400" : "text-muted")}>
          <Heart className={clsx("size-4", track?.liked === 1 && "fill-current")} />
        </button>
        <button type="button" aria-label="Previous" disabled={currentIndex <= 0}
          onClick={previous} className="grid size-9 cursor-pointer place-items-center rounded-lg text-muted hover:bg-white/10 hover:text-text disabled:opacity-30">
          <SkipBack className="size-4" />
        </button>
        <button type="button" aria-label={playing ? "Pause" : "Play"} onClick={() => setPlaying(!playing)}
          className="grid size-10 cursor-pointer place-items-center rounded-full bg-accent text-white shadow-lg hover:brightness-110">
          {playing ? <Pause className="size-4" /> : <Play className="size-4 translate-x-[1px]" />}
        </button>
        <button type="button" aria-label="Skip" disabled={!track}
          onClick={() => { feedback({ skipped: true }); next(); }}
          className="grid size-9 cursor-pointer place-items-center rounded-lg text-muted hover:bg-white/10 hover:text-text disabled:opacity-30">
          <SkipForward className="size-4" />
        </button>
      </div>
      <div className="hidden shrink-0 items-center gap-2 lg:flex">
        <Volume2 className="size-4 text-muted" />
        <input type="range" min={0} max={1} step={0.01} value={volume} aria-label="Volume"
          onChange={(event) => changeVolume(Number(event.target.value))}
          className="w-20 accent-accent-hi" />
      </div>
      <div className="shrink-0 text-[11px] tabular-nums text-faint">
        {stamp(position)}{duration ? ` / ${stamp(duration)}` : ""}
      </div>
    </div>
  );
}
