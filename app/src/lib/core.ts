// One typed door to the Python core. Inside Tauri it goes through the Rust bridge
// (invoke + events); in a plain browser (dev/testing) through scripts/dev-bridge.mjs.
import type {
  BlockDevice, BrowseDirsResult, BuildReport, BuildPreview, CardInfo, CleanupScan, CoverCurrentInfo, CoverPreview, DetectedCard, EditResult, LibraryData, LrclibResult, LyricsImportReport, LyricsImportTrack, LyricsInfo, LyricsMode, LyricsState, OperationDetail, TagRow,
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
        catch { return; } // a malformed line must not strand pending promises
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

export interface CoverSource { image_path?: string; image_b64?: string; path?: string; track?: string }
export interface CoverResizeOptions { max_side?: number; square_crop?: boolean; resize_current?: boolean }

export interface BuildOptions {
  path: string;
  library: boolean;
  covers: boolean;
  fingerprint: boolean;
  dry_run: boolean;
  use_cache: boolean;
  rebuild_cache?: boolean;
  allow_folder: boolean;
  firmware_version?: string;
  scope?: 0 | 1;
}

export interface PlaylistArtInfo { image: string | null; key: string }
export interface ImageModelResult { models: string[] }
export interface ImageGenerateOptions {
  base_url: string;
  api_key?: string;
  model: string;
  prompt: string;
  size?: string;
}

export const core = {
  onStatus: transport.onStatus,
  ping: () => call<{ version: string }>("ping"),
  listCards: () => call<DetectedCard[]>("list_cards"),
  inspectCard: (path: string) => call<CardInfo>("inspect_card", { path }),
  browseDirs: (path?: string) => call<BrowseDirsResult>("browse_dirs", path ? { path } : {}),
  listBlockDevices: () => call<BlockDevice[]>("list_block_devices"),
  unmountCard: (device: string) => call<{ device: string; unmounted: boolean }>("unmount_card", { device }),
  checkFingerprint: (path: string, scope: 0 | 1 = 0, firmwareVersion?: string) =>
    call<{ matches: boolean; has_stored: boolean }>("check_fingerprint", {
      path, scope, ...(firmwareVersion ? { firmware_version: firmwareVersion } : {}),
    }),
  build: (options: BuildOptions, onProgress: Progress, onRequest?: RequestId) =>
    call<BuildReport>("build", options, onProgress, onRequest),
  buildPreview: (options: Omit<BuildOptions, "dry_run" | "rebuild_cache">) =>
    call<BuildPreview>("build_preview", options),
  cacheClear: () => call<{ removed: number; directory: string }>("cache_clear"),
  cancel: (id: number) => call<{ cancelled: boolean }>("cancel", { id }),
  library: (path: string) => call<LibraryData>("library", { path }),
  savePlaylist: (path: string, name: string, tracks: string[], folder: string, overwrite: boolean) =>
    call<{ file: string; count: number }>("save_playlist", { path, name, tracks, folder, overwrite }),
  playlistArtGet: (path: string, name: string) =>
    call<PlaylistArtInfo>("playlist_art_get", { path, name }),
  playlistArtSet: (path: string, name: string, image_b64: string) =>
    call<{ name: string; key: string; bytes: number }>("playlist_art_set", { path, name, image_b64 }),
  playlistArtClear: (path: string, name: string) =>
    call<{ removed: boolean }>("playlist_art_clear", { path, name }),
  imageModels: (base_url: string, api_key?: string) =>
    call<ImageModelResult>("image_models", { base_url, ...(api_key ? { api_key } : {}) }),
  imageGenerate: (options: ImageGenerateOptions) =>
    call<{ image: string }>("image_generate", options),
  tags: (path: string) => call<TagRow[]>("tags", { path }),
  applyEdits: (
    path: string, changes: Record<string, Record<string, string>>,
    cover: CoverSource | null, embed: boolean, folder: boolean, options: CoverResizeOptions = {},
  ) => call<EditResult>("apply_edits", { path, changes, embed, folder, ...(cover ?? {}), ...options }),
  undo: (operation?: string) => call<{ restored: number }>("undo", operation ? { operation } : {}),
  operationHistory: () => call<OperationDetail[]>("operation_history"),
  lyricsScan: (path: string) => call<Record<string, LyricsState>>("lyrics_scan", { path }),
  lyricsRead: (path: string, track: string) => call<LyricsInfo>("lyrics_read", { path, track }),
  lyricsFetch: (path: string, track: string) => call<LrclibResult>("lyrics_fetch", { path, track }),
  lyricsApply: (path: string, changes: Record<string, string>, mode: LyricsMode) =>
    call<{ operation: string; changed: string[]; skipped: Record<string, string> }>("lyrics_apply", { path, changes, mode }),
  lyricsImportAlbum: (path: string, tracks: LyricsImportTrack[], mode: LyricsMode,
    onProgress?: Progress, onRequest?: RequestId) =>
    call<LyricsImportReport>("lyrics_import_album", { path, tracks, mode }, onProgress, onRequest),
  cleanupScan: (path: string, categories?: string[]) => call<CleanupScan>("cleanup_scan", { path, categories }),
  cleanupRemove: (path: string, paths: string[]) =>
    call<{ operation: string; removed: string[]; skipped: Record<string, string>; freed: number }>("cleanup_remove", { path, paths }),
  coverCurrent: (path: string, track: string) => call<CoverCurrentInfo>("cover_current", { path, track }),
  coversGrid: (path: string, tracks: string[]) => call<Record<string, string | null>>("covers_grid", { path, tracks }),
  coverPreview: (source: CoverSource, options: CoverResizeOptions = {}) =>
    call<CoverPreview>("cover_preview", { ...source, ...options }),
};
