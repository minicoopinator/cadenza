import { Download, FileArchive, FolderOpen, HardDriveDownload, Upload } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import type { BackupChunk, BackupInfo } from "../lib/types";
import { Button, ConfirmDialog } from "./ui";

const CHUNK = 2 * 1024 * 1024;

function parseRootMap(text: string): Record<string, string> {
  const map: Record<string, string> = {};
  for (const line of text.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    const split = trimmed.indexOf("=");
    if (split < 1 || split === trimmed.length - 1) {
      throw new Error(`Root remaps must be OLD=NEW, got ${trimmed}`);
    }
    map[trimmed.slice(0, split).trim()] = trimmed.slice(split + 1).trim();
  }
  return map;
}

/** Explicit catalog export/restore. Audio files are never copied or changed. */
export function BackupPanel() {
  const { refreshRoots, refreshStats, refreshHistory } = useStore();
  const [path, setPath] = useState("");
  const [rootMap, setRootMap] = useState("");
  const [info, setInfo] = useState<BackupInfo | null>(null);
  const [busy, setBusy] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [includeImages, setIncludeImages] = useState(true);

  const browse = async (save: boolean) => {
    try {
      const { open, save: saveDialog } = await import("@tauri-apps/plugin-dialog");
      const picked = save
        ? await saveDialog({ filters: [{ name: "Cadenza backup", extensions: ["zip"] }] })
        : await open({ filters: [{ name: "Cadenza backup", extensions: ["zip"] }], multiple: false });
      if (typeof picked === "string") {
        setPath(picked);
        setInfo(null);
      }
    } catch {
      toast.info("Folder picker needs the desktop app; enter a local path instead");
    }
  };

  const refreshAfter = async () => {
    await Promise.all([refreshRoots(), refreshStats(), refreshHistory()]);
  };

  const exportBackup = async () => {
    setBusy("export");
    try {
      const result = await core.backupExport(path.trim() || undefined, includeImages,
        (line) => toast.info(line, { id: "backup-progress" }));
      setPath(result.path);
      toast.success(`Backup written to ${result.path}`);
      await preview(result.path);
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy("");
    }
  };

  const preview = async (target = path.trim()) => {
    if (!target) {
      toast.error("Choose a backup file first");
      return;
    }
    setBusy("info");
    try {
      setInfo(await core.backupInfo(target));
    } catch (error) {
      setInfo(null);
      toast.error((error as Error).message);
    } finally {
      setBusy("");
    }
  };

  const download = async () => {
    if (!path.trim()) return;
    setBusy("download");
    try {
      const decode = (data: string) =>
        Uint8Array.from(atob(data), (character) => character.charCodeAt(0));
      const first: BackupChunk = await core.backupDownload(path.trim(), 0, 0);
      const chunks: Uint8Array[] = [decode(first.data)];
      let done = first.done;
      let offset = first.offset + chunks[0].length;
      while (!done) {
        const chunk: BackupChunk = await core.backupDownload(path.trim(), offset, CHUNK);
        const bytes = decode(chunk.data);
        chunks.push(bytes);
        offset += bytes.length;
        done = chunk.done;
      }
      const blob = new Blob(chunks as BlobPart[], { type: "application/zip" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = path.trim().split(/[\\/]/).pop() || "cadenza-backup.zip";
      link.click();
      URL.revokeObjectURL(url);
      toast.success("Backup downloaded");
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy("");
    }
  };

  const restore = async () => {
    setBusy("import");
    try {
      let mapping: Record<string, string> = {};
      try {
        mapping = parseRootMap(rootMap);
      } catch (error) {
        toast.error((error as Error).message);
        return;
      }
      const result = await core.backupImport(path.trim(), mapping,
        (line) => toast.info(line, { id: "backup-progress" }));
      const rows = Object.values(result.tables).reduce((sum, count) => sum + count, 0);
      toast.success(`Restored ${rows} catalog rows and ${result.images} cached images`);
      await refreshAfter();
      await preview();
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setConfirm(false);
      setBusy("");
    }
  };

  const counts = info ? Object.entries(info.tables).filter(([, count]) => count > 0) : [];

  return (
    <section className="rounded-2xl border border-white/[.08] bg-white/[.025] p-4">
      <div className="mb-1 flex items-center gap-2">
        <FileArchive className="size-4 text-accent-hi" />
        <h2 className="text-[14px] font-semibold">Portable catalog backup</h2>
      </div>
      <p className="mb-3 text-[11.5px] leading-relaxed text-muted">
        Export a versioned zip of the catalog, cached metadata and provenance. Secrets stay masked
        and unsafe MCP configs are skipped on restore. Music files are never copied or touched.
        Restoring replaces the current catalog and is explicit.
      </p>

      <label className="mb-2 block">
        <span className="mb-0.5 block text-[11px] text-muted">Archive path</span>
        <span className="flex items-center gap-2">
          <input value={path} onChange={(event) => { setPath(event.target.value); setInfo(null); }}
            placeholder="Leave empty for the Cadenza data directory"
            className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 font-mono text-[11.5px] outline-none focus:border-accent-hi/60" />
          <Button icon={<FolderOpen className="size-4" />} title="Choose an existing archive"
            onClick={() => void browse(false)} />
        </span>
      </label>

      <div className="flex flex-wrap items-center gap-2">
        <label className="inline-flex items-center gap-1.5 text-[11.5px] text-muted">
          <input type="checkbox" checked={includeImages} onChange={(event) => setIncludeImages(event.target.checked)}
            className="accent-accent-hi" />
          Include cached images
        </label>
        <Button icon={<FolderOpen className="size-4" />} title="Choose export destination"
          onClick={() => void browse(true)} />
        <Button icon={<HardDriveDownload className="size-4" />} variant="primary" loading={busy === "export"}
          onClick={() => void exportBackup()}>Export</Button>
        <Button onClick={() => void preview()} loading={busy === "info"}>Preview</Button>
        <Button icon={<Download className="size-4" />} onClick={() => void download()} loading={busy === "download"}
          disabled={!path.trim()}>Download</Button>
        <Button icon={<Upload className="size-4" />} variant="danger" onClick={() => setConfirm(true)}
          disabled={!path.trim() || !info}>Restore…</Button>
      </div>

      {info && (
        <div className="mt-3 rounded-xl border border-white/[.08] bg-white/[.02] p-3 text-[11px] text-muted">
          <div className="mb-1 flex flex-wrap gap-x-4 gap-y-1">
            <span>Version {info.version} · {(info.size / 1024).toFixed(1)} KiB</span>
            <span>{info.images} cached images</span>
            <span>{info.redacted_servers + info.redacted_providers} masked config
              {info.redacted_servers + info.redacted_providers === 1 ? "" : "s"}</span>
            <span className="truncate">From {info.source_home || "another machine"}</span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {counts.map(([name, count]) => (
              <span key={name} className="rounded-md border border-white/10 px-1.5 py-0.5 font-mono text-[10.5px]">
                {name}: {count}
              </span>
            ))}
          </div>
          <label className="mt-2 block">
            <span className="mb-0.5 block text-[10.5px] text-faint">
              Root remaps, one OLD=NEW per line, if this catalog lives somewhere else now
            </span>
            <textarea value={rootMap} rows={2} onChange={(event) => setRootMap(event.target.value)}
              placeholder="/old/music=/new/music"
              className="w-full resize-none rounded-lg border border-white/10 bg-white/[.05] px-2 py-1 font-mono text-[10.5px] outline-none focus:border-accent-hi/60" />
          </label>
        </div>
      )}

      <ConfirmDialog open={confirm} onOpenChange={(open) => { if (!open) setConfirm(false); }}
        title="Replace the current catalog?"
        body="All catalog rows are restored from the archive. Your music files are not changed. Any entries added since the backup will be lost."
        confirm="Restore backup" danger onConfirm={() => void restore()} />
    </section>
  );
}
