import type { PlayableTrack } from "./types";

/** Convert an absolute library file to a catalog-relative path for cover/lyrics RPCs. */
export function relativeToRoot(path: string, root?: string | null): string | undefined {
  if (!root) return undefined;
  const normalized = root.length > 1 ? root.replace(/[\\/]+$/, "") : root;
  const prefix = normalized.endsWith("/") || normalized.endsWith("\\") ? normalized : `${normalized}/`;
  const windowsPrefix = `${normalized}\\`;
  if (!path.startsWith(prefix) && !path.startsWith(windowsPrefix)) return undefined;
  return path.slice(prefix.length).replace(/\\/g, "/");
}

interface PlayableSource {
  path: string;
  title: string;
  artist: string;
  album: string;
  duration_ms?: number | null;
  liked?: number | null;
  has_cover?: number;
  relative?: string;
  root_path?: string;
}

/** Normalize catalog/playlist rows so every player surface can fetch art and lyrics. */
export function toPlayable(row: PlayableSource, rootPath?: string): PlayableTrack {
  const root = row.root_path ?? rootPath;
  return {
    path: row.path,
    title: row.title,
    artist: row.artist,
    album: row.album,
    duration_ms: row.duration_ms,
    liked: row.liked,
    has_cover: row.has_cover,
    relative: row.relative ?? relativeToRoot(row.path, root),
    root_path: root,
  };
}
