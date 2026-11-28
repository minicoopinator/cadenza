import clsx from "clsx";
import {
  Activity, Disc3, Heart, Layers3, LibraryBig, ListMusic, Music2, Network,
  PanelLeftClose, PanelLeftOpen, Settings, Sparkles,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useStore } from "../lib/store";
import type { PageId } from "../lib/types";

const NAV: { id: PageId; label: string; icon: typeof LibraryBig }[] = [
  { id: "library", label: "Library", icon: LibraryBig },
  { id: "batch", label: "Batch Desk", icon: Layers3 },
  { id: "playlists", label: "Playlists", icon: ListMusic },
  { id: "map", label: "Music Map", icon: Network },
  { id: "hygiene", label: "Hygiene", icon: Sparkles },
  { id: "settings", label: "Settings", icon: Settings },
  { id: "about", label: "About", icon: Heart },
];

export function Sidebar({ page, onPage }: { page: PageId; onPage: (page: PageId) => void }) {
  const [collapsed, setCollapsed] = useState(false);
  const { connected, activity, setActivityOpen, stats } = useStore();
  const running = activity.filter((item) => item.status === "running").length;

  useEffect(() => {
    const toggle = () => setCollapsed((value) => !value);
    window.addEventListener("cadenza:toggle-sidebar", toggle);
    return () => window.removeEventListener("cadenza:toggle-sidebar", toggle);
  }, []);

  return (
    <aside className={clsx("glass flex shrink-0 flex-col gap-4 transition-all", collapsed ? "w-[54px] p-2" : "w-[218px] p-3")}>
      <div className={clsx("flex items-center gap-2", collapsed ? "justify-center" : "px-1")}>
        <div className={clsx("grid shrink-0 place-items-center rounded-xl bg-gradient-to-br from-accent-hi to-accent text-white shadow-lg",
          collapsed ? "size-9" : "size-10")}>
          <Music2 className={collapsed ? "size-[18px]" : "size-5"} />
        </div>
        {!collapsed && (
          <div className="min-w-0">
            <div className="truncate text-[15px] font-bold tracking-tight">Cadenza</div>
            <div className="flex items-center gap-1.5 text-[11px] text-muted">
              <span className={clsx("size-1.5 rounded-full", connected ? "bg-good" : "bg-bad")} />
              {connected ? "Core connected" : "Core offline"}
            </div>
          </div>
        )}
      </div>

      <nav className="flex flex-1 flex-col gap-1" aria-label="Main navigation">
        {NAV.map(({ id, label, icon: Icon }) => (
          <button key={id} type="button" onClick={() => onPage(id)} title={collapsed ? label : undefined}
            aria-current={page === id ? "page" : undefined}
            className={clsx(
              "flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5 text-left text-[13px] font-medium transition",
              collapsed && "justify-center px-0",
              page === id ? "bg-accent/25 text-text shadow-[inset_0_0_0_1px_rgba(120,175,255,.22)]"
                : "text-muted hover:bg-white/[.07] hover:text-text",
            )}>
            <Icon className="size-[18px] shrink-0" />
            {!collapsed && <span className="truncate">{label}</span>}
          </button>
        ))}
      </nav>

      {!collapsed && stats && (
        <div className="rounded-xl border border-white/[.08] bg-white/[.035] px-3 py-2.5 text-[11.5px] text-muted">
          <div className="flex items-center gap-2"><Disc3 className="size-3.5" />{Number(stats.tracks ?? 0).toLocaleString()} tracks</div>
          <div className="mt-1">FTS {stats.fts ? "on" : "off"} · parser {String(stats.parser_version)}</div>
        </div>
      )}

      <button type="button" onClick={() => setActivityOpen(true)}
        className={clsx("relative flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] font-medium text-muted transition hover:bg-white/[.07] hover:text-text",
          collapsed && "justify-center px-0")}
        title="Activity center">
        <Activity className="size-[18px]" />
        {!collapsed && <span>Activity</span>}
        {running > 0 && <span className="absolute right-2 top-1.5 grid size-4 place-items-center rounded-full bg-accent text-[9px] text-white">{running}</span>}
      </button>

      <button type="button" onClick={() => setCollapsed((value) => !value)}
        className="flex cursor-pointer items-center justify-center gap-2 rounded-xl py-2 text-[12px] text-faint hover:bg-white/[.06] hover:text-text">
        {collapsed ? <PanelLeftOpen className="size-4" /> : <><PanelLeftClose className="size-4" />Collapse</>}
      </button>
    </aside>
  );
}
