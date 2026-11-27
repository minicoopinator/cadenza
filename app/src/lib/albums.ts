import type { TagRow } from "./types";

export interface AlbumGroup {
  key: string;
  album: string;
  artist: string;
  tracks: TagRow[];
}

function trackNumber(value: string): number {
  const parsed = parseInt(value, 10);
  return Number.isFinite(parsed) ? parsed : Number.MAX_SAFE_INTEGER;
}

/** Stable album grouping shared by the tags/covers and lyrics views. */
export function groupByAlbum(rows: TagRow[]): AlbumGroup[] {
  const byKey = new Map<string, AlbumGroup>();
  for (const row of rows) {
    const album = row.tags.album?.trim() || "Untitled album";
    const artist = row.tags.albumartist?.trim() || row.tags.artist?.trim() || "Unknown artist";
    const key = `${artist}\u0000${album}`;
    let group = byKey.get(key);
    if (!group) {
      group = { key, album, artist, tracks: [] };
      byKey.set(key, group);
    }
    group.tracks.push(row);
  }
  return [...byKey.values()]
    .map((group) => ({
      ...group,
      tracks: [...group.tracks].sort((a, b) =>
        trackNumber(a.tags.discnumber) - trackNumber(b.tags.discnumber) ||
        trackNumber(a.tags.tracknumber) - trackNumber(b.tags.tracknumber) ||
        a.path.localeCompare(b.path)),
    }))
    .sort((a, b) => a.key.localeCompare(b.key));
}

/** One representative track per album, for a single cover lookup RPC. */
export function albumRepresentatives(groups: AlbumGroup[]): string[] {
  return groups.map((group) => group.tracks[0]?.path).filter((path): path is string => !!path);
}
