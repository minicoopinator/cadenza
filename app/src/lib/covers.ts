import { useEffect, useState } from "react";
import { core } from "./core";
import { relativeToRoot } from "./playable";
import { useStore } from "./store";
import type { PlayableTrack } from "./types";

const cache = new Map<string, string | null>();

/** Batch album art for queue entries. Cached by absolute path for the session. */
export function useTrackCovers(tracks: PlayableTrack[]) {
  const roots = useStore((state) => state.roots);
  const [covers, setCovers] = useState<Record<string, string | null>>({});
  const key = tracks.map((track) => track.path).join("|");

  useEffect(() => {
    let alive = true;
    const run = async () => {
      const next: Record<string, string | null> = {};
      for (const root of roots) {
        const members = tracks.filter((track) => relativeToRoot(track.path, root.path)).slice(0, 300);
        if (!members.length) continue;
        const relatives = members.map((track) => relativeToRoot(track.path, root.path) ?? "");
        const missing = relatives.filter((relative) => !cache.has(`${root.path}/${relative}`));
        if (missing.length) {
          try {
            const found = await core.coversGrid(root.path, missing);
            for (const [relative, image] of Object.entries(found)) cache.set(`${root.path}/${relative}`, image);
          } catch { /* core offline; keep placeholders */ }
        }
        members.forEach((track, index) => {
          const relative = relatives[index];
          next[track.path] = cache.get(`${root.path}/${relative}`) ?? null;
        });
      }
      if (alive) setCovers(next);
    };
    void run();
    return () => { alive = false; };
  }, [key, roots]);

  return covers;
}
