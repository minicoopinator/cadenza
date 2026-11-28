import { Activity, ListMusic, Hammer, Tags, Mic2, Eraser, Info, HardDrive, TriangleAlert, Sun, Moon, Settings } from "lucide-react";
import { motion } from "framer-motion";
import clsx from "clsx";
import { useMemo, useState } from "react";
import { APP_NAME, BrandLogo } from "./BrandLogo";
import { CardManagerDialog } from "./CardManagerDialog";
import { Glass, formatBytes } from "./ui";
import { useStore } from "../lib/store";

export type PageId = "build" | "playlists" | "tags" | "lyrics" | "cleanup" | "settings" | "about";
const items: { id: PageId; label: string; icon: typeof Hammer; key: string }[] = [
  { id: "build", label: "Build", icon: Hammer, key: "1" },
  { id: "playlists", label: "Playlists", icon: ListMusic, key: "2" },
  { id: "tags", label: "Tags & covers", icon: Tags, key: "3" },
  { id: "lyrics", label: "Lyrics", icon: Mic2, key: "4" },
  { id: "cleanup", label: "Cleanup", icon: Eraser, key: "5" },
  { id: "settings", label: "Settings", icon: Settings, key: "6" },
  { id: "about", label: "About", icon: Info, key: "7" },
];

export function Sidebar({ page, onPage }: { page: PageId; onPage: (p: PageId) => void }) {
  const { connected, card, info, library, tagRows, theme, setTheme, activity, setActivityOpen } = useStore();
  const [cardOpen, setCardOpen] = useState(false);
  const running = activity.filter((item) => item.status === "running").length;

  const trackCount = useMemo(() => {
    if (info?.tracks != null) return info.tracks;
    if (library) return library.tracks.length;
    if (tagRows) return tagRows.length;
    return null;
  }, [info?.tracks, library, tagRows]);

  const albumCount = useMemo(() => {
    if (info?.albums != null) return info.albums;
    if (library) return new Set(library.tracks.map((t) => `${t.album_artist || t.artist}\0${t.album}`)).size;
    if (tagRows) return new Set(tagRows.map((r) => `${r.tags.albumartist || r.tags.artist}\0${r.tags.album}`)).size;
    return null;
  }, [info?.albums, library, tagRows]);

  const total = info?.total_bytes ?? 0;
  const used = info?.used_bytes ?? 0;
  const free = info?.free_bytes ?? 0;
  const usedPct = total > 0 ? Math.min(100, Math.round((used / total) * 100)) : 0;

  return (
    <>
      <Glass className="flex w-[224px] shrink-0 flex-col p-3.5">
        <div className="flex items-center gap-2.5 px-2 pb-5 pt-2">
          <BrandLogo size={32} />
          <div className="text-[15px] font-bold tracking-wide">{APP_NAME}</div>
        </div>
        <nav className="flex flex-col gap-1">
          {items.map(({ id, label, icon: Icon, key }) => {
            const active = page === id;
            return (
              <button
                key={id} onClick={() => onPage(id)} title={`${label} (Ctrl+${key})`}
                className={clsx(
                  "relative flex cursor-pointer items-center gap-3 rounded-[14px] px-3.5 py-3 text-[13.5px] font-medium transition-colors",
                  active ? "text-text" : "text-muted hover:text-text hover:bg-white/[.06]",
                )}
              >
                {active && (
                  <motion.span
                    layoutId="nav-pill" transition={{ type: "spring", stiffness: 500, damping: 38 }}
                    className="absolute inset-0 rounded-[14px] border border-accent-hi/40 bg-gradient-to-br from-accent-hi/30 to-accent/20"
                  />
                )}
                <Icon className="relative size-[18px]" strokeWidth={1.9} />
                <span className="relative">{label}</span>
              </button>
            );
          })}
          <button
            type="button"
            onClick={() => setActivityOpen(true)}
            className="mt-1 flex cursor-pointer items-center gap-3 rounded-[14px] px-3.5 py-3 text-[13.5px] font-medium text-muted transition-colors hover:bg-white/[.06] hover:text-text"
          >
            <Activity className="size-[18px]" strokeWidth={1.9} />
            <span>Activity</span>
            {running > 0 && (
              <span className="ml-auto grid size-5 place-items-center rounded-full bg-accent-hi/30 text-[10.5px] font-semibold text-text">{running}</span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setCardOpen(true)}
            className="flex cursor-pointer items-center gap-3 rounded-[14px] px-3.5 py-3 text-[13.5px] font-medium text-muted transition-colors hover:bg-white/[.06] hover:text-text"
          >
            <HardDrive className="size-[18px]" strokeWidth={1.9} />
            <span>SD Card</span>
          </button>
        </nav>

        <div className="mt-auto flex flex-col gap-3 pt-4">
          <button
            type="button"
            onClick={() => setCardOpen(true)}
            title={card || "Select an SD card"}
            className="flex cursor-pointer flex-col gap-2 rounded-2xl border border-white/[.09] bg-white/[.04] p-3 text-left transition hover:border-accent-hi/40 hover:bg-white/[.07]"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-faint">Mounted card</span>
              {info?.read_only && <TriangleAlert className="size-3.5 shrink-0 text-bad" />}
            </div>
            <div className="truncate text-[12.5px] font-medium text-text">
              {card || "None selected"}
            </div>
            {info && (
              <>
                {total > 0 && (
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                    <div className="h-full rounded-full bg-accent-hi" style={{ width: `${usedPct}%` }} />
                  </div>
                )}
                <div className="grid grid-cols-3 gap-1 text-[10.5px] leading-tight text-muted">
                  <div>
                    <div className="text-faint">Total</div>
                    <div className="tabular-nums font-medium text-text">{total ? formatBytes(total) : "—"}</div>
                  </div>
                  <div>
                    <div className="text-faint">Used</div>
                    <div className="tabular-nums font-medium text-text">{total ? formatBytes(used) : "—"}</div>
                  </div>
                  <div>
                    <div className="text-faint">Free</div>
                    <div className="tabular-nums font-medium text-text">{formatBytes(free)}</div>
                  </div>
                </div>
                <div className="flex items-center justify-between border-t border-white/[.07] pt-1.5 text-[11px] text-muted">
                  <span>{albumCount !== null ? `${albumCount.toLocaleString()} albums` : "— albums"}</span>
                  <span>{trackCount !== null ? `${trackCount.toLocaleString()} tracks` : "— tracks"}</span>
                </div>
              </>
            )}
          </button>

          <div className="flex items-center justify-between px-2 text-[11.5px] text-muted">
            <span className="flex items-center gap-2">
              <span className={clsx("size-2 rounded-full", connected ? "bg-good shadow-[0_0_8px_rgba(95,212,136,.8)]" : "bg-bad")} />
              {connected ? "Core connected" : "Core offline"}
            </span>
            <button
              type="button"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
              title={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              aria-label="Toggle theme"
              className="grid size-7 cursor-pointer place-items-center rounded-lg text-muted transition hover:bg-white/10 hover:text-text"
            >
              {theme === "dark" ? <Sun className="size-3.5" /> : <Moon className="size-3.5" />}
            </button>
          </div>
        </div>
      </Glass>
      <CardManagerDialog open={cardOpen} onOpenChange={setCardOpen} />
    </>
  );
}
