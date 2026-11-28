import { useEffect, useMemo, useState } from "react";
import { core } from "./core";
import { parseLyrics, type LyricLine } from "./lyrics";
import { relativeToRoot } from "./playable";
import { useStore } from "./store";
import type { PlayableTrack } from "./types";

interface LyricsView {
  lines: LyricLine[];
  synced: boolean;
  loading: boolean;
}

/** Read lyrics already in the library; never fetches or writes anything. */
export function useLyrics(track: PlayableTrack | null): LyricsView {
  const roots = useStore((state) => state.roots);
  const [text, setText] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let alive = true;
    setText("");
    if (!track) { setLoading(false); return; }
    const root = track.root_path ?? roots.find((item) => track.path.startsWith(item.path))?.path;
    const relative = track.relative ?? relativeToRoot(track.path, root);
    if (!root || !relative) { setLoading(false); return; }
    setLoading(true);
    void core.lyricsRead(root, relative)
      .then((info) => { if (alive) setText(info.sidecar.trim() ? info.sidecar : info.embedded); })
      .catch(() => { if (alive) setText(""); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [track?.path, roots]);

  return useMemo<LyricsView>(() => {
    if (!text.trim()) return { lines: [], synced: false, loading };
    const parsed = parseLyrics(text);
    if (parsed.synced) return { lines: parsed.lines, synced: true, loading };
    const plain = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
    const total = track?.duration_ms ? track.duration_ms / 1000 : plain.length * 4;
    const step = plain.length ? total / plain.length : 0;
    return {
      lines: plain.map((line, index) => ({ time: index * step, text: line })),
      synced: false,
      loading,
    };
  }, [text, track?.duration_ms, loading]);
}
