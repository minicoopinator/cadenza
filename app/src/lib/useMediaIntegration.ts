import { useEffect } from "react";
import { useTrackCovers } from "./covers";
import { core } from "./core";
import { useStore } from "./store";

type MediaAction = "toggle" | "play" | "pause" | "next" | "previous" | "stop";

const isTauri = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

function perform(action: MediaAction) {
  const state = useStore.getState();
  switch (action) {
    case "toggle":
      state.togglePlaying();
      break;
    case "play":
      state.setPlaying(true);
      break;
    case "pause":
      state.setPlaying(false);
      break;
    case "stop":
      state.setPlaying(false);
      state.seek(0);
      break;
    case "next": {
      const track = state.queue[state.currentIndex];
      if (track) void core.trackFeedback(track.path, { skipped: true }).catch(() => {});
      state.next();
      break;
    }
    case "previous":
      state.previous();
      break;
  }
}

/** Registers OS media keys in Tauri and the Media Session API in a plain browser. */
export function useMediaIntegration() {
  const track = useStore((state) => state.currentIndex >= 0
    ? state.queue[state.currentIndex] : null);
  const playing = useStore((state) => state.playing);
  const position = useStore((state) => state.position);
  const duration = useStore((state) => state.duration);
  const mediaKeys = useStore((state) => state.settings.mediaKeys);
  const covers = useTrackCovers(track ? [track] : []);
  const cover = track ? covers[track.path] : null;

  useEffect(() => {
    if (!isTauri || !mediaKeys) return;
    let alive = true;
    let unlisten: (() => void) | undefined;
    void core.mediaKeys(true).catch(() => {});
    void import("@tauri-apps/api/event").then(({ listen }) =>
      listen<{ action: MediaAction }>("cadenza-media-key", ({ payload }) => {
        if (alive && payload?.action) perform(payload.action);
      }).then((off) => {
        if (alive) unlisten = off;
        else off();
      })).catch(() => {});
    return () => {
      alive = false;
      unlisten?.();
      void core.mediaKeys(false).catch(() => {});
    };
  }, [mediaKeys]);

  useEffect(() => {
    if (!("mediaSession" in navigator)) return;
    const session = navigator.mediaSession;
    const cleanups: Array<() => void> = [];
    if (!isTauri) {
      const handlers: Array<[MediaSessionAction, MediaSessionActionHandler]> = [
        ["play", () => perform("play")],
        ["pause", () => perform("pause")],
        ["previoustrack", () => perform("previous")],
        ["nexttrack", () => perform("next")],
        ["stop", () => perform("stop")],
        ["seekto", (details) => { if (details.seekTime != null) useStore.getState().seek(details.seekTime); }],
        ["seekbackward", (details) => {
          const state = useStore.getState();
          state.seek(Math.max(0, state.position - (details.seekOffset ?? 10)));
        }],
        ["seekforward", (details) => {
          const state = useStore.getState();
          state.seek(state.position + (details.seekOffset ?? 10));
        }],
      ];
      for (const [action, handler] of handlers) {
        try {
          session.setActionHandler(action, handler);
          cleanups.push(() => {
            try { session.setActionHandler(action, null); } catch { /* unsupported */ }
          });
        } catch { /* unsupported by this browser */ }
      }
    }
    return () => cleanups.forEach((off) => off());
  }, []);

  useEffect(() => {
    if (!("mediaSession" in navigator)) return;
    const session = navigator.mediaSession;
    try {
      session.metadata = new MediaMetadata({
        title: track?.title || "Nothing playing",
        artist: track?.artist || "Cadenza",
        album: track?.album || "",
        artwork: cover ? [{ src: cover, sizes: "512x512", type: "image/jpeg" }] : [],
      });
      session.playbackState = track ? (playing ? "playing" : "paused") : "none";
      if (track && duration > 0 && Number.isFinite(position)) {
        session.setPositionState({
          duration,
          position: Math.max(0, Math.min(position, duration)),
          playbackRate: 1,
        });
      }
    } catch { /* some browsers restrict Media Session metadata */ }
  }, [track?.title, track?.artist, track?.album, cover, playing, position, duration]);
}
