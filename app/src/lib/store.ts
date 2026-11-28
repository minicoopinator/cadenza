import { create } from "zustand";
import { core } from "./core";
import type { CatalogStats, OperationDetail, PlayableTrack, Root } from "./types";

export type ActivityStatus = "running" | "done" | "error" | "cancelled";
export type RepeatMode = "off" | "all" | "one";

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
const savedVolume = (() => {
  const value = Number(read("volume") ?? 0.8);
  return Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0.8;
})();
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
  cancelActivity: (id: number | string) => Promise<void>;
  history: OperationDetail[];
  refreshHistory: () => Promise<void>;
  undoOperation: (id: string) => Promise<number>;

  queue: PlayableTrack[];
  currentIndex: number;
  /** Incremented whenever the same path must be loaded again (replay / row click). */
  playToken: number;
  playing: boolean;
  position: number;
  duration: number;
  volume: number;
  nativeAvailable: boolean;
  fullscreen: boolean;
  queueOpen: boolean;
  shuffle: boolean;
  repeat: RepeatMode;
  setQueue: (tracks: PlayableTrack[], index?: number) => void;
  addQueue: (tracks: PlayableTrack[]) => void;
  playAt: (index: number) => void;
  removeAt: (index: number) => void;
  moveTrack: (index: number, delta: number) => void;
  clearQueue: () => void;
  toggleShuffle: () => void;
  cycleRepeat: () => void;
  setCurrentIndex: (index: number) => void;
  setPlaying: (playing: boolean) => void;
  setProgress: (position: number, duration: number) => void;
  setVolume: (level: number) => void;
  seek: (seconds: number) => void;
  setNativeAvailable: (available: boolean) => void;
  setFullscreen: (open: boolean) => void;
  setQueueOpen: (open: boolean) => void;
  next: () => void;
  previous: () => void;
}

let activityCounter = 0;
let audioElement: HTMLAudioElement | null = null;

/** PlayerBar registers its hidden <audio> element so the settings store can drive it. */
export function registerAudioElement(element: HTMLAudioElement | null) {
  audioElement = element;
  if (element) element.volume = useStore.getState().volume;
}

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
  playToken: 0,
  playing: false,
  position: 0,
  duration: 0,
  volume: savedVolume,
  nativeAvailable: false,
  fullscreen: false,
  queueOpen: false,
  shuffle: false,
  repeat: "off",
  setQueue: (queue, index = 0) => set((state) => ({
    queue, currentIndex: queue.length ? index : -1, playing: queue.length > 0,
    position: 0, duration: 0, playToken: state.playToken + 1,
  })),
  addQueue: (tracks) => set((state) => ({ queue: [...state.queue, ...tracks] })),
  playAt: (index) => set((state) => ({
    currentIndex: Math.max(0, Math.min(state.queue.length - 1, index)),
    playing: true, position: 0, duration: 0, playToken: state.playToken + 1,
  })),
  removeAt: (index) => set((state) => {
    const queue = state.queue.filter((_, i) => i !== index);
    const wasCurrent = index === state.currentIndex;
    let currentIndex = state.currentIndex;
    if (index < currentIndex) currentIndex -= 1;
    else if (wasCurrent) currentIndex = Math.min(currentIndex, queue.length - 1);
    return { queue, currentIndex, playing: queue.length ? state.playing : false,
      playToken: wasCurrent ? state.playToken + 1 : state.playToken };
  }),
  moveTrack: (index, delta) => set((state) => {
    const target = index + delta;
    if (target < 0 || target >= state.queue.length) return state;
    const queue = [...state.queue];
    [queue[index], queue[target]] = [queue[target], queue[index]];
    let currentIndex = state.currentIndex;
    if (currentIndex === index) currentIndex = target;
    else if (currentIndex === target) currentIndex = index;
    return { queue, currentIndex };
  }),
  clearQueue: () => set((state) => ({ queue: [], currentIndex: -1, playing: false,
    position: 0, duration: 0, playToken: state.playToken + 1 })),
  toggleShuffle: () => set((state) => {
    const shuffle = !state.shuffle;
    if (!shuffle || state.currentIndex < 0) return { shuffle };
    const queue = [...state.queue];
    const head = queue.slice(0, state.currentIndex + 1);
    const rest = queue.slice(state.currentIndex + 1);
    for (let i = rest.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [rest[i], rest[j]] = [rest[j], rest[i]];
    }
    return { shuffle, queue: [...head, ...rest] };
  }),
  cycleRepeat: () => set((state) => ({
    repeat: state.repeat === "off" ? "all" : state.repeat === "all" ? "one" : "off",
  })),
  setCurrentIndex: (currentIndex) => set((state) => ({
    currentIndex, playing: currentIndex >= 0, playToken: state.playToken + 1,
  })),
  setPlaying: (playing) => set({ playing }),
  setProgress: (position, duration) => set({ position, duration }),
  setVolume: (level) => {
    const volume = Math.max(0, Math.min(1, level));
    write("volume", String(volume));
    set({ volume });
    if (get().settings.playback === "native") void core.playerVolume(volume).catch(() => {});
    else if (audioElement) audioElement.volume = volume;
  },
  seek: (seconds) => {
    const target = Math.max(0, seconds);
    set({ position: target });
    if (get().settings.playback === "native") void core.playerSeek(target).catch(() => {});
    else if (audioElement) audioElement.currentTime = target;
  },
  setNativeAvailable: (nativeAvailable) => set({ nativeAvailable }),
  setFullscreen: (fullscreen) => set({ fullscreen }),
  setQueueOpen: (queueOpen) => set({ queueOpen }),
  next: () => set((state) => {
    if (!state.queue.length) return state;
    const index = state.currentIndex + 1;
    const token = state.playToken + 1;
    if (index < state.queue.length) {
      return { currentIndex: index, playing: true, position: 0, duration: 0, playToken: token };
    }
    if (state.repeat === "all") {
      return { currentIndex: 0, playing: true, position: 0, duration: 0, playToken: token };
    }
    return { currentIndex: -1, playing: false, position: 0, duration: 0, playToken: token };
  }),
  previous: () => {
    const { currentIndex, position } = get();
    if (position > 3) { get().seek(0); return; }
    if (currentIndex > 0) get().playAt(currentIndex - 1);
    else if (currentIndex === 0) get().seek(0);
  },
}));
