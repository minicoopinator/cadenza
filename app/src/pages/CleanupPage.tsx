import { Eraser, Folder, FileX, RefreshCw, Undo2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import clsx from "clsx";
import { Button, ConfirmDialog, Empty, Glass, formatBytes } from "../components/ui";
import { VirtualTable, type Column } from "../components/VirtualTable";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import type { CleanupItem, CleanupScan } from "../lib/types";

export function CleanupPage() {
  const {
    card, invalidate, undoOperation, undoLastForCard, startActivity, finishActivity,
  } = useStore();
  const [scan, setScan] = useState<CleanupScan | null>(null);
  const [scanning, setScanning] = useState(false);
  const [filter, setFilter] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [removing, setRemoving] = useState(false);
  const [confirm, setConfirm] = useState(false);

  const load = useCallback(async () => {
    if (!card) return;
    setScanning(true);
    try {
      const s = await core.cleanupScan(card);
      setScan(s); setSelected(new Set(s.items.map((i) => i.path)));
    } catch (e) { toast.error((e as Error).message); } finally { setScanning(false); }
  }, [card]);
  useEffect(() => { setScan(null); setSelected(new Set()); if (card) void load(); }, [card, load]);

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const i of scan?.items ?? []) c[i.category] = (c[i.category] ?? 0) + 1;
    return c;
  }, [scan]);
  const rows = useMemo(() => (scan?.items ?? []).filter((i) => !filter || i.category === filter), [scan, filter]);
  const chosen = useMemo(() => (scan?.items ?? []).filter((i) => selected.has(i.path)), [scan, selected]);
  const total = chosen.reduce((n, i) => n + i.size, 0);

  const remove = async () => {
    setRemoving(true);
    try {
      const r = await core.cleanupRemove(card, chosen.map((i) => i.path));
      const skipped = Object.keys(r.skipped).length;
      const detail = `${r.removed.length} item${r.removed.length === 1 ? "" : "s"} · ${formatBytes(r.freed)} freed`;
      const activity = startActivity("Clean up card", { detail, card });
      finishActivity(activity, "done", { operation: r.operation, detail });
      toast.success(`Removed ${r.removed.length} item${r.removed.length === 1 ? "" : "s"} · freed ${formatBytes(r.freed)}`, {
        description: skipped ? `${skipped} skipped — ${Object.values(r.skipped)[0]}` : "Moved to a backup on this computer.",
        action: { label: "Undo", onClick: () => void undo(r.operation) },
      });
      invalidate(); await load();
    } catch (e) { toast.error((e as Error).message); } finally { setRemoving(false); }
  };
  const undo = async (operation?: string) => {
    try {
      const restored = operation ? await undoOperation(operation) : await undoLastForCard();
      toast.success(`Restored ${restored} file${restored === 1 ? "" : "s"}`);
      invalidate(); await load();
    } catch (e) { toast.error((e as Error).message); }
  };

  const cols: Column<CleanupItem>[] = [
    { key: "i", header: "", width: "28px", render: (r) => r.kind === "dir" ? <Folder className="size-4 text-muted" /> : <FileX className="size-4 text-muted" /> },
    { key: "p", header: "Path", width: "3fr", render: (r) => <span className="font-medium">{r.path}</span> },
    { key: "c", header: "Why", width: "1.6fr", render: (r) => <span className="text-muted">{scan?.categories[r.category] ?? r.category}</span> },
    { key: "s", header: "Size", width: "80px", align: "right", render: (r) => <span className="text-muted">{r.kind === "dir" && !r.size ? "" : formatBytes(r.size)}</span> },
  ];

  return (
    <div className="flex h-full min-h-0 gap-4">
      <Glass className="flex min-w-0 flex-1 flex-col p-5">
        <div className="mb-3 flex items-baseline justify-between">
          <h1 className="text-[22px] font-semibold">Cleanup</h1>
          <Button size="sm" variant="subtle" icon={<RefreshCw className={clsx("size-3.5", scanning && "animate-spin")} />} onClick={() => void load()} disabled={!card || scanning}>Rescan</Button>
        </div>
        {scan && scan.items.length > 0 && (
          <div className="mb-3 flex flex-wrap gap-1.5">
            {[[null, "All"] as const, ...Object.entries(scan.categories).filter(([k]) => counts[k]).map(([k, v]) => [k, v] as const)].map(([key, label]) => (
              <button key={key ?? "all"} onClick={() => setFilter(key)}
                className={clsx("cursor-pointer rounded-full border px-3 py-1 text-[12px] transition", filter === key ? "border-accent-hi/60 bg-accent/25 text-text" : "border-white/10 text-muted hover:text-text")}>
                {key ? label.split(" (")[0] : label} · {key ? counts[key] : scan.items.length}
              </button>
            ))}
          </div>
        )}
        {!card ? <Empty icon={<Eraser className="size-6" />} title="Choose a card first" hint="Pick your SD card above to look for clutter." /> :
          scanning && !scan ? <div className="flex flex-col gap-2">{Array.from({ length: 6 }, (_, i) => <div key={i} className="skeleton h-9" />)}</div> : (
            <VirtualTable rows={rows} columns={cols} rowId={(r) => r.path} selected={selected} onSelect={setSelected}
              empty={<Empty icon={<Eraser className="size-6" />} title="Nothing to clean up" hint="No system files, leftovers, empty folders or orphan lyrics found." />} />
          )}
        <div className="mt-3 text-[12px] text-faint">Your music, covers, playlists and the player's own files are never listed.</div>
      </Glass>

      <Glass className="flex w-[340px] shrink-0 flex-col">
        <div className="flex flex-1 flex-col gap-3 p-5">
          <h2 className="text-[15px] font-semibold">Selected</h2>
          <div className="text-[28px] font-semibold tabular-nums">{chosen.length}<span className="ml-1.5 text-[13px] font-normal text-muted">item{chosen.length === 1 ? "" : "s"}</span></div>
          <div className="text-[13px] text-muted">{formatBytes(total)} will be freed.</div>
          <p className="mt-2 text-[12px] leading-relaxed text-muted">Files aren't deleted outright — they're moved to a backup on this computer, and Undo puts them back where they were.</p>
          <div className="flex gap-2">
            <Button size="sm" variant="subtle" onClick={() => setSelected(new Set(rows.map((r) => r.path)))}>Select shown</Button>
            <Button size="sm" variant="subtle" onClick={() => setSelected(new Set())}>Select none</Button>
          </div>
        </div>
        <div className="flex gap-2.5 border-t border-white/[.08] p-4">
          <Button className="flex-1" variant="primary" size="lg" loading={removing} disabled={chosen.length === 0} onClick={() => setConfirm(true)}>Clean up</Button>
          <Button size="lg" icon={<Undo2 className="size-4" />} onClick={() => void undo()}>Undo</Button>
        </div>
      </Glass>

      <ConfirmDialog open={confirm} onOpenChange={setConfirm} confirm="Clean up" title={`Remove ${chosen.length} item${chosen.length === 1 ? "" : "s"} from the card?`}
        body={<>{formatBytes(total)} will be freed. Everything is backed up first and can be undone.</>}
        onConfirm={() => void remove()} />
    </div>
  );
}
