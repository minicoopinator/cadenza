import { create } from "zustand";
import { core } from "./core";
import type { CatalogStats, OperationDetail, PlayableTrack, Root } from "./types";

export type ActivityStatus = "running" | "done" | "error" | "cancelled";

export interface ActivityEntry {
  id: string;
  title: string;
  detail: string;
  root: string;
  status: ActivityStatus;
  started: number;
  finished?: number;
  requestId?: number;
  operation?: string;
  logs: string[];
}

export interface Settings {
  imageBaseUrl: string;
  imageApiKey: string;
  imageModel: string;
  imagePrompt: string;
  playback: "html" | "native";
}

const read = (key: string) => { try { return localStorage.getItem(key); } catch { return null; } };
const write = (key: string, value: string) => { try { localStorage.setItem(key, value); } catch { /* unavailable */ } };

const savedTheme = read("theme") === "light" ? "light" : "dark";
const savedSettings: Settings = (() => {
  try {
    const parsed = JSON.parse(read("settings") ?? "{}") as Partial<Settings>;
    return {
      imageBaseUrl: parsed.imageBaseUrl ?? "",
      imageApiKey: parsed.imageApiKey ?? "",
      imageModel: parsed.imageModel ?? "",
      imagePrompt: parsed.imagePrompt ?? "",
      playback: parsed.playback === "native" ? "native" : "html",
    };
  } catch {
    return { imageBaseUrl: "", imageApiKey: "", imageModel: "", imagePrompt: "", playback: "html" };
  }
})();

interface Store {
  connected: boolean;
  setConnected: (value: boolean) => void;
  theme: "dark" | "light";
  setTheme: (value: "dark" | "light") => void;
  vibrant: boolean;
  setVibrant: (value: boolean) => void;
  settings: Settings;
  setSettings: (settings: Settings) => void;

  roots: Root[];
  stats: CatalogStats | null;
  setRoots: (roots: Root[]) => void;
  setStats: (stats: Store["stats"]) => void;
  refreshRoots: () => Promise<void>;
  refreshStats: () => Promise<void>;

  activity: ActivityEntry[];
  activityOpen: boolean;
  setActivityOpen: (open: boolean) => void;
  startActivity: (entry: Omit<ActivityEntry, "id" | "started" | "logs" | "status">) => string;
  appendLog: (id: string, line: string) => void;
  finishActivity: (id: string, status: ActivityStatus, operation?: string) => void;
  cancelActivity: (id: string) => Promise<void>;
  history: OperationDetail[];
  refreshHistory: () => Promise<void>;
  undoOperation: (id: string) => Promise<number>;

  queue: PlayableTrack[];
  currentIndex: number;
  playing: boolean;
  setQueue: (tracks: PlayableTrack[], index?: number) => void;
  setCurrentIndex: (index: number) => void;
  setPlaying: (playing: boolean) => void;
  next: () => void;
  previous: () => void;
}

let activityCounter = 0;

export const useStore = create<Store>((set, get) => ({
  connected: false,
  setConnected: (connected) => set({ connected }),
  theme: savedTheme,
  setTheme: (theme) => { write("theme", theme); set({ theme }); },
  vibrant: true,
  setVibrant: (vibrant) => set({ vibrant }),
  settings: savedSettings,
  setSettings: (settings) => { write("settings", JSON.stringify(settings)); set({ settings }); },

  roots: [],
  stats: null,
  setRoots: (roots) => set({ roots }),
  setStats: (stats) => set({ stats }),
  refreshRoots: async () => {
    try {
      const result = await core.rootList();
      set({ roots: result.roots });
    } catch { /* offline */ }
  },
  refreshStats: async () => {
    try { set({ stats: await core.stats() }); } catch { /* offline */ }
  },

  activity: [],
  activityOpen: false,
  setActivityOpen: (activityOpen) => set({ activityOpen }),
  startActivity: (entry) => {
    const id = `${Date.now()}-${++activityCounter}`;
    const item: ActivityEntry = { ...entry, id, started: Date.now(), logs: [], status: "running" };
    set((state) => ({ activity: [item, ...state.activity].slice(0, 12) }));
    return id;
  },
  appendLog: (id, line) => set((state) => ({
    activity: state.activity.map((item) => item.id === id
      ? { ...item, logs: [...item.logs, line].slice(-80) } : item),
  })),
  finishActivity: (id, status, operation) => set((state) => ({
    activity: state.activity.map((item) => item.id === id
      ? { ...item, status, finished: Date.now(), operation: operation ?? item.operation } : item),
  })),
  cancelActivity: async (id) => {
    const entry = get().activity.find((item) => item.id === id);
    if (entry?.requestId !== undefined) {
      try { await core.cancel(entry.requestId); } catch { /* already finished */ }
    }
  },
  history: [],
  refreshHistory: async () => {
    try { set({ history: await core.operationHistory() }); } catch { /* offline */ }
  },
  undoOperation: async (id) => {
    const result = await core.undo(id);
    await Promise.all([get().refreshRoots(), get().refreshStats(), get().refreshHistory()]);
    return result.restored;
  },

  queue: [],
  currentIndex: -1,
  playing: false,
  setQueue: (queue, index = 0) => set({ queue, currentIndex: queue.length ? index : -1, playing: queue.length > 0 }),
  setCurrentIndex: (currentIndex) => set({ currentIndex }),
  setPlaying: (playing) => set({ playing }),
  next: () => {
    const { queue, currentIndex } = get();
    if (!queue.length) return;
    const index = currentIndex + 1;
    set(index < queue.length
      ? { currentIndex: index, playing: true }
      : { currentIndex: -1, playing: false });
  },
  previous: () => {
    const { currentIndex } = get();
    if (currentIndex > 0) set({ currentIndex: currentIndex - 1, playing: true });
  },
}));
