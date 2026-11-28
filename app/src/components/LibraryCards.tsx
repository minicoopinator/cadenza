import clsx from "clsx";
import { Disc3, ExternalLink, Heart, Play, Sparkles, Star, UserRound } from "lucide-react";
import type { ReactNode } from "react";
import { useTrackCovers } from "../lib/covers";
import type { LibraryGroup, PlayableTrack } from "../lib/types";

export function formatWhen(ns: number | null | undefined): string {
  if (!ns) return "—";
  return new Date(ns / 1_000_000).toLocaleDateString(undefined, {
    year: "numeric", month: "short", day: "numeric",
  });
}

export function RatingStars({ value, onChange, max = 5 }: {
  value: number | null | undefined;
  onChange?: (rating: number) => void;
  max?: number;
}) {
  const rounded = Math.round(Number(value ?? 0));
  return (
    <span className="inline-flex items-center gap-0.5" aria-label={`Rating ${rounded} of ${max}`}>
      {Array.from({ length: max }, (_, index) => {
        const star = index + 1;
        const active = star <= rounded;
        if (!onChange) return <Star key={star} className={clsx("size-3", active ? "fill-warn text-warn" : "text-faint")} />;
        return (
          <button key={star} type="button" aria-label={`Rate ${star}`}
            onClick={(event) => { event.stopPropagation(); onChange(star === rounded ? 0 : star); }}
            className="cursor-pointer transition hover:scale-110">
            <Star className={clsx("size-3", active ? "fill-warn text-warn" : "text-faint hover:text-warn")} />
          </button>
        );
      })}
    </span>
  );
}

export function LikeButton({ liked, onToggle, label = "Like" }: {
  liked: number | null | undefined;
  onToggle: () => void;
  label?: string;
}) {
  const active = Boolean(liked);
  return (
    <button type="button" aria-label={label} aria-pressed={active}
      onClick={(event) => { event.stopPropagation(); onToggle(); }}
      className={clsx("grid size-6 shrink-0 cursor-pointer place-items-center rounded-md transition hover:bg-white/10",
        active ? "text-pink-400" : "text-faint hover:text-text")}>
      <Heart className={clsx("size-3.5", active && "fill-current")} />
    </button>
  );
}

function rootPathFor(group: LibraryGroup) {
  const relative = group.relative || group.cover_relative;
  return relative && group.sample_path.endsWith(relative)
    ? group.sample_path.slice(0, -relative.length - 1)
    : "";
}

function useGroupCovers(groups: LibraryGroup[], kind: "artists" | "albums") {
  const tracks: PlayableTrack[] = groups.map((group) => ({
    path: group.sample_path, title: group.name, artist: group.artist,
    album: kind === "albums" ? group.name : "", relative: group.relative || group.cover_relative,
    root_path: rootPathFor(group),
  }));
  return useTrackCovers(tracks);
}

