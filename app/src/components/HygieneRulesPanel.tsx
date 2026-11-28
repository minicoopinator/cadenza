import * as Dialog from "@radix-ui/react-dialog";
import { CheckCircle2, Pencil, Plus, RefreshCw, Trash2, Undo2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { VirtualTable, type Column } from "./VirtualTable";
import { Button, Empty, Switch } from "./ui";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import type { HygieneApplyResult, HygienePreviewRow, HygieneRule, HygieneRuleRow } from "../lib/types";

const keyOf = (row: HygieneRuleRow) => `${row.path}\u0000${row.field}\u0000${row.index}`;

const EMPTY_DRAFT: HygieneRule = {
  id: "", name: "", field: "comment", pattern: "", flags: "i",
  action: "replace", replacement: "", enabled: true,
};

/** Saved regex rules plus a read-only diff preview before any rewrite. */
export function HygieneRulesPanel({ root }: { root: string }) {
  const { refreshRoots, refreshStats, startActivity, appendLog, finishActivity, undoOperation } = useStore();
  const [rules, setRules] = useState<HygieneRule[]>([]);
  const [draft, setDraft] = useState<HygieneRule>(EMPTY_DRAFT);
  const [editing, setEditing] = useState(false);
  const [minScore, setMinScore] = useState(30);
  const [rows, setRows] = useState<HygieneRuleRow[]>([]);
  const [limited, setLimited] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [previewRows, setPreviewRows] = useState<HygienePreviewRow[] | null>(null);
  const [result, setResult] = useState<HygieneApplyResult | null>(null);
  const [busy, setBusy] = useState(false);

  const loadRules = useCallback(async () => {
    try {
      setRules((await core.hygieneRulesList()).items);
    } catch (error) {
      toast.error((error as Error).message);
    }
  }, []);

  useEffect(() => { void loadRules(); }, [loadRules]);

  const scan = useCallback(async () => {
    setBusy(true);
    setResult(null);
    try {
      const answer = await core.hygieneRulesScan(root, { minScore });
      setRows(answer.items);
      setLimited(answer.limited);
      setSelected(new Set(answer.items.filter((row) => !!row.planned || row.delete).map(keyOf)));
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  }, [root, minScore]);

  const columns = useMemo<Column<HygieneRuleRow>[]>(() => [
    { key: "path", header: "Track", width: "2.2fr", render: (row) => row.path },
    { key: "field", header: "Field", width: "0.8fr", render: (row) => row.field },
    { key: "value", header: "Current", width: "2fr", render: (row) => row.value || <span className="text-faint">(empty)</span> },
    { key: "planned", header: "Planned", width: "1.5fr", render: (row) =>
      row.planned === null && row.delete
        ? <span className="text-bad">remove</span>
        : row.planned ?? <span className="text-faint">—</span> },
    { key: "score", header: "Score", width: "60px", align: "right", render: (row) => String(row.score) },
  ], []);

  const chosen = useMemo(() => rows.filter((row) => selected.has(keyOf(row))), [rows, selected]);

  const saveRule = async () => {
    try {
      await core.hygieneRuleSave(draft);
      setDraft(EMPTY_DRAFT);
      setEditing(false);
      await loadRules();
      toast.success("Rule saved locally");
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const deleteRule = async (rule: HygieneRule) => {
    try {
      await core.hygieneRuleDelete(rule.id);
      if (draft.id === rule.id) { setDraft(EMPTY_DRAFT); setEditing(false); }
      await loadRules();
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const toggleRule = async (rule: HygieneRule) => {
    const next = { ...rule, enabled: !rule.enabled };
    try {
      await core.hygieneRuleSave(next);
      setRules((value) => value.map((item) => item.id === next.id ? next : item));
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const askPreview = async () => {
    if (!chosen.length) return;
    setBusy(true);
    try {
      const answer = await core.hygienePreview(root, chosen);
      setPreviewRows(answer.items);
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    if (!previewRows) return;
    const items = chosen.filter((_, index) => !previewRows[index]?.error
      && (previewRows[index]?.planned !== null || previewRows[index]?.delete));
    if (!items.length) return;
    const activity = startActivity({
      title: "Cleaning tag values", detail: `${items.length} value(s) · backup saved`, root,
    });
    setBusy(true);
    try {
      const answer = await core.hygieneApply(root, items, (line) => appendLog(activity, line));
      finishActivity(activity, "done", answer.operation);
      setResult(answer);
      setPreviewRows(null);
      void refreshStats();
      toast.success(`Updated ${answer.changed.length} file(s) · backup saved`);
      // Refresh the table in place so the undo banner stays visible.
      const fresh = await core.hygieneRulesScan(root, { minScore });
      setRows(fresh.items);
      setLimited(fresh.limited);
      setSelected(new Set());
    } catch (error) {
      appendLog(activity, (error as Error).message);
      finishActivity(activity, "error");
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const undo = async () => {
    if (!result) return;
    try {
      const restored = await undoOperation(result.operation);
      await refreshRoots();
      setResult(null);
      await scan();
      toast.success(`Restored ${restored} file${restored === 1 ? "" : "s"}`);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const invalidPreview = !previewRows?.length
    || previewRows.some((row) => !!row.error)
    || !previewRows.some((row) => row.delete || row.planned !== null);

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      <section className="space-y-2 rounded-xl border border-white/[.08] p-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-[12px] font-semibold">Custom regex rules</h2>
          <span className="text-[11px] text-faint">saved locally · previews only</span>
          <Button size="sm" className="ml-auto" icon={<Plus className="size-3.5" />}
            onClick={() => { setDraft(EMPTY_DRAFT); setEditing((open) => !open); }}>New rule</Button>
        </div>
        {rules.length === 0 && !editing && (
          <p className="text-[11.5px] text-muted">No rules yet. Add one to flag junk text such as URLs or downloader credits.</p>
        )}
        {rules.map((rule) => (
          <div key={rule.id} className="flex flex-wrap items-center gap-2 rounded-lg bg-white/[.03] px-2 py-1.5 text-[11.5px]">
            <Switch checked={rule.enabled} onChange={() => void toggleRule(rule)} title="" />
            <button type="button" onClick={() => { setDraft(rule); setEditing(true); }}
              className="cursor-pointer font-medium hover:text-accent-hi">{rule.name}</button>
            <code className="text-faint">{rule.field} · /{rule.pattern}/{rule.flags} · {rule.action}</code>
            <button type="button" aria-label={`Delete ${rule.name}`} onClick={() => void deleteRule(rule)}
              className="ml-auto cursor-pointer rounded p-1 text-faint hover:bg-bad/15 hover:text-bad"><Trash2 className="size-3.5" /></button>
          </div>
        ))}
        {editing && (
          <div className="grid gap-2 rounded-lg border border-accent-hi/25 bg-accent/[.08] p-2.5 sm:grid-cols-2">
            <label className="space-y-0.5"><span className="text-[10px] uppercase text-faint">Name</span>
              <input value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })}
                placeholder="Drop URLs" className="w-full rounded-md border border-white/10 bg-white/[.05] px-2 py-1 text-[12px] outline-none" /></label>
            <label className="space-y-0.5"><span className="text-[10px] uppercase text-faint">Field (or *)</span>
              <input value={draft.field} onChange={(event) => setDraft({ ...draft, field: event.target.value })}
                placeholder="comment" className="w-full rounded-md border border-white/10 bg-white/[.05] px-2 py-1 font-mono text-[12px] outline-none" /></label>
            <label className="space-y-0.5 sm:col-span-2"><span className="text-[10px] uppercase text-faint">Regular expression</span>
              <input value={draft.pattern} onChange={(event) => setDraft({ ...draft, pattern: event.target.value })}
                placeholder="https?://\\S+" className="w-full rounded-md border border-white/10 bg-white/[.05] px-2 py-1 font-mono text-[12px] outline-none" /></label>
            <label className="space-y-0.5"><span className="text-[10px] uppercase text-faint">Flags + action</span>
              <div className="flex gap-1">
                <input value={draft.flags} onChange={(event) => setDraft({ ...draft, flags: event.target.value })}
                  className="w-16 rounded-md border border-white/10 bg-white/[.05] px-2 py-1 font-mono text-[12px] outline-none" />
                <select value={draft.action} onChange={(event) => setDraft({ ...draft, action: event.target.value as "replace" | "delete" })}
                  className="flex-1 rounded-md border border-white/10 bg-white/[.05] px-2 py-1 text-[12px] outline-none">
                  <option value="replace">replace with</option><option value="delete">delete match</option>
                </select>
              </div></label>
            <label className="space-y-0.5"><span className="text-[10px] uppercase text-faint">Replacement</span>
              <input value={draft.replacement} disabled={draft.action === "delete"}
                onChange={(event) => setDraft({ ...draft, replacement: event.target.value })}
                className="w-full rounded-md border border-white/10 bg-white/[.05] px-2 py-1 text-[12px] outline-none disabled:opacity-40" /></label>
            <div className="flex gap-2 sm:col-span-2">
              <Button size="sm" variant="primary" icon={<Pencil className="size-3.5" />} onClick={() => void saveRule()}>Save rule</Button>
              <Button size="sm" onClick={() => { setEditing(false); setDraft(EMPTY_DRAFT); }}>Cancel</Button>
            </div>
          </div>
        )}
      </section>

      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-1.5 text-[11.5px] text-muted">Min garbage score
          <input type="number" min={0} max={100} value={minScore}
            onChange={(event) => setMinScore(Math.max(0, Math.min(100, Number(event.target.value) || 0)))}
            className="w-16 rounded-md border border-white/10 bg-white/[.05] px-2 py-1 text-[12px] outline-none" /></label>
        <Button size="sm" icon={<RefreshCw className={`size-3.5 ${busy ? "animate-spin" : ""}`} />}
          onClick={() => void scan()}>Scan values</Button>
        <span className="ml-auto text-[11.5px] text-muted">{rows.length} value{rows.length === 1 ? "" : "s"}{limited ? " (capped)" : ""}</span>
      </div>

      {result && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-good/25 bg-good/[.08] px-3 py-2 text-[12px]">
          <CheckCircle2 className="size-4 text-good" />
          <span>Updated {result.changed.length} file(s){Object.keys(result.skipped).length ? `, skipped ${Object.keys(result.skipped).length}` : ""}</span>
          <Button size="sm" icon={<Undo2 className="size-3.5" />} onClick={() => void undo()}>Undo</Button>
        </div>
      )}

      <div className="flex min-h-0 flex-1 flex-col rounded-xl border border-white/[.08]">
        <VirtualTable rows={rows} columns={columns} rowId={keyOf} selected={selected} onSelect={setSelected}
          empty={<Empty icon={<RefreshCw className="size-6" />} title="No matching values"
            hint="Run a scan to find values flagged by your rules or the garbage-score filter." />} />
      </div>

      <div className="flex items-center gap-2">
        <Button variant="primary" disabled={!chosen.length || busy} icon={<CheckCircle2 className="size-4" />}
          onClick={() => void askPreview()}>Preview {chosen.length || ""} change{chosen.length === 1 ? "" : "s"}</Button>
        <span className="text-[11px] text-faint">Every change is shown before anything is written.</span>
      </div>

      {previewRows && (
        <Dialog.Root open onOpenChange={(open) => { if (!open) setPreviewRows(null); }}>
          <Dialog.Portal>
            <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm" />
            <Dialog.Content className="glass modal-panel fixed left-1/2 top-1/2 z-50 flex max-h-[80vh] w-[min(620px,94vw)] -translate-x-1/2 -translate-y-1/2 flex-col gap-2 p-5 focus:outline-none">
              <Dialog.Title className="text-[15px] font-semibold">Review hygiene changes</Dialog.Title>
              <Dialog.Description className="text-[11px] text-muted">
                Only error-free values are rewritten through the normal tag editor. One backup and one undo cover the batch.
              </Dialog.Description>
              <div className="scroll min-h-0 flex-1 space-y-1.5 overflow-y-auto">
                {previewRows.map((row, index) => (
                  <section key={`${row.path}:${row.field}:${row.index}:${index}`} className="rounded-lg border border-white/[.08] bg-white/[.03] p-2.5">
                    <div className="truncate text-[11px] text-faint" title={row.path}>{row.path} · {row.field}</div>
                    {row.error && <div className="mt-1 text-[11px] text-bad">{row.error}</div>}
                    <div className="mt-1 break-all text-[11px] text-muted">From: {row.current || <span className="text-faint">(empty)</span>}</div>
                    <div className="mt-0.5 break-all text-[11px]">
                      To: {row.delete ? <span className="text-bad">(remove value)</span> : row.planned ?? <span className="text-faint">—</span>}
                    </div>
                  </section>
                ))}
              </div>
              <div className="flex justify-end gap-2 pt-1">
                <Button onClick={() => setPreviewRows(null)}>Cancel</Button>
                <Button variant="primary" disabled={invalidPreview || busy} loading={busy}
                  onClick={() => void apply()}>Apply changes</Button>
              </div>
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      )}
    </div>
  );
}
