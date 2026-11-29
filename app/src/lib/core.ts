// One typed door to the Python core. Inside Tauri it goes through the Rust bridge
// (invoke + events); in a plain browser (dev/testing) through scripts/dev-bridge.mjs.
import type {
  AudioDevice, BrowseDirsResult, CatalogPage, CatalogStats, CoverCurrentInfo, CoverPreview,
  CoverResizeOptions, CoverSource, EditResult, HygieneScan, ImageGenerateOptions,
  ImageModelResult, AlbumMetadata, AlbumDetail, AlbumProfile, ArtistMetadata, ArtistProfile,
  FieldRegistry, ProfileNote, TrackProfile,
  CurateConstraints, CurateResult, CuratorMode, HotnessPolicy, PromptParse,
  GraphDegrees, GraphExplanation, GraphMode, GraphNeighbors, GraphNode, GraphPathTracks,
  GraphPaths, GraphRebuild, GraphSummary,
  LibraryData, LibraryFolders, LibraryKind, MetadataSource,
  MetadataProvider, ProviderPreview, ProviderSearchResult,
  LibraryGroupPage, LibraryHighlights, LetterCount, LrclibResult, LyricsImportReport,
  LyricsImportTrack, LyricsInfo, LyricsMode, LyricsState, McpApproval, McpAudit,
  McpConfigExport, McpServerOverview, McpToolItem, AgentOperation,
  BackupChunk, BackupImportResult, BackupInfo, BackupSummary,
  FilenameParseRow, HygieneApplyResult, HygienePreviewResult, HygieneRule, HygieneRuleRow,
  HygieneRuleScan, OperationDetail, PlayerDevices, PlayerStatus, PristineApplyResult, PristineScan,
  RawChange, RawFrameRow, RawPreviewRow, RenameApplyResult, RenamePreviewRow,
  ReplayGainInfo, Root, ScanReport, TagRow,
} from "./types";

export class CoreError extends Error {
  code: string;
  constructor(message: string, code = "error") {
    super(message);
    this.code = code;
  }
}

type Progress = (line: string) => void;
type RequestId = (id: number) => void;
type EditOptions = CoverResizeOptions & { raw_changes?: Record<string, RawChange[]> };
interface RpcMessage {
  event?: string;
  id?: number;
  line?: string;
  ok?: boolean;
  result?: unknown;
  error?: { message?: string; code?: string };
}
interface Transport {
  call(method: string, params: object, onProgress?: Progress, onRequest?: RequestId): Promise<unknown>;
  onStatus(listener: (connected: boolean) => void): () => void;
}

const isTauri = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

function tauriTransport(): Transport {
  const progress = new Map<number, Progress>();
  const listeners: Array<(c: boolean) => void> = [];
  let ready: Promise<void> | null = null;
  const setup = () =>
    (ready ??= (async () => {
      const { listen } = await import("@tauri-apps/api/event");
      await listen<{ event: string; id?: number; line?: string }>("core-event", ({ payload }) => {
        if (payload.event === "progress" && payload.id != null) progress.get(payload.id)?.(payload.line ?? "");
        if (payload.event === "ready") listeners.forEach((l) => l(true));
        if (payload.event === "exit") listeners.forEach((l) => l(false));
      });
    })());
  return {
    async call(method, params, onProgress, onRequest) {
      await setup();
      const { invoke } = await import("@tauri-apps/api/core");
      const id = await invoke<number>("next_request_id");
      onRequest?.(id);
      if (onProgress) progress.set(id, onProgress);
      try {
        const reply = await invoke<{ ok: boolean; result?: unknown; error?: { message: string; code?: string } }>("rpc", { id, method, params });
        if (!reply.ok) throw new CoreError(reply.error?.message ?? "unknown error", reply.error?.code);
        return reply.result;
      } catch (error) {
        if (error instanceof CoreError) throw error;
        const e = error as { message?: string; code?: string } | string;
        throw typeof e === "string" ? new CoreError(e) : new CoreError(e.message ?? "unknown error", e.code);
      } finally {
        progress.delete(id);
      }
    },
    onStatus(listener) {
      listeners.push(listener);
      void setup().then(async () => {
        const { invoke } = await import("@tauri-apps/api/core");
        listener(await invoke<boolean>("core_running"));
      });
      return () => {
        const index = listeners.indexOf(listener);
        if (index >= 0) listeners.splice(index, 1);
      };
    },
  };
}

