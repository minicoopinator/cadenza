import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useState } from "react";
import { Toaster } from "sonner";
import { ActivityCenter } from "./components/ActivityCenter";
import { NowPlaying } from "./components/NowPlaying";
import { PlayerBar } from "./components/PlayerBar";
import { Sidebar, type PageId } from "./components/Sidebar";
import { TooltipProvider } from "./components/ui";
import { core } from "./lib/core";
import { useStore } from "./lib/store";
import { useMediaIntegration } from "./lib/useMediaIntegration";
import { AboutPage } from "./pages/AboutPage";
import { HygienePage } from "./pages/HygienePage";
import { LibraryPage } from "./pages/LibraryPage";
import { LyricsPage } from "./pages/LyricsPage";
import { PlaylistsPage } from "./pages/PlaylistsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TagsPage } from "./pages/TagsPage";

export default function App() {
  const [page, setPage] = useState<PageId>("library");
  const { setConnected, vibrant, setVibrant, refreshRoots, refreshStats, refreshHistory, theme } = useStore();
  useMediaIntegration();

  useEffect(() => {
    const off = core.onStatus(setConnected);
    if ("__TAURI_INTERNALS__" in window) {
      void import("@tauri-apps/api/core").then(({ invoke }) =>
        invoke<string>("window_effect").then((effect) =>
          setVibrant(effect === "mica" || effect === "acrylic")).catch(() => {}));
    }
    void Promise.all([refreshRoots(), refreshStats(), refreshHistory()]);
    return off;
  }, [setConnected, setVibrant, refreshRoots, refreshStats, refreshHistory]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey)) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable='true']")) return;
      if (event.key.toLowerCase() === "b") {
        event.preventDefault();
        window.dispatchEvent(new CustomEvent("cadenza:toggle-sidebar"));
        return;
      }
      const map: Record<string, PageId> = {
        "1": "library", "2": "tags", "3": "lyrics", "4": "playlists",
        "5": "hygiene", "6": "settings", "7": "about",
      };
      if (map[event.key]) { event.preventDefault(); setPage(map[event.key]); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <TooltipProvider>
      <div className="app-bg" data-vibrant={vibrant} />
      <div className="flex h-full gap-4 p-4">
        <Sidebar page={page} onPage={setPage} />
        <main className="flex min-w-0 flex-1 flex-col gap-3">
          <div className="min-h-0 flex-1">
            <AnimatePresence mode="wait" initial={false}>
              <motion.div key={page} className="h-full" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.16 }}>
                {page === "library" && <LibraryPage />}
                {page === "tags" && <TagsPage />}
                {page === "lyrics" && <LyricsPage />}
                {page === "playlists" && <PlaylistsPage />}
                {page === "hygiene" && <HygienePage />}
                {page === "settings" && <SettingsPage />}
                {page === "about" && <AboutPage />}
              </motion.div>
            </AnimatePresence>
          </div>
          <PlayerBar />
        </main>
      </div>
      <Toaster theme={theme} position="top-right" offset={{ top: 16, right: 16 }}
        toastOptions={{ style: {
          background: theme === "light" ? "rgba(255,255,255,.94)" : "rgba(22,24,29,.92)",
          border: theme === "light" ? "1px solid rgba(20,28,45,.12)" : "1px solid rgba(255,255,255,.1)",
          backdropFilter: "blur(20px)",
        } }} />
      <ActivityCenter />
      <NowPlaying />
    </TooltipProvider>
  );
}
