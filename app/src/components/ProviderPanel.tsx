import * as Dialog from "@radix-ui/react-dialog";
import { CheckCircle2, ExternalLink, Loader2, Search, ShieldCheck, Undo2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import type {
  MetadataProvider, ProviderPreview, ProviderPreviewRow, ProviderSearchResult,
} from "../lib/types";
import { Button, Empty } from "./ui";

/**
 * Opt-in provider search for an artist/album profile. Every lookup is explicit,
 * cached with provenance, and never writes tags until the user reviews a diff
 * and presses Apply (one backup, one undo for the whole batch).
 */
export function ProviderPanel({ query, path, tracks, onApplied }: {
  query: string; path: string; tracks: string[]; onApplied?: () => void;
}) {
  const { startActivity, appendLog, finishActivity, undoOperation, refreshStats, refreshRoots } = useStore();
  const [providers, setProviders] = useState<MetadataProvider[]>([]);
  const [name, setName] = useState("lastfm");
  const [text, setText] = useState(query);
  const [result, setResult] = useState<ProviderSearchResult | null>(null);
  const [selected, setSelected] = useState("");
  const [preview, setPreview] = useState<ProviderPreview | null>(null);
  const [operation, setOperation] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { setText(query); setResult(null); setSelected(""); }, [query]);

  useEffect(() => {
    let live = true;
    void core.metadataProviders().then((answer) => {
      if (!live) return;
      setProviders(answer.items);
      const first = answer.items.find((item) => item.enabled);
      if (first) setName(first.name);
    }).catch((error) => toast.error((error as Error).message));
    return () => { live = false; };
  }, []);

  const active = providers.find((item) => item.name === name);
  const enabled = providers.filter((item) => item.enabled);

  const search = useCallback(async (cached = false) => {
    if (!text.trim()) return;
    if (!active?.enabled) {
      toast.error(`${active?.label ?? "Provider"} is off; enable it in Settings first`);
      return;
    }
    setBusy(true);
    try {
      const answer = cached
        ? await core.metadataProviderCached(name, text.trim())
        : await core.metadataProviderSearch(name, text.trim());
      if (!answer) { toast.info("No cached result; run a search first"); setResult(null); }
      else {
        setResult(answer);
        setSelected(answer.items[0] ? String(answer.items[0].id) : "");
      }
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  }, [active, name, text]);

  const askPreview = async () => {
    if (!result || !selected || !tracks.length) return;
    setBusy(true);
    try {
      setPreview(await core.metadataProviderPreview(name, result.query, selected, path, tracks));
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    if (!preview || !Object.keys(preview.changes).length) return;
    const activity = startActivity({
      title: `Provider tags · ${preview.label}`,
      detail: `${Object.keys(preview.changes).length} file(s) · backup saved`, root: path,
    });
    setBusy(true);
    try {
      const answer = await core.applyEdits(path, preview.changes, null, false, false, {});
      finishActivity(activity, "done", answer.operation);
      setOperation(answer.operation);
      setPreview(null);
      void refreshStats();
      onApplied?.();
      toast.success(`Updated ${answer.changed.length} file(s) · backup saved`);
    } catch (error) {
      appendLog(activity, (error as Error).message);
      finishActivity(activity, "error");
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const undo = async () => {
    if (!operation) return;
    try {
      const restored = await undoOperation(operation);
      await refreshRoots();
      setOperation("");
      onApplied?.();
      toast.success(`Restored ${restored} file${restored === 1 ? "" : "s"}`);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const rows: ProviderPreviewRow[] = preview?.items ?? [];
  const clean = rows.filter((row) => !row.error && Object.keys(row.planned).length);

  return (
    <section className="rounded-2xl border border-white/[.08] bg-white/[.025] p-3.5">
      <div className="mb-2 flex items-center gap-2">
        <ShieldCheck className="size-4 text-accent-hi" />
        <h2 className="text-[13px] font-semibold">Provider lookups</h2>
        <span className="text-[10.5px] text-faint">optional · cached with provenance · no silent tag writes</span>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <select value={name} onChange={(event) => { setName(event.target.value); setResult(null); }}
          className="rounded-lg border border-white/10 bg-white/[.05] px-2 py-1.5 text-[11.5px]">
          {providers.map((item) => (
            <option key={item.name} value={item.name}>
              {item.label}{item.enabled ? "" : " (off)"}
            </option>
          ))}
        </select>
        <input value={text} onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => { if (event.key === "Enter") void search(); }}
          placeholder="Artist or release to look up"
          className="min-w-[160px] flex-1 rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[11.5px]" />
        <Button size="sm" variant="primary" disabled={busy || !text.trim()}
          icon={<Search className="size-3.5" />} onClick={() => void search()}>Search</Button>
        <Button size="sm" disabled={busy || !text.trim()}
          onClick={() => void search(true)}>Cached</Button>
      </div>
      {active && (
        <p className="mt-1.5 text-[10.5px] text-muted">
          {active.description} {active.key_env && !active.enabled &&
            `Enable it in Settings and set ${active.key_env} in the environment.`}
          <a href={active.terms_url} target="_blank" rel="noreferrer"
            className="ml-1 inline-flex items-center gap-0.5 text-accent-hi hover:underline">
            API terms <ExternalLink className="size-2.5" />
          </a>
        </p>
      )}
      {!enabled.length && (
        <p className="mt-1.5 text-[10.5px] text-warn">All providers are off by default. Enable one in Settings to search.</p>
      )}

      {result && (
        <div className="mt-2.5 space-y-1.5">
          {result.items.length === 0 && <p className="text-[11px] text-faint">No results.</p>}
          {result.items.map((item) => (
            <label key={String(item.id)} className={`flex cursor-pointer items-start gap-2 rounded-lg border p-2 text-[11.5px] ${
              selected === String(item.id) ? "border-accent-hi/60 bg-accent-hi/[.08]" : "border-white/[.08] bg-white/[.02]"}`}>
              <input type="radio" name="provider-result" checked={selected === String(item.id)}
                onChange={() => setSelected(String(item.id))} className="mt-0.5" />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium">{item.title}</span>
                <span className="block truncate text-faint">
                  {Object.entries(item.facts).filter(([key, value]) => value && key !== "source_url")
                    .slice(0, 5).map(([key, value]) => `${key}: ${value}`).join(" · ")}
                </span>
              </span>
            </label>
          ))}
          {result.sources.map((source) => (
            <div key={source.url} className="flex items-center gap-1 text-[10px] text-faint">
              <ShieldCheck className="size-3" />
              <span>{source.attribution} · {source.license}</span>
              <a href={source.url} target="_blank" rel="noreferrer" className="text-accent-hi hover:underline">source</a>
            </div>
          ))}
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <Button size="sm" variant="primary" disabled={!selected || !tracks.length || busy}
              icon={busy ? <Loader2 className="size-3.5 animate-spin" /> : <CheckCircle2 className="size-3.5" />}
              onClick={() => void askPreview()}>Preview tag changes</Button>
            <span className="text-[10.5px] text-faint">Targets {tracks.length} local track(s). Nothing is written until you apply.</span>
          </div>
        </div>
      )}

      {operation && (
        <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-good/25 bg-good/[.08] px-2.5 py-1.5 text-[11px]">
          <CheckCircle2 className="size-3.5 text-good" />
          <span>Tags updated with one backup saved.</span>
          <Button size="sm" icon={<Undo2 className="size-3.5" />} onClick={() => void undo()}>Undo</Button>
        </div>
      )}

      {preview && (
        <Dialog.Root open onOpenChange={(open) => { if (!open) setPreview(null); }}>
          <Dialog.Portal>
            <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm" />
            <Dialog.Content className="glass modal-panel fixed left-1/2 top-1/2 z-50 flex max-h-[80vh] w-[min(620px,94vw)] -translate-x-1/2 -translate-y-1/2 flex-col gap-2 p-5 focus:outline-none">
              <Dialog.Title className="text-[15px] font-semibold">Review provider tag changes</Dialog.Title>
              <Dialog.Description className="text-[11px] text-muted">
                {preview.label} facts mapped onto writable registry fields. One backup and one undo cover the batch.
              </Dialog.Description>
              <div className="scroll min-h-0 flex-1 space-y-1.5 overflow-y-auto">
                {rows.map((row) => (
                  <section key={row.path} className="rounded-lg border border-white/[.08] bg-white/[.03] p-2.5">
                    <div className="truncate text-[11px] text-faint" title={row.path}>{row.path}</div>
                    {row.error && <div className="mt-1 text-[11px] text-bad">{row.error}</div>}
                    {Object.entries(row.planned).map(([field, values]) => (
                      <div key={field} className="mt-1 break-all text-[11px]">
                        <span className="text-muted">{field}: </span>
                        <span>{row.current[field] || <span className="text-faint">(empty)</span>}</span>
                        <span className="mx-1 text-faint">→</span>
                        <span className="text-accent-hi">{values.join(", ")}</span>
                      </div>
                    ))}
                    {!row.error && !Object.keys(row.planned).length && (
                      <div className="mt-1 text-[11px] text-faint">Already up to date.</div>
                    )}
                  </section>
                ))}
              </div>
              <div className="flex justify-end gap-2 pt-1">
                <Button onClick={() => setPreview(null)}>Cancel</Button>
                <Button variant="primary" disabled={!clean.length || busy} loading={busy}
                  onClick={() => void apply()}>Apply {clean.length} change{clean.length === 1 ? "" : "s"}</Button>
              </div>
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      )}
      {!result && !providers.length && (
        <Empty icon={<Search className="size-6" />} title="No providers loaded" hint="Core returned no provider descriptors." />
      )}
    </section>
  );
}