function socketTransport(): Transport {
  const url = (import.meta.env.VITE_BRIDGE as string | undefined) ?? "ws://127.0.0.1:8765";
  const pending = new Map<number, { resolve: (v: unknown) => void; reject: (e: Error) => void }>();
  const progress = new Map<number, Progress>();
  const listeners: Array<(c: boolean) => void> = [];
  let nextId = 0;
  let socket: Promise<WebSocket> | null = null;
  const open = () =>
    (socket ??= new Promise<WebSocket>((resolve, reject) => {
      const ws = new WebSocket(url);
      ws.onopen = () => resolve(ws);
      ws.onerror = () => reject(new CoreError("Can't reach the core bridge. Run `npm run bridge`."));
      ws.onclose = () => {
        socket = null;
        listeners.forEach((l) => l(false));
      };
      ws.onmessage = ({ data }) => {
        let message: RpcMessage;
        try { message = JSON.parse(String(data)) as RpcMessage; }
        catch { return; }
        if (message.event === "ready") listeners.forEach((l) => l(true));
        if (message.event === "progress" && message.id !== undefined && message.line !== undefined) {
          progress.get(message.id)?.(message.line);
        }
        if (message.ok === undefined || message.id === undefined) return;
        const waiter = pending.get(message.id);
        pending.delete(message.id);
        if (message.ok) waiter?.resolve(message.result);
        else waiter?.reject(new CoreError(message.error?.message ?? "Core error", message.error?.code));
      };
    }));
  return {
    async call(method, params, onProgress, onRequest) {
      const ws = await open();
      const id = ++nextId;
      onRequest?.(id);
      if (onProgress) progress.set(id, onProgress);
      try {
        return await new Promise((resolve, reject) => {
          pending.set(id, { resolve, reject });
          ws.send(JSON.stringify({ id, method, params }));
        });
      } finally {
        progress.delete(id);
      }
    },
    onStatus(listener) {
      listeners.push(listener);
      open().catch(() => listener(false));
      return () => {
        const index = listeners.indexOf(listener);
        if (index >= 0) listeners.splice(index, 1);
      };
    },
  };
}

const transport = isTauri ? tauriTransport() : socketTransport();

const call = <T,>(method: string, params: object = {}, onProgress?: Progress, onRequest?: RequestId) =>
  transport.call(method, params, onProgress, onRequest) as Promise<T>;

