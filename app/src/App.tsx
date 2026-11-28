import { useEffect } from "react";
import { Toaster } from "sonner";
import { ActivityCenter } from "./components/ActivityCenter";
import { NowPlaying } from "./components/NowPlaying";
import { PlayerBar } from "./components/PlayerBar";
import { Sidebar } from "./components/Sidebar";
import { TooltipProvider } from "./components/ui";
import { core } from "./lib/core";
import { useStore } from "./lib/store";
import type { PageId } from "./lib/types";
import { useMediaIntegration } from "./lib/useMediaIntegration";
import { AboutPage } from "./pages/AboutPage";
import { BatchDeskPage } from "./pages/BatchDeskPage";
import { HygienePage } from "./pages/HygienePage";
import { LibraryPage } from "./pages/LibraryPage";
import { MapPage } from "./pages/MapPage";
import { PlaylistsPage } from "./pages/PlaylistsPage";
import { ProfilePage } from "./pages/ProfilePage";
import { SettingsPage } from "./pages/SettingsPage";

export default function App() {
  const {
    setConnected, vibrant, setVibrant, refreshRoots, refreshStats, refreshHistory, theme,
    page, setPage, profile, fullscreen, setInspectorTab, setInspectorOpen,
  } = useStore();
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
      if (fullscreen) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable='true'], [role='dialog']")) return;
      const key = event.key.toLowerCase();
      if (event.ctrlKey || event.metaKey) {
        if (key === "b") {
          event.preventDefault();
          window.dispatchEvent(new CustomEvent("cadenza:toggle-sidebar"));
          return;
        }
        const pages: Record<string, PageId> = {
          "1": "library", "2": "batch", "3": "playlists", "4": "map",
          "5": "hygiene", "6": "settings", "7": "about",
        };
        if (pages[event.key]) { event.preventDefault(); setPage(pages[event.key]); }
        return;
      }
      const tools: Record<string, "details" | "tags" | "art" | "lyrics" | "taste"> = {
        i: "details", e: "tags", c: "art", l: "lyrics", t: "taste",
      };
      if (tools[key]) {
        event.preventDefault();
        setInspectorTab(tools[key]);
        setInspectorOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [fullscreen, setPage, setInspectorTab, setInspectorOpen]);

  return (
    <TooltipProvider>
      <div className="app-bg" data-vibrant={vibrant} />
      <div className="flex h-full gap-4 p-4">
        <Sidebar page={page} onPage={setPage} />
        <main className="flex min-w-0 flex-1 flex-col gap-3">
          <div className="min-h-0 flex-1">
            <div className="h-full">
              {profile ? <ProfilePage /> : (
                <>
                  {page === "library" && <LibraryPage />}
                  {page === "batch" && <BatchDeskPage />}
                  {page === "playlists" && <PlaylistsPage />}
                  {page === "map" && <MapPage />}
                  {page === "hygiene" && <HygienePage />}
                  {page === "settings" && <SettingsPage />}
                  {page === "about" && <AboutPage />}
                </>
              )}
            </div>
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
