/** Top-level navigation destinations. Tools live inside the library workspace. */
export type PageId = "library" | "batch" | "playlists" | "map" | "hygiene" | "settings" | "about";

/** A standalone profile opened from a card, the table or the Inspector. */
export type ProfileTarget =
  | { kind: "artist"; name: string }
  | { kind: "album"; name: string; artist: string }
  | { kind: "track"; name: string; path: string };

/** Roots are typed so music and spoken-word collections never share editing rules. */
export type LibraryKind = "music" | "audiobook";

export interface Root {
  id: number;
  path: string;
  label: string;
  enabled: number;
  last_scan_ns: number | null;
  parser_version: string;
  kind: LibraryKind;
  tracks: number;
  albums: number;
}

export interface CatalogStats {
  files: number;
  tracks: number;
  missing: number;
  artists: number;
  albums: number;
  roots: number;
  duration_ms: number;
  parser_version: string;
  fts: boolean;
  database: string;
}

export interface ScanReport {
  roots: Array<{
    root_id: number;
    parsed: number;
    reused: number;
    added: number;
    changed: number;
    missing: number;
    unreadable: number;
    seconds: number;
  }>;
  parsed: number;
  reused: number;
  added: number;
  changed: number;
  missing: number;
  unreadable: number;
  seconds: number;
}

export interface Track {
  file_id: number;
  root_id: number;
  path: string;
  relative: string;
  root_path: string;
  size: number;
  mtime_ns: number;
  title: string;
  artist: string;
  album_artist: string;
  album: string;
  genre: string;
  date: string;
  year: number | null;
  track_no: number | null;
  track_total: number | null;
  disc_no: number | null;
  disc_total: number | null;
  duration_ms: number | null;
  bitrate: number | null;
  sample_rate: number | null;
  channels: number | null;
  codec: string;
  rating: number | null;
  favorite: number;
  liked: number | null;
  play_count: number;
  skip_count: number;
  last_played_ns: number | null;
  has_cover: number;
  has_lyrics: number;
  disease_flags: string;
}

/** Everything the bottom player needs; playlists can supply minimal rows. */
export interface PlayableTrack {
  path: string;
  title: string;
  artist: string;
  album: string;
  duration_ms?: number | null;
  liked?: number | null;
  has_cover?: number;
  /** Catalog-relative path and root, used to fetch artwork and lyrics. */
  relative?: string;
  root_path?: string;
}

export interface CatalogPage {
  items: Track[];
  total: number;
  page: number;
  page_size: number;
  has_more: boolean;
}

/** Aggregated artist/album rows used by the grouped library views. */
export interface LibraryGroup {
  name: string;
  artist: string;
  track_count: number;
  album_count: number;
  liked_count: number;
  play_count: number;
  skip_count: number;
  last_played_ns: number | null;
  added_ns: number | null;
  cover_path: string | null;
  cover_relative: string;
  sample_path: string;
  relative: string;
}

export interface LibraryGroupPage {
  items: LibraryGroup[];
  total: number;
  page: number;
  page_size: number;
  has_more: boolean;
  kind: "artists" | "albums";
}

export interface LetterCount {
  letter: string;
  count: number;
}

export interface LibraryFolder {
  path: string;
  name: string;
  root_id: number;
  root_path: string;
  tracks: number;
  direct_tracks: number;
}

export interface LibraryFolders {
  current: (LibraryFolder & { folders: number }) | null;
  folders: LibraryFolder[];
}

export interface LibraryHighlights {
  latest_albums: LibraryGroup[];
  most_played: Track[];
  recently_played: Track[];
}

export interface MetadataSource {
  source: string;
  url: string;
  fetched_ns: number;
  license: string;
  attribution: string;
}

export interface MetadataImage extends MetadataSource {
  data_url: string;
}

export interface AlbumMetadata {
  facts: Record<string, string>;
  sources: MetadataSource[];
  images: MetadataImage[];
  fetched_ns: number;
  cached: boolean;
}

export interface ArtistDiscographyItem {
  title: string;
  year: string;
  type: string;
  mbid: string;
  source_url?: string;
  in_library?: boolean;
  library_artist?: string;
}

export interface ArtistMetadata extends AlbumMetadata {
  discography: ArtistDiscographyItem[];
}

/** An optional, user-enabled metadata provider (Last.fm / Discogs / AcoustID). */
export interface MetadataProvider {
  name: string;
  label: string;
  description: string;
  url: string;
  terms_url: string;
  license: string;
  attribution: string;
  key_env: string;
  key_label: string;
  kind: string;
  enabled: boolean;
  /** Only a {env:NAME} placeholder is ever returned; literal keys are rejected. */
  key: string;
  updated_ns: number;
}

