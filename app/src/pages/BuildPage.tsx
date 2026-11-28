import { AnimatePresence, animate, motion, useMotionValue, useTransform } from "framer-motion";
import { CheckCircle2, ChevronDown, Hammer, OctagonX, ScanSearch, Sparkles, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import clsx from "clsx";
import { Button, Chip, Empty, Glass, Switch, formatBytes } from "../components/ui";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import type { BuildPreview, BuildReport } from "../lib/types";

function Counter({ to }: { to: number }) {
  const value = useMotionValue(0);
  const text = useTransform(value, (v) => Math.round(v).toLocaleString());
  useEffect(() => { const c = animate(value, to, { duration: 0.8, ease: "easeOut" }); return () => c.stop(); }, [to, value]);
  return <motion.span>{text}</motion.span>;
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-2xl border border-white/[.09] bg-white/[.05] px-4 py-3.5">
      <div className="text-[24px] font-semibold leading-none tabular-nums"><Counter to={value} /></div>
      <div className="mt-1.5 text-[12px] text-muted">{label}</div>
    </div>
  );
}

function Report({ report, dry }: { report: BuildReport; dry: boolean }) {
  const c = report.cache;
  const reused = (c.tracks_reused ?? 0) + (c.covers_reused ?? 0);
  const total = reused + (c.tracks_read ?? 0) + (c.covers_rendered ?? 0);
  const problems = Object.entries(report.playlist_problems);
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <div className="grid size-10 place-items-center rounded-xl bg-good/15 text-good"><CheckCircle2 className="size-5" /></div>
        <div>
          <div className="text-[15px] font-semibold">{dry ? "Dry run finished — nothing was written" : "Card is ready"}</div>
          <div className="text-[12px] text-muted">Finished in {report.seconds.toFixed(1)} s{!dry && " · eject the card safely before using it"}</div>
        </div>
      </div>
      <div className="grid grid-cols-3 gap-3">
        <Stat label="Tracks" value={report.tracks} />
        <Stat label="Albums" value={report.albums} />
        <Stat label="Artists" value={report.artists} />
        <Stat label="Playlists" value={report.playlists} />
        <Stat label="Covers" value={report.covers} />
        <Stat label="Without art" value={report.albums_without_art.length} />
        {report.chapters > 0 && <Stat label="Chapters" value={report.chapters} />}
      </div>
      {total > 0 && (
        <div>
          <div className="mb-1.5 flex justify-between text-[12px] text-muted">
            <span className="flex items-center gap-1.5"><Sparkles className="size-3.5" />Fast rebuild</span>
            <span>{reused.toLocaleString()} of {total.toLocaleString()} reused</span>
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
            <motion.div className="h-full rounded-full bg-gradient-to-r from-accent to-[#7cc4ff]" initial={{ width: 0 }} animate={{ width: `${(reused / total) * 100}%` }} transition={{ duration: 0.8 }} />
          </div>
        </div>
      )}
      {!dry && !report.fingerprint_recorded && (
        <div className="flex gap-2 rounded-xl border border-warn/30 bg-warn/10 px-3.5 py-3 text-[12.5px] text-warn">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" />No fingerprint was recorded, so the player will scan the card once.
        </div>
      )}
      {report.chapters > 0 && (
        <div className="flex gap-2 rounded-xl border border-white/10 bg-white/[.04] px-3.5 py-3 text-[12.5px] text-muted">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" />Embedded chapters were saved to <code>.echo/chapters.bin</code>. Current firmware still treats each track in a book folder as one chapter.
        </div>
      )}
      {(report.unreadable_tags.length > 0 || problems.length > 0) && (
        <details className="rounded-xl border border-white/10 bg-white/[.04] px-3.5 py-3 text-[12.5px]">
          <summary className="cursor-pointer text-warn">{report.unreadable_tags.length + problems.length} things need attention</summary>
          <ul className="mt-2 space-y-1 text-muted">
            {report.unreadable_tags.slice(0, 20).map((u) => <li key={u}>Skipped: {u}</li>)}
            {problems.map(([name, n]) => <li key={name}>Playlist “{name}”: {n} entries not found</li>)}
          </ul>
        </details>
      )}
    </motion.div>
  );
}