export function GroupGrid({ groups, kind, columns, selected, onSelect, onActivate, onMetadata, onProfile }: {
  groups: LibraryGroup[];
  kind: "artists" | "albums";
  columns: 3 | 4;
  selected: Set<string>;
  onSelect: (name: string) => void;
  onActivate: (group: LibraryGroup) => void;
  onMetadata?: (group: LibraryGroup) => void;
  onProfile?: (group: LibraryGroup) => void;
}) {
  const covers = useGroupCovers(groups, kind);
  return (
    <div className="scroll min-h-0 flex-1 overflow-y-auto p-3">
      <div className="grid gap-3" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
        {groups.map((group) => {
          const image = covers[group.sample_path];
          const id = `${kind}:${group.artist}:${group.name}`;
          return (
            <div key={id} role="button" tabIndex={0} aria-selected={selected.has(id)}
              onClick={() => onSelect(id)} onDoubleClick={() => onActivate(group)}
              onKeyDown={(event) => { if (event.key === "Enter") onActivate(group); }}
              className={clsx("group relative cursor-default overflow-hidden rounded-2xl border transition",
                selected.has(id) ? "border-accent-hi/70 bg-accent/25" :
                  "border-white/[.08] bg-white/[.035] hover:border-white/20 hover:bg-white/[.06]")}>
              <div className="relative aspect-square overflow-hidden bg-white/[.04]">
                {image ? <img src={image} alt="" className="size-full object-cover" /> : (
                  <div className="grid size-full place-items-center text-faint">
                    {kind === "albums" ? <Disc3 className="size-10 opacity-50" /> : <UserRound className="size-10 opacity-50" />}
                  </div>
                )}
                <button type="button" aria-label={`Play ${group.name}`}
                  onClick={(event) => { event.stopPropagation(); onActivate(group); }}
                  className="absolute bottom-2 right-2 grid size-9 cursor-pointer place-items-center rounded-full bg-black/60 text-white opacity-0 shadow-lg transition group-hover:opacity-100 focus:opacity-100">
                  <Play className="size-4 fill-current" />
                </button>
              </div>
              <div className="space-y-1 p-3">
                <div className="truncate text-[13px] font-semibold" title={group.name}>{group.name}</div>
                <div className="truncate text-[11.5px] text-muted" title={group.artist}>
                  {kind === "artists" ? `${group.album_count} album${group.album_count === 1 ? "" : "s"}` : group.artist}
                </div>
                <div className="flex items-center gap-2 text-[11px] text-faint">
                  <span>{group.track_count} tracks</span>
                  {group.play_count > 0 && <span>· {group.play_count} plays</span>}
                  <span className="ml-auto">{formatWhen(group.added_ns)}</span>
                  {onProfile && (
                    <button type="button" aria-label={`Open ${kind === "albums" ? "album" : "artist"} profile for ${group.name}`}
                      title="Open full profile"
                      onClick={(event) => { event.stopPropagation(); onProfile(group); }}
                      className="grid size-6 shrink-0 cursor-pointer place-items-center rounded-md text-faint transition hover:bg-white/10 hover:text-accent-hi">
                      <ExternalLink className="size-3.5" />
                    </button>
                  )}
                </div>
                {onMetadata && kind === "albums" && (
                  <button type="button" onClick={(event) => { event.stopPropagation(); onMetadata(group); }}
                    className="mt-1 flex cursor-pointer items-center gap-1.5 rounded-lg border border-white/10 px-2 py-1 text-[11px] text-muted transition hover:border-accent-hi/40 hover:text-text">
                    <Sparkles className="size-3.5" />Fetch info &amp; art
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
      {groups.length === 0 && (
        <div className="grid h-full place-items-center text-[12.5px] text-muted">Nothing in this view.</div>
      )}
    </div>
  );
}

export function GroupList({ groups, kind, selected, onSelect, onActivate, onMetadata, onProfile }: {
  groups: LibraryGroup[];
  kind: "artists" | "albums";
  selected: Set<string>;
  onSelect: (name: string) => void;
  onActivate: (group: LibraryGroup) => void;
  onMetadata?: (group: LibraryGroup) => void;
  onProfile?: (group: LibraryGroup) => void;
}) {
  const covers = useGroupCovers(groups, kind);
  return (
    <div className="scroll min-h-0 flex-1 overflow-y-auto p-2">
      <div className="grid grid-cols-[minmax(0,2fr)_minmax(0,1.4fr)_80px_90px] gap-2 px-2 pb-2 text-[10.5px] font-semibold uppercase tracking-wide text-muted">
        <span>Name</span><span>{kind === "albums" ? "Artist" : "Albums"}</span><span className="text-right">Tracks</span><span className="text-right">Added</span>
      </div>
      {groups.map((group) => {
        const id = `${kind}:${group.artist}:${group.name}`;
        const image = covers[group.sample_path];
        return (
          <div key={id} role="button" tabIndex={0} aria-selected={selected.has(id)}
            onClick={() => onSelect(id)} onDoubleClick={() => onActivate(group)}
            onKeyDown={(event) => { if (event.key === "Enter") onActivate(group); }}
            className={clsx("mb-1 grid cursor-default items-center gap-2 rounded-xl px-2 py-1.5 text-[12.5px] transition",
              selected.has(id) ? "bg-accent/35 text-text" : "hover:bg-white/[.06]")}>
            <div className="flex min-w-0 items-center gap-2.5">
              <div className="size-9 shrink-0 overflow-hidden rounded-md bg-white/[.06]">
                {image ? <img src={image} alt="" className="size-full object-cover" /> : (
                  <div className="grid size-full place-items-center text-faint">
                    {kind === "albums" ? <Disc3 className="size-4" /> : <UserRound className="size-4" />}
                  </div>
                )}
              </div>
              <span className="truncate font-medium" title={group.name}>{group.name}</span>
              {onProfile && (
                <button type="button" aria-label={`Open ${kind === "albums" ? "album" : "artist"} profile for ${group.name}`}
                  title="Open full profile"
                  onClick={(event) => { event.stopPropagation(); onProfile(group); }}
                  className="grid size-6 shrink-0 cursor-pointer place-items-center rounded-md text-faint transition hover:bg-white/10 hover:text-accent-hi">
                  <ExternalLink className="size-3.5" />
                </button>
              )}
              {onMetadata && kind === "albums" && (
                <button type="button" aria-label={`Fetch info for ${group.name}`}
                  onClick={(event) => { event.stopPropagation(); onMetadata(group); }}
                  className="grid size-6 shrink-0 cursor-pointer place-items-center rounded-md text-faint transition hover:bg-white/10 hover:text-accent-hi">
                  <Sparkles className="size-3.5" />
                </button>
              )}
            </div>
            <span className="truncate text-muted">{kind === "albums" ? group.artist : group.album_count}</span>
            <span className="text-right tabular-nums text-muted">{group.track_count}</span>
            <span className="text-right text-[11px] text-faint">{formatWhen(group.added_ns)}</span>
          </div>
        );
      })}
      {groups.length === 0 && (
        <div className="grid h-full place-items-center text-[12.5px] text-muted">Nothing in this view.</div>
      )}
    </div>
  );
}

export function SectionHeader({ icon, title, detail, action }: {
  icon: ReactNode; title: string; detail?: string; action?: ReactNode;
}) {
  return (
    <div className="mb-2 flex items-center gap-2">
      <span className="text-accent-hi">{icon}</span>
      <div className="min-w-0">
        <div className="text-[13px] font-semibold">{title}</div>
        {detail && <div className="text-[11px] text-muted">{detail}</div>}
      </div>
      {action && <div className="ml-auto">{action}</div>}
    </div>
  );
}
