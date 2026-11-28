import { ExternalLink, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { core } from "../lib/core";
import type { MetadataProvider } from "../lib/types";
import { Button, Switch } from "./ui";

const PLACEHOLDER = /^\{env:[A-Za-z_][A-Za-z0-9_]*\}$/;

/** Opt-in configuration for the direct provider adapters. Secrets are never literals. */
export function ProviderSettingsPanel() {
  const [items, setItems] = useState<MetadataProvider[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});

  const load = useCallback(async () => {
    try {
      const answer = await core.metadataProviders();
      setItems(answer.items);
      setDrafts(Object.fromEntries(answer.items.map((item) =>
        [item.name, item.key || `{env:${item.key_env}}`])));
    } catch (error) {
      toast.error((error as Error).message);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const save = async (item: MetadataProvider) => {
    const key = (drafts[item.name] ?? "").trim();
    if (key && !PLACEHOLDER.test(key)) {
      toast.error("Keys must be {env:NAME} placeholders; literal secrets are rejected");
      return;
    }
    try {
      await core.metadataProviderSave(item.name, item.enabled, { key });
      toast.success(`${item.label} settings saved locally`);
      await load();
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  return (
    <section className="rounded-2xl border border-white/[.08] bg-white/[.025] p-4">
      <div className="mb-1 flex items-center gap-2">
        <ShieldCheck className="size-4 text-accent-hi" />
        <h2 className="text-[14px] font-semibold">Metadata providers</h2>
      </div>
      <p className="mb-3 text-[11.5px] text-muted">
        Optional Last.fm, Discogs and AcoustID adapters. All are off by default. Keys are never
        stored as literals — use a <code className="text-accent-hi">{"{env:NAME}"}</code> placeholder
        and set that variable in the process environment before starting Cadenza. Lookups are
        explicit, cached with source/URL/fetched/license provenance, and never write tags on their own.
      </p>
      <div className="space-y-2">
        {items.map((item) => (
          <div key={item.name} className="rounded-xl border border-white/[.08] bg-white/[.02] p-3">
            <Switch checked={item.enabled} title={item.label} detail={item.description}
              onChange={(enabled) => setItems((current) => current.map((row) =>
                row.name === item.name ? { ...row, enabled } : row))} />
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <span className="w-[104px] shrink-0 text-[11px] text-faint">{item.key_label}</span>
              <input value={drafts[item.name] ?? ""}
                placeholder={`{env:${item.key_env}}`}
                onChange={(event) => setDrafts((current) => ({ ...current, [item.name]: event.target.value }))}
                className="min-w-[180px] flex-1 rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 font-mono text-[11.5px]" />
              <Button size="sm" variant="primary" onClick={() => void save(item)}>Save</Button>
              <a href={item.terms_url} target="_blank" rel="noreferrer"
                className="inline-flex items-center gap-1 text-[11px] text-accent-hi hover:underline">
                API terms <ExternalLink className="size-3" />
              </a>
            </div>
            <p className="mt-1 text-[10.5px] text-faint">
              Environment variable: <code className="text-muted">{item.key_env}</code> · {item.license}
            </p>
          </div>
        ))}
      </div>
    </section>
  );
}
