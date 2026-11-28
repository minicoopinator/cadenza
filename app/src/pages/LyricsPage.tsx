import { AudioLines, Download, RefreshCw, Save, Search, Sparkles } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { VirtualTable, type Column } from "../components/VirtualTable";
import { Button, Empty, Glass, formatDuration } from "../components/ui";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import type { LyricsInfo, LyricsMode, LyricsState, LrclibResult } from "../lib/types";

interface Row {
  path: string;
  state: LyricsState;
  duration_ms: number | null;
  title: string;
  artist: string;
}

const STATE_LABELS: Record<LyricsState, string> = {
  none: "—", embedded: "Embedded", lrc: ".lrc", both: "Both",
};

export function LyricsPage() {
  const { roots, refreshStats, startActivity, appendLog, finishActivity } = useStore();
  const root = roots[0] ?? null;
  const [rows, setRows] = useState<Row[]>([]);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [info, setInfo] = useState<LyricsInfo | null>(null);
  const [draft, setDraft] = useState("");
  const [mode, setMode] = useState<LyricsMode>("both");
  const [hit, setHit] = useState<LrclibResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);

  const scan = useCallback(async () => {
    if (!root) return;
    setBusy(true);
    try {
      const states = await core.lyricsScan(root.path);
      const page = await core.query({ page_size: 50000, sort: "path", root_id: root.id });
      setRows(page.items.map((track) => ({
        path: track.relative,
        state: states[track.relative] ?? "none",
        duration_ms: track.duration_ms,
        title: track.title || track.relative.split("/").pop() || "",
        artist: track.artist,
      })));
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  }, [root]);

  useEffect(() => { void scan(); }, [scan, revision]);

  useEffect(() => {
    setInfo(null);
    setDraft("");
    setHit(null);
    if (!root || selected.size !== 1) return;
    const path = [...selected][0];
    void core.lyricsRead(root.path, path).then((result) => {
      setInfo(result);
      setDraft(result.embedded || result.sidecar || "");
    }).catch((error) => toast.error((error as Error).message));
  }, [root, selected]);

  const shown = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter((row) => `${row.title} ${row.artist} ${row.path}`.toLowerCase().includes(needle));
  }, [rows, filter]);

  const columns = useMemo<Column<Row>[]>(() => [
    { key: "title", header: "Title", width: "2fr", render: (row) => row.title },
    { key: "artist", header: "Artist", width: "1.4fr", render: (row) => row.artist },
    { key: "state", header: "Lyrics", width: "90px", render: (row) => STATE_LABELS[row.state] },
    { key: "duration", header: "Time", width: "70px", align: "right", render: (row) => formatDuration(row.duration_ms ?? 0) },
  ], []);

  const save = async () => {
    if (!root || selected.size !== 1) return;
    const path = [...selected][0];
    try {
      const result = await core.lyricsApply(root.path, { [path]: draft }, mode);
      toast.success(result.changed.length ? "Lyrics saved" : `Not saved: ${Object.values(result.skipped)[0] ?? "unsupported"}`);
      setRevision((value) => value + 1);
      void refreshStats();
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const fetch = async () => {
    if (!root || selected.size !== 1) return;
    setBusy(true);
    try {
      setHit(await core.lyricsFetch(root.path, [...selected][0]));
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const importMissing = async () => {
    if (!root) return;
    const missing = rows.filter((row) => row.state === "none");
    if (!missing.length) { toast.info("No tracks are missing lyrics"); return; }
    const id = startActivity({ title: "Importing lyrics", detail: `${missing.length} track(s) from LRCLIB`, root: root.path });
    try {
      const report = await core.lyricsImportAlbum(
        root.path,
        missing.map((row) => ({ path: row.path, title: row.title, artist: row.artist })),
        mode,
        { onProgress: (line) => appendLog(id, line) },
      );
      finishActivity(id, "done", report.operation ?? undefined);
      setRevision((value) => value + 1);
      void refreshStats();
      toast.success(`Applied ${report.applied}, no match ${report.missing.length}, failed ${Object.keys(report.failed).length}`);
    } catch (error) {
      appendLog(id, (error as Error).message);
      finishActivity(id, "error");
      toast.error((error as Error).message);
    }
  };

  if (!root) {
    return <Glass className="grid h-full place-items-center"><Empty icon={<AudioLines className="size-6" />}
      title="Add a library folder first" hint="Scan a folder on the Library page, then manage its lyrics here." /></Glass>;
  }

  return (
    <Glass className="flex h-full flex-col gap-3 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-[18px] font-semibold"><AudioLines className="size-5 text-accent-hi" />Lyrics</h1>
          <p className="text-[12px] text-muted">Embedded text, .lrc sidecars, and opt-in LRCLIB lookup</p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
            <input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Filter tracks…" aria-label="Filter tracks"
              className="w-[210px] rounded-xl border border-white/10 bg-white/[.05] py-2 pl-8 pr-3 text-[12.5px] outline-none placeholder:text-faint focus:border-accent-hi/60" />
          </div>
          <Button icon={<RefreshCw className={`size-4 ${busy ? "animate-spin" : ""}`} />} onClick={() => setRevision((value) => value + 1)}>Refresh</Button>
          <Button variant="primary" icon={<Download className="size-4" />} disabled={busy} onClick={() => void importMissing()}>Import missing</Button>
        </div>
      </div>

      <div className="flex min-h-0 flex-1 gap-3">
        <div className="flex min-w-0 flex-1 flex-col rounded-xl border border-white/[.08]">
          <VirtualTable rows={shown} columns={columns} rowId={(row) => row.path} selected={selected} onSelect={setSelected}
            empty={<Empty icon={<Search className="size-6" />} title="No tracks" hint={busy ? "Reading lyrics…" : "Scan your library first."} />} />
        </div>

        <div className="scroll flex w-[360px] shrink-0 flex-col gap-2 overflow-y-auto rounded-xl border border-white/[.08] bg-white/[.025] p-3">
          <div className="text-[13px] font-semibold">{selected.size === 1 ? [...selected][0] : "Select one track"}</div>
          {info && <div className="flex flex-wrap gap-1.5 text-[11px] text-muted">
            <span className="rounded-md bg-white/[.07] px-1.5 py-0.5">{info.embedded ? "embedded" : "no embedded"}</span>
            <span className="rounded-md bg-white/[.07] px-1.5 py-0.5">{info.has_sidecar ? ".lrc" : "no .lrc"}</span>
            {info.synced && <span className="rounded-md bg-white/[.07] px-1.5 py-0.5">synced</span>}
          </div>}
          <textarea value={draft} disabled={selected.size !== 1} onChange={(event) => setDraft(event.target.value)}
            placeholder="Paste plain or synced [00:12.40] lyrics here…" aria-label="Lyrics text"
            className="min-h-[260px] w-full flex-1 resize-none rounded-xl border border-white/10 bg-white/[.05] p-2.5 font-mono text-[12px] leading-relaxed outline-none placeholder:text-faint focus:border-accent-hi/60 disabled:opacity-40" />
          <div className="flex items-center gap-2">
            <span className="text-[11px] text-muted">Save as</span>
            <select value={mode} onChange={(event) => setMode(event.target.value as LyricsMode)} aria-label="Lyrics save mode"
              className="cursor-pointer rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 text-[12px]">
              <option value="both">Both</option><option value="embed">Embedded</option><option value="lrc">.lrc file</option>
            </select>
            <Button size="sm" variant="primary" disabled={selected.size !== 1} icon={<Save className="size-3.5" />} onClick={() => void save()}>Save</Button>
            <Button size="sm" disabled={selected.size !== 1 || busy} icon={<Sparkles className="size-3.5" />} onClick={() => void fetch()}>Fetch</Button>
          </div>
          {hit && (
            <div className="sunken rounded-xl border p-2.5">
              <div className="text-[12px] font-semibold">{hit.track} — {hit.artist}</div>
              <div className="mt-0.5 text-[11px] text-muted">{hit.found ? (hit.instrumental ? "Instrumental" : `${hit.synced ? "synced" : "plain"} lyrics found`) : "No match"}</div>
              {(hit.synced || hit.plain) && <div className="mt-2 flex gap-2">
                {hit.synced && <Button size="sm" onClick={() => setDraft(hit.synced)}>Use synced</Button>}
                {hit.plain && <Button size="sm" onClick={() => setDraft(hit.plain)}>Use plain</Button>}
              </div>}
            </div>
          )}
          <p className="text-[11px] leading-relaxed text-faint">Lookups send track metadata to lrclib.net. Nothing is written until you save.</p>
        </div>
      </div>
    </Glass>
  );
}
