import { Bot, Check, Clipboard, Clock, Plug, ShieldCheck, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Button, Empty } from "./ui";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import type { McpApproval, McpAudit, McpServerConfig } from "../lib/types";

const when = (ns: number) => new Date(ns / 1_000_000).toLocaleString();

function summary(approval: McpApproval) {
  try {
    const plan = JSON.parse(approval.plan_json);
    if (Array.isArray(plan.items)) return `${plan.items.length} tag frame(s)`;
    if (Array.isArray(plan.paths)) return `${plan.paths.length} item(s)`;
    if (Array.isArray(plan.changes)) return `${plan.changes.length} track(s)`;
    if (plan.name) return `Playlist “${plan.name}” · ${(plan.tracks ?? []).length} track(s)`;
  } catch { /* show the raw plan */ }
  return approval.plan_json.slice(0, 120);
}

export function McpPanel() {
  const { refreshRoots, refreshStats, refreshHistory } = useStore();
  const [approvals, setApprovals] = useState<McpApproval[]>([]);
  const [audit, setAudit] = useState<McpAudit[]>([]);
  const [servers, setServers] = useState<McpServerConfig[]>([]);
  const [busy, setBusy] = useState("");
  const [name, setName] = useState("");
  const [command, setCommand] = useState("");

  const reload = useCallback(async () => {
    try {
      const [pending, history, configured] = await Promise.all([
        core.mcpApprovalsList(), core.mcpAuditList(60), core.mcpServersList(),
      ]);
      setApprovals(pending.items);
      setAudit(history.items);
      setServers(configured.items);
    } catch (error) {
      toast.error((error as Error).message);
    }
  }, []);

  useEffect(() => { void reload(); }, [reload]);

  const decide = async (approval: McpApproval, approved: boolean) => {
    setBusy(approval.id);
    try {
      const answer = await core.mcpApprovalDecide(approval.id, approved);
      toast.success(approved ? `Applied · ${answer.status}` : "Proposal rejected");
      await Promise.all([reload(), refreshRoots(), refreshStats(), refreshHistory()]);
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy("");
    }
  };

  const addServer = async () => {
    if (!name.trim() || !command.trim()) return;
    try {
      const config = JSON.parse(command);
      await core.mcpServerAdd(name.trim(), config);
      setName(""); setCommand("");
      toast.success("MCP server added");
      await reload();
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  return (
    <section className="rounded-2xl border border-white/[.08] bg-white/[.025] p-4">
      <h2 className="mb-1 flex items-center gap-2 text-[14px] font-semibold"><Bot className="size-4 text-accent-hi" />Model Context Protocol</h2>
      <p className="mb-3 text-[11.5px] leading-relaxed text-muted">
        Cadenza can serve a local stdio MCP server (<code className="text-text">cadenza mcp</code>).
        Its tools are read-only; any write returns a proposal that must be approved here.
        Host identity is logged but never used to grant write access.
      </p>

      <div className="mb-4 rounded-xl border border-good/20 bg-good/[.06] p-3">
        <div className="mb-2 flex items-center gap-2 text-[12px] font-medium"><ShieldCheck className="size-4 text-good" />Pending proposals</div>
        {approvals.length ? approvals.map((item) => (
          <div key={item.id} className="mb-1.5 flex flex-wrap items-center gap-2 rounded-lg border border-white/[.08] bg-white/[.035] px-2.5 py-2 text-[11.5px]">
            <Check className="size-3.5 text-accent-hi" />
            <span className="font-medium">{item.tool}</span>
            <span className="text-muted">{summary(item)}</span>
            <span className="text-faint">from {item.host || "unknown"} · {when(item.created_ns)}</span>
            <div className="ml-auto flex gap-1.5">
              <Button size="sm" disabled={busy === item.id} onClick={() => void decide(item, false)}
                icon={<X className="size-3.5" />}>Reject</Button>
              <Button size="sm" variant="primary" disabled={busy === item.id}
                onClick={() => void decide(item, true)} icon={<Check className="size-3.5" />}>Approve</Button>
            </div>
          </div>
        )) : <div className="py-1 text-[11.5px] text-faint">No pending writes. The library has not changed.</div>}
      </div>

      <div className="mb-4">
        <div className="mb-2 flex items-center gap-2 text-[12px] font-medium"><Clock className="size-4 text-muted" />Recent tool calls</div>
        {audit.length ? (
          <div className="max-h-[180px] overflow-y-auto rounded-xl border border-white/[.08]">
            {audit.map((item) => (
              <div key={item.id} className="flex flex-wrap items-center gap-2 border-b border-white/[.05] px-2.5 py-1.5 text-[11px] last:border-0">
                <span className="font-medium">{item.tool}</span>
                <span className="truncate text-muted">{item.result_summary}</span>
                <span className="ml-auto shrink-0 text-faint">{item.host} · {when(item.created_ns)}</span>
              </div>
            ))}
          </div>
        ) : <Empty icon={<Clipboard className="size-5" />} title="No MCP calls yet" hint="Connect an MCP host to cadenza mcp to see its audited calls here." />}
      </div>

      <div>
        <div className="mb-2 flex items-center gap-2 text-[12px] font-medium"><Plug className="size-4 text-muted" />Connected MCP servers</div>
        <p className="mb-2 text-[11px] text-faint">Optional servers whose tools Cadenza can consume. Stored locally; nothing is contacted until you use it.</p>
        <div className="space-y-1.5">
          {servers.map((server) => {
            let label = server.config_json;
            try { label = (JSON.parse(server.config_json).command ?? []).join(" ") || server.config_json; } catch { /* raw */ }
            return (
              <div key={server.id} className="flex items-center gap-2 rounded-xl border border-white/[.08] bg-white/[.035] px-2.5 py-2 text-[11.5px]">
                <div className="min-w-0 flex-1">
                  <div className="truncate">{server.name}</div>
                  <div className="truncate text-faint" title={label}>{label}</div>
                </div>
                <Button size="sm" onClick={() => void core.mcpServerUpdate(server.id, { enabled: !server.enabled }).then(reload)}>
                  {server.enabled ? "Disable" : "Enable"}
                </Button>
                <button type="button" aria-label={`Remove ${server.name}`} onClick={() => void core.mcpServerRemove(server.id).then(reload)}
                  className="cursor-pointer rounded-lg p-1.5 text-muted hover:bg-white/10 hover:text-bad"><X className="size-4" /></button>
              </div>
            );
          })}
        </div>
        <div className="mt-2 grid gap-2 sm:grid-cols-[1fr_2fr_auto]">
          <input value={name} onChange={(event) => setName(event.target.value)} placeholder="Server name"
            className="rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12px] outline-none focus:border-accent-hi/60" />
          <input value={command} onChange={(event) => setCommand(event.target.value)} placeholder='{"command":["python","-m","server"]}'
            className="rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 font-mono text-[11px] outline-none focus:border-accent-hi/60" />
          <Button onClick={() => void addServer()} disabled={!name.trim() || !command.trim()}>Add</Button>
        </div>
      </div>
    </section>
  );
}
