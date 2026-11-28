import clsx from "clsx";
import {
  AlertTriangle, CheckCircle2, Eye, FolderTree, Layers3, Play, RotateCcw,
  Save, Search, Sparkles,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import type { FieldRegistry, Track } from "../lib/types";
import { Button, formatDuration } from "../components/ui";

type Job = { id: number; field: string; value: string; clear: boolean };
type PreviewItem = {
  path: string;
  current: Record<string, string>;
  planned: Record<string, string[]>;
  error: string | null;
};

const STEPS = ["Scope", "Job", "Preview", "Run", "Review"] as const;
const RECIPES: Array<{ label: string; field: string; clear: boolean }> = [
  { label: "Genre", field: "genre", clear: false },
  { label: "Album artist", field: "albumartist", clear: false },
  { label: "Release date", field: "date", clear: false },
  { label: "Clear comment", field: "comment", clear: true },
];

function jobValue(job: Job): string | string[] {
  if (job.clear) return [];
  const values = job.value.split(";").map((item) => item.trim()).filter(Boolean);
  return values.length > 1 ? values : (values[0] ?? "");
}

function plannedChanges(tracks: Track[], jobs: Job[]): Map<string, Record<string, Record<string, string | string[]>>> {
  const byRoot = new Map<string, Record<string, Record<string, string | string[]>>>();
  for (const track of tracks) {
    const root = track.root_path;
    if (!root || !track.relative) continue;
    const files = byRoot.get(root) ?? {};
    const fields = files[track.relative] ?? {};
    for (const job of jobs) {
      if (job.clear || job.value.trim()) fields[job.field] = jobValue(job);
    }
    files[track.relative] = fields;
    byRoot.set(root, files);
  }
  return byRoot;
}

export function BatchDeskPage() {
  const {
    libraryKind, roots, selection, selectionTracks, history, refreshHistory, refreshStats,
    startActivity, appendLog, finishActivity, undoOperation,
    setSelection, setRootId: setCatalogRoot, setPage,
  } = useStore();
  const [registry, setRegistry] = useState<FieldRegistry | null>(null);
  const [scope, setScope] = useState<"selection" | "filters">("filters");
  const [rootId, setRootId] = useState<number | "all">("all");
  const [query, setQuery] = useState("");
  const [artist, setArtist] = useState("");
  const [album, setAlbum] = useState("");
  const [genre, setGenre] = useState("");
  const [tracks, setTracks] = useState<Track[]>([]);
  const [jobs, setJobs] = useState<Job[]>([{ id: 1, field: "genre", value: "", clear: false }]);
  const [preview, setPreview] = useState<PreviewItem[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [runReport, setRunReport] = useState<{ changed: number; skipped: number } | null>(null);
  const [step, setStep] = useState(0);

  useEffect(() => {
    let alive = true;
    void core.fieldRegistry(libraryKind).then((value) => { if (alive) setRegistry(value); });
    void refreshHistory();
    return () => { alive = false; };
  }, [libraryKind, refreshHistory]);

  const writable = useMemo(() => registry?.groups.flatMap((group) => group.fields)
    .filter((field) => field.writable) ?? [], [registry]);

  const rootLabels = useMemo(() => new Map(roots.map((root) => [
    root.id, root.label || root.path.split(/[\\/]/).filter(Boolean).pop() || `Root ${root.id}`,
  ])), [roots]);

  const scopeStats = useMemo(() => ({
    roots: new Set(tracks.map((track) => track.root_path)).size,
    artists: new Set(tracks.map((track) => track.artist || track.album_artist).filter(Boolean)).size,
    albums: new Set(tracks.map((track) => `${track.album_artist || track.artist}|${track.album}`)
      .filter((key) => key.split("|")[1])).size,
    duration: tracks.reduce((sum, track) => sum + (track.duration_ms ?? 0), 0),
  }), [tracks]);

  const gaps = useMemo(() => {
    const counts = { genre: 0, date: 0, albumartist: 0, cover: 0, lyrics: 0 };
    for (const track of tracks) {
      if (!track.genre) counts.genre++;
      if (!track.date && !track.year) counts.date++;
      if (!track.album_artist) counts.albumartist++;
      if (!track.has_cover) counts.cover++;
      if (!track.has_lyrics) counts.lyrics++;
    }
    return [
      { field: "genre" as string | null, label: "Missing genre", count: counts.genre },
      { field: "date" as string | null, label: "Missing release date", count: counts.date },
      { field: "albumartist" as string | null, label: "Missing album artist", count: counts.albumartist },
      { field: null, label: "Missing cover art", count: counts.cover },
      { field: null, label: "Missing lyrics", count: counts.lyrics },
    ];
  }, [tracks]);

  const stageField = (field: string) => {
    setStep(1);
    if (jobs.some((job) => job.field === field && !job.clear)) return;
    setJobs((items) => [...items, {
      id: Math.max(0, ...items.map((item) => item.id)) + 1, field, value: "", clear: false,
    }]);
    toast.success(`${field} staged — enter a value, then preview the write`);
  };

  const applyRecipe = (field: string, clear: boolean) => {
    setJobs([{ id: 1, field, value: "", clear }]);
    setStep(1);
  };

  const openInLibrary = (track: Track) => {
    setCatalogRoot(track.root_id);
    setSelection([track]);
    setPage("library");
  };

  const buildScope = async () => {
    setBusy(true);
    setPreview(null); setRunReport(null);
    try {
      const found = scope === "selection"
        ? selection.map((path) => selectionTracks[path]).filter(Boolean)
        : (await core.query({
            library_kind: libraryKind,
            ...(rootId === "all" ? {} : { root_id: rootId }),
            ...(query ? { q: query } : {}),
            ...(artist ? { artist } : {}),
            ...(album ? { album } : {}),
            ...(genre ? { genre } : {}),
            page_size: 500,
          })).items;
      setTracks(found);
      setStep(found.length ? 1 : 0);
      toast.success(`${found.length} track(s) in scope`);
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const makePreview = async () => {
    if (!tracks.length) return;
    setBusy(true);
    try {
      const changes = plannedChanges(tracks, jobs);
      if (!changes.size) { toast.error("Add at least one field value or clear action"); return; }
      const groups = await Promise.all([...changes].map(async ([path, fields]) =>
        (await core.editsPreview(path, fields)).items));
      setPreview(groups.flat());
      setRunReport(null);
      setStep(2);
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const run = async () => {
    if (!preview) return;
    const changes = plannedChanges(tracks, jobs);
    const id = startActivity({
      title: "Batch Desk job",
      detail: `${tracks.length} track(s) · ${jobs.length} field job(s)`,
      root: changes.size === 1 ? [...changes.keys()][0] : `${changes.size} roots`,
    });
    setBusy(true);
    try {
      let changed = 0; let skipped = 0;
      for (const [path, fields] of changes) {
        const result = await core.applyEdits(path, fields, null, false, false, {});
        changed += result.changed.length;
        skipped += Object.keys(result.skipped).length;
        for (const line of Object.values(result.skipped)) appendLog(id, String(line));
      }
      finishActivity(id, skipped ? "done" : "done");
      setRunReport({ changed, skipped });
      setStep(3);
      await Promise.all([refreshStats(), refreshHistory()]);
      toast.success(`Applied to ${changed} track(s) · backups saved`);
    } catch (error) {
      appendLog(id, (error as Error).message);
      finishActivity(id, "error");
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const visiblePreview = (preview ?? []).filter((row) => row.error ||
    Object.entries(row.planned).some(([field, values]) =>
      JSON.stringify(values) !== JSON.stringify(row.current[field] ? [row.current[field]] : [])));

  return (
    <div className="glass flex h-full min-h-0 flex-col gap-3 overflow-hidden p-4">
      <div className="flex items-start gap-3">
        <div className="grid size-10 place-items-center rounded-xl bg-accent/25 text-accent-hi">
          <Layers3 className="size-5" />
        </div>
        <div className="min-w-0 flex-1">
          <h1 className="text-[16px] font-semibold">Batch Desk</h1>
          <p className="text-[12px] text-muted">Scope, build a job, preview every write, then run and review with undo.</p>
        </div>
      </div>
      <div className="flex flex-wrap gap-1" aria-label="Batch job steps">
        {STEPS.map((label, index) => (
          <button key={label} type="button" onClick={() => index <= step && setStep(index)}
            className={clsx("cursor-pointer rounded-lg px-2.5 py-1 text-[11px] transition",
              index === step ? "bg-accent/30 text-text" : index < step ? "bg-white/[.08] text-muted" : "text-faint")}>
            {index + 1}. {label}
          </button>
        ))}
      </div>

      {tracks.length > 0 && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-5">
          {[
            ["Tracks", tracks.length],
            ["Roots", scopeStats.roots],
            ["Artists", scopeStats.artists],
            ["Albums", scopeStats.albums],
            ["Duration", formatDuration(scopeStats.duration)],
          ].map(([label, value]) => (
            <div key={String(label)} className="rounded-xl border border-white/[.08] bg-white/[.03] px-3 py-2">
              <div className="text-[9.5px] font-semibold uppercase tracking-[.12em] text-faint">{label}</div>
              <div className="text-[13px] font-semibold tabular-nums">{value}</div>
            </div>
          ))}
        </div>
      )}

      <div className="scroll grid min-h-0 flex-1 grid-cols-1 gap-3 overflow-y-auto lg:grid-cols-[minmax(260px,340px)_1fr]">
        <div className="space-y-3">
          <section className="rounded-xl border border-white/[.08] p-3">
            <h2 className="mb-2 text-[12px] font-semibold">1 · Scope</h2>
            <div className="mb-2 flex gap-1 rounded-lg bg-white/[.05] p-0.5">
              {(["filters", "selection"] as const).map((value) => (
                <button key={value} type="button" onClick={() => setScope(value)}
                  className={clsx("flex-1 cursor-pointer rounded-md px-2 py-1 text-[11px] capitalize",
                    scope === value ? "bg-accent/30 text-text" : "text-muted")}>
                  {value === "selection" ? `Work set (${selection.length})` : "Filters"}
                </button>
              ))}
            </div>
            {scope === "filters" ? (
              <div className="space-y-1.5">
                <select value={rootId} onChange={(event) => setRootId(
                  event.target.value === "all" ? "all" : Number(event.target.value))}
                  aria-label="Batch root"
                  className="w-full cursor-pointer rounded-lg border border-white/10 bg-white/[.05] px-2 py-1.5 text-[12px]">
                  <option value="all">All {libraryKind} roots</option>
                  {roots.filter((root) => root.kind === libraryKind).map((root) => (
                    <option key={root.id} value={root.id}>{root.label || root.path}</option>
                  ))}
                </select>
                {[[query, setQuery, "Search"], [artist, setArtist, "Artist"],
                  [album, setAlbum, "Album"], [genre, setGenre, "Genre"]].map(
                    ([value, setter, label]) => (
                      <input key={label as string} value={value as string}
                        onChange={(event) => (setter as (text: string) => void)(event.target.value)}
                        placeholder={label as string} aria-label={`Batch ${label as string}`}
                        className="w-full rounded-lg border border-white/10 bg-white/[.05] px-2 py-1.5 text-[12px] outline-none placeholder:text-faint focus:border-accent-hi/60" />
                    ))}
              </div>
            ) : (
              <p className="text-[11px] text-muted">Uses the current work set from the library, including cross-root selections.</p>
            )}
            <Button className="mt-2 w-full" disabled={busy} icon={<Search className="size-4" />}
              onClick={() => void buildScope()}>Build scope</Button>
            <div className="mt-2 text-[11px] text-faint">
              {tracks.length ? `${tracks.length} track(s) · ${formatDuration(tracks.reduce((sum, track) => sum + (track.duration_ms ?? 0), 0))}` : "No scope built yet"}
            </div>
          </section>

          <section className="rounded-xl border border-white/[.08] p-3">
            <h2 className="mb-2 text-[12px] font-semibold">2 · Job</h2>
            {jobs.map((job, index) => (
              <div key={job.id} className="mb-2 rounded-lg border border-white/[.08] p-2">
                <select value={job.field} onChange={(event) => setJobs((items) => items.map(
                  (item) => item.id === job.id ? { ...item, field: event.target.value } : item))}
                  aria-label={`Job ${index + 1} field`}
                  className="mb-1 w-full cursor-pointer rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 text-[11.5px]">
                  {writable.map((field) => <option key={field.name} value={field.name}>{field.label}</option>)}
                </select>
                <div className="flex items-center gap-1.5">
                  <input value={job.value} disabled={job.clear} onChange={(event) => setJobs((items) => items.map(
                    (item) => item.id === job.id ? { ...item, value: event.target.value } : item))}
                    placeholder="New value, or a; b for multi-value"
                    aria-label={`Job ${index + 1} value`}
                    className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 text-[11.5px] outline-none placeholder:text-faint focus:border-accent-hi/60" />
                  <label className="flex cursor-pointer items-center gap-1 text-[10.5px] text-muted">
                    <input type="checkbox" checked={job.clear} onChange={(event) => setJobs((items) => items.map(
                      (item) => item.id === job.id ? { ...item, clear: event.target.checked } : item))}
                      className="accent-current" /> Clear
                  </label>
                </div>
              </div>
            ))}
            <div className="mb-2 border-t border-white/[.08] pt-2">
              <div className="mb-1.5 flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wide text-faint">
                <Sparkles className="size-3.5" /> Quick jobs
              </div>
              <div className="flex flex-wrap gap-1">
                {RECIPES.map((recipe) => (
                  <button key={recipe.field} type="button"
                    onClick={() => applyRecipe(recipe.field, recipe.clear)}
                    className="cursor-pointer rounded-lg border border-white/[.08] bg-white/[.04] px-2 py-1 text-[11px] text-muted transition hover:border-accent-hi/40 hover:text-text">
                    {recipe.clear ? recipe.label : `Set ${recipe.label}`}
                  </button>
                ))}
              </div>
            </div>
            <div className="flex gap-2">
              <Button className="flex-1" onClick={() => setJobs((items) => [...items, {
                id: Math.max(0, ...items.map((item) => item.id)) + 1, field: writable[0]?.name ?? "genre",
                value: "", clear: false,
              }])}>Add field</Button>
              {jobs.length > 1 && <Button onClick={() => setJobs((items) => items.slice(0, -1))}>Remove</Button>}
            </div>
            <Button variant="primary" className="mt-2 w-full" disabled={busy || !tracks.length}
              icon={<Eye className="size-4" />} onClick={() => void makePreview()}>Preview writes</Button>
          </section>
        </div>

        <div className="space-y-3">
          <section className="rounded-xl border border-white/[.08] p-3">
            <h2 className="mb-2 text-[12px] font-semibold">3 · Preview</h2>
            {!preview && <p className="text-[12px] text-muted">Build a scope and job, then preview. Nothing is written until you run.</p>}
            {preview && (
              <>
                <div className="mb-2 flex flex-wrap gap-2 text-[11px] text-muted">
                  <span>{visiblePreview.length} change(s)</span>
                  <span>{preview.filter((row) => row.error).length} validation error(s)</span>
                  <span>{tracks.length - visiblePreview.length} unchanged</span>
                </div>
                <div className="scroll max-h-[340px] space-y-1 overflow-y-auto">
                  {visiblePreview.slice(0, 200).map((row) => (
                    <div key={row.path} className="rounded-lg border border-white/[.07] px-2 py-1.5 text-[11px]">
                      <div className="truncate text-muted" title={row.path}>{row.path}</div>
                      {row.error ? <div className="text-bad">{row.error}</div> : (
                        <div className="mt-0.5 flex flex-wrap gap-x-3 gap-y-0.5">
                          {Object.entries(row.planned).map(([field, values]) => (
                            <span key={field}>
                              <span className="text-faint">{field}:</span>{" "}
                              <span className="line-through">{row.current[field] || "∅"}</span> →{" "}
                              <span className="text-accent-hi">{values.length ? values.join("; ") : "∅"}</span>
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
                {visiblePreview.length > 200 && <p className="mt-1 text-[11px] text-faint">Showing the first 200 changes.</p>}
                <Button variant="primary" className="mt-2" disabled={busy || !visiblePreview.length}
                  icon={<Play className="size-4" />} onClick={() => void run()}>Run job with backup</Button>
              </>
            )}
          </section>

          <section className="rounded-xl border border-white/[.08] p-3">
            <div className="mb-2 flex items-center justify-between gap-2">
              <h2 className="text-[12px] font-semibold">Scope insights</h2>
              <span className="text-[10px] text-faint">stage a field job</span>
            </div>
            {!tracks.length ? (
              <p className="text-[12px] text-muted">Build a scope to see which fields need attention and review the exact files in it.</p>
            ) : (
              <>
                <div className="grid gap-2 sm:grid-cols-2">
                  {gaps.map((gap) => (
                    <div key={gap.label} className="flex items-center gap-2 rounded-lg border border-white/[.07] px-2 py-1.5 text-[11px]">
                      <AlertTriangle className={`size-3.5 shrink-0 ${gap.count ? "text-warn" : "text-good"}`} />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-muted">{gap.label}</div>
                        <div className="tabular-nums text-faint">{gap.count} of {tracks.length}</div>
                      </div>
                      {gap.field && <Button size="sm" onClick={() => stageField(gap.field as string)}>Stage</Button>}
                    </div>
                  ))}
                </div>
                <div className="mt-2 flex items-center gap-2 border-t border-white/[.08] pt-2 text-[10.5px] text-faint">
                  <CheckCircle2 className="size-3.5" />
                  Cover and lyrics are edited in the Inspector; clicking a scope track carries the selection into the Library.
                </div>
              </>
            )}
          </section>

          <div className="grid gap-3 2xl:grid-cols-2">
            <section className="rounded-xl border border-white/[.08] p-3">
              <h2 className="mb-2 text-[12px] font-semibold">Scope tracks</h2>
              {!tracks.length ? (
                <p className="text-[12px] text-muted">No scope built yet.</p>
              ) : (
                <div className="scroll max-h-[230px] space-y-1 overflow-y-auto">
                  {tracks.slice(0, 150).map((track) => (
                    <button key={track.path} type="button" onClick={() => openInLibrary(track)}
                      title={`${track.path}\nClick to review in the Library`}
                      className="flex w-full cursor-pointer items-center gap-2 rounded-lg border border-white/[.07] px-2 py-1.5 text-left text-[11px] transition hover:bg-white/[.05]">
                      <FolderTree className="size-3.5 shrink-0 text-faint" />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-text">{track.title || track.relative.split("/").pop()}</span>
                        <span className="block truncate text-faint">{track.artist || "Unknown artist"} · {track.album || "No album"}</span>
                      </span>
                      <span className="shrink-0 truncate text-[10px] text-faint" title={track.root_path}>
                        {rootLabels.get(track.root_id) ?? `Root ${track.root_id}`}
                      </span>
                    </button>
                  ))}
                </div>
              )}
              {tracks.length > 150 && <p className="mt-1 text-[10.5px] text-faint">Showing the first 150 scope tracks.</p>}
            </section>

            <section className="rounded-xl border border-white/[.08] p-3">
              <h2 className="mb-2 text-[12px] font-semibold">4–5 · Run & review</h2>
              {runReport && (
                <p className="mb-2 text-[12px]">Updated <strong>{runReport.changed}</strong> track(s), skipped {runReport.skipped}. Every run has a backup.</p>
              )}
              {history.length === 0 && <p className="text-[12px] text-muted">Previous operations will appear here.</p>}
              <div className="scroll max-h-[260px] space-y-1 overflow-y-auto">
                {history.slice(0, 40).map((entry) => (
                  <div key={entry.id} className="flex items-center gap-2 rounded-lg border border-white/[.07] px-2 py-1.5 text-[11px]">
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-muted" title={entry.root}>{entry.root || "Backup"}</div>
                      <div className="text-faint">{entry.files} file(s) · {entry.covers} cover(s)</div>
                    </div>
                    <Button size="sm" icon={<RotateCcw className="size-3.5" />}
                      onClick={() => void undoOperation(entry.id).then(() => refreshHistory())}>Undo</Button>
                  </div>
                ))}
              </div>
              <div className="mt-2 flex items-center gap-2 text-[11px] text-faint">
                <Save className="size-3.5" /> Negative numbers, clears and malformed values are rejected before any file is touched.
              </div>
            </section>
          </div>
        </div>
      </div>
    </div>
  );
}
