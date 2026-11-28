import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useState } from "react";
import { Toaster } from "sonner";
import { ActivityCenter } from "./components/ActivityCenter";
import { Sidebar, type PageId } from "./components/Sidebar";
import { SplashDialog } from "./components/SplashDialog";
import { TooltipProvider } from "./components/ui";
import { core } from "./lib/core";
import { useStore } from "./lib/store";
import { BuildPage } from "./pages/BuildPage";
import { PlaylistsPage } from "./pages/PlaylistsPage";
import { TagsPage } from "./pages/TagsPage";
import { LyricsPage } from "./pages/LyricsPage";
import { CleanupPage } from "./pages/CleanupPage";
import { SettingsPage } from "./pages/SettingsPage";
import { AboutPage } from "./pages/AboutPage";

export default function App() {
  const [page, setPage] = useState<PageId>("build");
  const { setConnected, vibrant, setVibrant, refreshInfo, refreshHistory, theme } = useStore();

  useEffect(() => {
    const off = core.onStatus(setConnected);
    if ("__TAURI_INTERNALS__" in window) {
      void import("@tauri-apps/api/core").then(({ invoke }) =>
        invoke<string>("window_effect").then((effect) =>
          setVibrant(effect === "mica" || effect === "acrylic")).catch(() => {}));
    }
    void refreshInfo();
    void refreshHistory();
    return off;
  }, [setConnected, setVibrant, refreshInfo, refreshHistory]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      const target = e.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable='true']")) return;
      const map: Record<string, PageId> = { "1": "build", "2": "playlists", "3": "tags", "4": "lyrics", "5": "cleanup", "6": "settings", "7": "about" };
      if (map[e.key]) { e.preventDefault(); setPage(map[e.key]); }
    };
    window.addEventListener("keydown", onKey); return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <TooltipProvider>
      <div className="app-bg" data-vibrant={vibrant} />
      <div className="flex h-full gap-4 p-4">
        <Sidebar page={page} onPage={setPage} />
        <main className="flex min-w-0 flex-1 flex-col gap-4">
          <div className="min-h-0 flex-1">
            <AnimatePresence mode="wait" initial={false}>
              <motion.div key={page} className="h-full" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.16 }}>
                {page === "build" && <BuildPage />}
                {page === "playlists" && <PlaylistsPage />}
                {page === "tags" && <TagsPage />}
                {page === "lyrics" && <LyricsPage />}
                {page === "cleanup" && <CleanupPage />}
                {page === "settings" && <SettingsPage />}
                {page === "about" && <AboutPage />}
              </motion.div>
            </AnimatePresence>
          </div>
        </main>
      </div>
      <Toaster theme={theme} position="top-right" offset={{ top: 16, right: 16 }} toastOptions={{ style: { background: theme === "light" ? "rgba(255,255,255,.94)" : "rgba(22,24,29,.92)", border: theme === "light" ? "1px solid rgba(20,28,45,.12)" : "1px solid rgba(255,255,255,.1)", backdropFilter: "blur(20px)" } }} />
      <ActivityCenter />
      <SplashDialog />
    </TooltipProvider>
  );
}