export interface ProviderSearchResult {
  provider: string;
  label: string;
  query: string;
  items: Array<{
    id: string;
    title: string;
    thumbnail?: string;
    facts: Record<string, string>;
  }>;
  sources: MetadataSource[];
  fetched_ns?: number;
  cached: boolean;
}

export interface ProviderPreviewRow {
  path: string;
  current: Record<string, string>;
  planned: Record<string, string[]>;
  error: string | null;
}

export interface ProviderPreview {
  provider: string;
  label: string;
  items: ProviderPreviewRow[];
  changes: Record<string, Record<string, string[]>>;
  sources: MetadataSource[];
  fetched_ns: number;
}

/** One field as advertised by the Python registry. */
export interface FieldDefinition {
  name: string;
  label: string;
  multi: boolean;
  numeric: boolean;
  writable: boolean;
  reason: string;
}

export interface FieldGroup {
  key: string;
  label: string;
  fields: FieldDefinition[];
}

export interface FieldRegistry {
  kind: LibraryKind;
  labels: Record<string, string>;
  order: string[];
  groups: FieldGroup[];
}

/** Album-wide tags plus the fine-grained per-track values. */
export interface AlbumDetail {
  artist: string;
  album: string;
  tracks: Array<{
    file_id: number;
    path: string;
    relative: string;
    root_path: string;
    title: string;
    track_no: number | null;
    disc_no: number | null;
    duration_ms: number | null;
    rating: number | null;
    liked: number | null;
    play_count: number;
    tags: Record<string, string[]>;
  }>;
  /** Fields with an identical value across every track of the album. */
  shared: Record<string, string | string[]>;
}

export interface ProfileNote {
  note: string;
  updated_ns: number;
}

export interface TagCorrection {
  field: string;
  from: string;
  to: string;
  path: string;
  relative: string;
  root_path: string;
}

export interface ArtistProfile {
  kind: "artist";
  name: string;
  canonical_name: string;
  facts: Record<string, string>;
  sources: MetadataSource[];
  images: MetadataImage[];
  bio: string;
  discography: ArtistDiscographyItem[];
  missing_releases: ArtistDiscographyItem[];
  albums: LibraryGroup[];
  top_tracks: Track[];
  related_artists: Array<{ artist: string; shared: number; reason: string }>;
  corrections: TagCorrection[];
  note: ProfileNote;
  cached: boolean;
}

export interface AlbumProfile {
  kind: "album";
  name: string;
  artist: string;
  album_artist: string;
  compilation: boolean;
  facts: Record<string, string>;
  sources: MetadataSource[];
  images: MetadataImage[];
  tracks: AlbumDetail["tracks"];
  shared: AlbumDetail["shared"];
  local_tracks: Track[];
  health: Record<string, number>;
  note: ProfileNote;
  cached: boolean;
}

export interface TrackProfile {
  kind: "track";
  name: string;
  track: Track;
  copies: Track[];
  similar: Track[];
  note: ProfileNote;
}

export interface BrowseDirsResult {
  current: string;
  parent: string | null;
  roots: { name: string; path: string }[];
  dirs: { name: string; path: string }[];
}

export interface TagRow {
  path: string;
  tags: Record<string, string>;
}

export type RawFormat = "id3" | "mp4" | "vorbis" | "ape" | "asf";

export interface RawFrame {
  format: string;
  kind: string;
  key: string;
  values: string[];
}

export interface RawChange extends RawFrame {}

export interface RawFrameRow {
  path: string;
  frames: RawFrame[];
  error?: string | null;
}

export interface RawPreviewRow {
  path: string;
  current: RawFrame[];
  planned: RawChange[];
  error?: string | null;
}

export interface EditResult {
  operation: string;
  changed: string[];
  skipped: Record<string, string>;
  covers_written: string[];
  raw_changed?: string[];
}

export interface RenamePreviewRow {
  path: string;
  current: string;
  planned: string | null;
  error: string | null;
}

export interface RenameApplyResult {
  operation: string;
  moved: Array<{ from: string; to: string }>;
  skipped: Record<string, string>;
}

export interface FilenameParseRow {
  path: string;
  current: Record<string, string>;
  planned: Record<string, string[]>;
  error: string | null;
}

export interface OperationDetail {
  id: string;
  root: string;
  files: number;
  covers: number;
  created: number;
  dirs?: number;
  moves?: number;
}

export interface CoverCurrentInfo {
  image: string | null;
  source: string | null;
  active: { width: number | null; height: number | null; bytes: number } | null;
  embedded: { width: number | null; height: number | null; bytes: number } | null;
  folder: { filename: string; bytes: number; width: number | null; height: number | null } | null;
  has_cover_jpg: boolean;
}

export interface CoverPreview {
  image: string;
  device: string;
  size: number;
  prepared_width: number | null;
  prepared_height: number | null;
  prepared_bytes: number;
}

