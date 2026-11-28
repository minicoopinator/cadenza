import clsx from "clsx";
import { Disc3, Heart, ListMusic, Maximize2, Pause, Play, SkipBack, SkipForward, ThumbsDown, Volume2, VolumeX } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { toast } from "sonner";
import { useTrackCovers } from "../lib/covers";
import { core } from "../lib/core";
import { registerAudioDriver, useStore, type Settings } from "../lib/store";

type Deck = "main" | "next";
type Provider = "html" | "native";

interface DeckInfo { key: string; path: string }
interface Transition {
  kind: "crossfade" | "gapless";
  from: Deck;
  to: Deck;
  targetKey: string;
  expectedToken: number;
  startedAt: number;
  duration: number;
  raf: number;
  repeatOne: boolean;
  ready: boolean;
}
interface NextTrack { track: NonNullable<ReturnType<typeof currentQueue>["track"]>; repeatOne: boolean }

const stamp = (seconds: number) => {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
};

const fill = (value: number, max: number) => ({
  ["--fill" as string]: `${max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0}%`,
}) as CSSProperties;

const decks: Deck[] = ["main", "next"];
const other = (deck: Deck): Deck => (deck === "main" ? "next" : "main");
const keyFor = (path: string, token: number) => `${token}:${path}`;

function currentQueue() {
  const state = useStore.getState();
  return { state, track: state.currentIndex >= 0 ? state.queue[state.currentIndex] : null };
}

function nativeSettings(settings: Settings) {
  return {
    replay_gain: settings.replayGain,
    replay_gain_preamp: settings.replayGainPreamp,
    replay_gain_fallback: settings.replayGainFallback,
    replay_gain_clip: settings.replayGainClip,
    gapless: settings.gapless,
    output_device: settings.outputDevice,
  };
}

