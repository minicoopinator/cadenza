import {
  ArrowLeft, Disc3, ExternalLink, ListMusic, Loader2, Music2, Play, RefreshCw,
  Save, Sparkles, UserRound,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Attribution } from "../components/Provenance";
import { ProviderPanel } from "../components/ProviderPanel";
import { LikeButton, RatingStars, formatWhen } from "../components/LibraryCards";
import { Button, Glass, formatDuration } from "../components/ui";
import { core } from "../lib/core";
import { toPlayable } from "../lib/playable";
import { useStore } from "../lib/store";
import type { LyricsInfo, ProfileTarget, Track } from "../lib/types";
import type { AlbumProfile, ArtistProfile, TrackProfile } from "../lib/types";

type Data = ArtistProfile | AlbumProfile | TrackProfile;
type PreviewRow = {
  path: string; current: Record<string, string>;
  planned: Record<string, string[]>; error: string | null;
};

const FACT_LABELS: Record<string, string> = {
  name: "Canonical name", sort_name: "Sort name", type: "Type", country: "Country",
  area: "Area", begin: "Formed", end: "Ended", mbid: "MusicBrainz ID",
  wikidata_id: "Wikidata ID", wikipedia_url: "Wikipedia", date: "Release date",
  label: "Label", format: "Format", barcode: "Barcode", status: "Status",
  title: "Release", tracks: "Tracks", bio_title: "Article",
};

function keyFor(target: ProfileTarget): string {
  if (target.kind === "album") return `${target.artist}\x1f${target.name}`;
  return target.kind === "artist" ? target.name : target.path;
}

/** Provider previews write through one library root at a time. */
function providerTarget(tracks: Track[]): { path: string; tracks: string[] } {
  const usable = tracks.filter((track) => track.root_path && track.relative);
  if (!usable.length) return { path: "", tracks: [] };
  const root = usable[0].root_path as string;
  return {
    path: root,
    tracks: usable.filter((track) => track.root_path === root).map((track) => track.relative),
  };
}

function FactGrid({ facts }: { facts: Record<string, string> }) {
  const rows = Object.entries(facts).filter(([key, value]) =>
    value && key !== "discography" && !key.startsWith("wikipedia_url")).slice(0, 14);
  if (!rows.length) return <p className="text-[11px] text-faint">No cached facts yet.</p>;
  return (
    <div className="divide-y divide-white/[.05] rounded-xl border border-white/[.08]">
      {rows.map(([key, value]) => (
        <div key={key} className="flex gap-2 px-2.5 py-1.5 text-[11.5px]">
          <span className="w-[104px] shrink-0 text-faint">{FACT_LABELS[key] ?? key}</span>
          <span className="min-w-0 flex-1 break-words text-text" title={value}>{value}</span>
        </div>
      ))}
    </div>
  );
}

function TrackList({ tracks, onPlay, onOpen, onLike, empty }: {
  tracks: Track[]; onPlay: (tracks: Track[]) => void;
  onOpen?: (track: Track) => void; empty?: string;
  onLike?: (track: Track, liked: boolean | null) => void;
}) {
  if (!tracks.length) return <p className="text-[11px] text-faint">{empty ?? "Nothing here yet."}</p>;
  return (
    <div className="divide-y divide-white/[.05] rounded-xl border border-white/[.08]">
      {tracks.map((track) => (
        <div key={track.path} className="flex items-center gap-2 px-2.5 py-1.5 text-[11.5px]">
          <button type="button" aria-label={`Play ${track.title}`} onClick={() => onPlay([track])}
            className="grid size-6 shrink-0 cursor-pointer place-items-center rounded-md text-muted hover:bg-white/10 hover:text-accent-hi">
            <Play className="size-3" />
          </button>
          <div className="min-w-0 flex-1">
            <button type="button" disabled={!onOpen} onClick={() => onOpen?.(track)}
              className={`block max-w-full cursor-pointer truncate text-left ${onOpen ? "hover:text-accent-hi" : ""}`}
              title={track.title}>{track.title || track.relative.split("/").pop()}</button>
            <div className="truncate text-[10px] text-faint">{track.artist}{track.album ? ` · ${track.album}` : ""}</div>
          </div>
          <span className="shrink-0 text-[10px] tabular-nums text-faint">{formatDuration(track.duration_ms ?? 0)}</span>
          {onLike && (
            <LikeButton liked={track.liked} onSet={(value) => onLike(track, value)}
              label={track.title || track.relative.split("/").pop() || "track"} />
          )}
        </div>
      ))}
    </div>
  );
}