function Preview({ data, onRefresh, busy }: { data: BuildPreview; onRefresh: () => void; busy: boolean }) {
  const changes = data.changes;
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <div className={`grid size-10 place-items-center rounded-xl ${data.ready ? "bg-good/15 text-good" : "bg-bad/15 text-bad"}`}>
          {data.ready ? <CheckCircle2 className="size-5" /> : <OctagonX className="size-5" />}
        </div>
        <div>
          <div className="text-[15px] font-semibold">{data.ready ? "Ready to build" : "Fix these before building"}</div>
          <div className="text-[12px] text-muted">About {formatBytes(data.estimated_total)} of output · {formatBytes(data.free_bytes)} free</div>
        </div>
        <Button size="sm" variant="subtle" loading={busy} onClick={onRefresh}>Refresh</Button>
      </div>

      {data.blockers.length > 0 && (
        <ul className="space-y-1 rounded-xl border border-bad/30 bg-bad/10 p-3.5 text-[12.5px] text-bad">
          {data.blockers.map((line) => <li key={line}>• {line}</li>)}
        </ul>
      )}
      {data.warnings.length > 0 && (
        <ul className="space-y-1 rounded-xl border border-warn/30 bg-warn/10 p-3.5 text-[12.5px] text-warn">
          {data.warnings.map((line) => <li key={line}>• {line}</li>)}
        </ul>
      )}

      <div className="grid grid-cols-3 gap-3">
        <Stat label="New tracks" value={changes.added.length} />
        <Stat label="Changed" value={changes.changed.length} />
        <Stat label="Removed" value={changes.removed.length} />
      </div>

      {(changes.added.length > 0 || changes.changed.length > 0 || changes.removed.length > 0) && (
        <details className="rounded-xl border border-white/10 bg-white/[.04] px-3.5 py-3 text-[12.5px]">
          <summary className="cursor-pointer text-muted">Review track changes</summary>
          <ul className="scroll mt-2 max-h-48 space-y-1 overflow-auto text-[11.5px] text-faint">
            {changes.added.map((path) => <li key={`a${path}`}>+ {path}</li>)}
            {changes.changed.map((path) => <li key={`c${path}`}>~ {path}</li>)}
            {changes.removed.map((path) => <li key={`r${path}`}>− {path}</li>)}
          </ul>
        </details>
      )}

      <div className="rounded-xl border border-white/10 bg-white/[.04] p-3.5 text-[12.5px] text-muted">
        <div className="mb-1.5 font-medium text-text">Files this build will write</div>
        {data.wrote.length === 0 ? "Nothing selected" : data.wrote.map((name) => (
          <div key={name} className="flex justify-between tabular-nums">
            <span>{name}</span><span>{formatBytes(data.estimated[name] ?? 0)}</span>
          </div>
        ))}
      </div>
      {!data.previous_build && (
        <p className="text-[11.5px] text-faint">No previous build was recorded for this card yet — after the first build you’ll see a diff here.</p>
      )}
    </motion.div>
  );
}

function logTone(line: string) {
  if (/skipped|not found|error/i.test(line)) return "text-warn";
  if (/^\s*\d+ (tracks|covers)|wrote|written/i.test(line)) return "text-good";
  return "text-[#c9c9d1]";
}

interface BuildOpts {
  library: boolean;
  covers: boolean;
  fingerprint: boolean;
  use_cache: boolean;
  rebuild_cache: boolean;
  allow_folder: boolean;
  firmware_version: string;
  scope: 0 | 1;
}

