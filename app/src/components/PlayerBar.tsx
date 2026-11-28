import clsx from "clsx";
import { Disc3, Heart, ListMusic, Pause, Play, SkipBack, SkipForward, Volume2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { core } from "../lib/core";
import { useStore } from "../lib/store";

export function PlayerBar() {
  const { queue, currentIndex, playing, setPlaying, next, previous } = useStore();
  const audio = useRef<HTMLAudioElement>(null);
  const [position, setPosition] = useState(0);
  const [duration, setDuration] = useState(0);
  const [volume, setVolume] = useState(0.8);
  const track = currentIndex >= 0 ? queue[currentIndex] : null;
  const [src, setSrc] = useState("");

  useEffect(() => {
    let alive = true;
    if (!track) { setSrc(""); return; }
    if ("__TAURI_INTERNALS__" in window) {
      void import("@tauri-apps/api/core").then(({ convertFileSrc }) => {
        if (alive) setSrc(convertFileSrc(track.path));
      }).catch(() => { if (alive) setSrc(track.path); });
    } else {
      setSrc(track.path);
    }
    return () => { alive = false; };
  }, [track?.path]);

  useEffect(() => {
    const element = audio.current;
    if (!element) return;
    if (playing && src) void element.play().catch(() => setPlaying(false));
    else element.pause();
  }, [playing, src, setPlaying]);

  const feedback = (signals: { played?: boolean; skipped?: boolean; liked?: boolean | null; favorite?: boolean }) => {
    if (!track) return;
    void core.trackFeedback(track.path, signals).catch(() => {});
  };

  const onEnded = () => {
    feedback({ played: true });
    next();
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
        <div className="truncate text-[13.5px] font-semibold">{track?.title ?? "Nothing playing"}</div>
        <div className="truncate text-[11.5px] text-muted">
          {track ? `${track.artist} · ${track.album}` : "Double-click a track in the library to play it"}
        </div>
        <div className="mt-1 h-1 overflow-hidden rounded-full bg-white/10">
          <div className="h-full rounded-full bg-accent-hi transition-[width]"
            style={{ width: duration ? `${(position / duration) * 100}%` : "0%" }} />
        </div>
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
          onChange={(event) => {
            const value = Number(event.target.value);
            setVolume(value);
            if (audio.current) audio.current.volume = value;
          }}
          className="w-20 accent-accent-hi" />
      </div>
      <div className="shrink-0 text-[11px] tabular-nums text-faint">
        {Math.floor(position / 60)}:{String(Math.floor(position % 60)).padStart(2, "0")}
        {duration ? ` / ${Math.floor(duration / 60)}:${String(Math.floor(duration % 60)).padStart(2, "0")}` : ""}
      </div>
    </div>
  );
}
