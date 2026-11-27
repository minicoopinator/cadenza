import { create } from "zustand";
import { core } from "./core";
import type { CardInfo, DetectedCard, LibraryData, TagRow } from "./types";

const saved = (() => { try { return localStorage.getItem("card") ?? ""; } catch { return ""; } })();
const savedTheme = ((): "dark" | "light" => {
  try { return localStorage.getItem("theme") === "light" ? "light" : "dark"; } catch { return "dark"; }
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
  setConnected: (c: boolean) => void;
  setVibrant: (v: boolean) => void;
  setTheme: (t: "dark" | "light") => void;
  setCard: (path: string) => Promise<void>;
  refreshInfo: () => Promise<void>;
  refreshCards: () => Promise<void>;
  loadLibrary: (force?: boolean) => Promise<void>;
  loadTags: (force?: boolean) => Promise<void>;
  invalidate: () => void;
}

export const useStore = create<State>((set, get) => ({
  connected: false, vibrant: false, theme: savedTheme, card: saved, info: null, infoError: null, cards: [],
  library: null, libraryLoading: false, tagRows: null, tagsLoading: false,
  setConnected: (connected) => set({ connected }),
  setVibrant: (vibrant) => set({ vibrant }),
  setTheme: (theme) => {
    try { localStorage.setItem("theme", theme); } catch { /* storage unavailable */ }
    if (typeof document !== "undefined") document.documentElement.dataset.theme = theme;
    set({ theme });
  },
  async setCard(path) {
    try { localStorage.setItem("card", path); } catch { /* storage unavailable */ }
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
}));
