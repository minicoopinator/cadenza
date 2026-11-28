import { CheckCircle2, RefreshCw, Sparkles, Trash2, Undo2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { VirtualTable, type Column } from "./VirtualTable";
import { Button, ConfirmDialog, Empty } from "./ui";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import { PRISTINE_LABELS, type PristineApplyResult, type PristineItem } from "../lib/types";

const CATEGORIES = Object.keys(PRISTINE_LABELS);
const keyOf = (item: PristineItem) => `${item.path}\u0000${item.frame}`;

export function PristinePanel({ root }: { root: string }) {
  const { refreshRoots, refreshStats, startActivity, appendLog, finishActivity, undoOperation } = useStore();
  const [wanted, setWanted] = useState<Set<string>>(new Set(CATEGORIES));
  const [items, setItems] = useState<PristineItem[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [confirm, setConfirm] = useState(false);
  const [result, setResult] = useState<PristineApplyResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);

  const scan = useCallback(async () => {
    setBusy(true);
    try {
      const answer = await core.pristineScan(root, wanted.size === CATEGORIES.length ? undefined : [...wanted]);
      setItems(answer.items);
      setSelected(new Set(answer.items.map(keyOf)));
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  }, [root, wanted]);

  useEffect(() => { void scan(); }, [scan, revision]);

  const columns = useMemo<Column<PristineItem>[]>(() => [
    { key: "path", header: "Track", width: "2fr", render: (row) => row.path },
    { key: "frame", header: "Frame", width: "1.2fr", render: (row) => row.frame },
    { key: "category", header: "Category", width: "1fr", render: (row) => PRISTINE_LABELS[row.category] ?? row.category },
    { key: "value", header: "Value", width: "2fr", render: (row) => row.value || <span className="text-faint">(empty)</span> },
  ], []);

  const chosen = useMemo(() => items.filter((item) => selected.has(keyOf(item)))
    .map((item) => ({ path: item.path, frame: item.frame })), [items, selected]);

  const remove = async () => {
    if (!chosen.length) return;
    const id = startActivity({ title: "Cleaning tags", detail: `${chosen.length} frame(s)`, root });
    try {
      const answer = await core.pristineApply(root, chosen,
        wanted.size === CATEGORIES.length ? undefined : [...wanted],
        (line) => appendLog(id, line));
      finishActivity(id, "done", answer.operation);
      setResult(answer);
      setRevision((value) => value + 1);
      void refreshStats();
      toast.success(`Removed ${answer.removed.length} frame(s) from ${answer.changed.length} track(s)`);
    } catch (error) {
      appendLog(id, (error as Error).message);
      finishActivity(id, "error");
      toast.error((error as Error).message);
    }
  };

  const undo = async () => {
    if (!result) return;
    try {
      const restored = await undoOperation(result.operation);
      await refreshRoots();
      setResult(null);
      setRevision((value) => value + 1);
      toast.success(`Restored ${restored} file${restored === 1 ? "" : "s"}`);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const toggle = (category: string) => {
    setResult(null);
    setWanted((value) => {
      const next = new Set(value);
      if (next.has(category)) next.delete(category); else next.add(category);
      return next;
    });
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      <div className="flex flex-wrap items-center gap-1.5">
        {CATEGORIES.map((category) => (
          <button key={category} type="button" onClick={() => toggle(category)}
            className={`cursor-pointer rounded-full border px-2.5 py-1 text-[11.5px] transition ${wanted.has(category) ? "border-accent-hi/50 bg-accent/25 text-text" : "border-white/10 bg-white/[.03] text-faint hover:text-text"}`}>
            {PRISTINE_LABELS[category]}
          </button>
        ))}
        <span className="ml-auto text-[11.5px] text-muted">{items.length} frame{items.length === 1 ? "" : "s"} found</span>
      </div>

      {result && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-good/25 bg-good/[.08] px-3 py-2 text-[12px]">
          <CheckCircle2 className="size-4 text-good" />
          <span>Removed {result.removed.length} frame(s) from {result.changed.length} track(s){Object.keys(result.skipped).length ? `, skipped ${Object.keys(result.skipped).length}` : ""}</span>
          <Button size="sm" icon={<Undo2 className="size-3.5" />} onClick={() => void undo()}>Undo</Button>
        </div>
      )}

      <div className="flex min-h-0 flex-1 flex-col rounded-xl border border-white/[.08]">
        <VirtualTable rows={items} columns={columns} rowId={keyOf} selected={selected} onSelect={setSelected}
          empty={<Empty icon={<Sparkles className="size-6" />} title="Tags look clean"
            hint={busy ? "Scanning tags…" : "No downloader, website or promotional frames were found in this folder."} />} />
      </div>

      <div className="flex items-center gap-2">
        <Button icon={<RefreshCw className={`size-4 ${busy ? "animate-spin" : ""}`} />}
          onClick={() => { setResult(null); setRevision((value) => value + 1); }}>Rescan tags</Button>
        <Button variant="danger" className="ml-auto" icon={<Trash2 className="size-4" />}
          disabled={!chosen.length} onClick={() => setConfirm(true)}>Remove {chosen.length || ""}</Button>
      </div>

      <ConfirmDialog open={confirm} onOpenChange={setConfirm} title="Clean selected tag frames?"
        body={`${chosen.length} frame${chosen.length === 1 ? "" : "s"} will be removed from verified copies of your files. Originals are backed up, and the whole batch can be undone.`}
        confirm="Clean tags" danger onConfirm={() => void remove()} />
    </div>
  );
}