export function ProfilePage() {
  const actions = useStore();
  const { profile, closeProfile, libraryKind, roots, setSelection, setInspectorTab, setPage, setQueue } = actions;
  const key = profile ? keyFor(profile) : "";
  const [data, setData] = useState<Data | null>(null);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState("");
  const [noteDraft, setNoteDraft] = useState("");
  const [preview, setPreview] = useState<PreviewRow[] | null>(null);
  const [lyrics, setLyrics] = useState<LyricsInfo | null>(null);
  const kind = profile?.kind ?? "artist";

  const load = useCallback(async () => {
    if (!profile) { setData(null); return; }
    setBusy(true);
    try {
      const result = profile.kind === "artist"
        ? await core.artistProfile(profile.name, libraryKind)
        : profile.kind === "album"
          ? await core.albumProfile(profile.artist, profile.name, libraryKind)
          : await core.trackProfile(profile.path, libraryKind);
      setData(result);
      setNoteDraft(result.note.note);
      setPreview(null);
      setLyrics(null);
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, profile?.kind, libraryKind]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !document.querySelector("[role='dialog']")) closeProfile();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [closeProfile]);

  const play = (tracks: Track[]) => {
    if (tracks.length) setQueue(tracks.map((track) => toPlayable(track, track.root_path ?? roots[0]?.path)), 0);
  };
  const viewInLibrary = (tracks: Track[]) => {
    setSelection(tracks);
    setInspectorTab("details");
    closeProfile();
    setPage("library");
  };
  const openTrack = (track: Track) => {
    if (track.path) actions.openProfile({ kind: "track", name: track.title || track.relative, path: track.path });
  };

  const setLiked = async (track: Track, liked: boolean | null) => {
    try {
      await core.trackFeedback(track.path, liked === null ? { clear_liked: true } : { liked });
      const value = liked === null ? null : liked ? 1 : 0;
      const patch = <T extends { path: string; liked: number | null }>(item: T): T =>
        item.path === track.path ? { ...item, liked: value } : item;
      setData((current) => {
        if (!current) return current;
        if (current.kind === "track") return { ...current, track: patch(current.track) };
        if (current.kind === "artist") return { ...current, top_tracks: current.top_tracks.map(patch) };
        return { ...current, tracks: current.tracks.map(patch),
          local_tracks: current.local_tracks.map(patch) };
      });
    } catch (error) { toast.error((error as Error).message); }
  };

  const fetchExternal = async () => {
    if (!profile || profile.kind === "track") return;
    setBusy(true); setProgress("Starting lookup…");
    try {
      if (profile.kind === "artist") {
        await core.metadataArtist(profile.name, { refresh: true, onProgress: setProgress });
      } else {
        await core.metadataAlbum(profile.artist, profile.name, { refresh: true, onProgress: setProgress });
      }
      toast.success("Metadata cached with source details");
      await load();
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false); setProgress("");
    }
  };

  const saveNote = async () => {
    if (!profile) return;
    try {
      await core.setProfileNote(profile.kind, key, noteDraft);
      toast.success("Note saved locally");
      await load();
    } catch (error) { toast.error((error as Error).message); }
  };

  const previewCorrections = async () => {
    if (!data || data.kind !== "artist") return;
    const byRoot = new Map<string, Record<string, Record<string, string[]>>>();
    for (const change of data.corrections) {
      if (!change.root_path || !change.relative) continue;
      const root = byRoot.get(change.root_path) ?? {};
      root[change.relative] = { ...(root[change.relative] ?? {}), [change.field]: [change.to] };
      byRoot.set(change.root_path, root);
    }
    const rows: PreviewRow[] = [];
    try {
      for (const [root, changes] of byRoot) {
        const result = await core.editsPreview(root, changes);
        rows.push(...result.items);
      }
      setPreview(rows);
    } catch (error) { toast.error((error as Error).message); }
  };

  const applyCorrections = async () => {
    if (!data || data.kind !== "artist" || !preview) return;
    const byRoot = new Map<string, Record<string, Record<string, string[]>>>();
    for (const change of data.corrections) {
      if (!change.root_path || !change.relative) continue;
      const root = byRoot.get(change.root_path) ?? {};
      root[change.relative] = { ...(root[change.relative] ?? {}), [change.field]: [change.to] };
      byRoot.set(change.root_path, root);
    }
    const activity = actions.startActivity({
      title: `Normalise artist tags · ${data.name}`,
      detail: `${data.corrections.length} suggestion(s)`, root: [...byRoot.keys()].join(", "),
    });
    try {
      let changed = 0;
      for (const [root, changes] of byRoot) {
        changed += (await core.applyEdits(root, changes, null, false, false, {})).changed.length;
      }
      actions.finishActivity(activity, "done");
      toast.success(`Updated ${changed} track(s); backup created`);
      await actions.refreshStats();
      await load();
    } catch (error) {
      actions.appendLog(activity, (error as Error).message);
      actions.finishActivity(activity, "error");
      toast.error((error as Error).message);
    }
  };

  const readLyrics = async () => {
    if (data?.kind !== "track") return;
    const { root_path, relative } = data.track;
    if (!root_path || !relative) return;
    try { setLyrics(await core.lyricsRead(root_path, relative)); }
    catch (error) { toast.error((error as Error).message); }
  };

  const title = profile?.name ?? "Profile";
  const subtitle = profile?.kind === "album" ? `Album · ${profile.artist}`
    : profile?.kind === "track" ? "Track" : "Artist";

  return (
    <Glass className="flex h-full min-h-0 w-full flex-col gap-3 overflow-hidden p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" icon={<ArrowLeft className="size-3.5" />} onClick={closeProfile}>Back</Button>
        <div className="min-w-0">
          <div className="flex items-center gap-2 text-[17px] font-semibold">
            {kind === "artist" ? <UserRound className="size-5 text-accent-hi" />
              : kind === "album" ? <Disc3 className="size-5 text-accent-hi" />
                : <Music2 className="size-5 text-accent-hi" />}
            <span className="truncate" title={title}>{title}</span>
          </div>
          <div className="text-[11px] text-muted">{subtitle}</div>
        </div>
        <div className="ml-auto flex items-center gap-2">
          {busy && <span className="flex items-center gap-1.5 text-[11px] text-muted"><Loader2 className="size-3.5 animate-spin" />{progress || "Loading…"}</span>}
          {kind !== "track" && <Button size="sm" icon={<Sparkles className="size-3.5" />}
            disabled={busy} onClick={() => void fetchExternal()}>Fetch facts</Button>}
          <Button size="sm" variant="subtle" icon={<RefreshCw className="size-3.5" />} onClick={() => void load()}>Reload</Button>
        </div>
      </div>

      {!data ? (
        <div className="grid flex-1 place-items-center text-[12px] text-muted">No profile selected.</div>
      ) : (
        <div className="scroll min-h-0 flex-1 space-y-3 overflow-y-auto pr-1">
          {data.kind === "artist" && (
            <div className="grid gap-3 xl:grid-cols-[280px_minmax(0,1fr)]">
              <div className="space-y-3">
                {data.images.find((image) => image.data_url) && (
                  <img src={data.images.find((image) => image.data_url)?.data_url}
                    alt={`${data.name} artist image`}
                    className="h-44 w-full rounded-xl border border-white/[.08] object-cover" />
                )}
                <section className="space-y-2 rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                  <h3 className="text-[11px] font-semibold uppercase tracking-wide text-faint">Identity</h3>
                  <FactGrid facts={data.facts} />
                  {data.facts.wikidata_id?.startsWith("Q") && (
                    <a href={`https://www.wikidata.org/wiki/${encodeURIComponent(data.facts.wikidata_id)}`}
                      target="_blank" rel="noreferrer"
                      className="inline-flex items-center gap-1 text-[11px] text-accent-hi hover:underline">
                      Wikidata entry <ExternalLink className="size-3" />
                    </a>
                  )}
                </section>
                <Attribution sources={data.sources} images={data.images}
                  fetched_ns={data.sources[0]?.fetched_ns} cached={data.cached} />
              </div>
              <div className="space-y-3">
                {data.bio && <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                  <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-faint">Biography</h3>
                  <p className="whitespace-pre-line text-[12px] leading-relaxed text-muted">{data.bio}</p>
                  {data.facts.wikipedia_url?.startsWith("http") && (
                    <a href={data.facts.wikipedia_url} target="_blank" rel="noreferrer"
                      className="mt-2 inline-flex items-center gap-1 text-[11px] text-accent-hi hover:underline">
                      Read source <ExternalLink className="size-3" />
                    </a>
                  )}
                </section>}
                <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                  <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-faint">Discography</h3>
                  {data.discography.length === 0 ? <p className="text-[11px] text-faint">No cached discography.</p> : (
                    <div className="grid gap-1 sm:grid-cols-2">
                      {data.discography.map((release) => {
                        const inLibrary = release.in_library ?? data.albums.some((album) =>
                          album.name.toLowerCase() === release.title.toLowerCase());
                        const artist = release.library_artist || data.name;
                        return (
                          <div key={`${release.mbid}:${release.title}`}
                            className="flex items-center gap-2 rounded-lg border border-white/[.07] px-2 py-1.5 text-[11px]">
                            {inLibrary ? (
                              <button type="button" onClick={() => actions.openProfile({
                                kind: "album", name: release.title, artist,
                              })} title={`Open ${release.title} profile`}
                                className="min-w-0 flex-1 cursor-pointer truncate text-left hover:text-accent-hi">
                                {release.title}
                              </button>
                            ) : (
                              <span className="min-w-0 flex-1 truncate" title={release.title}>{release.title}</span>
                            )}
                            <span className="text-faint">{release.year || "—"}</span>
                            {release.source_url && (
                              <a href={release.source_url} target="_blank" rel="noreferrer"
                                aria-label={`View ${release.title} source`} title="View source"
                                className="text-accent-hi hover:underline"><ExternalLink className="size-3" /></a>
                            )}
                            <span className={`rounded-full px-1.5 py-0.5 text-[9px] ${inLibrary ? "bg-good/15 text-good" : "bg-white/[.07] text-faint"}`}>
                              {inLibrary ? "In library" : "Missing"}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </section>
                <div className="grid gap-3 lg:grid-cols-2">
                  <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                    <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-faint">Top tracks · local plays</h3>
                    <TrackList tracks={data.top_tracks} onPlay={play} onOpen={openTrack}
                      onLike={(track, liked) => void setLiked(track, liked)} />
                  </section>
                  <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                    <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-faint">Related artists</h3>
                    {data.related_artists.length === 0 ? <p className="text-[11px] text-faint">No local neighbours yet.</p> : (
                      <div className="flex flex-wrap gap-1.5">
                        {data.related_artists.map((item) => (
                          <button key={item.artist} type="button"
                            onClick={() => actions.openProfile({ kind: "artist", name: item.artist })}
                            className="cursor-pointer rounded-full border border-white/10 bg-white/[.04] px-2 py-1 text-[11px] hover:text-accent-hi">
                            {item.artist} <span className="text-faint">{item.reason}</span>
                          </button>
                        ))}
                      </div>
                    )}
                  </section>
                </div>
                {data.corrections.length > 0 && (
                  <section className="space-y-2 rounded-xl border border-warn/20 bg-warn/[.04] p-3">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-[11px] font-semibold uppercase tracking-wide text-warn">Tag correction suggestions · {data.corrections.length}</h3>
                      <Button size="sm" disabled={busy} onClick={() => void previewCorrections()}>Preview changes</Button>
                    </div>
                    <p className="text-[11px] text-muted">Canonical name from cached metadata: <strong>{data.canonical_name}</strong>. Nothing is written until you preview and apply.</p>
                    {preview && (
                      <div className="scroll max-h-56 space-y-1 overflow-y-auto">
                        {preview.map((row) => (
                          <div key={row.path} className="rounded-lg border border-white/[.07] px-2 py-1 text-[11px]">
                            <div className="truncate text-faint" title={row.path}>{row.path}</div>
                            {Object.entries(row.planned).map(([field, values]) => (
                              <div key={field} className="text-muted">{field}: <span className="text-faint">{row.current[field] || "(empty)"}</span> → <span className="text-accent-hi">{values.join(", ")}</span></div>
                            ))}
                            {row.error && <div className="text-bad">{row.error}</div>}
                          </div>
                        ))}
                        <Button size="sm" variant="primary" icon={<Save className="size-3.5" />}
                          disabled={busy || preview.some((row) => row.error)}
                          onClick={() => void applyCorrections()}>Apply with backup &amp; undo</Button>
                      </div>
                    )}
                  </section>
                )}
                {(() => {
                  const target = providerTarget(data.top_tracks);
                  return target.tracks.length ? (
                    <ProviderPanel query={data.name} path={target.path} tracks={target.tracks}
                      onApplied={() => void load()} />
                  ) : null;
                })()}
              </div>
            </div>
          )}

          {data.kind === "album" && (
            <div className="grid gap-3 xl:grid-cols-[280px_minmax(0,1fr)]">
              <div className="space-y-3">
                {data.images.filter((image) => image.data_url).slice(0, 3).map((image, index) => (
                  <img key={`${image.url}:${index}`} src={image.data_url} alt={`${data.name} cover ${index + 1}`}
                    className="h-40 w-full rounded-xl border border-white/[.08] object-cover" />
                ))}
                <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                  <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-faint">Release facts</h3>
                  <FactGrid facts={data.facts} />
                </section>
                <Attribution sources={data.sources} images={data.images} cached={data.cached} />
              </div>
              <div className="space-y-3">
                <div className="flex flex-wrap gap-2 rounded-xl border border-white/[.08] bg-white/[.02] p-3 text-[11px]">
                  <span><strong>{data.tracks.length}</strong> tracks</span>
                  {data.compilation && (
                    <span className="rounded-full bg-warn/15 px-2 py-0.5 text-warn">
                      Compilation · {data.album_artist}
                    </span>
                  )}
                  {Object.entries(data.health).map(([key, value]) => (
                    <span key={key} className="rounded-full bg-white/[.06] px-2 py-0.5 text-muted">
                      {key.replace("missing_", "No ").replace("_", " ")}: <strong>{value}</strong>
                    </span>
                  ))}
                  <Button size="sm" className="ml-auto" onClick={() => viewInLibrary(data.local_tracks)}>Open in library</Button>
                </div>
                <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                  <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-faint">Tracklist</h3>
                  <TrackList tracks={data.local_tracks} onPlay={play} onOpen={openTrack}
                    onLike={(track, liked) => void setLiked(track, liked)} />
                </section>
                <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                  <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-faint">Shared fields</h3>
                  {Object.keys(data.shared).length === 0 ? <p className="text-[11px] text-faint">No fields are identical across every track.</p> : (
                    <FactGrid facts={Object.fromEntries(Object.entries(data.shared).map(
                      ([key, value]) => [key, Array.isArray(value) ? value.join(", ") : value]))} />
                  )}
                </section>
                {(() => {
                  const target = providerTarget(data.local_tracks);
                  return target.tracks.length ? (
                    <ProviderPanel query={`${data.artist} ${data.name}`.trim()}
                      path={target.path} tracks={target.tracks} onApplied={() => void load()} />
                  ) : null;
                })()}
              </div>
            </div>
          )}

          {data.kind === "track" && (
            <div className="grid gap-3 xl:grid-cols-[280px_minmax(0,1fr)]">
              <div className="space-y-3">
                {data.track.has_cover && <p className="text-[11px] text-muted">Cover art is embedded or in the folder.</p>}
                <section className="space-y-2 rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                  <h3 className="text-[11px] font-semibold uppercase tracking-wide text-faint">Taste &amp; playback</h3>
                  <div className="flex items-center gap-2"><RatingStars value={data.track.rating} /></div>
                  <div className="text-[11px] text-muted">{data.track.play_count ?? 0} plays · {data.track.skip_count ?? 0} skips</div>
                  <div className="text-[11px] text-muted">Last played {formatWhen(data.track.last_played_ns)}</div>
                  <LikeButton liked={data.track.liked}
                    onSet={(liked) => void setLiked(data.track, liked)}
                    label={data.track.title || data.track.relative.split("/").pop() || "track"} />
                </section>
              </div>
              <div className="space-y-3">
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="primary" icon={<Play className="size-3.5" />} onClick={() => play([data.track])}>Play</Button>
                  <Button size="sm" icon={<ListMusic className="size-3.5" />} onClick={() => viewInLibrary([data.track])}>Open in library</Button>
                  {data.track.artist && <Button size="sm" onClick={() => actions.openProfile({ kind: "artist", name: data.track.artist })}>Artist profile</Button>}
                  {data.track.album && <Button size="sm" onClick={() => actions.openProfile({ kind: "album", name: data.track.album, artist: data.track.album_artist || data.track.artist })}>Album profile</Button>}
                </div>
                <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                  <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-faint">Local copies · {data.copies.length}</h3>
                  <TrackList tracks={data.copies} onPlay={play} onOpen={openTrack} empty="No other copies." />
                </section>
                <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                  <div className="mb-2 flex items-center justify-between">
                    <h3 className="text-[11px] font-semibold uppercase tracking-wide text-faint">Lyrics</h3>
                    <Button size="sm" onClick={() => void readLyrics()}>Read</Button>
                  </div>
                  {lyrics ? <pre className="scroll max-h-52 overflow-auto whitespace-pre-wrap text-[11.5px] leading-relaxed text-muted">
                    {lyrics.embedded || lyrics.sidecar || "No lyrics found."}
                  </pre> : <p className="text-[11px] text-faint">Lyrics stay local; nothing is fetched automatically.</p>}
                </section>
                <section className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
                  <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-faint">Similar in library</h3>
                  <TrackList tracks={data.similar} onPlay={play} onOpen={openTrack} />
                </section>
              </div>
            </div>
          )}

          <section className="space-y-2 rounded-xl border border-white/[.08] bg-white/[.02] p-3">
            <div className="flex items-center justify-between">
              <h3 className="text-[11px] font-semibold uppercase tracking-wide text-faint">Local notes</h3>
              {data.note.updated_ns > 0 && <span className="text-[10px] text-faint">Saved {formatWhen(data.note.updated_ns)}</span>}
            </div>
            <textarea value={noteDraft} onChange={(event) => setNoteDraft(event.target.value)}
              rows={3} placeholder="Private notes for this profile — never written to tags"
              className="w-full resize-y rounded-lg border border-white/10 bg-white/[.04] px-2.5 py-2 text-[12px] outline-none placeholder:text-faint focus:border-accent-hi/60" />
            <Button size="sm" variant="subtle" icon={<Save className="size-3.5" />}
              disabled={noteDraft === data.note.note} onClick={() => void saveNote()}>Save note</Button>
          </section>
        </div>
      )}
    </Glass>
  );
}
