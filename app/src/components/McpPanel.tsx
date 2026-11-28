import {
  Bot, Check, Clipboard, Clock, Download, Plug, RefreshCw, ShieldCheck, Sparkles, Terminal, X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { Button, Empty, Tip } from "./ui";
import { core } from "../lib/core";
import { useStore } from "../lib/store";
import type { AgentOperation, McpApproval, McpAudit, McpServerOverview, McpToolItem } from "../lib/types";

const when = (ns: number) => new Date(ns / 1_000_000).toLocaleString();
const object = (value: unknown): Record<string, unknown> =>
  value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown> : {};
const text = (value: unknown) => typeof value === "string" ? value : String(value ?? "");

const SERVER_TEMPLATE = JSON.stringify({
  transport: "stdio",
  command: ["/absolute/path/to/server"],
  args: [],
  env: { CATALOG_HOME: "/path/to/catalog" },
  allow_tools: [],
  deny_tools: ["raw_sql", "write_file"],
}, null, 2);

function summary(approval: McpApproval) {
  try {
    const plan = object(JSON.parse(approval.plan_json));
    if (Array.isArray(plan.items)) return `${plan.items.length} item(s)`;
    const changes = object(plan.changes);
    if (Object.keys(changes).length) return `${Object.keys(changes).length} file(s)`;
    if (Array.isArray(plan.paths)) return `${plan.paths.length} item(s)`;
    if (plan.name) return `Playlist “${text(plan.name)}” · ${(plan.tracks as unknown[] ?? []).length} track(s)`;
    if (plan.agent) return text(plan.agent);
  } catch { /* show the raw plan */ }
  return approval.plan_json.slice(0, 120);
}

export function McpPanel() {
  const { roots, refreshRoots, refreshStats, refreshHistory } = useStore();
  const rootId = roots[0]?.id ?? 1;
  const [approvals, setApprovals] = useState<McpApproval[]>([]);
  const [applied, setApplied] = useState<McpApproval[]>([]);
  const [audit, setAudit] = useState<McpAudit[]>([]);
  const [servers, setServers] = useState<McpServerOverview[]>([]);
  const [tools, setTools] = useState<McpToolItem[]>([]);
  const [operations, setOperations] = useState<AgentOperation[]>([]);
  const [busy, setBusy] = useState("");
  const [name, setName] = useState("");
  const [config, setConfig] = useState("");
  const [toolServer, setToolServer] = useState(0);
  const [toolName, setToolName] = useState("");
  const [toolArgs, setToolArgs] = useState("{}");
  const [toolResult, setToolResult] = useState("");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [alias, setAlias] = useState("");
  const [canonical, setCanonical] = useState("");
  const [prompt, setPrompt] = useState("");
  const [seedQuery, setSeedQuery] = useState("");
  const [seeds, setSeeds] = useState<string[]>([]);
  const [seedHits, setSeedHits] = useState<Array<{ path: string; title: string; artist: string }>>([]);
  const [profileKind, setProfileKind] = useState("artist");
  const [profileName, setProfileName] = useState("");
  const [profileArtist, setProfileArtist] = useState("");
  const [profileSummary, setProfileSummary] = useState<Record<string, unknown> | null>(null);

  const reload = useCallback(async () => {
    try {
      const [pending, done, history, configured, agentOps] = await Promise.all([
        core.mcpApprovalsList(), core.mcpApprovalsList(false), core.mcpAuditList(60),
        core.mcpServersList(), core.agentOperationsList(60),
      ]);
      setApprovals(pending.items);
      setApplied(done.items.filter((item) => item.status === "applied"));
      setAudit(history.items);
      setServers(configured.items);
      setOperations(agentOps.items);
      if (!toolServer && configured.items.length) setToolServer(configured.items[0].id);
      setTools(await core.mcpToolsList().then((answer) => answer.items).catch(() => []));
    } catch (error) {
      toast.error((error as Error).message);
    }
  }, [toolServer]);

  useEffect(() => { void reload(); }, [reload]);

  useEffect(() => {
    const needle = seedQuery.trim();
    if (!needle) { setSeedHits([]); return; }
    let active = true;
    core.query({ q: needle, page_size: 6 }).then((result) => {
      if (active) setSeedHits(result.items.slice(0, 6).map((item) => ({
        path: String(item.path), title: String(item.title ?? ""), artist: String(item.artist ?? ""),
      })));
    }).catch(() => undefined);
    return () => { active = false; };
  }, [seedQuery]);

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

  const undo = async (operation: string) => {
    setBusy(operation);
    try {
      const answer = await core.agentUndo(operation);
      toast.success(`Undid ${answer.kind} · ${answer.restored} item(s)`);
      await Promise.all([reload(), refreshRoots(), refreshStats(), refreshHistory()]);
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy("");
    }
  };

  const addServer = async () => {
    if (!name.trim() || !config.trim()) return;
    try {
      await core.mcpServerAdd(name.trim(), JSON.parse(config));
      setName(""); setConfig("");
      toast.success("MCP server added — secrets must use {env:NAME} placeholders");
      await reload();
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const refreshTools = async (server: McpServerOverview) => {
    setBusy(`tools-${server.id}`);
    try {
      const answer = await core.mcpServerToolsRefresh(server.id, (line) => toast.message(line));
      setToolServer(server.id);
      setTools(await core.mcpToolsList(server.id).then((result) => result.items));
      toast.success(`Cached ${answer.items.length} tool(s) from ${server.name}`);
      await reload();
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy("");
    }
  };

  const callTool = async () => {
    if (!toolServer || !toolName) { toast.error("Choose a server and tool first"); return; }
    setBusy(`call-${toolName}`);
    try {
      const answer = await core.mcpServerToolCall(toolServer, toolName, JSON.parse(toolArgs || "{}"));
      setToolResult(JSON.stringify(answer, null, 2).slice(0, 6000));
      toast.success(answer.is_error ? "External tool reported an error" : "External tool call finished");
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy("");
    }
  };

  const exportConfig = async () => {
    try {
      const answer = await core.mcpConfigExport();
      const blob = new Blob([JSON.stringify(answer, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url; link.download = "cadenza-mcp-servers.json"; link.click();
      URL.revokeObjectURL(url);
      toast.success("Exported server configs without secrets");
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const proposeAlias = async () => {
    if (!alias.trim() || !canonical.trim()) { toast.error("Enter an alias and canonical name"); return; }
    setBusy("alias");
    try {
      const answer = await core.agentAliasPropose(alias.trim(), canonical.trim(), rootId);
      const proposal = object(answer.proposal);
      toast.success(`${text(proposal.count)} tag(s) proposed · approve in the queue`);
      await reload();
    } catch (error) { toast.error((error as Error).message); } finally { setBusy(""); }
  };

  const proposePlaylist = async () => {
    if (!seeds.length) { toast.error("Choose at least one seed track"); return; }
    setBusy("playlist");
    try {
      await core.agentPlaylistPropose(rootId, prompt, seeds);
      toast.success("Playlist draft proposed · approve in the queue");
      setSeeds([]); setSeedQuery(""); setPrompt("");
      await reload();
    } catch (error) { toast.error((error as Error).message); } finally { setBusy(""); }
  };

  const queueRefresh = async () => {
    if (!profileName.trim()) { toast.error("Enter an artist or album name"); return; }
    setBusy("profile");
    try {
      await core.agentProfileRefresh(profileKind, profileName.trim(), profileArtist.trim());
      toast.success("Metadata refresh proposed · approve in the queue");
      await reload();
    } catch (error) { toast.error((error as Error).message); } finally { setBusy(""); }
  };

  const summarizeProfile = async () => {
    if (!profileName.trim()) { toast.error("Enter an artist or album name"); return; }
    setBusy("summary");
    try {
      const answer = await core.agentProfileSummary(profileKind, profileName.trim(), profileArtist.trim());
      setProfileSummary(answer.summary);
    } catch (error) { toast.error((error as Error).message); } finally { setBusy(""); }
  };

  const operationFor = (approvalId: string) =>
    operations.find((item) => item.approval_id === approvalId && !item.undone);
  const visibleTools = useMemo(
    () => tools.filter((item) => toolServer === 0 || item.server_id === toolServer), [tools, toolServer]);

  return (
    <section className="rounded-2xl border border-white/[.08] bg-white/[.025] p-4">
      <h2 className="mb-1 flex items-center gap-2 text-[14px] font-semibold">
        <Bot className="size-4 text-accent-hi" />Model Context Protocol
      </h2>
      <p className="mb-3 text-[11.5px] leading-relaxed text-muted">
        Cadenza serves a local stdio MCP server (<code className="text-text">cadenza mcp</code>) and can
        consume explicit external servers. Read tools work immediately; every write, from any host or
        agent, becomes a proposal that must be approved here. Host identity is logged, never trusted.
      </p>

      <div className="mb-4 rounded-xl border border-good/20 bg-good/[.06] p-3">
        <div className="mb-2 flex items-center gap-2 text-[12px] font-medium">
          <ShieldCheck className="size-4 text-good" />Pending proposals
        </div>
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

      {applied.length > 0 && (
        <div className="mb-4 rounded-xl border border-white/[.08] p-3">
          <div className="mb-2 flex items-center gap-2 text-[12px] font-medium">
            <RefreshCw className="size-4 text-muted" />Applied agent writes
          </div>
          {applied.slice(0, 12).map((item) => {
            const operation = operationFor(item.id);
            return (
              <div key={item.id} className="mb-1 flex flex-wrap items-center gap-2 rounded-lg bg-white/[.03] px-2.5 py-1.5 text-[11px]">
                <span className="font-medium">{item.tool}</span>
                <span className="text-muted">{summary(item)}</span>
                <span className="text-faint">{when(item.created_ns)}</span>
                <div className="ml-auto">
                  {operation ? (
                    <Button size="sm" disabled={busy === operation.id} icon={<RefreshCw className="size-3" />}
                      onClick={() => void undo(operation.id)}>Undo</Button>
                  ) : <span className="text-[10px] text-faint">no undo record</span>}
                </div>
              </div>
            );
          })}
        </div>
      )}

      <div className="mb-4">
        <div className="mb-2 flex items-center gap-2 text-[12px] font-medium">
          <Clock className="size-4 text-muted" />Recent tool calls
        </div>
        {audit.length ? (
          <div className="max-h-[170px] overflow-y-auto rounded-xl border border-white/[.08]">
            {audit.map((item) => (
              <div key={item.id} className="flex flex-wrap items-center gap-2 border-b border-white/[.05] px-2.5 py-1.5 text-[11px] last:border-0">
                <span className="font-medium">{item.tool}</span>
                <span className="truncate text-muted">{item.result_summary}</span>
                <span className="ml-auto shrink-0 text-faint">{item.host} · {when(item.created_ns)}</span>
              </div>
            ))}
          </div>
        ) : <Empty icon={<Clipboard className="size-5" />} title="No MCP calls yet"
          hint="Connect an MCP host to cadenza mcp to see its audited calls here." />}
      </div>

      <div className="mb-4 rounded-xl border border-white/[.08] p-3">
        <div className="mb-2 flex items-center gap-2 text-[12px] font-medium">
          <Sparkles className="size-4 text-accent-hi" />Agent workflows
        </div>
        <p className="mb-2 text-[10.5px] leading-snug text-faint">
          Local, deterministic rules only. Each action proposes a bounded plan; the AI never supplies
          file IDs, tag values or a final track order.
        </p>
        <div className="grid gap-2 md:grid-cols-3">
          <div className="rounded-lg border border-white/[.08] p-2">
            <div className="mb-1 text-[11px] font-semibold">Artist aliases</div>
            <input value={alias} onChange={(event) => setAlias(event.target.value)}
              placeholder="Current alias" aria-label="Current artist alias"
              className="mb-1 w-full rounded-lg border border-white/10 bg-black/20 px-2 py-1.5 text-[11px] outline-none focus:border-accent-hi" />
            <input value={canonical} onChange={(event) => setCanonical(event.target.value)}
              placeholder="Canonical name" aria-label="Canonical artist name"
              className="mb-1 w-full rounded-lg border border-white/10 bg-black/20 px-2 py-1.5 text-[11px] outline-none focus:border-accent-hi" />
            <Button size="sm" disabled={busy === "alias"} onClick={() => void proposeAlias()}>
              Propose corrections
            </Button>
          </div>
          <div className="rounded-lg border border-white/[.08] p-2">
            <div className="mb-1 text-[11px] font-semibold">Playlist from seeds</div>
            <input value={prompt} onChange={(event) => setPrompt(event.target.value)}
              placeholder="e.g. 30 tracks, no live, 70s" aria-label="Playlist prompt"
              className="mb-1 w-full rounded-lg border border-white/10 bg-black/20 px-2 py-1.5 text-[11px] outline-none focus:border-accent-hi" />
            <input value={seedQuery} onChange={(event) => setSeedQuery(event.target.value)}
              placeholder="Find seed tracks" aria-label="Find seed tracks"
              className="mb-1 w-full rounded-lg border border-white/10 bg-black/20 px-2 py-1.5 text-[11px] outline-none focus:border-accent-hi" />
            {seedHits.length > 0 && (
              <div className="glass-inset mb-1 max-h-24 overflow-auto rounded-lg p-1">
                {seedHits.map((hit) => (
                  <button key={hit.path} type="button"
                    onClick={() => setSeeds((current) => current.includes(hit.path) ? current : [...current, hit.path].slice(0, 2))}
                    className="block w-full cursor-pointer truncate rounded px-1.5 py-1 text-left text-[10px] hover:bg-white/10">
                    {hit.title} · {hit.artist}
                  </button>
                ))}
              </div>
            )}
            <div className="mb-1 truncate text-[10px] text-faint">
              Seeds: {seeds.length ? seeds.map((path) => path.split("/").pop()).join(", ") : "none"}
            </div>
            <Button size="sm" disabled={busy === "playlist" || !seeds.length}
              onClick={() => void proposePlaylist()}>Propose playlist</Button>
          </div>
          <div className="rounded-lg border border-white/[.08] p-2">
            <div className="mb-1 text-[11px] font-semibold">Profile context</div>
            <div className="mb-1 flex gap-1">
              {["artist", "album", "track"].map((kind) => (
                <button key={kind} type="button" onClick={() => setProfileKind(kind)}
                  className={`cursor-pointer rounded-md border px-1.5 py-0.5 text-[10px] ${
                    profileKind === kind ? "border-accent-hi bg-accent/20" : "border-white/10 text-faint"}`}>
                  {kind}
                </button>
              ))}
            </div>
            {profileKind === "album" && (
              <input value={profileArtist} onChange={(event) => setProfileArtist(event.target.value)}
                placeholder="Artist" aria-label="Album artist"
                className="mb-1 w-full rounded-lg border border-white/10 bg-black/20 px-2 py-1.5 text-[11px]" />
            )}
            <input value={profileName} onChange={(event) => setProfileName(event.target.value)}
              placeholder={profileKind === "track" ? "Track path" : "Name"}
              aria-label="Profile name"
              className="mb-1 w-full rounded-lg border border-white/10 bg-black/20 px-2 py-1.5 text-[11px]" />
            <div className="flex gap-1">
              <Button size="sm" disabled={busy === "summary"} onClick={() => void summarizeProfile()}>
                Summarize
              </Button>
              {profileKind !== "track" && (
                <Button size="sm" variant="subtle" disabled={busy === "profile"}
                  onClick={() => void queueRefresh()}>Propose refresh</Button>
              )}
            </div>
            {profileSummary && (
              <div className="glass-inset mt-1 max-h-28 overflow-auto rounded-lg p-2 text-[10px] text-muted">
                <div className="font-semibold text-text">{text(profileSummary.name)}</div>
                <div>{text(profileSummary.source_label)}</div>
                <div className="mt-1">{Object.keys(object(profileSummary.facts)).length} cached fact(s) ·
                  {(profileSummary.sources as unknown[] ?? []).length} source(s)</div>
                {text(profileSummary.bio) && <div className="mt-1 line-clamp-3">{text(profileSummary.bio)}</div>}
              </div>
            )}
          </div>
        </div>
      </div>

      <div>
        <div className="mb-2 flex items-center gap-2 text-[12px] font-medium">
          <Plug className="size-4 text-muted" />External MCP servers
        </div>
        <p className="mb-2 text-[11px] text-faint">
          Disabled by default; nothing is contacted until you refresh tools or call one. Secrets must be
          <code className="text-text"> {"{env:NAME}"} </code> placeholders, never literals.
        </p>
        <div className="space-y-1.5">
          {servers.map((server) => (
            <div key={server.id} className="rounded-xl border border-white/[.08] bg-white/[.035] px-2.5 py-2 text-[11.5px]">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`size-1.5 rounded-full ${server.enabled ? "bg-good" : "bg-faint"}`} />
                <div className="min-w-0 flex-1">
                  <div className="truncate">{server.name}</div>
                  <div className="truncate text-faint">
                    {server.transport} · {server.tools} cached tool(s) · {server.allowed} allowed
                  </div>
                </div>
                <Tip text={server.enabled ? "Remove its tools from the registry view" : "Enable server"}>
                  <Button size="sm" onClick={() => void core.mcpServerUpdate(server.id,
                    { enabled: !server.enabled }).then(reload)}>
                    {server.enabled ? "Disable" : "Enable"}
                  </Button>
                </Tip>
                <Button size="sm" variant="subtle" disabled={busy === `tools-${server.id}` || !server.enabled}
                  icon={<RefreshCw className="size-3" />} onClick={() => void refreshTools(server)}>
                  Tools
                </Button>
                <button type="button" aria-label={`Remove ${server.name}`}
                  onClick={() => void core.mcpServerRemove(server.id).then(reload)}
                  className="cursor-pointer rounded-lg p-1.5 text-muted hover:bg-white/10 hover:text-bad">
                  <X className="size-4" />
                </button>
              </div>
            </div>
          ))}
        </div>

        <div className="mt-2 grid gap-2 md:grid-cols-[1fr_2fr_auto_auto]">
          <input value={name} onChange={(event) => setName(event.target.value)} placeholder="Server name"
            aria-label="MCP server name"
            className="rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 text-[12px] outline-none focus:border-accent-hi/60" />
          <input value={config} onChange={(event) => setConfig(event.target.value)}
            placeholder='{"command":["python","-m","server"]}' aria-label="MCP server config"
            className="rounded-lg border border-white/10 bg-white/[.05] px-2.5 py-1.5 font-mono text-[11px] outline-none focus:border-accent-hi/60" />
          <Button variant="subtle" onClick={() => setConfig(SERVER_TEMPLATE)}>Template</Button>
          <Button onClick={() => void addServer()} disabled={!name.trim() || !config.trim()}>Add</Button>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button type="button" onClick={() => setShowAdvanced((value) => !value)}
            className="cursor-pointer text-[11px] text-accent-hi">
            {showAdvanced ? "Hide tool browser" : "Browse and call external tools"}
          </button>
          <Button size="sm" variant="ghost" icon={<Download className="size-3.5" />}
            onClick={() => void exportConfig()}>Export configs</Button>
        </div>

        {showAdvanced && (
          <div className="mt-2 rounded-xl border border-white/[.08] p-2.5">
            <div className="mb-2 grid gap-2 md:grid-cols-[1fr_2fr]">
              <select value={toolServer} onChange={(event) => {
                const id = Number(event.target.value); setToolServer(id); setToolName("");
              }} aria-label="Tool server"
                className="rounded-lg border border-white/10 bg-black/20 px-2 py-1.5 text-[11px]">
                <option value={0}>All enabled servers</option>
                {servers.map((server) => <option key={server.id} value={server.id}>{server.name}</option>)}
              </select>
              <select value={toolName} onChange={(event) => setToolName(event.target.value)}
                aria-label="External tool"
                className="rounded-lg border border-white/10 bg-black/20 px-2 py-1.5 text-[11px]">
                <option value="">Choose a tool…</option>
                {visibleTools.map((tool) => (
                  <option key={`${tool.server_id}-${tool.name}`} value={tool.name}>
                    {tool.server_name} · {tool.name}{tool.allowed ? "" : " (denied)"}
                  </option>
                ))}
              </select>
            </div>
            {visibleTools.find((tool) => tool.name === toolName) && (
              <div className="mb-2 text-[10px] text-faint">
                {visibleTools.find((tool) => tool.name === toolName)?.description}
              </div>
            )}
            <textarea value={toolArgs} onChange={(event) => setToolArgs(event.target.value)}
              aria-label="External tool arguments" rows={3}
              className="mb-2 w-full rounded-lg border border-white/10 bg-black/20 px-2 py-1.5 font-mono text-[11px] outline-none focus:border-accent-hi" />
            <Button size="sm" icon={<Terminal className="size-3.5" />} disabled={!toolName || !!busy}
              onClick={() => void callTool()}>Call tool</Button>
            {toolResult && (
              <pre className="glass-inset mt-2 max-h-52 overflow-auto rounded-lg p-2 text-[10px] text-muted">
                {toolResult}
              </pre>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