export type LyricsState = "none" | "embedded" | "lrc" | "both";
export type LyricsMode = "embed" | "lrc" | "both";

export interface LyricsInfo {
  embedded: string;
  sidecar: string;
  has_sidecar: boolean;
  synced: boolean;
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
  already_present: number;
  missing: string[];
  failed: Record<string, string>;
  operation: string | null;
  changed: string[];
  skipped: Record<string, string>;
}

export interface HygieneItem {
  path: string;
  kind: "file" | "dir";
  category: string;
  size: number;
}

export interface HygieneScan {
  items: HygieneItem[];
}

export interface HygieneRule {
  id: string;
  name: string;
  field: string;
  pattern: string;
  flags: string;
  action: "replace" | "delete";
  replacement: string;
  enabled: boolean;
}

export interface HygieneRuleRow {
  path: string;
  field: string;
  index: number;
  value: string;
  planned: string | null;
  delete: boolean;
  rules: string[];
  score: number;
}

export interface HygieneRuleScan {
  items: HygieneRuleRow[];
  total: number;
  limited: boolean;
}

export interface HygienePreviewRow {
  path: string;
  field: string;
  index: number;
  current: string;
  planned: string | null;
  delete: boolean;
  error: string | null;
}

export interface HygienePreviewResult {
  items: HygienePreviewRow[];
  total: number;
}

export interface HygieneApplyResult {
  operation: string;
  changed: string[];
  skipped: Record<string, string>;
}

export interface PristineItem {
  path: string;
  frame: string;
  category: string;
  value: string;
}

export interface PristineScan {
  items: PristineItem[];
}

export interface PristineApplyResult {
  operation: string;
  changed: string[];
  removed: PristineItem[];
  skipped: Record<string, string>;
}

export interface PlayerStatus {
  backend: string;
  slot?: "main" | "next";
  available: boolean;
  running: boolean;
  playing: boolean;
  path: string;
  position: number;
  duration: number;
  volume: number;
  replay_gain?: string;
  audio_device?: string;
  events: Array<{ event: string; reason?: string }>;
}

export interface AudioDevice {
  id: string;
  label: string;
}

export interface PlayerDevices {
  current: string;
  devices: AudioDevice[];
}

export interface ReplayGainInfo {
  gain_db: number;
  linear: number;
}

export interface McpApproval {
  id: string;
  created_ns: number;
  host: string;
  tool: string;
  args_json: string;
  plan_json: string;
  status: string;
}

export interface McpAudit {
  id: number;
  created_ns: number;
  host: string;
  tool: string;
  args_json: string;
  result_summary: string;
}

export interface McpServerConfig {
  id: number;
  name: string;
  config_json: string;
  enabled: number;
}

export interface McpServerOverview {
  id: number;
  name: string;
  enabled: boolean;
  transport: string;
  config: Record<string, unknown>;
  tools: number;
  allowed: number;
}

export interface McpToolItem {
  server_id: number;
  server_name: string;
  name: string;
  description: string;
  schema_json: string;
  allowed: boolean;
}

export interface McpConfigExport {
  servers: Array<{
    id: number; name: string; enabled: boolean; config: Record<string, unknown>;
  }>;
}

export interface BackupSummary {
  path: string;
  size: number;
  format: string;
  version: number;
  created_ns: number;
  tables: Record<string, number>;
  images: number;
  redacted_servers: number;
  redacted_providers: number;
}

export interface BackupInfo extends BackupSummary {
  source_home: string;
  parser_version: string;
}

export interface BackupImportResult {
  tables: Record<string, number>;
  images: number;
  skipped: Record<string, number>;
  root_changes: Record<string, string>;
  created_ns: number;
}

export interface BackupChunk {
  data: string;
  offset: number;
  size: number;
  done: boolean;
}

export interface AgentOperation {
  id: string;
  created_ns: number;
  approval_id: string;
  host: string;
  kind: string;
  target: string;
  before_json: string;
  after_json: string;
  undone: number;
  tool?: string | null;
}

export interface PlaylistSummary {
  relative: string;
  name: string;
  tracks: string[];
  missing: string[];
}

export interface LibraryData {
  tracks: Array<{
    path: string; title: string; artist: string; album: string;
    album_artist: string; genre: string; year: number | null;
    disc: number | null; number: number | null; duration_ms: number | null;
  }>;
  unreadable: string[];
  playlists: PlaylistSummary[];
}

export interface CurateChip { label: string; tone: "good" | "warn" | "bad" | "info" }

export interface CuratedItem {
  path: string; relative: string; title: string; artist: string; album: string;
  year: number | null; duration_ms: number | null;
  score: number; reason: string; chips: CurateChip[];
}

