import clsx from "clsx";
import { Check, Music2, Plus } from "lucide-react";
import { useRef, type MouseEvent, type ReactNode } from "react";
import type { GridColumns } from "../lib/view";

export interface AlbumTile<T> {
  key: string;
  title: string;
  subtitle: string;
  tracks: T[];
  cover?: string | null;
  badge?: ReactNode;
  actions?: ReactNode;
}

interface Props<T> {
  albums: AlbumTile<T>[];
  columns: GridColumns;
  getPath: (item: T) => string;
  selected: Set<string>;
  onSelect: (next: Set<string>) => void;
  renderTrack?: (item: T) => ReactNode;
  renderTrackMeta?: (item: T) => ReactNode;
  empty?: ReactNode;
}

/** Album cards for the grid view. Selection always contains track paths only. */
export function AlbumGrid<T>({
  albums, columns, getPath, selected, onSelect, renderTrack, renderTrackMeta, empty,
}: Props<T>) {
  const anchor = useRef<{ album: string; path: string } | null>(null);

  const toggleAlbum = (album: AlbumTile<T>) => {
    const paths = album.tracks.map(getPath);
    const allSelected = paths.length > 0 && paths.every((path) => selected.has(path));
    const next = new Set(selected);
    for (const path of paths) {
      if (allSelected) next.delete(path); else next.add(path);
    }
    onSelect(next);
  };

  const selectTrack = (album: AlbumTile<T>, item: T, e: MouseEvent) => {
    const path = getPath(item);
    const paths = album.tracks.map(getPath);
    if (e.shiftKey && anchor.current?.album === album.key) {
      const [a, b] = [paths.indexOf(anchor.current.path), paths.indexOf(path)].sort((x, y) => x - y);
      if (a >= 0 && b >= 0) {
        onSelect(new Set(paths.slice(a, b + 1)));
        anchor.current = { album: album.key, path };
        return;
      }
    }
    if (e.metaKey || e.ctrlKey) {
      const next = new Set(selected);
      if (next.has(path)) next.delete(path); else next.add(path);
      onSelect(next);
    } else {
      onSelect(new Set([path]));
    }
    anchor.current = { album: album.key, path };
  };

  if (albums.length === 0) return <>{empty}</>;

  return (
    <div className="scroll min-h-0 flex-1 overflow-y-auto rounded-xl pr-1">
      <div className={clsx("grid gap-3 pb-2", columns === 3 ? "grid-cols-3" : "grid-cols-4")}>
        {albums.map((album) => {
          const paths = album.tracks.map(getPath);
          const selectedCount = paths.filter((path) => selected.has(path)).length;
          const allSelected = paths.length > 0 && selectedCount === paths.length;
          const someSelected = selectedCount > 0 && !allSelected;
          return (
            <div key={album.key} className={clsx(
              "flex min-w-0 flex-col overflow-hidden rounded-2xl border bg-white/[.035] transition",
              allSelected ? "border-accent-hi/70 shadow-[0_0_0_3px_rgba(82,145,240,.15)]"
                : someSelected ? "border-accent/40" : "border-white/[.09]",
            )}>
              <div className="relative aspect-[4/3] overflow-hidden bg-black/30">
                {album.cover ? (
                  <img src={album.cover} alt="" className="size-full object-cover" draggable={false} />
                ) : (
                  <div className="grid size-full place-items-center text-faint"><Music2 className="size-8" /></div>
                )}
                <button type="button" aria-label={allSelected ? "Deselect album" : "Select album"}
                  title={allSelected ? "Deselect album" : "Select album"}
                  onClick={() => toggleAlbum(album)}
                  className={clsx("absolute left-2 top-2 grid size-7 cursor-pointer place-items-center rounded-full border text-[11px] shadow-lg transition",
                    allSelected || someSelected
                      ? "border-accent-hi bg-accent text-white"
                      : "border-white/25 bg-black/55 text-white hover:bg-black/75")}>
                  {allSelected ? <Check className="size-4" /> : someSelected ? selectedCount : <Plus className="size-4" />}
                </button>
                {album.badge && (
                  <span className="absolute bottom-2 right-2 rounded-md bg-black/65 px-2 py-0.5 text-[11px] text-white">{album.badge}</span>
                )}
              </div>
              <div className="flex min-w-0 flex-col gap-1 p-3">
                <div className="truncate text-[13px] font-semibold" title={album.title}>{album.title}</div>
                <div className="truncate text-[11.5px] text-muted" title={album.subtitle}>{album.subtitle}</div>
                <div className="mt-1 flex items-center justify-between gap-2">
                  <span className="truncate text-[11px] text-faint">
                    {paths.length} track{paths.length === 1 ? "" : "s"}{selectedCount ? ` · ${selectedCount} selected` : ""}
                  </span>
                  {album.actions}
                </div>
                <div className="scroll mt-2 max-h-36 space-y-1 overflow-y-auto pr-1">
                  {album.tracks.map((item) => {
                    const path = getPath(item);
                    const isSelected = selected.has(path);
                    return (
                      <button key={path} type="button" aria-pressed={isSelected}
                        onClick={(e) => selectTrack(album, item, e)}
                        className={clsx("flex w-full items-center gap-2 rounded-lg px-2 py-1 text-left text-[12px] transition",
                          isSelected ? "bg-accent/45 text-text" : "text-muted hover:bg-white/[.07] hover:text-text")}>
                        <span className="min-w-0 flex-1 truncate">{renderTrack?.(item) ?? path.split("/").pop()}</span>
                        {renderTrackMeta?.(item)}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
