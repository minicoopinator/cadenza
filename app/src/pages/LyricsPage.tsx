import { Download, Mic2, Search, Undo2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import clsx from "clsx";
import { AlbumGrid } from "../components/AlbumGrid";
import { Button, ConfirmDialog, Empty, Glass, Chip, ViewToggle } from "../components/ui";
import { VirtualTable, type Column, type RowGroup } from "../components/VirtualTable";
import { albumRepresentatives, groupByAlbum } from "../lib/albums";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import { useAlbumCovers } from "../lib/useAlbumCovers";
import { useViewMode } from "../lib/view";
import type { LyricsImportTrack, LyricsInfo, LyricsMode, LyricsState, TagRow } from "../lib/types";

const STATE_LABEL: Record<LyricsState, string> = { none: "—", embedded: "Embedded", lrc: ".lrc", both: "Both" };
const MODES: { id: LyricsMode; label: string; hint: string }[] = [
  { id: "both", label: "Both", hint: "Embedded in the file and as a .lrc next to it" },
  { id: "embed", label: "Embedded", hint: "MP3, FLAC and M4A only" },
  { id: "lrc", label: ".lrc file", hint: "Works for every format" },
];

const SELECTION_KEY = "__lyrics_selection__";

interface ImportTarget {
  key: string;
  label: string;
  rows: TagRow[];
}

export function LyricsPage() {
  const {
    card, tagRows, tagsLoading, loadTags, invalidate, undoOperation, undoLastForCard,
    startActivity, activityLog, setActivityRequest, finishActivity,
  } = useStore();
  const [states, setStates] = useState<Record<string, LyricsState>>({});
  const [query, setQuery] = useState("");
  const { view, setView, columns, cycleColumns } = useViewMode("lyrics-view");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [info, setInfo] = useState<LyricsInfo | null>(null);
  const [text, setText] = useState("");
  const [orig, setOrig] = useState("");
  const [mode, setMode] = useState<LyricsMode>("both");
  const [saving, setSaving] = useState(false);
  const [fetching, setFetching] = useState(false);
  const [confirmImport, setConfirmImport] = useState<ImportTarget | null>(null);
  const [importing, setImporting] = useState<Set<string>>(new Set());
  const [importProgress, setImportProgress] = useState("");
  const [importRequest, setImportRequest] = useState<number | null>(null);

  const reloadStates = () => card ? core.lyricsScan(card).then(setStates).catch((e) => toast.error((e as Error).message)) : undefined;
  useEffect(() => { if (card) { loadTags().catch(() => {}); void reloadStates(); } }, [card]); // eslint-disable-line react-hooks/exhaustive-deps

  const rows = useMemo(() => {
    const q = query.toLowerCase().trim();
    const all = tagRows ?? [];
    return q ? all.filter((r) => `${r.path} ${Object.values(r.tags).join(" ")}`.toLowerCase().includes(q)) : all;
  }, [tagRows, query]);

  const albumGroups = useMemo(() => groupByAlbum(rows), [rows]);
  const representatives = useMemo(() => albumRepresentatives(albumGroups), [albumGroups]);
  const covers = useAlbumCovers(card, representatives, view === "grid");
  const groups = useMemo<RowGroup<TagRow>[]>(() => albumGroups.map((group) => {
    const withLyrics = group.tracks.filter((row) => {
      const state = states[row.path];
      return state !== undefined && state !== "none";
    }).length;
    return {
      key: group.key,
      label: <span className="block truncate">{group.album}<span className="ml-2 font-normal text-muted">{group.artist}</span></span>,
      meta: <span className={clsx(withLyrics === group.tracks.length ? "text-good" : "text-muted")}>{withLyrics} with lyrics</span>,
      rows: group.tracks,
    };
  }), [albumGroups, states]);

  const selectedRows = useMemo(() => (tagRows ?? []).filter((row) => selected.has(row.path)), [tagRows, selected]);
  const selectedAlbumCount = useMemo(() => groupByAlbum(selectedRows).length, [selectedRows]);
  const selectionTarget = useMemo<ImportTarget | null>(() => selectedRows.length ? {
    key: SELECTION_KEY,
    label: `${selectedRows.length} selected track${selectedRows.length === 1 ? "" : "s"}`,
    rows: selectedRows,
  } : null, [selectedRows]);

  const one = selected.size === 1 ? [...selected][0] : null;
  useEffect(() => {
    setInfo(null); setText(""); setOrig("");
    if (!one) return;
    let alive = true;
    core.lyricsRead(card, one).then((r) => {
      if (!alive) return;
      const start = r.sidecar || r.embedded;
      setInfo(r); setText(start); setOrig(start);
      setMode(r.has_sidecar && !r.embedded ? "lrc" : "both");
    }).catch((e) => toast.error((e as Error).message));
    return () => { alive = false; };
  }, [one, card]);

  const dirty = text !== orig;
  const synced = /\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]/.test(text);
  const lines = text ? text.split("\n").length : 0;

  const undo = async (operation?: string) => {
    try {
      const restored = operation ? await undoOperation(operation) : await undoLastForCard();
      toast.success(`Restored ${restored} file${restored === 1 ? "" : "s"}`);
      invalidate(); await loadTags(true); await reloadStates(); if (one) setSelected(new Set([one]));
    } catch (e) { toast.error((e as Error).message); }
  };

  const run = async (changes: Record<string, string>, what: string) => {
    setSaving(true);
    try {
      const r = await core.lyricsApply(card, changes, mode);
      const skipped = Object.keys(r.skipped).length;
      const detail = `${r.changed.length} track${r.changed.length === 1 ? "" : "s"} · skipped ${skipped}`;
      const activity = startActivity(what, { detail, card });
      finishActivity(activity, "done", { operation: r.operation, detail });
      toast.success(`${what}: ${r.changed.length} track${r.changed.length === 1 ? "" : "s"}`, {
        description: skipped ? `${skipped} skipped — ${Object.values(r.skipped)[0]}` : "Backed up first. Lyrics don't affect Build.",
        action: { label: "Undo", onClick: () => void undo(r.operation) },
      });
      invalidate(); await loadTags(true); await reloadStates();
      if (one) setOrig(changes[one] ?? "");
    } catch (e) { toast.error((e as Error).message); } finally { setSaving(false); }
  };

  const fetchOnline = async () => {
    if (!card || !one) return;
    setFetching(true);
    try {
      const r = await core.lyricsFetch(card, one);
      if (!r.found) {
        toast.info("No lyrics found on LRCLIB", { description: `${r.artist ? `${r.artist} — ` : ""}${r.track}` });
        return;
      }
      if (r.instrumental) {
        toast.info("LRCLIB marks this track as instrumental");
      }
      const next = r.synced || r.plain;
      if (!next) {
        toast.info("LRCLIB entry has no lyrics text");
        return;
      }
      setText(next);
      toast.success(r.synced ? "Fetched synced lyrics from LRCLIB" : "Fetched plain lyrics from LRCLIB", {
        description: `${r.artist} — ${r.track}. Review and click Save lyrics.`,
      });
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setFetching(false);
    }
  };

  const runImport = async (target: ImportTarget) => {
    if (!card || !target.rows.length) return;
    setConfirmImport(null);
    setImporting((current) => new Set(current).add(target.key));
    setImportProgress(`Looking up ${target.rows.length} track${target.rows.length === 1 ? "" : "s"}…`);
    const activity = startActivity("Import lyrics", { detail: target.label, card });
    try {
      const tracks: LyricsImportTrack[] = target.rows.map((row) => ({
        path: row.path, title: row.tags.title,
        artist: row.tags.artist || row.tags.albumartist, album: row.tags.album,
      }));
      const report = await core.lyricsImportAlbum(card, tracks, mode,
        (line) => { setImportProgress(line); activityLog(activity, line); },
        (id) => { setImportRequest(id); setActivityRequest(activity, id); });
      const details = [
        report.applied ? `${report.applied} saved` : "",
        report.missing.length ? `${report.missing.length} not found` : "",
        Object.keys(report.skipped).length ? `${Object.keys(report.skipped).length} skipped` : "",
        report.instrumental ? `${report.instrumental} instrumental` : "",
      ].filter(Boolean).join(", ");
      finishActivity(activity, "done", {
        detail: details || `${report.applied} saved`,
        ...(report.operation ? { operation: report.operation } : {}),
      });
      if (report.applied) {
        toast.success(`Imported lyrics for ${target.label}`, {
          description: `${details || `${report.applied} saved`}. Backed up first.`,
          ...(report.operation ? { action: { label: "Undo", onClick: () => void undo(report.operation!) } } : {}),
        });
        invalidate(); await loadTags(true); await reloadStates();
      } else {
        toast.info("No lyrics imported", { description: details || "LRCLIB had no usable matches." });
      }
    } catch (e) {
      const cancelled = (e as { code?: string }).code === "cancelled";
      finishActivity(activity, cancelled ? "cancelled" : "error", { detail: (e as Error).message });
      if (cancelled) toast.info("Lyrics import cancelled");
      else toast.error((e as Error).message);
    } finally {
      setImporting((current) => { const next = new Set(current); next.delete(target.key); return next; });
      setImportRequest(null); setImportProgress("");
    }
  };

  const toggleGroup = (key: string) => setCollapsed((current) => {
    const next = new Set(current);
    if (next.has(key)) next.delete(key); else next.add(key);
    return next;
  });

  const cancelImport = async () => {
    if (importRequest === null) return;
    try { await core.cancel(importRequest); }
    catch (e) { toast.error((e as Error).message); }
  };

  const importButton = useCallback((target: ImportTarget) => {
    const busy = importing.has(target.key);
    const otherBusy = importing.size > 0 && !busy;
    return (
      <div className="flex shrink-0 items-center gap-1">
        {busy && importRequest !== null && (
          <Button size="sm" variant="subtle" onClick={(e) => { e.stopPropagation(); void cancelImport(); }}>Cancel</Button>
        )}
        <Button size="sm" variant="subtle" loading={busy} disabled={otherBusy}
          icon={!busy ? <Download className="size-3.5" /> : undefined}
          title="Look up lyrics for every track on this album at LRCLIB"
          onClick={(e) => { e.stopPropagation(); setConfirmImport(target); }}>
          {busy ? "Importing lyrics…" : "Import lyrics"}
        </Button>
      </div>
    );
  }, [importing, importRequest, cancelImport]);

  const renderGroup = useCallback((group: RowGroup<TagRow>) => importButton({
    key: group.key,
    label: group.rows[0]?.tags.album || "this album",
    rows: group.rows,
  }), [importButton]);

  const gridAlbums = useMemo(() => albumGroups.map((group) => {
    const withLyrics = group.tracks.filter((row) => {
      const state = states[row.path];
      return state !== undefined && state !== "none";
    }).length;
    const target: ImportTarget = { key: group.key, label: group.album, rows: group.tracks };
    return {
      key: group.key,
      title: group.album,
      subtitle: group.artist,
      tracks: group.tracks,
      cover: covers[group.tracks[0]?.path ?? ""] ?? null,
      badge: <span className={clsx(withLyrics === group.tracks.length ? "text-good" : "text-muted")}>
        {withLyrics}/{group.tracks.length} with lyrics
      </span>,
      actions: importButton(target),
    };
  }), [albumGroups, states, covers, importButton]);

  const cols: Column<TagRow>[] = [
    { key: "n", header: "#", width: "52px", render: (r) => {
      const disc = r.tags.discnumber && r.tags.discnumber !== "1" ? `${r.tags.discnumber}.` : "";
      return <span className="tabular-nums text-faint">{disc}{r.tags.tracknumber || "—"}</span>;
    } },
    { key: "t", header: "Title", width: "2fr", render: (r) => <span className="font-medium">{r.tags.title || r.path.split("/").pop()}</span> },
    { key: "a", header: "Artist", width: "1.3fr", render: (r) => <span className="text-muted">{r.tags.artist}</span> },
    { key: "l", header: "Lyrics", width: "90px", render: (r) => {
      const s = states[r.path] ?? "none";
      return <span className={clsx("text-[12px]", s === "none" ? "text-faint" : "text-good")}>{STATE_LABEL[s]}</span>;
    } },
  ];

  return (
    <div className="flex h-full min-h-0 gap-4">
      <Glass className="flex min-w-0 flex-1 flex-col p-5">
        <div className="mb-3 flex items-center justify-between gap-3">
          <h1 className="text-[22px] font-semibold">Lyrics</h1>
          <div className="flex items-center gap-3">
            <span className="text-[12px] text-muted">{tagRows ? `${Object.values(states).filter((s) => s !== "none").length.toLocaleString()} of ${tagRows.length.toLocaleString()} have lyrics` : ""}</span>
            <ViewToggle value={view} columns={columns} onChange={setView} onCycleColumns={cycleColumns} />
          </div>
        </div>
        <div className="relative mb-3">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
          <input className="input !pl-9" placeholder="Search title, artist, album or path" value={query} onChange={(e) => setQuery(e.target.value)} />
        </div>
        {importProgress && <div className="mb-2 truncate rounded-lg bg-white/[.04] px-3 py-1.5 text-[11.5px] text-muted">{importProgress}</div>}
        {!card ? <Empty icon={<Mic2 className="size-6" />} title="Choose a card first" hint="Pick your SD card above to edit lyrics." /> :
          tagsLoading && !tagRows ? <div className="flex flex-col gap-2">{Array.from({ length: 9 }, (_, i) => <div key={i} className="skeleton h-9" />)}</div> :
            view === "list" ? (
              <VirtualTable rows={rows} columns={cols} rowId={(r) => r.path} selected={selected} onSelect={setSelected}
                groups={groups} collapsed={collapsed} onToggleGroup={toggleGroup} renderGroup={renderGroup}
                empty={<Empty icon={<Mic2 className="size-6" />} title="No music found" />} />
            ) : (
              <AlbumGrid
                albums={gridAlbums}
                columns={columns}
                getPath={(r) => r.path}
                selected={selected}
                onSelect={setSelected}
                renderTrack={(r) => (
                  <>
                    <span className="font-medium">{r.tags.title || r.path.split("/").pop()}</span>
                    {r.tags.tracknumber && <span className="ml-1.5 tabular-nums text-faint">#{r.tags.tracknumber}</span>}
                  </>
                )}
                renderTrackMeta={(r) => {
                  const state = states[r.path] ?? "none";
                  return <span className={clsx("shrink-0 text-[11px]", state === "none" ? "text-faint" : "text-good")}>{STATE_LABEL[state]}</span>;
                }}
                empty={<Empty icon={<Mic2 className="size-6" />} title="No music found" />}
              />
            )}
        <div className="mt-3 text-[12px] text-faint">
          Click <strong>+</strong> on an album to select it (or several), then use <strong>Import lyrics</strong> in the sidebar.
          The player doesn't display lyrics yet — they're stored in standard places so they'll show up once it can.
        </div>
      </Glass>

      <Glass className="flex w-[440px] shrink-0 flex-col">
        <div className="flex min-h-0 flex-1 flex-col gap-3 p-5">
          <div className="flex items-baseline justify-between gap-2">
            <h2 className="text-[15px] font-semibold">{one ? (info ? "Lyrics" : "Loading…") : selected.size > 1 ? "Import lyrics" : "Edit lyrics"}</h2>
            <div className="flex items-center gap-2">
              {one && info && (
                <Button size="sm" variant="subtle" loading={fetching} icon={<Download className="size-3.5" />} onClick={() => void fetchOnline()}>
                  Fetch LRCLIB
                </Button>
              )}
              <span className="text-[12px] text-muted">{selected.size === 0 ? "Select a track" : selected.size > 1 ? `${selected.size} tracks · ${selectedAlbumCount} album${selectedAlbumCount === 1 ? "" : "s"}` : `${lines} line${lines === 1 ? "" : "s"}`}</span>
            </div>
          </div>
          {selected.size > 1 ? (
            <div className="flex flex-1 flex-col items-center justify-center gap-4 px-1 text-center text-[13px] text-muted">
              <div>
                <p className="font-medium text-text">Bulk import lyrics</p>
                <p className="mt-1">
                  {selected.size} track{selected.size === 1 ? "" : "s"} from {selectedAlbumCount} album{selectedAlbumCount === 1 ? "" : "s"} selected.
                  Look them all up on LRCLIB and save the matches in one undoable operation.
                </p>
              </div>
              {selectionTarget && (importing.has(SELECTION_KEY) && importRequest !== null ? (
                <Button variant="subtle" onClick={() => void cancelImport()}>Cancel import</Button>
              ) : (
                <Button variant="primary" icon={<Download className="size-4" />} disabled={importing.size > 0}
                  onClick={() => setConfirmImport(selectionTarget)}>
                  Import lyrics for {selected.size} tracks
                </Button>
              ))}
              <p className="max-w-[330px] text-[11.5px] text-faint">
                Uses the current save mode (<strong>{MODES.find((m) => m.id === mode)?.label}</strong>).
                Track metadata is sent to lrclib.net. Existing lyrics are backed up and can be undone.
              </p>
            </div>
          ) : (
            <>
              <textarea
                className="input scroll min-h-0 flex-1 resize-none font-mono !text-[12.5px] leading-relaxed" spellCheck={false}
                disabled={!one || !info} value={text} onChange={(e) => setText(e.target.value)}
                placeholder={one ? "Paste plain or synced (.lrc) lyrics here…\n\n[00:12.40] First line\n[00:16.80] Second line" : ""}
              />
              <div className="flex flex-wrap gap-2">
                {info && <Chip label="Format" value={text ? (synced ? "Synced (LRC)" : "Plain text") : "None"} tone={synced ? "good" : undefined} />}
                {info?.has_sidecar && <Chip label="File" value=".lrc present" />}
                {info?.embedded && <Chip label="Tag" value="embedded" />}
              </div>
              <div className="flex gap-1.5 rounded-xl bg-white/[.04] p-1" role="radiogroup" aria-label="Where to save">
                {MODES.map((m) => (
                  <button key={m.id} role="radio" aria-checked={mode === m.id} title={m.hint} onClick={() => setMode(m.id)}
                    className={clsx("flex-1 cursor-pointer rounded-lg px-2 py-1.5 text-[12.5px] transition", mode === m.id ? "bg-accent/30 text-text" : "text-muted hover:text-text")}>
                    {m.label}
                  </button>
                ))}
              </div>
            </>
          )}
        </div>
        <div className="flex gap-2.5 border-t border-white/[.08] p-4">
          <Button className="flex-1" variant="primary" size="lg" loading={saving} disabled={!one || !info || !dirty} onClick={() => void run({ [one!]: text }, "Saved lyrics")}>Save lyrics</Button>
          <Button size="lg" icon={<Undo2 className="size-4" />} onClick={() => void undo()}>Undo</Button>
        </div>
      </Glass>

      <ConfirmDialog open={confirmImport !== null} onOpenChange={(open) => { if (!open) setConfirmImport(null); }} confirm="Import lyrics"
        title={`Import lyrics for ${confirmImport?.label ?? "these tracks"}?`}
        body={<>Looks up all {confirmImport?.rows.length ?? 0} tracks on LRCLIB and saves synced or plain lyrics using the current mode (<strong>{MODES.find((m) => m.id === mode)?.label}</strong>). Track metadata is sent to lrclib.net. Existing lyrics are replaced, but originals are backed up and can be undone.</>}
        onConfirm={() => { if (confirmImport) void runImport(confirmImport); }} />
    </div>
  );
}