export const core = {
  onStatus: transport.onStatus,
  ping: () => call<{ version: string; protocol: number; database: string }>("ping"),
  browseDirs: (path?: string) => call<BrowseDirsResult>("browse_dirs", path ? { path } : {}),
  cancel: (id: number) => call<{ cancelled: boolean }>("cancel", { id }),

  rootAdd: (path: string, label?: string, kind?: LibraryKind) =>
    call<Root>("catalog_root_add", { path, label, ...(kind ? { kind } : {}) }),
  rootList: () => call<{ roots: Root[] }>("catalog_root_list"),
  rootRemove: (root_id: number) => call<{ removed: number }>("catalog_root_remove", { root_id }),
  rootSetEnabled: (root_id: number, enabled: boolean) =>
    call<Root>("catalog_root_set_enabled", { root_id, enabled }),
  rootSetKind: (root_id: number, kind: LibraryKind) =>
    call<Root>("catalog_root_set_kind", { root_id, kind }),
  scan: (params: { root_id?: number } = {}, onProgress?: Progress, onRequest?: RequestId) =>
    call<ScanReport>("catalog_scan", params, onProgress, onRequest),
  query: (params: Record<string, unknown>) => call<CatalogPage>("catalog_query", params),
  libraryGroups: (kind: "artists" | "albums", params: Record<string, unknown>) =>
    call<LibraryGroupPage>("library_groups", { kind, ...params }),
  libraryLetters: (kind: "artists" | "albums", params: Record<string, unknown>) =>
    call<{ items: LetterCount[] }>("library_letters", { kind, ...params }),
  libraryFolders: (params: Record<string, unknown>) =>
    call<LibraryFolders>("library_folders", params),
  libraryHighlights: (limit = 12) => call<LibraryHighlights>("library_highlights", { limit }),
  fieldRegistry: (libraryKind: LibraryKind) => call<FieldRegistry>("field_registry", { library_kind: libraryKind }),
  albumDetail: (artist: string, album: string, params: Record<string, unknown> = {}) =>
    call<AlbumDetail>("album_detail", { artist, album, ...params }),
  metadataSources: () => call<{ items: MetadataSource[] }>("metadata_sources", {}),
  metadataAlbum: (artist: string, album: string, options: { barcode?: string; refresh?: boolean; onProgress?: Progress } = {}) =>
    call<AlbumMetadata>("metadata_album", { artist, album, ...(options.barcode ? { barcode: options.barcode } : {}),
      refresh: options.refresh ?? false }, options.onProgress),
  metadataArtist: (artist: string, options: { refresh?: boolean; onProgress?: Progress } = {}) =>
    call<ArtistMetadata>("metadata_artist", { artist, refresh: options.refresh ?? false }, options.onProgress),
  metadataProviders: () => call<{ items: MetadataProvider[] }>("metadata_providers_list", {}),
  metadataProviderSave: (name: string, enabled: boolean, config: { key?: string }) =>
    call<MetadataProvider>("metadata_provider_save", { name, enabled, config }),
  metadataProviderSearch: (name: string, query: string, onProgress?: Progress) =>
    call<ProviderSearchResult>("metadata_search_provider", { name, query }, onProgress),
  metadataProviderCached: (name: string, query: string) =>
    call<ProviderSearchResult | null>("metadata_provider_cached", { name, query }),
  metadataProviderPreview: (name: string, query: string, itemId: string,
    path: string, tracks: string[]) =>
    call<ProviderPreview>("metadata_provider_preview",
      { name, query, item_id: itemId, path, tracks }),
  artistProfile: (artist: string, libraryKind?: LibraryKind) =>
    call<ArtistProfile>("artist_profile", { artist, ...(libraryKind ? { library_kind: libraryKind } : {}) }),
  albumProfile: (artist: string, album: string, libraryKind?: LibraryKind) =>
    call<AlbumProfile>("album_profile", { artist, album,
      ...(libraryKind ? { library_kind: libraryKind } : {}) }),
  trackProfile: (path: string, libraryKind?: LibraryKind) =>
    call<TrackProfile>("track_profile", { path,
      ...(libraryKind ? { library_kind: libraryKind } : {}) }),
  setProfileNote: (kind: string, key: string, note: string) =>
    call<ProfileNote>("profile_note_set", { kind, key, note }),
  stats: (libraryKind?: LibraryKind) =>
    call<CatalogStats>("catalog_stats", libraryKind ? { library_kind: libraryKind } : {}),
  trackFeedback: (path: string, signals: { played?: boolean; skipped?: boolean; liked?: boolean | null; favorite?: boolean; clear_liked?: boolean }) =>
    call<Record<string, unknown>>("track_feedback", { path, ...signals }),

  playerStatus: (slot: "main" | "next" = "main") => call<PlayerStatus>("player_status", { slot }),
  playerConfigure: (settings: {
    replay_gain: string; replay_gain_preamp: number; replay_gain_fallback: number;
    replay_gain_clip: boolean; gapless: boolean; output_device: string;
  }) => call<PlayerStatus>("player_configure", settings),
  playerPlay: (path: string, start = 0, slot: "main" | "next" = "main", preload = false) =>
    call<PlayerStatus>("player_play", { path, start, slot, preload }),
  playerPause: (paused: boolean, slot: "main" | "next" = "main") =>
    call<PlayerStatus>("player_pause", { paused, slot }),
  playerSeek: (seconds: number, absolute = true, slot: "main" | "next" = "main") =>
    call<PlayerStatus>("player_seek", { seconds, absolute, slot }),
  playerVolume: (level: number, slot: "main" | "next" = "main") =>
    call<PlayerStatus>("player_volume", { level, slot }),
  playerStop: (slot: "main" | "next" = "main", all = false) =>
    call<PlayerStatus>("player_stop", { slot, all }),
  playerDevices: () => call<PlayerDevices>("player_devices", {}),
  playerReplayGain: (path: string, mode: string, preamp = 0, fallback = 0, clip = false) =>
    call<ReplayGainInfo>("player_replaygain", { path, mode, preamp, fallback, clip }),
  playerOpenExternal: (path: string) => call<{ opened: string }>("player_open_external", { path }),

  /** Global media keys are a desktop feature; browser dev uses the Media Session API. */
  mediaKeys: async (enabled: boolean) => {
    if (!isTauri) return false;
    const { invoke } = await import("@tauri-apps/api/core");
    await invoke("media_keys", { enabled });
    return true;
  },
  browserAudioDevices: async (): Promise<AudioDevice[]> => {
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.enumerateDevices) return [];
    const found = await navigator.mediaDevices.enumerateDevices();
    return found.filter((device) => device.kind === "audiooutput").map((device, index) => ({
      id: device.deviceId || `default-${index}`,
      label: device.label || `Output ${index + 1}`,
    }));
  },

  library: (path: string) => call<LibraryData>("library", { path }),
  savePlaylist: (path: string, name: string, tracks: string[], folder: string, overwrite: boolean) =>
    call<{ file: string; count: number }>("save_playlist", { path, name, tracks, folder, overwrite }),

  curatorModes: () => call<{ items: CuratorMode[] }>("curator_modes"),
  curatorHotnessPolicy: () => call<HotnessPolicy>("curator_hotness_policy"),
  curatorParsePrompt: (prompt: string) => call<PromptParse>("curator_parse_prompt", { prompt }),
  curatePlaylist: (
    params: { mode: string; seed_paths: string[]; length: number; familiarity: number; adventure: number;
              hotness: number; constraints: CurateConstraints; pinned: string[]; excluded: string[]; name: string },
    onProgress?: Progress, onRequest?: RequestId,
  ) => call<CurateResult>("curate_playlist", params, onProgress, onRequest),

  graphModes: () => call<{ modes: GraphMode[] }>("graph_modes"),
  graphSummary: () => call<GraphSummary>("graph_summary"),
  graphSearch: (params: { q: string; kind?: string; limit?: number }) =>
    call<{ items: GraphNode[] }>("graph_search", params),
  graphRebuild: (params: { external?: boolean } = {}, onProgress?: Progress, onRequest?: RequestId) =>
    call<GraphRebuild>("graph_rebuild", params, onProgress, onRequest),
  graphExternalRefresh: (params: { node?: string; name?: string },
    onProgress?: Progress, onRequest?: RequestId) =>
    call<{ name: string; cached_facts: Record<string, number>; graph: GraphRebuild }>(
      "graph_external_refresh", params, onProgress, onRequest),
  graphNeighbors: (params: { node: string; depth?: number; mode?: string; limit?: number }) =>
    call<GraphNeighbors>("graph_neighbors", params),
  graphDegrees: (params: { node: string; depth?: number; mode?: string }) =>
    call<GraphDegrees>("graph_degrees", params),
  graphPath: (params: { from_node: string; to_node: string; mode?: string;
    max_depth?: number; limit?: number }) => call<GraphPaths>("graph_path", params),
  graphPathTracks: (params: { nodes: string[]; limit?: number }) =>
    call<GraphPathTracks>("graph_path_tracks", params),
  graphExplain: (params: { nodes?: string[]; from_node?: string; to_node?: string }) =>
    call<GraphExplanation>("graph_explain", params),
  graphUpdateEdge: (params: { action: "hide" | "unhide" | "link"; edge_id?: number;
    from_node?: string; to_node?: string; relation?: string; evidence?: string }) =>
    call<Record<string, unknown>>("graph_update_edge", params),

  tags: (path: string) => call<TagRow[]>("tags", { path }),
  tagsRead: (path: string, tracks: string[]) => call<TagRow[]>("tags_read", { path, tracks }),
  rawFramesRead: (path: string, tracks: string[]) =>
    call<RawFrameRow[]>("raw_frames_read", { path, tracks }),
  rawFramesPreview: (path: string, changes: Record<string, RawChange[]>) =>
    call<{ items: RawPreviewRow[]; total: number }>("raw_frames_preview", { path, raw_changes: changes }),
  editsPreview: (path: string, changes: Record<string, Record<string, string | string[]>>) =>
    call<{ items: Array<{ path: string; current: Record<string, string>; planned: Record<string, string[]>; error: string | null }>; total: number }>(
      "edits_preview", { path, changes }),
  renamePreview: (path: string, tracks: string[], template: string) =>
    call<{ items: RenamePreviewRow[]; total: number }>("rename_preview", { path, tracks, template }),
  renameApply: (path: string, moves: Record<string, string>) =>
    call<RenameApplyResult>("rename_apply", { path, moves }),
  filenameParse: (path: string, tracks: string[], pattern: string) =>
    call<{ items: FilenameParseRow[]; total: number }>("filename_parse", { path, tracks, pattern }),
  applyEdits: (
    path: string, changes: Record<string, Record<string, string | string[]>>,
    cover: CoverSource | null, embed: boolean, folder: boolean, options: EditOptions = {},
  ) => call<EditResult>("apply_edits", { path, changes, embed, folder, ...(cover ?? {}), ...options }),
  bulkResizeCovers: (path: string, tracks: string[], max_side = 128) =>
    call<EditResult>("bulk_resize_covers", { path, tracks, max_side }),
  undo: (operation?: string) => call<{ restored: number }>("undo", operation ? { operation } : {}),
  operationHistory: () => call<OperationDetail[]>("operation_history"),

  backupExport: (path?: string, includeImages = true, onProgress?: Progress) =>
    call<BackupSummary>("backup_export", { path, include_images: includeImages }, onProgress),
  backupInfo: (path: string) => call<BackupInfo>("backup_info", { path }),
  backupImport: (path: string, rootMap: Record<string, string> = {}, onProgress?: Progress) =>
    call<BackupImportResult>("backup_import", { path, root_map: rootMap }, onProgress),
  backupDownload: (path: string, offset = 0, length?: number) =>
    call<BackupChunk>("backup_download", { path, offset, ...(length ? { length } : {}) }),

  lyricsScan: (path: string) => call<Record<string, LyricsState>>("lyrics_scan", { path }),
  lyricsRead: (path: string, track: string) => call<LyricsInfo>("lyrics_read", { path, track }),
  lyricsFetch: (path: string, track: string) => call<LrclibResult>("lyrics_fetch", { path, track }),
  lyricsApply: (path: string, changes: Record<string, string>, mode: LyricsMode) =>
    call<{ operation: string; changed: string[]; skipped: Record<string, string> }>("lyrics_apply", { path, changes, mode }),
  lyricsImportAlbum: (path: string, tracks: LyricsImportTrack[], mode: LyricsMode,
    options: { onlyMissing?: boolean; onProgress?: Progress; onRequest?: RequestId } = {}) =>
    call<LyricsImportReport>("lyrics_import_album",
      { path, tracks, mode, only_missing: options.onlyMissing ?? false },
      options.onProgress, options.onRequest),

  hygieneScan: (path: string, categories?: string[]) =>
    call<HygieneScan>("hygiene_scan", { path, categories }),
  hygieneRemove: (path: string, paths: string[], onProgress?: Progress, onRequest?: RequestId) =>
    call<{ operation: string; removed: string[]; skipped: Record<string, string>; freed: number }>(
      "hygiene_remove", { path, paths }, onProgress, onRequest),
  hygieneRulesList: () => call<{ items: HygieneRule[] }>("hygiene_rules_list", {}),
  hygieneRuleSave: (rule: HygieneRule) => call<HygieneRule>("hygiene_rule_save", { rule }),
  hygieneRuleDelete: (id: string) => call<{ deleted: boolean }>("hygiene_rule_delete", { id }),
  hygieneRulesScan: (path: string, options: { minScore?: number; fields?: string[]; rules?: HygieneRule[] } = {}) =>
    call<HygieneRuleScan>("hygiene_rules_scan", {
      path, min_score: options.minScore, fields: options.fields, rules: options.rules,
    }),
  hygienePreview: (path: string, items: HygieneRuleRow[]) =>
    call<HygienePreviewResult>("hygiene_preview", { path, items }),
  hygieneApply: (path: string, items: HygieneRuleRow[], onProgress?: Progress, onRequest?: RequestId) =>
    call<HygieneApplyResult>("hygiene_apply", { path, items }, onProgress, onRequest),
  pristineScan: (path: string, categories?: string[]) =>
    call<PristineScan>("pristine_scan", { path, categories }),
  pristineApply: (
    path: string, items: Array<{ path: string; frame: string }>, categories?: string[],
    onProgress?: Progress, onRequest?: RequestId,
  ) => call<PristineApplyResult>("pristine_apply", { path, items, categories }, onProgress, onRequest),

  mcpAuditList: (limit = 100) => call<{ items: McpAudit[] }>("mcp_audit_list", { limit }),
  mcpApprovalsList: (pendingOnly = true) =>
    call<{ items: McpApproval[] }>("mcp_approvals_list", { pending_only: pendingOnly }),
  mcpApprovalDecide: (id: string, approved: boolean) =>
    call<{ status: string; result?: unknown }>("mcp_approval_decide", { id, approved }),
  mcpServersList: () => call<{ items: McpServerOverview[] }>("mcp_servers_list", {}),
  mcpServerAdd: (name: string, config: unknown) =>
    call<{ item: McpServerOverview }>("mcp_server_add", { name, config }),
  mcpServerUpdate: (id: number, patch: { name?: string; config?: unknown; enabled?: boolean }) =>
    call<{ item: McpServerOverview }>("mcp_server_update", { id, ...patch }),
  mcpServerRemove: (id: number) => call<{ removed: boolean }>("mcp_server_remove", { id }),
  mcpConfigExport: () => call<McpConfigExport>("mcp_config_export", {}),
  mcpToolsList: (serverId?: number) =>
    call<{ items: McpToolItem[] }>("mcp_tools_list", serverId ? { server_id: serverId } : {}),
  mcpServerToolsRefresh: (id: number, onProgress?: Progress) =>
    call<{ items: Array<{ name: string; description: string; allowed: boolean }> }>(
      "mcp_server_tools_refresh", { id }, onProgress),
  mcpServerToolCall: (id: number, tool: string, args: Record<string, unknown>) =>
    call<{ is_error: boolean; content: unknown[]; structured?: unknown }>(
      "mcp_server_tool_call", { id, tool, arguments: args }),

  agentAliasPropose: (alias: string, canonical: string, rootId?: number) =>
    call<{ approval_id: string; status: string; proposal?: Record<string, unknown> }>(
      "agent_alias_propose", { alias, canonical, root_id: rootId }),
  agentPlaylistPropose: (rootId: number, prompt: string, seeds: string[],
                         mode?: string, length?: number) =>
    call<{ approval_id: string; status: string; proposal?: Record<string, unknown> }>(
      "agent_playlist_propose", { root_id: rootId, prompt, seeds, mode, length }),
  agentProfileRefresh: (entityType: string, name: string, artist?: string) =>
    call<{ approval_id: string; status: string }>(
      "agent_profile_refresh", { entity_type: entityType, name, artist }),
  agentProfileSummary: (kind: string, name: string, artist?: string) =>
    call<{ summary: Record<string, unknown> }>(
      "agent_profile_summary", { kind, name, artist }),
  agentOperationsList: (limit = 100) =>
    call<{ items: AgentOperation[] }>("agent_operations_list", { limit }),
  agentUndo: (operation: string, onProgress?: Progress) =>
    call<{ restored: number; kind: string; operation: string }>(
      "agent_undo", { operation }, onProgress),

  coverCurrent: (path: string, track: string) => call<CoverCurrentInfo>("cover_current", { path, track }),
  coversGrid: (path: string, tracks: string[]) => call<Record<string, string | null>>("covers_grid", { path, tracks }),
  coverPreview: (source: CoverSource, options: CoverResizeOptions = {}) =>
    call<CoverPreview>("cover_preview", { ...source, ...options }),

  imageModels: (base_url: string, api_key?: string) =>
    call<ImageModelResult>("image_models", { base_url, ...(api_key ? { api_key } : {}) }),
  imageGenerate: (options: ImageGenerateOptions) => call<{ image: string }>("image_generate", options),
};
