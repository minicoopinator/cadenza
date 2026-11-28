import { create } from "zustand";
import { core } from "./core";
import type { CardInfo, DetectedCard, LibraryData, OperationDetail, TagRow } from "./types";

export type ActivityStatus = "running" | "done" | "error" | "cancelled";
export interface ActivityEntry {
  id: string;
  title: string;
  detail: string;
  card: string;
  status: ActivityStatus;
  started: number;
  finished?: number;
  requestId?: number;
  operation?: string;
  logs: string[];
}

export interface Settings {
  fastBuild: boolean;
  scope: 0 | 1;
  firmwareVersion: string;
  logLimit: number;
  imageBaseUrl: string;
  imageApiKey: string;
  imageModel: string;
  imagePrompt: string;
}

const read = (key: string) => { try { return localStorage.getItem(key); } catch { return null; } };
const write = (key: string, value: string) => { try { localStorage.setItem(key, value); } catch { /* storage unavailable */ } };

const saved = read("card") ?? "";
const savedTheme = read("theme") === "light" ? "light" : "dark";
const savedSettings: Settings = (() => {
  try {
    const raw = read("settings");
    if (!raw) throw new Error("empty");
    const value = JSON.parse(raw) as Partial<Settings>;
    return {
      fastBuild: typeof value.fastBuild === "boolean" ? value.fastBuild : true,
      scope: value.scope === 1 ? 1 : 0,
      firmwareVersion: typeof value.firmwareVersion === "string" ? value.firmwareVersion : "",
      logLimit: Number.isFinite(value.logLimit) ? Math.min(1000, Math.max(20, Number(value.logLimit))) : 200,
      imageBaseUrl: typeof value.imageBaseUrl === "string" ? value.imageBaseUrl : "http://127.0.0.1:1234/v1",
      imageApiKey: typeof value.imageApiKey === "string" ? value.imageApiKey : "",
      imageModel: typeof value.imageModel === "string" ? value.imageModel : "",
      imagePrompt: typeof value.imagePrompt === "string" ? value.imagePrompt :
        "Square playlist cover art, bold graphic design, no text, high contrast, music mood",
    };
  } catch {
    return {
      fastBuild: true, scope: 0, firmwareVersion: "", logLimit: 200,
      imageBaseUrl: "http://127.0.0.1:1234/v1", imageApiKey: "", imageModel: "",
      imagePrompt: "Square playlist cover art, bold graphic design, no text, high contrast, music mood",
    };
  }
})();
const savedActivity: ActivityEntry[] = (() => {
  try {
    const raw = read("activity");
    const value = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(value)) return [];
    return value.slice(0, 20).map((item, index) => {
      const entry = item as ActivityEntry;
      const running = entry.status === "running";
      return {
        ...entry,
        status: running ? "cancelled" : entry.status,
        logs: Array.isArray(entry.logs) ? entry.logs.slice(-savedSettings.logLimit) : [],
        detail: running ? "Interrupted — the app restarted" : String(entry.detail ?? ""),
        finished: running ? Date.now() : entry.finished,
        card: String(entry.card ?? ""),
        title: String(entry.title ?? "Activity"),
        id: String(entry.id ?? `${Date.now()}-${index}`),
        started: Number(entry.started) || Date.now(),
      };
    });
  } catch {
    return [];
  }
})();

if (typeof document !== "undefined") {
  document.documentElement.dataset.theme = savedTheme;
}

interface State {
  connected: boolean;
  vibrant: boolean;
  theme: "dark" | "light";
  card: string;
  info: CardInfo | null;
  infoError: string | null;
  cards: DetectedCard[];
  library: LibraryData | null;
  libraryLoading: boolean;
  tagRows: TagRow[] | null;
  tagsLoading: boolean;
  settings: Settings;
  activity: ActivityEntry[];
  activityOpen: boolean;
  history: OperationDetail[];
  setConnected: (c: boolean) => void;
  setVibrant: (v: boolean) => void;
  setTheme: (t: "dark" | "light") => void;
  setCard: (path: string) => Promise<void>;
  refreshInfo: () => Promise<void>;
  refreshCards: () => Promise<void>;
  loadLibrary: (force?: boolean) => Promise<void>;
  loadTags: (force?: boolean) => Promise<void>;
  invalidate: () => void;
  updateSettings: (patch: Partial<Settings>) => void;
  setActivityOpen: (open: boolean) => void;
  startActivity: (title: string, options?: { detail?: string; requestId?: number; card?: string }) => string;
  activityLog: (id: string, line: string) => void;
  setActivityRequest: (id: string, requestId: number) => void;
  finishActivity: (id: string, status: ActivityStatus, options?: { operation?: string; detail?: string }) => void;
  cancelActivity: (id: string) => Promise<void>;
  refreshHistory: () => Promise<void>;
  undoOperation: (operation?: string) => Promise<number>;
  undoLastForCard: () => Promise<number>;
}