export interface CurateConstraints {
  exclude_live: boolean; exclude_covers: boolean;
  year_min: number | null; year_max: number | null;
  max_per_artist: number; only_library: boolean;
  genre: string; mood: string;
}

export interface CurateResult {
  mode: string; name: string; items: CuratedItem[]; total: number;
  options: { mode: string; length: number; familiarity: number; adventure: number; hotness: number;
             constraints: CurateConstraints; seeds: string[]; pinned: string[]; excluded: string[] };
  warnings: string[]; hotness_source: string;
}

export interface CuratorMode { id: string; label: string }

export interface HotnessPolicy {
  version: number; source: string; label: string; summary: string;
  external_charts_enabled: boolean; network_calls: boolean; scraping_allowed: boolean;
  opt_in_required: boolean; cache_required: boolean; attribution_required: boolean;
  tag_writes_allowed: boolean; rules: string[];
}

export interface PromptParse {
  name: string; constraints: CurateConstraints; length?: number | null;
  notes: string[]; source: string;
}

export interface GraphNode {
  id: string; kind: string; name: string; detail: string; path: string; root_path: string;
  local_track_count: number; mbid: string; wikidata_qid: string; disliked: number;
  degree: number; centrality: number; updated_ns: number; hops?: number;
}

export interface GraphEdge {
  id: number; from_id: string; to_id: string; relation: string; weight: number;
  confidence: number; source: string; source_url: string; evidence: string;
  license: string; attribution: string; fetched_ns: number;
  user_confirmed: number; user_hidden: number;
  from_kind?: string; to_kind?: string; from_disliked?: number; to_disliked?: number;
}

export interface GraphMode { id: string; label: string }
export interface GraphSummary {
  nodes: number; edges: number; hidden: number;
  visible_nodes: number; visible_edges: number;
  sources: Array<{ source: string; count: number }>;
  kinds: Array<{ kind: string; count: number }>;
}
export interface GraphRebuild { nodes: number; edges: number }
export interface GraphNeighbors {
  node: string; mode: string; depth: number; nodes: GraphNode[]; edges: GraphEdge[]; total: number;
}
export interface GraphDegrees {
  node: string; depth: number; mode: string; counts: Record<string, number>; total: number;
}
export interface GraphPath {
  nodes: string[]; labels?: string[]; disliked_nodes?: boolean[]; edges: GraphEdge[];
  hops: number; cost: number; chips: string[]; sources: string[];
}
export interface GraphPaths {
  from: GraphNode; to: GraphNode; mode: string; paths: GraphPath[];
  message?: string; degrees?: { from: number; to: number };
}
export interface GraphExplanation {
  from: string; to: string; hops: number; cost: number; summary: string; sources: string[];
  steps: Array<{
    from_id: string; to_id: string; relation: string; source: string; source_url: string;
    evidence: string; license: string; attribution: string; chip: string;
  }>;
}
export interface GraphTrackItem {
  path: string; relative: string; title: string; artist: string; album: string;
  year: number | null; duration_ms: number | null; score: number; reason: string; chips: string[];
}
export interface GraphPathTracks { items: GraphTrackItem[]; total: number; nodes: string[] }

export const DEFAULT_CURATE_CONSTRAINTS: CurateConstraints = {
  exclude_live: false, exclude_covers: false, year_min: null, year_max: null,
  max_per_artist: 3, only_library: true, genre: "", mood: "",
};

export interface ImageModelResult { models: string[] }
export interface ImageGenerateOptions {
  base_url: string;
  api_key?: string;
  model: string;
  prompt: string;
  size?: string;
}

export interface CoverSource { image_path?: string; image_b64?: string; path?: string; track?: string }
export interface CoverResizeOptions { max_side?: number; square_crop?: boolean; resize_current?: boolean }

export const TAG_FIELDS = [
  "title", "artist", "albumartist", "album", "genre", "date", "discnumber", "tracknumber",
  "narrator", "series", "series_part", "volume", "rating",
] as const;
export type TagField = (typeof TAG_FIELDS)[number];

export const TAG_LABELS: Record<TagField, string> = {
  title: "Title", artist: "Artist", albumartist: "Album artist", album: "Album",
  genre: "Genre", date: "Year", discnumber: "Disc", tracknumber: "Track",
  narrator: "Narrator", series: "Series", series_part: "Series part", volume: "Volume",
  rating: "Rating (0–5)",
};

export const HYGIENE_LABELS: Record<string, string> = {
  system: "OS metadata", temp: "Temporary files", clutter: "Rip logs and clutter",
  orphan_lyrics: "Orphan lyrics", empty_dirs: "Empty folders",
};

export const PRISTINE_LABELS: Record<string, string> = {
  source: "Download source", website: "Website links",
  downloader: "Downloader names", spam: "Promotional text", empty: "Empty frames",
};