export function PlayerBar() {
  const {
    queue, currentIndex, playToken, playing, position, duration, volume, settings, nativeAvailable,
    setPlaying, setProgress, setVolume, seek, next,
    setFullscreen, setQueueOpen, setNativeAvailable,
  } = useStore();
  const audioRefs = useRef<Record<Deck, HTMLAudioElement | null>>({ main: null, next: null });
  const gainRefs = useRef<Record<Deck, GainNode | null>>({ main: null, next: null });
  const contextRef = useRef<AudioContext | null>(null);
  const deckRef = useRef<Record<Deck, DeckInfo>>({
    main: { key: "", path: "" }, next: { key: "", path: "" },
  });
  const activeRef = useRef<Deck>("main");
  const providerRef = useRef<Provider>(settings.playback);
  const fadeRef = useRef<Record<Deck, number>>({ main: 1, next: 0 });
  const eofRef = useRef<Record<Deck, boolean>>({ main: false, next: false });
  const gainCache = useRef(new Map<string, number>());
  const transitionRef = useRef<Transition | null>(null);
  const volumeAtRef = useRef<Record<Deck, number>>({ main: 0, next: 0 });
  const currentDeviceRef = useRef(settings.outputDevice);
  currentDeviceRef.current = settings.outputDevice;
  const track = currentIndex >= 0 ? queue[currentIndex] : null;
  const covers = useTrackCovers(track ? [track] : []);
  const cover = track ? covers[track.path] : null;
  const native = settings.playback === "native";
  const [likedOverride, setLikedOverride] = useState<Record<string, number | null>>({});
  const liked = track ? likedOverride[track.path] ?? track.liked : null;

  const feedback = useCallback((signals: {
    played?: boolean; skipped?: boolean; liked?: boolean | null;
    favorite?: boolean; clear_liked?: boolean;
  }) => {
    if (!track) return;
    const path = track.path;
    void core.trackFeedback(path, signals).then(() => {
      if (signals.clear_liked || signals.liked !== undefined) {
        const value = signals.clear_liked ? null : signals.liked ? 1 : 0;
        setLikedOverride((current) => ({ ...current, [path]: value }));
      }
    }).catch(() => {});
  }, [track?.path]);

  const cacheKey = (path: string, current = useStore.getState().settings) =>
    `${current.replayGain}|${current.replayGainPreamp}|${current.replayGainFallback}|${current.replayGainClip}|${path}`;

  const fetchGain = useCallback((path: string) => {
    if (useStore.getState().settings.playback === "native") return Promise.resolve(0);
    const key = cacheKey(path);
    const cached = gainCache.current.get(key);
    if (cached !== undefined) return Promise.resolve(cached);
    const current = useStore.getState().settings;
    return core.playerReplayGain(path, current.replayGain, current.replayGainPreamp,
      current.replayGainFallback, current.replayGainClip)
      .then((info) => {
        gainCache.current.set(key, info.gain_db);
        return info.gain_db;
      })
      .catch(() => 0);
  }, []);

  const applyGain = useCallback((deck: Deck, factor: number, force = false) => {
    // A deck with no track has nothing to control; sending volume RPCs to it
    // would start idle mpv processes before provider settings are applied.
    if (!deckRef.current[deck].key) return;
    fadeRef.current[deck] = factor;
    const state = useStore.getState();
    const path = deckRef.current[deck].path;
    const replayDb = path ? (gainCache.current.get(cacheKey(path, state.settings)) ?? 0) : 0;
    const replayLinear = Math.pow(10, replayDb / 20);
    const target = state.settings.playback === "native"
      ? state.volume * factor
      : Math.min(4, state.volume * factor * replayLinear);
    if (state.settings.playback === "native") {
      const now = performance.now();
      if (!force && now - volumeAtRef.current[deck] < 60) return;
      volumeAtRef.current[deck] = now;
      void core.playerVolume(target, deck).catch(() => {});
      return;
    }
    const gain = gainRefs.current[deck];
    const context = contextRef.current;
    if (gain && context) {
      const now = context.currentTime;
      gain.gain.cancelScheduledValues(now);
      gain.gain.setTargetAtTime(target, now, 0.02);
    } else {
      const element = audioRefs.current[deck];
      if (element) element.volume = Math.min(1, target);
    }
  }, []);

  const playDeck = useCallback((deck: Deck, shouldPlay: boolean) => {
    if (!deckRef.current[deck].key) return;
    if (useStore.getState().settings.playback === "native") {
      void core.playerPause(!shouldPlay, deck).catch(() => {});
      return;
    }
    const element = audioRefs.current[deck];
    if (!element) return;
    if (shouldPlay) {
      void contextRef.current?.resume().catch(() => {});
      void element.play().catch(() => useStore.getState().setPlaying(false));
    } else {
      element.pause();
    }
  }, []);

  const stopDeck = useCallback((deck: Deck, provider: Provider = useStore.getState().settings.playback) => {
    deckRef.current[deck] = { key: "", path: "" };
    eofRef.current[deck] = false;
    if (provider === "native") {
      // Stop before any further volume command: a late playerVolume would
      // otherwise restart the deck we just released through _start().
      void core.playerStop(deck).catch(() => {});
      return;
    }
    applyGain(deck, 0, true);
    const element = audioRefs.current[deck];
    if (!element) return;
    element.pause();
    element.removeAttribute("src");
    element.load();
  }, [applyGain]);

  const loadDeck = useCallback(async (
    deck: Deck, path: string, token: number, options: { play: boolean; gain: number },
  ) => {
    const provider = useStore.getState().settings.playback;
    deckRef.current[deck] = { key: keyFor(path, token), path };
    eofRef.current[deck] = false;
    applyGain(deck, options.gain, true);
    if (provider === "native") {
      const current = useStore.getState().settings;
      await core.playerConfigure(nativeSettings(current));
      await core.playerPlay(path, 0, deck, !options.play);
    } else {
      const element = audioRefs.current[deck];
      if (!element) return;
      const url = "__TAURI_INTERNALS__" in window
        ? await import("@tauri-apps/api/core").then(({ convertFileSrc }) => convertFileSrc(path))
        : path;
      element.src = url;
      element.load();
      if (currentDeviceRef.current && element.setSinkId) {
        try { await element.setSinkId(currentDeviceRef.current); } catch { /* device unavailable */ }
      }
      playDeck(deck, options.play);
    }
    await fetchGain(path);
    applyGain(deck, options.gain, true);
  }, [applyGain, fetchGain, playDeck]);

  const cancelTransition = useCallback(() => {
    const pending = transitionRef.current;
    if (!pending) return;
    if (pending.raf) cancelAnimationFrame(pending.raf);
    transitionRef.current = null;
    if (pending.to !== activeRef.current && deckRef.current[pending.to].key) stopDeck(pending.to);
  }, [stopDeck]);

  const finishTransition = useCallback((pending: Transition) => {
    if (transitionRef.current !== pending) return;
    if (pending.raf) cancelAnimationFrame(pending.raf);
    transitionRef.current = null;
    const state = useStore.getState();
    const finished = state.queue[state.currentIndex];
    if (finished) void core.trackFeedback(finished.path, { played: true }).catch(() => {});
    // stopDeck() silences and releases the old deck; do not queue a volume RPC
    // for it here, because RPC workers may run that command after player_stop.
    applyGain(pending.to, 1, true);
    activeRef.current = pending.to;
    stopDeck(pending.from);
    if (pending.repeatOne) state.playAt(state.currentIndex);
    else state.next();
  }, [applyGain, stopDeck]);

  const nextTrack = useCallback((): NextTrack | null => {
    const { state } = currentQueue();
    if (!state.queue.length || state.currentIndex < 0) return null;
    if (state.repeat === "one") return { track: state.queue[state.currentIndex], repeatOne: true };
    let index = state.currentIndex + 1;
    if (index >= state.queue.length) {
      if (state.repeat !== "all") return null;
      index = 0;
    }
    return { track: state.queue[index], repeatOne: false };
  }, []);

  const startCrossfade = useCallback((upcoming: NextTrack, seconds: number) => {
    if (transitionRef.current) return;
    const from = activeRef.current;
    const to = other(from);
    const state = useStore.getState();
    const expectedToken = state.playToken + 1;
    const pending: Transition = {
      kind: "crossfade", from, to, targetKey: keyFor(upcoming.track.path, expectedToken),
      expectedToken, startedAt: performance.now(), duration: seconds * 1000,
      raf: 0, repeatOne: upcoming.repeatOne, ready: false,
    };
    transitionRef.current = pending;
    eofRef.current[from] = true;  // the fade, not EOF, advances the queue
    void loadDeck(to, upcoming.track.path, expectedToken, { play: true, gain: 0 })
      .then(() => {
        if (transitionRef.current !== pending) return;
        pending.ready = true;
        pending.startedAt = performance.now();
        const tick = () => {
          if (transitionRef.current !== pending) return;
          const progress = Math.min(1, (performance.now() - pending.startedAt) / pending.duration);
          if (progress < 1) {
            applyGain(from, 1 - progress);
            applyGain(to, progress);
            pending.raf = requestAnimationFrame(tick);
          } else {
            // Never queue a final volume command for the deck we are about to
            // stop: an out-of-order RPC would restart its mpv process.
            applyGain(to, 1, true);
            finishTransition(pending);
          }
        };
        pending.raf = requestAnimationFrame(tick);
      })
      .catch(() => {
        if (transitionRef.current === pending) transitionRef.current = null;
        eofRef.current[from] = false;
      });
  }, [applyGain, finishTransition, loadDeck]);

  const startGapless = useCallback((upcoming: NextTrack) => {
    if (transitionRef.current) return;
    const from = activeRef.current;
    const to = other(from);
    const state = useStore.getState();
    const expectedToken = state.playToken + 1;
    const pending: Transition = {
      kind: "gapless", from, to, targetKey: keyFor(upcoming.track.path, expectedToken),
      expectedToken, startedAt: 0, duration: 0, raf: 0,
      repeatOne: upcoming.repeatOne, ready: false,
    };
    transitionRef.current = pending;
    void loadDeck(to, upcoming.track.path, expectedToken, { play: false, gain: 0 })
      .then(() => {
        if (transitionRef.current === pending) pending.ready = true;
        else stopDeck(to);
      })
      .catch(() => {
        if (transitionRef.current === pending) transitionRef.current = null;
      });
  }, [loadDeck, stopDeck]);

  const checkTransition = useCallback((at: number, total: number) => {
    const state = useStore.getState();
    if (!state.playing || !deckRef.current[activeRef.current].key || total <= 0) return;
    if (transitionRef.current) return;
    const remaining = total - at;
    const crossfade = Math.max(0, Math.min(12, state.settings.crossfade));
    const upcoming = nextTrack();
    if (!upcoming) return;
    if (crossfade > 0 && remaining <= crossfade) {
      startCrossfade(upcoming, crossfade);
    } else if (!crossfade && state.settings.gapless && remaining <= 0.75) {
      startGapless(upcoming);
    }
  }, [nextTrack, startCrossfade, startGapless]);

  const handleEnded = useCallback((deck: Deck) => {
    if (deck !== activeRef.current || eofRef.current[deck]) return;
    eofRef.current[deck] = true;
    const pending = transitionRef.current;
    if (pending?.kind === "gapless" && pending.ready && pending.from === deck) {
      playDeck(pending.to, true);
      finishTransition(pending);
      return;
    }
    const state = useStore.getState();
    const finished = state.queue[state.currentIndex];
    if (finished) void core.trackFeedback(finished.path, { played: true }).catch(() => {});
    if (state.repeat === "one") state.playAt(state.currentIndex);
    else state.next();
  }, [finishTransition, playDeck]);

  const handleHtmlProgress = useCallback((deck: Deck, element: HTMLAudioElement) => {
    if (deck !== activeRef.current) return;
    const current = Number.isFinite(element.currentTime) ? element.currentTime : 0;
    const total = Number.isFinite(element.duration) ? element.duration : useStore.getState().duration;
    setProgress(current, total || 0);
    checkTransition(current, total || 0);
  }, [checkTransition, setProgress]);

  useEffect(() => {
    const Context = window.AudioContext
      ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Context) return;
    let context: AudioContext;
    try { context = new Context(); } catch { return; }
    contextRef.current = context;
    for (const deck of decks) {
      const element = audioRefs.current[deck];
      if (!element) continue;
      try {
        const source = context.createMediaElementSource(element);
        const gain = context.createGain();
        gain.gain.value = 0;
        source.connect(gain).connect(context.destination);
        gainRefs.current[deck] = gain;
      } catch { /* WebAudio unavailable; element volume is the fallback */ }
    }
    return () => {
      for (const deck of decks) gainRefs.current[deck] = null;
      contextRef.current = null;
      void context.close().catch(() => {});
    };
  }, []);

  useEffect(() => {
    registerAudioDriver({
      setVolume: () => {
        for (const deck of decks) applyGain(deck, fadeRef.current[deck], true);
      },
      seek: (seconds) => {
        const element = audioRefs.current[activeRef.current];
        if (element && Number.isFinite(element.duration)) {
          element.currentTime = Math.min(seconds, element.duration);
        }
      },
      setDevice: async (deviceId) => {
        for (const deck of decks) {
          const element = audioRefs.current[deck];
          if (element?.setSinkId && deckRef.current[deck].key) {
            try { await element.setSinkId(deviceId); } catch { /* device unavailable */ }
          }
        }
      },
    });
    return () => registerAudioDriver(null);
  }, [applyGain]);

  useEffect(() => {
    let alive = true;
    void core.playerStatus()
      .then((state) => { if (alive) setNativeAvailable(state.available); })
      .catch(() => {});
    return () => { alive = false; };
  }, [setNativeAvailable]);

  useEffect(() => {
    if (!native) return;
    void core.playerConfigure(nativeSettings(settings)).catch(() => {});
  }, [native, settings.replayGain, settings.replayGainPreamp, settings.replayGainFallback,
    settings.replayGainClip, settings.gapless, settings.outputDevice]);

  useEffect(() => {
    if (native) return;
    gainCache.current.clear();
    for (const deck of decks) {
      const info = deckRef.current[deck];
      if (!info.key) continue;
      void fetchGain(info.path).then(() => applyGain(deck, fadeRef.current[deck], true));
    }
  }, [native, settings.replayGain, settings.replayGainPreamp, settings.replayGainFallback,
    settings.replayGainClip, fetchGain, applyGain]);

  useEffect(() => {
    if (native) return;
    for (const deck of decks) {
      const element = audioRefs.current[deck];
      if (!element?.setSinkId || !deckRef.current[deck].key) continue;
      void element.setSinkId(settings.outputDevice).catch(() => {});
    }
  }, [native, settings.outputDevice]);

  // Load the requested track into the idle deck. A preloaded deck with the same
  // token wins, so a crossfade/gapless handoff never restarts the incoming file.
  useEffect(() => {
    const desiredKey = track ? keyFor(track.path, playToken) : "";
    const ready = decks.find((deck) => deckRef.current[deck].key === desiredKey && desiredKey);
    if (ready) {
      activeRef.current = ready;
      applyGain(ready, 1, true);
      return;
    }
    cancelTransition();
    if (providerRef.current !== settings.playback) {
      void core.playerStop("main", true).catch(() => {});
      for (const deck of decks) {
        stopDeck(deck, providerRef.current);
        audioRefs.current[deck]?.removeAttribute("src");
        audioRefs.current[deck]?.load();
      }
      activeRef.current = "main";
      providerRef.current = settings.playback;
    }
    if (!track) {
      for (const deck of decks) stopDeck(deck);
      return;
    }
    const from = activeRef.current;
    const to = decks.find((deck) => !deckRef.current[deck].key) ?? other(from);
    stopDeck(to);
    activeRef.current = to;
    const wantedPlaying = useStore.getState().playing;
    void loadDeck(to, track.path, playToken, { play: wantedPlaying, gain: 1 })
      .then(() => {
        if (from !== to && deckRef.current[from].key) stopDeck(from);
      })
      .catch((error: Error) => {
        toast.error(`Playback could not start: ${error.message}`);
        setPlaying(false);
      });
  }, [track?.path, playToken, settings.playback, loadDeck, cancelTransition, stopDeck, applyGain]);

  useEffect(() => {
    for (const deck of decks) {
      if (deckRef.current[deck].key) playDeck(deck, playing);
    }
  }, [playing, playDeck]);

  // mpv reports progress and EOF over JSON IPC; HTML audio uses element events.
  useEffect(() => {
    if (!native) return;
    let alive = true;
    const timer = window.setInterval(() => {
      const deck = activeRef.current;
      void core.playerStatus(deck).then((state) => {
        if (!alive || deck !== activeRef.current) return;
        setProgress(state.position || 0, state.duration || 0);
        const ended = state.events.some((event) => event.event === "end-file" && event.reason === "eof");
        if (ended) handleEnded(deck);
        checkTransition(state.position || 0, state.duration || 0);
      }).catch(() => {});
    }, 250);
    return () => { alive = false; window.clearInterval(timer); };
  }, [native, setProgress, handleEnded, checkTransition]);

  return (
    <div className="player-bar glass flex h-[84px] shrink-0 items-center gap-3 rounded-2xl px-3.5">
      {decks.map((deck) => (
        <audio key={deck} ref={(element) => { audioRefs.current[deck] = element; }}
          preload="auto" className="hidden"
          onTimeUpdate={(event) => handleHtmlProgress(deck, event.currentTarget)}
          onLoadedMetadata={(event) => handleHtmlProgress(deck, event.currentTarget)}
          onEnded={() => handleEnded(deck)}
          onError={() => {
            if (deck === activeRef.current && deckRef.current[deck].key && !native) {
              toast.error("This file cannot be decoded by the browser. Try the mpv provider.");
              setPlaying(false);
            }
          }} />
      ))}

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
          {settings.replayGain !== "off" && track && (
            <span className="shrink-0 rounded bg-accent-hi/15 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-accent-hi"
              title={`ReplayGain: ${settings.replayGain}${settings.replayGainPreamp ? `, ${settings.replayGainPreamp > 0 ? "+" : ""}${settings.replayGainPreamp} dB preamp` : ""}`}>
              rg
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
        <button type="button" aria-label={liked === 1 ? "Unlike" : "Like"} title="Like this track"
          aria-pressed={liked === 1}
          onClick={() => { if (liked === 1) feedback({ clear_liked: true }); else feedback({ liked: true }); toast.success("Taste saved"); }}
          className={clsx("grid size-8 cursor-pointer place-items-center rounded-lg transition hover:bg-white/10",
            liked === 1 ? "text-pink-400" : "text-muted")}>
          <Heart className={clsx("size-4", liked === 1 && "fill-current")} />
        </button>
        <button type="button" aria-label={liked === 0 ? "Undislike" : "Dislike"} title="Dislike this track"
          aria-pressed={liked === 0}
          onClick={() => { if (liked === 0) feedback({ clear_liked: true }); else feedback({ liked: false }); toast.success("Taste saved"); }}
          className={clsx("grid size-8 cursor-pointer place-items-center rounded-lg transition hover:bg-white/10",
            liked === 0 ? "text-bad" : "text-muted")}>
          <ThumbsDown className={clsx("size-4", liked === 0 && "fill-current")} />
        </button>
        <button type="button" aria-label="Previous" disabled={currentIndex <= 0}
          onClick={() => useStore.getState().previous()} className="control-icon">
          <SkipBack className="size-4" />
        </button>
        <button type="button" aria-label={playing ? "Pause" : "Play"} onClick={() => useStore.getState().togglePlaying()}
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