const sameRoot = (a: string, b: string) =>
  a.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase() ===
  b.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();

const persistActivity = (entries: ActivityEntry[]) => {
  write("activity", JSON.stringify(entries.slice(0, 20)));
};

export const useStore = create<State>((set, get) => ({
  connected: false, vibrant: false, theme: savedTheme, card: saved, info: null, infoError: null, cards: [],
  library: null, libraryLoading: false, tagRows: null, tagsLoading: false,
  settings: savedSettings, activity: savedActivity, activityOpen: false, history: [],
  setConnected: (connected) => set({ connected }),
  setVibrant: (vibrant) => set({ vibrant }),
  setTheme: (theme) => {
    write("theme", theme);
    if (typeof document !== "undefined") document.documentElement.dataset.theme = theme;
    set({ theme });
  },
  async setCard(path) {
    write("card", path);
    set({ card: path, library: null, tagRows: null, info: null, infoError: null });
    await get().refreshInfo();
  },
  async refreshInfo() {
    const { card } = get();
    if (!card.trim()) return set({ info: null, infoError: null });
    try { set({ info: await core.inspectCard(card), infoError: null }); }
    catch (e) { set({ info: null, infoError: (e as Error).message }); }
  },
  async refreshCards() {
    try { set({ cards: await core.listCards() }); } catch { set({ cards: [] }); }
  },
  async loadLibrary(force = false) {
    const { card, library, libraryLoading } = get();
    if (!card || libraryLoading || (library && !force)) return;
    set({ libraryLoading: true });
    try { set({ library: await core.library(card) }); }
    finally { set({ libraryLoading: false }); }
  },
  async loadTags(force = false) {
    const { card, tagRows, tagsLoading } = get();
    if (!card || tagsLoading || (tagRows && !force)) return;
    set({ tagsLoading: true });
    try { set({ tagRows: await core.tags(card) }); }
    finally { set({ tagsLoading: false }); }
  },
  invalidate: () => set({ library: null, tagRows: null }),
  updateSettings(patch) {
    const settings = { ...get().settings, ...patch };
    write("settings", JSON.stringify(settings));
    set({ settings });
  },
  setActivityOpen: (activityOpen) => set({ activityOpen }),
  startActivity(title, options = {}) {
    const id = typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    const entry: ActivityEntry = {
      id, title, detail: options.detail ?? "", card: options.card ?? get().card,
      status: "running", started: Date.now(), requestId: options.requestId, logs: [],
    };
    const activity = [entry, ...get().activity].slice(0, 20);
    persistActivity(activity);
    set({ activity });
    return id;
  },
  activityLog(id, line) {
    const limit = get().settings.logLimit;
    const activity = get().activity.map((entry) => entry.id === id
      ? { ...entry, logs: [...entry.logs, line].slice(-limit) } : entry);
    persistActivity(activity);
    set({ activity });
  },
  setActivityRequest(id, requestId) {
    const activity = get().activity.map((entry) => entry.id === id ? { ...entry, requestId } : entry);
    persistActivity(activity);
    set({ activity });
  },
  finishActivity(id, status, options = {}) {
    const activity = get().activity.map((entry) => entry.id === id ? {
      ...entry, status,
      finished: Date.now(),
      requestId: undefined,
      operation: options.operation ?? entry.operation,
      detail: options.detail ?? entry.detail,
    } : entry);
    persistActivity(activity);
    set({ activity });
    void get().refreshHistory();
  },
  async cancelActivity(id) {
    const entry = get().activity.find((item) => item.id === id);
    if (entry?.requestId != null) {
      try { await core.cancel(entry.requestId); }
      catch (e) { get().activityLog(id, `Cancel failed: ${(e as Error).message}`); }
    }
  },
  async refreshHistory() {
    try { set({ history: await core.operationHistory() }); } catch { set({ history: [] }); }
  },
  async undoOperation(operation) {
    const restored = (await core.undo(operation)).restored;
    get().invalidate();
    await get().refreshHistory();
    return restored;
  },
  async undoLastForCard() {
    const { card } = get();
    if (!card) throw new Error("Choose a card first");
    await get().refreshHistory();
    const last = get().history.find((item) => sameRoot(item.root, card));
    if (!last) throw new Error("No edits recorded for this card");
    return get().undoOperation(last.id);
  },
}));
