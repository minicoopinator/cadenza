import { CheckCircle2, RefreshCw, Sparkles, Trash2, Undo2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { HygieneRulesPanel } from "../components/HygieneRulesPanel";
import { PristinePanel } from "../components/PristinePanel";
import { VirtualTable, type Column } from "../components/VirtualTable";
import { Button, ConfirmDialog, Empty, Glass, formatBytes } from "../components/ui";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import { HYGIENE_LABELS, type HygieneItem } from "../lib/types";

const CATEGORIES = Object.keys(HYGIENE_LABELS);

export function HygienePage() {
  const { roots, refreshRoots, refreshStats, startActivity, appendLog, finishActivity, undoOperation } = useStore();
  const root = roots[0] ?? null;
  const [wanted, setWanted] = useState<Set<string>>(new Set(CATEGORIES));
  const [items, setItems] = useState<HygieneItem[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [confirm, setConfirm] = useState(false);
  const [result, setResult] = useState<{ removed: number; freed: number; skipped: number; operation: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [tab, setTab] = useState<"files" | "tags" | "rules">("files");

  const scan = useCallback(async () => {
    if (!root) return;
    setBusy(true);
    try {
      const answer = await core.hygieneScan(root.path, wanted.size === CATEGORIES.length ? undefined : [...wanted]);
      setItems(answer.items);
      setSelected(new Set(answer.items.map((item) => item.path)));
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  }, [root, wanted]);

  useEffect(() => { void scan(); }, [scan, revision]);

  const columns = useMemo<Column<HygieneItem>[]>(() => [
    { key: "path", header: "Item", width: "2.4fr", render: (row) => row.path },
    { key: "category", header: "Category", width: "1fr", render: (row) => HYGIENE_LABELS[row.category] ?? row.category },
    { key: "kind", header: "Type", width: "70px", render: (row) => row.kind },
    { key: "size", header: "Size", width: "90px", align: "right", render: (row) => formatBytes(row.size) },
  ], []);

  const remove = async () => {
    if (!root || !selected.size) return;
    const id = startActivity({ title: "Cleaning up library", detail: `${selected.size} item(s)`, root: root.path });
    try {
      const answer = await core.hygieneRemove(root.path, [...selected], (line) => appendLog(id, line));
      finishActivity(id, "done", answer.operation);
      setResult({ removed: answer.removed.length, freed: answer.freed, skipped: Object.keys(answer.skipped).length, operation: answer.operation });
      setRevision((value) => value + 1);
      void refreshStats();
      toast.success(`Removed ${answer.removed.length} item(s), freed ${formatBytes(answer.freed)}`);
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

  if (!root) {
    return <Glass className="grid h-full place-items-center"><Empty icon={<Sparkles className="size-6" />}
      title="Add a library folder first" hint="Scan a folder on the Library page, then tidy it here." /></Glass>;
  }

  return (
    <Glass className="flex h-full flex-col gap-3 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-[18px] font-semibold"><Sparkles className="size-5 text-accent-hi" />Hygiene</h1>
          <p className="text-[12px] text-muted">Preview clutter first. Every removal is backed up and undoable.</p>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <div className="flex rounded-xl border border-white/10 p-0.5 text-[11.5px]">
            <button type="button" onClick={() => setTab("files")}
              className={`cursor-pointer rounded-lg px-2.5 py-1 transition ${tab === "files" ? "bg-accent/35 text-text" : "text-muted hover:text-text"}`}>
              Files
            </button>
            <button type="button" onClick={() => setTab("tags")}
              className={`cursor-pointer rounded-lg px-2.5 py-1 transition ${tab === "tags" ? "bg-accent/35 text-text" : "text-muted hover:text-text"}`}>
              Tag frames
            </button>
            <button type="button" onClick={() => setTab("rules")}
              className={`cursor-pointer rounded-lg px-2.5 py-1 transition ${tab === "rules" ? "bg-accent/35 text-text" : "text-muted hover:text-text"}`}>
              Regex rules
            </button>
          </div>
          {tab === "files" && (
            <>
              <Button icon={<RefreshCw className={`size-4 ${busy ? "animate-spin" : ""}`} />} onClick={() => { setResult(null); setRevision((value) => value + 1); }}>Rescan</Button>
              <Button variant="danger" icon={<Trash2 className="size-4" />} disabled={!selected.size}
                onClick={() => setConfirm(true)}>Remove {selected.size || ""}</Button>
            </>
          )}
        </div>
      </div>

      {tab === "files" ? (
        <div className="flex min-h-0 flex-1 flex-col gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {CATEGORIES.map((category) => (
              <button key={category} type="button" onClick={() => toggle(category)}
                className={`cursor-pointer rounded-full border px-2.5 py-1 text-[11.5px] transition ${wanted.has(category) ? "border-accent-hi/50 bg-accent/25 text-text" : "border-white/10 bg-white/[.03] text-faint hover:text-text"}`}>
                {HYGIENE_LABELS[category]}
              </button>
            ))}
            <span className="ml-auto text-[11.5px] text-muted">{items.length} item{items.length === 1 ? "" : "s"} · {formatBytes(items.reduce((sum, item) => sum + item.size, 0))}</span>
          </div>

          {result && (
            <div className="flex flex-wrap items-center gap-3 rounded-xl border border-good/25 bg-good/[.08] px-3 py-2 text-[12px]">
              <CheckCircle2 className="size-4 text-good" />
              <span>Removed {result.removed}, freed {formatBytes(result.freed)}{result.skipped ? `, skipped ${result.skipped}` : ""}</span>
              <Button size="sm" icon={<Undo2 className="size-3.5" />} onClick={() => void undo()}>Undo</Button>
            </div>
          )}

          <div className="flex min-h-0 flex-1 flex-col rounded-xl border border-white/[.08]">
            <VirtualTable rows={items} columns={columns} rowId={(item) => item.path} selected={selected} onSelect={setSelected}
              empty={<Empty icon={<Sparkles className="size-6" />} title="Nothing to clean" hint={busy ? "Scanning…" : "No clutter found in this folder. Music, covers and playlists are never listed."} />} />
          </div>
        </div>
      ) : tab === "tags" ? (
        <PristinePanel root={root.path} />
      ) : (
        <HygieneRulesPanel root={root.path} />
      )}

      {tab === "files" && (
        <ConfirmDialog open={confirm} onOpenChange={setConfirm} title="Remove selected items?"
          body={`${selected.size} item${selected.size === 1 ? "" : "s"} will be moved to a backup on this computer. You can undo the whole batch from the activity center.`}
          confirm="Remove" danger onConfirm={() => void remove()} />
      )}
    </Glass>
  );
}
