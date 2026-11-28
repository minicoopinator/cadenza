export interface CardInfo {
  root: string;
  file_system: string;
  supported: boolean;
  caveat: string;
  has_echo: boolean;
  free_bytes: number;
  total_bytes?: number;
  used_bytes?: number;
  tracks?: number | null;
  albums?: number | null;
  files: Record<string, number | null>;
  read_only?: boolean;
}

export interface DetectedCard {
  path: string;
  file_system: string;
  supported: boolean;
  used_by_player: boolean;
}

export interface BuildPreview {
  ready: boolean;
  blockers: string[];
  warnings: string[];
  changes: { added: string[]; removed: string[]; changed: string[] };
  estimated: Record<string, number>;
  estimated_total: number;
  free_bytes: number;
  tracks: number;
  albums: number;
  chapters: number;
  wrote: string[];
  previous_build: boolean;
}

export interface BuildReport {
  tracks: number;
  albums: number;
  artists: number;
  playlists: number;
  covers: number;
  chapters: number;
  albums_without_art: string[];
  unreadable_tags: string[];
  playlist_problems: Record<string, number>;
  fingerprint_recorded: boolean;
  wrote: Record<string, number>;
  seconds: number;
  cache: { tracks_reused?: number; tracks_read?: number; covers_reused?: number; covers_rendered?: number };
}

export interface Track {
  path: string;
  title: string;
  artist: string;
  album: string;
  album_artist: string;
  genre: string;
  year: number;
  disc: number;
  number: number;
  duration_ms: number;
  narrator?: string;
  series?: string;
  series_part?: number;
  volume?: number;
}

export interface PlaylistFile {
  relative: string;
  name: string;
  tracks: string[];
  missing: string[];
}

export interface LibraryData {
  tracks: Track[];
  unreadable: string[];
  playlists: PlaylistFile[];
}

export const TAG_FIELDS = ["title", "artist", "albumartist", "album", "genre", "date", "discnumber", "tracknumber", "narrator", "series", "series_part", "volume"] as const;
export type TagField = (typeof TAG_FIELDS)[number];
export type Tags = Record<TagField, string>;

export interface TagRow {
  path: string;
  tags: Tags;
}

export interface EditResult {
  operation: string;
  changed: string[];
  skipped: Record<string, string>;
  covers_written: string[];
}

export interface CoverPreview {
  device: string;
  image: string;
  size: number;
  prepared_width?: number | null;
  prepared_height?: number | null;
  prepared_bytes?: number;
}

export interface CoverImageInfo {
  width: number | null;
  height: number | null;
  bytes: number;
}

export interface FolderCoverInfo extends CoverImageInfo {
  filename: string;
  is_cover_jpg: boolean;
}

export interface CoverCurrentInfo {
  image: string | null;
  source: "embedded" | "folder" | null;
  active: CoverImageInfo | null;
  embedded: CoverImageInfo | null;
  folder: FolderCoverInfo | null;
  has_cover_jpg: boolean;
}

export interface LrclibResult {
  found: boolean;
  synced: string;
  plain: string;
  track: string;
  artist: string;
  album: string;
  duration: number | null;
  instrumental: boolean;
}

export interface LyricsImportTrack {
  path: string;
  title?: string;
  artist?: string;
  album?: string;
}

export interface LyricsImportReport {
  found: number;
  applied: number;
  instrumental: number;
  missing: string[];
  failed: Record<string, string>;
  operation: string | null;
  changed: string[];
  skipped: Record<string, string>;
}

export interface DirEntry {
  name: string;
  path: string;
}

export interface BrowseDirsResult {
  current: string;
  parent: string | null;
  roots: DirEntry[];
  dirs: DirEntry[];
}

export interface BlockDevice {
  name: string;
  path: string;
  mountpoint: string | null;
  fstype: string;
  size: number;
  label: string;
  model: string;
  tran: string;
}

export interface OperationDetail {
  id: string;
  root: string;
  files: number;
  covers: number;
  created: number;
  dirs: number;
}

export type LyricsState = "none" | "embedded" | "lrc" | "both";
export type LyricsMode = "embed" | "lrc" | "both";
export interface LyricsInfo { embedded: string; sidecar: string; has_sidecar: boolean; synced: boolean }
export interface CleanupItem { path: string; kind: "file" | "dir"; category: string; size: number }
export interface CleanupScan { categories: Record<string, string>; items: CleanupItem[] }