export function BuildPage() {
  const {
    card, info, refreshInfo, invalidate, settings, startActivity, activityLog,
    setActivityRequest, finishActivity, cancelActivity,
  } = useStore();
  const [opts, setOpts] = useState<BuildOpts>(() => ({
    library: true, covers: true, fingerprint: true, use_cache: settings.fastBuild,
    rebuild_cache: false, allow_folder: false, firmware_version: settings.firmwareVersion,
    scope: settings.scope,
  }));
  const [advanced, setAdvanced] = useState(false);
  const [busy, setBusy] = useState<null | "build" | "dry" | "check">(null);
  const [log, setLog] = useState<string[]>([]);
  const [report, setReport] = useState<{ data: BuildReport; dry: boolean } | null>(null);
  const [preview, setPreview] = useState<BuildPreview | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [tab, setTab] = useState<"result" | "log" | "review">("log");
  const logRef = useRef<HTMLDivElement>(null);
  const requestId = useRef<number | null>(null);
  const activityId = useRef<string | null>(null);
  useEffect(() => { logRef.current?.scrollTo({ top: logRef.current.scrollHeight }); }, [log]);

  const files = info?.files ?? {};
  const fileTone = (n: number | null | undefined) => (n ? "good" : "warn") as "good" | "warn";

  const previewOptions = () => ({
    path: card, library: opts.library, covers: opts.covers, fingerprint: opts.fingerprint,
    use_cache: opts.use_cache, allow_folder: opts.allow_folder, scope: opts.scope,
    ...(opts.firmware_version.trim() ? { firmware_version: opts.firmware_version.trim() } : {}),
  });

  const refreshPreview = async () => {
    if (!card) return setPreview(null);
    setPreviewBusy(true);
    try { setPreview(await core.buildPreview(previewOptions())); }
    catch (e) { toast.error((e as Error).message); setPreview(null); }
    finally { setPreviewBusy(false); }
  };

  useEffect(() => {
    if (card) void refreshPreview(); else setPreview(null);
    // The options below are exactly the ones build_preview consumes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [card, opts.library, opts.covers, opts.fingerprint, opts.use_cache, opts.allow_folder,
    opts.scope, opts.firmware_version]);

  const run = async (dry: boolean) => {
    if (!card) return toast.info("Choose the card first");
    setBusy(dry ? "dry" : "build"); setLog([]); setReport(null); setTab("log");
    requestId.current = null;
    const activity = startActivity(dry ? "Dry run" : "Build library", {
      detail: dry ? "Checking what would be written" : "Writing the card index", card,
    });
    activityId.current = activity;
    try {
      const data = await core.build(
        { path: card, ...opts, dry_run: dry,
          ...(opts.firmware_version.trim() ? { firmware_version: opts.firmware_version.trim() } : {}) },
        (line) => { setLog((l) => [...l, line]); activityLog(activity, line); },
        (id) => { requestId.current = id; setActivityRequest(activity, id); },
      );
      setReport({ data, dry }); setTab("result");
      const detail = dry ? "No files were written" : `${data.tracks.toLocaleString()} tracks · ${data.covers} covers`;
      finishActivity(activity, "done", { detail });
      toast.success(dry ? "Dry run finished" : `Card ready — ${data.tracks.toLocaleString()} tracks`);
      if (!dry) { invalidate(); await refreshInfo(); void refreshPreview(); }
    } catch (e) {
      const message = (e as Error).message;
      const cancelled = (e as { code?: string }).code === "cancelled";
      finishActivity(activity, cancelled ? "cancelled" : "error", { detail: message });
      toast.error(message);
      setLog((l) => [...l, cancelled ? "Build cancelled" : `Error: ${message}`]);
    }
    finally {
      requestId.current = null;
      activityId.current = null;
      setOpts((current) => ({ ...current, rebuild_cache: false }));
      setBusy(null);
    }
  };

  const check = async () => {
    if (!card) return toast.info("Choose the card first");
    setBusy("check");
    try {
      const r = await core.checkFingerprint(card, opts.scope, opts.firmware_version.trim() || undefined);
      if (r.matches) toast.success("Fingerprint matches — the player won't rescan");
      else toast.warning(r.has_stored ? "Fingerprint doesn't match — the player will rescan" : "No fingerprint on the card yet");
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };

  return (
    <div className="flex h-full min-h-0 flex-col gap-4">
      <Glass className="px-6 py-5">
        <div className="mb-4 flex items-end justify-between">
          <div>
            <h1 className="text-[24px] font-semibold leading-tight">Prepare your card</h1>
            <p className="mt-1 text-muted">Index your music on this computer so the player doesn’t have to.</p>
          </div>
        </div>
        <div className="grid grid-cols-5 gap-3">
          <Chip label="File system" value={info ? info.file_system : "—"} tone={info ? (info.supported ? "good" : "warn") : undefined} />
          <Chip label="Free space" value={info ? formatBytes(info.free_bytes) : "—"} />
          <Chip label="library.db" value={info ? (files["library.db"] ? formatBytes(files["library.db"]) : "missing") : "—"} tone={info ? fileTone(files["library.db"]) : undefined} />
          <Chip label="covers.bin" value={info ? (files["covers.bin"] ? formatBytes(files["covers.bin"]) : "missing") : "—"} tone={info ? fileTone(files["covers.bin"]) : undefined} />
          <Chip label="scan.bin" value={info ? (files["scan.bin"] ? "present" : "missing") : "—"} tone={info ? fileTone(files["scan.bin"]) : undefined} />
        </div>
        {info?.caveat && <p className="mt-3 text-[12.5px] text-warn">{info.caveat.charAt(0).toUpperCase() + info.caveat.slice(1)}</p>}
      </Glass>

      <div className="flex min-h-0 flex-1 gap-4">
        <Glass className="flex w-[340px] shrink-0 flex-col p-5">
          <div className="scroll min-h-0 flex-1 overflow-y-auto pr-1">
          <div className="divide-y divide-white/[.07]">
            <Switch title="Library" detail="Index tracks, albums and artists" checked={opts.library} onChange={(v) => setOpts({ ...opts, library: v })} />
            <Switch title="Covers" detail="Build 128 × 128 and 64 × 64 art" checked={opts.covers} onChange={(v) => setOpts({ ...opts, covers: v })} />
            <Switch title="Fingerprint" detail="Lets the player skip its own scan" checked={opts.fingerprint} onChange={(v) => setOpts({ ...opts, fingerprint: v })} />
            <Switch title="Fast rebuild" detail="Reuse results for unchanged files" checked={opts.use_cache} onChange={(v) => setOpts({ ...opts, use_cache: v })} />
          </div>
          <button onClick={() => setAdvanced(!advanced)} className="mt-3 flex cursor-pointer items-center gap-1.5 text-[12px] text-muted hover:text-text">
            <ChevronDown className={clsx("size-3.5 transition", advanced && "rotate-180")} />Advanced
          </button>
          <AnimatePresence initial={false}>
            {advanced && (
              <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
                <Switch title="Rebuild cache" detail="Discard cached results once, then fill them again"
                  checked={opts.rebuild_cache} disabled={!opts.use_cache}
                  onChange={(v) => setOpts({ ...opts, rebuild_cache: v })} />
                <Switch title="Plain folder" detail="Testing only — skips the card check" checked={opts.allow_folder} onChange={(v) => setOpts({ ...opts, allow_folder: v })} />
                <label className="mt-2 block text-[12px] text-muted">
                  Firmware version
                  <input
                    value={opts.firmware_version}
                    onChange={(event) => setOpts({ ...opts, firmware_version: event.target.value })}
                    placeholder="Keep card version"
                    className="mt-1 w-full rounded-xl border border-white/[.10] bg-black/25 px-3 py-2 text-[12px] text-text placeholder:text-faint"
                  />
                </label>
                <div className="mt-2 flex items-center justify-between gap-3">
                  <span className="text-[12px] text-muted">Fingerprint scope</span>
                  <select
                    value={opts.scope}
                    onChange={(event) => setOpts({ ...opts, scope: Number(event.target.value) as 0 | 1 })}
                    className="rounded-xl border border-white/[.10] bg-black/25 px-2 py-1.5 text-[12px] text-text"
                  >
                    <option value={0}>Full card</option>
                    <option value={1}>Audiobook folders only</option>
                  </select>
                </div>
                {opts.scope === 1 && (
                  <p className="mt-1.5 text-[11px] text-warn">
                    This scope includes Audiobooks, Spoken and Books but skips Podcasts. Use Full card
                    if the card has podcasts.
                  </p>
                )}
              </motion.div>
            )}
          </AnimatePresence>
          </div>
          <div className="flex shrink-0 flex-col gap-2.5 pt-4">
            <Button variant="primary" size="lg" loading={busy === "build"} disabled={busy !== null || !card} icon={<Hammer className="size-[18px]" />} onClick={() => run(false)}>
              {busy === "build" ? "Building…" : "Build library"}
            </Button>
            <div className="grid grid-cols-3 gap-2.5">
              <Button loading={busy === "dry"} disabled={busy !== null || !card} onClick={() => run(true)}>Dry run</Button>
              <Button loading={busy === "check"} disabled={busy !== null || !card} icon={<ScanSearch className="size-4" />} onClick={check}>Check</Button>
              <Button loading={previewBusy} disabled={busy !== null || !card} onClick={() => void refreshPreview()}>Review</Button>
            </div>
            {(busy === "build" || busy === "dry") && (
              <Button icon={<OctagonX className="size-4" />} disabled={!activityId.current}
                onClick={() => activityId.current && void cancelActivity(activityId.current)}>
                Cancel
              </Button>
            )}
          </div>
        </Glass>

        <Glass className="flex min-w-0 flex-1 flex-col p-5">
          <div className="mb-3 flex items-center gap-1 rounded-xl bg-black/25 p-1 self-start">
            {(["result", "log", "review"] as const).map((t) => (
              <button key={t} onClick={() => setTab(t)} className={clsx("relative cursor-pointer rounded-lg px-3.5 py-1.5 text-[12.5px] font-medium capitalize transition", tab === t ? "text-text" : "text-muted hover:text-text")}>
                {tab === t && <motion.span layoutId="build-tab" className="absolute inset-0 rounded-lg bg-white/10" />}
                <span className="relative">{t === "log" ? "Activity" : t === "review" ? "Review" : "Result"}</span>
              </button>
            ))}
          </div>
          <div className="scroll min-h-0 flex-1 overflow-y-auto">
            {tab === "result" ? (
              report ? <Report report={report.data} dry={report.dry} /> :
                <Empty icon={<Hammer className="size-6" />} title="Nothing built yet" hint="Run a build and the summary appears here." />
            ) : tab === "review" ? (
              preview ? <Preview data={preview} busy={previewBusy} onRefresh={() => void refreshPreview()} /> :
                <Empty icon={<ScanSearch className="size-6" />} title="No review yet" hint="Choose a card to see what the next build would change." />
            ) : (
              <div ref={logRef} className="scroll glass-inset h-full overflow-y-auto p-3.5 font-mono text-[12px] leading-relaxed">
                {log.length === 0 ? <span className="text-faint">{busy ? "Starting…" : "Activity appears here while a build runs."}</span> :
                  log.map((l, i) => <div key={i} className={logTone(l)}>{l}</div>)}
              </div>
            )}
          </div>
          {busy === "build" && (
            <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-white/10">
              <motion.div className="h-full w-1/3 rounded-full bg-gradient-to-r from-accent to-[#7cc4ff]" animate={{ x: ["-100%", "300%"] }} transition={{ repeat: Infinity, duration: 1.3, ease: "easeInOut" }} />
            </div>
          )}
        </Glass>
      </div>
    </div>
  );
}
