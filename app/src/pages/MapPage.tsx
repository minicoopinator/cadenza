import {
  Background, BackgroundVariant, BaseEdge, Controls, EdgeLabelRenderer, Handle, MiniMap, Position,
  ReactFlow, ReactFlowProvider, getBezierPath, useReactFlow,
  type Edge, type EdgeProps, type EdgeTypes, type Node, type NodeProps, type NodeTypes,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import clsx from "clsx";
import {
  ArrowDown, ArrowUp, Disc3, EyeOff, FileAudio, GitFork, Info, Link2, ListMusic, Music2,
  Network, Pin, Play, Plus, RefreshCw, Save, Search, StickyNote, Tags, ThumbsDown, Trash2,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { Button, ConfirmDialog, Empty, Glass, Tip, formatDuration } from "../components/ui";
import { core } from "../lib/core";
import { toPlayable } from "../lib/playable";
import { useStore } from "../lib/store";
import type {
  GraphDegrees, GraphEdge, GraphExplanation, GraphMode, GraphNeighbors, GraphNode,
  GraphPath, GraphPaths, GraphSummary, GraphTrackItem,
} from "../lib/types";

const FALLBACK_MODES: GraphMode[] = [
  { id: "library", label: "Only my library" },
  { id: "known", label: "Known music graph" },
  { id: "mixed", label: "Mixed" },
];
const LINK_RELATIONS = [
  "user_linked", "similar_to", "collaborated_with", "influenced_by",
  "playlist_cooccurrence", "local_library_neighbor", "same_genre", "covered_by",
];
const KIND_ICON = {
  artist: Music2, album: Disc3, file: FileAudio, genre: Tags,
  playlist: ListMusic, note: StickyNote, label: Tags, scene: Network,
};
const KIND_COLOR: Record<string, string> = {
  artist: "#7aa8ff", album: "#9d7bff", file: "#63d1b1", genre: "#f0b45e",
  playlist: "#f27ba4", note: "#a0a6b5", label: "#f0b45e", scene: "#7aa8ff",
};

function sourceTone(source: string) {
  if (source === "user") return "text-accent-hi";
  if (source.startsWith("local")) return "text-good";
  return "text-warn";
}

function fetchedLabel(ns: number) {
  if (!ns) return "local";
  try { return new Date(ns / 1_000_000).toLocaleDateString(); } catch { return "unknown"; }
}

type MapNodeData = {
  node: GraphNode;
  pinned: boolean;
  onExpand: (id: string) => void;
  onPin: (id: string) => void;
};
type MapFlowNode = Node<MapNodeData, "map">;

function MapNodeCard({ data, selected }: NodeProps<MapFlowNode>) {
  const { node, pinned, onExpand, onPin } = data;
  const Icon = KIND_ICON[node.kind as keyof typeof KIND_ICON] ?? GitFork;
  const color = KIND_COLOR[node.kind] ?? "#9aa4b8";
  return (
    <div className={clsx(
      "group relative w-[196px] rounded-xl border bg-[#191c23]/95 px-2.5 py-2 shadow-lg transition",
      selected ? "border-accent-hi ring-2 ring-accent/30" : "border-white/12 hover:border-white/25",
      node.disliked ? "opacity-55" : "",
    )}>
      <Handle type="target" position={Position.Left} className="!size-2 !border-white/30 !bg-accent" />
      <div className="flex items-start gap-2">
        <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-lg"
          style={{ background: `${color}22`, color }}>
          <Icon className="size-3.5" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[12px] font-semibold" title={node.name}>{node.name || node.id}</div>
          <div className="mt-0.5 flex items-center gap-1.5 text-[9.5px] text-faint">
            <span>{node.kind}</span>
            {node.local_track_count > 0 && <span>· {node.local_track_count} local</span>}
            {node.degree > 0 && <span>· d{node.degree}</span>}
            {Boolean(node.disliked) && (
              <span className="inline-flex items-center gap-0.5 rounded bg-bad/15 px-1 py-0.5 text-bad">
                <ThumbsDown className="size-2.5" /> disliked
              </span>
            )}
          </div>
        </div>
      </div>
      <div className="absolute -right-2 -top-2 hidden gap-1 group-hover:flex nodrag nopan">
        <Tip text="Expand neighbours"><button type="button" aria-label="Expand neighbours"
          onClick={() => onExpand(node.id)}
          className="grid size-6 cursor-pointer place-items-center rounded-lg border border-white/15 bg-[#242831] text-muted hover:text-text">
          <Plus className="size-3.5" /></button></Tip>
        <Tip text={pinned ? "Unpin node" : "Pin node"}><button type="button" aria-label="Pin node"
          onClick={() => onPin(node.id)}
          className={clsx("grid size-6 cursor-pointer place-items-center rounded-lg border bg-[#242831] hover:text-text",
            pinned ? "border-accent-hi text-accent-hi" : "border-white/15 text-muted")}>
          <Pin className="size-3.5" /></button></Tip>
      </div>
      <Handle type="source" position={Position.Right} className="!size-2 !border-white/30 !bg-accent" />
    </div>
  );
}

type MapEdgeData = { edge: GraphEdge; onSelect: (edge: GraphEdge) => void };
type MapFlowEdge = Edge<MapEdgeData, "source">;

function MapEdgeLine({ id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition,
  data, selected, markerEnd }: EdgeProps<MapFlowEdge>) {
  const [path, labelX, labelY] = getBezierPath({
    sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition,
  });
  if (!data) return null;
  const { edge, onSelect } = data;
  return (
    <>
      <BaseEdge id={id} path={path} markerEnd={markerEnd}
        style={{ stroke: selected ? "#8ab8ff" : "#5d6675", strokeWidth: selected ? 2.2 : 1.3 }} />
      <EdgeLabelRenderer>
        <button type="button" onClick={(event) => { event.stopPropagation(); onSelect(edge); }}
          className={clsx("nodrag nopan absolute rounded-md border px-1.5 py-0.5 text-[9px] font-medium backdrop-blur-sm transition",
            selected ? "border-accent-hi bg-accent/25 text-text" : "border-white/10 bg-[#1a1d24]/90 hover:border-white/25")}
          style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`, pointerEvents: "all" }}
          title={`${edge.evidence || edge.relation} · ${edge.source}`}>
          <span className="text-text/80">{edge.relation.replace(/_/g, " ")}</span>
          <span className={clsx("ml-1", sourceTone(edge.source))}>· {edge.source}</span>
        </button>
      </EdgeLabelRenderer>
    </>
  );
}

const nodeTypes: NodeTypes = { map: MapNodeCard };
const edgeTypes: EdgeTypes = { source: MapEdgeLine };

function Chips({ labels, tone = "muted" }: { labels: string[]; tone?: "muted" | "good" | "warn" | "info" }) {
  const toneClass = { muted: "text-muted border-white/12", good: "text-good border-good/25",
    warn: "text-warn border-warn/25", info: "text-accent-hi border-accent-hi/25" }[tone];
  if (!labels.length) return null;
  return (
    <div className="flex flex-wrap gap-1">
      {labels.map((label, index) => (
        <span key={`${label}-${index}`}
          className={clsx("rounded-md border px-1.5 py-0.5 text-[9.5px]", toneClass)}>
          {label}
        </span>
      ))}
    </div>
  );
}

function MapWorkspace() {
  const { roots, setQueue } = useStore();
  const root = roots[0] ?? null;
  const { fitView } = useReactFlow();
  const [summary, setSummary] = useState<GraphSummary | null>(null);
  const [modes, setModes] = useState<GraphMode[]>(FALLBACK_MODES);
  const [mode, setMode] = useState("mixed");
  const [pathMode, setPathMode] = useState("mixed");
  const [depth, setDepth] = useState(2);
  const [focus, setFocus] = useState("");
  const [search, setSearch] = useState("");
  const [suggestions, setSuggestions] = useState<GraphNode[]>([]);
  const [neighbors, setNeighbors] = useState<GraphNeighbors | null>(null);
  const [degrees, setDegrees] = useState<GraphDegrees | null>(null);
  const [pinned, setPinned] = useState<Set<string>>(new Set());
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<GraphEdge | null>(null);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [pathDepth, setPathDepth] = useState(6);
  const [pathLimit, setPathLimit] = useState(3);
  const [paths, setPaths] = useState<GraphPaths | null>(null);
  const [activePath, setActivePath] = useState<GraphPath | null>(null);
  const [explanation, setExplanation] = useState<GraphExplanation | null>(null);
  const [draft, setDraft] = useState<GraphTrackItem[]>([]);
  const [playlistName, setPlaylistName] = useState("Graph path");
  const [folder, setFolder] = useState("Playlists");
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState("");
  const [revision, setRevision] = useState(0);
  const [linkOpen, setLinkOpen] = useState(false);
  const [linkFrom, setLinkFrom] = useState("");
  const [linkTo, setLinkTo] = useState("");
  const [linkRelation, setLinkRelation] = useState("user_linked");
  const [linkEvidence, setLinkEvidence] = useState("");
  const [confirmReplace, setConfirmReplace] = useState(false);
  const requestRef = useRef<number | null>(null);
  const seededRef = useRef(false);

  const refreshSummary = useCallback(async () => {
    try { setSummary(await core.graphSummary()); } catch (error) { toast.error((error as Error).message); }
  }, []);

  useEffect(() => {
    void refreshSummary();
    core.graphModes().then((result) => setModes(result.modes.length ? result.modes : FALLBACK_MODES))
      .catch(() => undefined);
  }, [refreshSummary]);

  useEffect(() => {
    const needle = search.trim();
    if (!needle) { setSuggestions([]); return; }
    let active = true;
    core.graphSearch({ q: needle, limit: 8 }).then((result) => {
      if (active) setSuggestions(result.items);
    }).catch(() => undefined);
    return () => { active = false; };
  }, [search, revision]);

  const expand = useCallback(async (value = focus) => {
    const node = value.trim();
    if (!node) { toast.error("Choose a node to expand"); return; }
    setBusy(true);
    setProgress("");
    try {
      const params = { node, depth, mode };
      const [near, degree] = await Promise.all([
        core.graphNeighbors(params), core.graphDegrees(params),
      ]);
      setNeighbors(near);
      setDegrees(degree);
      setFocus(near.node);
      setSearch("");
      setSelectedEdge(null);
      setSelectedNode(near.nodes.find((item) => item.id === near.node) ?? null);
      if (!from) setFrom(near.node);
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  }, [focus, depth, mode, from]);

  const seedCanvas = useCallback(async () => {
    try {
      const result = await core.graphSearch({ q: "", limit: 12 });
      const node = result.items.find((item) => item.kind === "artist" && item.local_track_count > 0)
        ?? result.items[0];
      if (node) await expand(node.id);
    } catch (error) {
      toast.error((error as Error).message);
    }
  }, [expand]);

  useEffect(() => {
    if (seededRef.current) return;
    seededRef.current = true;
    void seedCanvas();
  }, [seedCanvas]);

  const flowNodes = useMemo<MapFlowNode[]>(() => {
    if (!neighbors) return [];
    const grouped = new Map<number, GraphNode[]>();
    for (const node of neighbors.nodes) {
      const hop = node.hops ?? 0;
      grouped.set(hop, [...(grouped.get(hop) ?? []), node]);
    }
    const result: MapFlowNode[] = [];
    for (const [hop, nodes] of [...grouped.entries()].sort((a, b) => a[0] - b[0])) {
      const shown = nodes.slice(0, 60);
      shown.forEach((node, index) => {
        result.push({
          id: node.id,
          type: "map",
          position: { x: hop * 300, y: (index - (shown.length - 1) / 2) * 116 },
          selected: node.id === selectedNode?.id,
          data: {
            node,
            pinned: pinned.has(node.id),
            onExpand: (id) => { void expand(id); },
            onPin: (id) => togglePin(id),
          },
        });
      });
    }
    return result;
  }, [neighbors, selectedNode, pinned, expand]);

  const flowEdges = useMemo<MapFlowEdge[]>(() => {
    const visible = new Set(flowNodes.map((node) => node.id));
    return (neighbors?.edges ?? []).filter((edge) => visible.has(edge.from_id) && visible.has(edge.to_id))
      .map((edge) => ({
        id: String(edge.id), source: edge.from_id, target: edge.to_id, type: "source",
        selected: selectedEdge?.id === edge.id,
        data: { edge, onSelect: setSelectedEdge },
      }));
  }, [neighbors, flowNodes, selectedEdge]);

  useEffect(() => {
    if (!flowNodes.length) return;
    const frame = window.requestAnimationFrame(() => {
      void fitView({ padding: 0.22, duration: 300, maxZoom: 1.1 });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [flowNodes.length, fitView]);

  function togglePin(id: string) {
    setPinned((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }

  const runRebuild = async (external = false) => {
    setBusy(true);
    setProgress("");
    try {
      const result = await core.graphRebuild({ external }, setProgress, (id) => { requestRef.current = id; });
      toast.success(`Graph rebuilt: ${result.nodes} nodes, ${result.edges} edges`);
      setRevision((value) => value + 1);
      await refreshSummary();
      if (focus && neighbors?.nodes.some((node) => node.id === focus)) await expand(focus);
      else await seedCanvas();
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
      setProgress("");
    }
  };

  const refreshExternal = async () => {
    const node = selectedNode?.kind === "artist" ? selectedNode.id : focus;
    if (!node) { toast.error("Select an artist node first"); return; }
    setBusy(true);
    setProgress("");
    try {
      const result = await core.graphExternalRefresh({ node }, setProgress, (id) => { requestRef.current = id; });
      toast.success(`Cached ${Object.keys(result.cached_facts).length} fact group(s) for ${result.name}`);
      setRevision((value) => value + 1);
      await refreshSummary();
      if (focus) await expand(focus);
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
      setProgress("");
    }
  };

  const stop = async () => {
    if (requestRef.current) await core.cancel(requestRef.current).catch(() => undefined);
    setBusy(false);
    setProgress("Stopped locally");
  };

  const hideEdge = async () => {
    if (!selectedEdge) return;
    try {
      await core.graphUpdateEdge({ action: "hide", edge_id: selectedEdge.id });
      toast.success("Edge hidden — it will stay hidden after rebuild");
      setSelectedEdge(null);
      if (focus) await expand(focus);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const addLink = async () => {
    if (!linkFrom.trim() || !linkTo.trim()) { toast.error("Choose both nodes"); return; }
    try {
      const result = await core.graphUpdateEdge({
        action: "link", from_node: linkFrom, to_node: linkTo,
        relation: linkRelation, evidence: linkEvidence.trim() || "Added by you",
      });
      toast.success(`User link added: ${String(result["relation"] ?? linkRelation)}`);
      setLinkEvidence("");
      setRevision((value) => value + 1);
      await refreshSummary();
      await expand(linkFrom);
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const findPaths = async () => {
    if (!from.trim() || !to.trim()) { toast.error("Choose both endpoints"); return; }
    setBusy(true);
    try {
      const result = await core.graphPath({
        from_node: from, to_node: to, mode: pathMode, max_depth: pathDepth, limit: pathLimit,
      });
      setPaths(result);
      setActivePath(null);
      setExplanation(null);
      setDraft([]);
      if (!result.paths.length) toast.info(result.message ?? "No visible path in this mode");
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const openPath = async (path: GraphPath) => {
    setActivePath(path);
    setExplanation(null);
    try {
      const result = await core.graphPathTracks({ nodes: path.nodes, limit: 48 });
      setDraft(result.items);
    } catch (error) {
      setDraft([]);
      toast.error((error as Error).message);
    }
  };

  const explainPath = async () => {
    if (!activePath) return;
    try {
      setExplanation(await core.graphExplain({ nodes: activePath.nodes }));
    } catch (error) {
      toast.error((error as Error).message);
    }
  };

  const moveDraft = (index: number, delta: number) => {
    setDraft((current) => {
      const target = index + delta;
      if (target < 0 || target >= current.length) return current;
      const next = [...current];
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
  };

  const playDraft = () => {
    if (!root || !draft.length) return;
    setQueue(draft.map((item) => toPlayable(item, root.path)), 0);
    toast.success(`Queued ${draft.length} path track(s)`);
  };

  const saveDraft = async (overwrite = false) => {
    if (!root || !draft.length || !playlistName.trim()) return;
    try {
      const result = await core.savePlaylist(root.path, playlistName.trim(),
        draft.map((item) => item.path), folder, overwrite);
      toast.success(`Saved ${result.count} track(s) to ${result.file}`);
      setConfirmReplace(false);
    } catch (error) {
      if ((error as { code?: string }).code === "exists") setConfirmReplace(true);
      else toast.error((error as Error).message);
    }
  };

  const nameOf = (id: string) => {
    if (id === paths?.from.id) return paths.from.name;
    if (id === paths?.to.id) return paths.to.name;
    return neighbors?.nodes.find((node) => node.id === id)?.name ?? id.split(":").slice(1).join(":");
  };

  const nodeOptions = useMemo(() => {
    const found = [...suggestions, ...(neighbors?.nodes ?? [])];
    return found.filter((node, index) => found.findIndex((item) => item.id === node.id) === index).slice(0, 30);
  }, [suggestions, neighbors]);

  return (
    <div className="flex h-full min-h-0 gap-3">
      <Glass className="flex w-[274px] shrink-0 flex-col gap-3 overflow-hidden p-3">
        <div className="flex items-center gap-2">
          <Network className="size-[18px] text-accent-hi" />
          <div className="min-w-0 flex-1">
            <div className="text-[13px] font-semibold">Music Map</div>
            <div className="text-[10px] text-faint">
              {summary
                ? `${summary.visible_nodes.toLocaleString()} visible nodes · ${summary.visible_edges.toLocaleString()} visible edges · ${summary.hidden} hidden`
                : "Loading catalog graph…"}
            </div>
          </div>
          <Tip text="Rebuild local and cached edges"><Button size="sm" variant="subtle"
            disabled={busy} onClick={() => void runRebuild(false)} aria-label="Rebuild graph">
            <RefreshCw className={clsx("size-4", busy && "animate-spin")} />
          </Button></Tip>
        </div>

        <div className="flex flex-wrap gap-1">
          {modes.map((item) => (
            <button key={item.id} type="button" onClick={() => setMode(item.id)}
              className={clsx("cursor-pointer rounded-lg border px-2 py-1 text-[10px] transition",
                mode === item.id ? "border-accent-hi bg-accent/25 text-text" : "border-white/10 text-faint hover:text-text")}>
              {item.label}
            </button>
          ))}
        </div>

        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 size-3.5 text-faint" />
          <input value={search} onChange={(event) => setSearch(event.target.value)}
            onKeyDown={(event) => { if (event.key === "Enter") void expand(search || focus); }}
            placeholder="Find a node by name" aria-label="Find graph node"
            className="w-full rounded-xl border border-white/10 bg-white/[.04] py-2 pl-8 pr-2 text-[12px] outline-none placeholder:text-faint focus:border-accent-hi" />
          {nodeOptions.length > 0 && search.trim() && (
            <div className="glass-inset absolute left-0 right-0 top-full z-20 mt-1 max-h-56 overflow-auto rounded-xl p-1">
              {nodeOptions.slice(0, 8).map((node) => (
                <button key={node.id} type="button" onClick={() => { setSearch(node.name); void expand(node.id); }}
                  className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[11px] hover:bg-white/[.07]">
                  <span className="size-1.5 shrink-0 rounded-full" style={{ background: KIND_COLOR[node.kind] ?? "#888" }} />
                  <span className="min-w-0 flex-1 truncate">{node.name}</span>
                  <span className="text-[9px] text-faint">{node.kind}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="flex items-center gap-2">
          <label className="text-[10px] text-faint">Depth</label>
          <input type="number" min={1} max={8} value={depth}
            onChange={(event) => setDepth(Number(event.target.value))}
            className="w-14 rounded-lg border border-white/10 bg-white/[.04] px-2 py-1 text-[11px]" />
          <Button size="sm" variant="primary" disabled={busy}
            onClick={() => void expand(search || focus)}>Expand</Button>
          <Button size="sm" variant="ghost" disabled={!busy} onClick={() => void stop()}>Stop</Button>
        </div>
        {progress && <div className="text-[10px] text-faint">{progress}</div>}

        {degrees && (
          <div className="glass-inset rounded-xl p-2.5">
            <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wide text-faint">BFS degree count</div>
            <div className="flex flex-wrap gap-1">
              {Object.entries(degrees.counts).map(([hop, count]) => (
                <span key={hop} className="rounded-md border border-white/10 px-1.5 py-0.5 text-[10px] text-muted">
                  {hop} hop{hop === "1" ? "" : "s"}: <b className="text-text">{count}</b>
                </span>
              ))}
              <span className="rounded-md border border-accent-hi/25 px-1.5 py-0.5 text-[10px] text-accent-hi">
                total: {degrees.total}
              </span>
            </div>
          </div>
        )}

        {selectedNode && (
          <div className="glass-inset rounded-xl p-2.5">
            <div className="mb-1 flex items-center gap-1.5">
              <Info className="size-3.5 text-accent-hi" />
              <span className="truncate text-[11px] font-semibold">{selectedNode.name}</span>
              <span className="text-[9px] text-faint">{selectedNode.kind}</span>
            </div>
            <div className="flex flex-wrap gap-1">
              <Button size="sm" variant="subtle" onClick={() => setFrom(selectedNode.id)}>Set A</Button>
              <Button size="sm" variant="subtle" onClick={() => setTo(selectedNode.id)}>Set B</Button>
              <Button size="sm" variant="subtle" onClick={() => void expand(selectedNode.id)}>Expand</Button>
              <Button size="sm" variant="subtle" onClick={() => togglePin(selectedNode.id)}>
                {pinned.has(selectedNode.id) ? "Unpin" : "Pin"}
              </Button>
            </div>
            {selectedNode.mbid && <div className="mt-1 truncate text-[9px] text-faint">MBID {selectedNode.mbid}</div>}
            {selectedNode.wikidata_qid && <div className="truncate text-[9px] text-faint">Wikidata {selectedNode.wikidata_qid}</div>}
          </div>
        )}

        {pinned.size > 0 && (
          <div className="glass-inset rounded-xl p-2.5">
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-faint">Pinned ({pinned.size})</div>
            <div className="flex flex-wrap gap-1">
              {[...pinned].map((id) => (
                <button key={id} type="button" onClick={() => void expand(id)}
                  className="cursor-pointer rounded-md border border-accent-hi/25 px-1.5 py-0.5 text-[10px] text-accent-hi">
                  {nameOf(id)}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="mt-auto flex flex-col gap-1.5 border-t border-white/[.08] pt-2.5">
          <Button size="sm" variant="ghost" icon={<Link2 className="size-3.5" />}
            onClick={() => { setLinkFrom(focus || from); setLinkTo(to); setLinkOpen(true); }}>
            Add manual link
          </Button>
          <Button size="sm" variant="ghost" icon={<Network className="size-3.5" />}
            disabled={busy || selectedNode?.kind !== "artist"} onClick={() => void refreshExternal()}>
            Fetch external relationships
          </Button>
          <div className="text-[9px] leading-snug text-faint">
            External facts are opt-in, cached with source and licence, and never written to tags.
          </div>
        </div>
      </Glass>

      <Glass className="relative min-w-[320px] flex-1 overflow-hidden">
        {flowNodes.length > 0 ? (
          <>
            <ReactFlow<MapFlowNode, MapFlowEdge>
              nodes={flowNodes} edges={flowEdges} nodeTypes={nodeTypes} edgeTypes={edgeTypes}
              nodesDraggable={false} fitView minZoom={0.2} maxZoom={1.8}
              onNodeClick={(_, node) => setSelectedNode(node.data.node)}
              onEdgeClick={(_, edge) => edge.data && setSelectedEdge(edge.data.edge)}
              proOptions={{ hideAttribution: false }}>
              <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="#ffffff18" />
              <Controls showInteractive={false} className="!bottom-3 !left-3" />
              <MiniMap pannable zoomable nodeColor={(node) => {
                const kind = (node.data as MapNodeData | undefined)?.node?.kind ?? "";
                return KIND_COLOR[kind] ?? "#555";
              }} maskColor="rgba(10,12,16,.72)" className="!bottom-3 !right-3" />
            </ReactFlow>
            <div className="pointer-events-none absolute left-3 top-3 flex flex-wrap gap-1">
              {Object.entries(KIND_COLOR).slice(0, 6).map(([kind, color]) => (
                <span key={kind} className="rounded-md border border-white/10 bg-[#1a1d24]/90 px-1.5 py-0.5 text-[9px] text-muted">
                  <span className="mr-1 inline-block size-1.5 rounded-full" style={{ background: color }} />{kind}
                </span>
              ))}
            </div>
          </>
        ) : (
          <Empty icon={<Network className="size-6" />} title="No graph connections shown"
            hint="Rebuild the local graph, then search for an artist, album, genre or track to expand."
            action={<Button size="sm" variant="primary" disabled={busy} onClick={() => void runRebuild(false)}>
              Rebuild graph
            </Button>} />
        )}
      </Glass>

      <Glass className="scroll flex w-[352px] shrink-0 flex-col gap-3 overflow-y-auto p-3">
        <div className="text-[13px] font-semibold">Six Degrees</div>
        <div className="grid grid-cols-2 gap-2">
          <label className="block">
            <span className="mb-0.5 block text-[10px] text-faint">From</span>
            <input list="map-node-options" value={from} onChange={(event) => setFrom(event.target.value)}
              placeholder="Artist or node" aria-label="Path start"
              className="w-full rounded-lg border border-white/10 bg-white/[.04] px-2 py-1.5 text-[11px] outline-none focus:border-accent-hi" />
          </label>
          <label className="block">
            <span className="mb-0.5 block text-[10px] text-faint">To</span>
            <input list="map-node-options" value={to} onChange={(event) => setTo(event.target.value)}
              placeholder="Artist or node" aria-label="Path end"
              className="w-full rounded-lg border border-white/10 bg-white/[.04] px-2 py-1.5 text-[11px] outline-none focus:border-accent-hi" />
          </label>
        </div>
        <datalist id="map-node-options">
          {nodeOptions.map((node) => <option key={node.id} value={node.id}>{node.name}</option>)}
        </datalist>
        <div className="flex flex-wrap gap-1">
          {modes.map((item) => (
            <button key={item.id} type="button" onClick={() => setPathMode(item.id)}
              className={clsx("cursor-pointer rounded-lg border px-2 py-1 text-[10px] transition",
                pathMode === item.id ? "border-accent-hi bg-accent/25 text-text" : "border-white/10 text-faint hover:text-text")}>
              {item.label}
            </button>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-2">
          <label className="block">
            <span className="mb-0.5 block text-[10px] text-faint">Max hops</span>
            <input type="number" min={1} max={8} value={pathDepth}
              onChange={(event) => setPathDepth(Number(event.target.value))}
              className="w-full rounded-lg border border-white/10 bg-white/[.04] px-2 py-1.5 text-[11px]" />
          </label>
          <label className="block">
            <span className="mb-0.5 block text-[10px] text-faint">Alternatives</span>
            <input type="number" min={1} max={5} value={pathLimit}
              onChange={(event) => setPathLimit(Number(event.target.value))}
              className="w-full rounded-lg border border-white/10 bg-white/[.04] px-2 py-1.5 text-[11px]" />
          </label>
        </div>
        <Button size="sm" variant="primary" disabled={busy} onClick={() => void findPaths()}>
          Find paths
        </Button>

        {selectedEdge && (
          <div className="glass-inset rounded-xl p-2.5">
            <div className="mb-1 flex items-center gap-1.5">
              <GitFork className="size-3.5 text-accent-hi" />
              <span className="text-[11px] font-semibold">{selectedEdge.relation.replace(/_/g, " ")}</span>
              <span className={clsx("ml-auto text-[10px]", sourceTone(selectedEdge.source))}>{selectedEdge.source}</span>
            </div>
            <div className="text-[10px] leading-snug text-muted">{selectedEdge.evidence || "No evidence recorded"}</div>
            <Chips labels={[`confidence ${selectedEdge.confidence}`, `weight ${selectedEdge.weight}`,
              fetchedLabel(selectedEdge.fetched_ns), selectedEdge.license].filter(Boolean)} />
            {selectedEdge.source_url && (
              <a href={selectedEdge.source_url} target="_blank" rel="noreferrer"
                className="mt-1 block truncate text-[9.5px] text-accent-hi">{selectedEdge.source_url}</a>
            )}
            <Button size="sm" variant="danger" className="mt-2" icon={<EyeOff className="size-3.5" />}
              onClick={() => void hideEdge()}>Hide edge</Button>
          </div>
        )}

        {paths && (
          <div className="flex flex-col gap-1.5">
            <div className="text-[10px] font-semibold uppercase tracking-wide text-faint">
              {paths.paths.length} path{paths.paths.length === 1 ? "" : "s"} · {pathMode}
            </div>
            {paths.paths.map((path, index) => (
              <button key={`${path.nodes.join("-")}-${index}`} type="button" onClick={() => void openPath(path)}
                className={clsx("cursor-pointer rounded-xl border p-2.5 text-left transition",
                  activePath === path ? "border-accent-hi bg-accent/15" : "border-white/10 hover:border-white/25")}>
                <div className="flex items-center gap-2 text-[11px] font-semibold">
                  <span>Path {index + 1}</span>
                  <span className="text-faint">· {path.hops} hops</span>
                  {path.disliked_nodes?.some(Boolean) && (
                    <span className="rounded bg-bad/15 px-1.5 py-0.5 text-[9px] text-bad">disliked</span>
                  )}
                  <span className="ml-auto text-[9px] text-faint">cost {path.cost}</span>
                </div>
                <div className="mt-1 truncate text-[10px] text-muted"
                  title={path.nodes.map((id, index) => path.labels?.[index] ?? nameOf(id)).join(" → ")}>
                  {path.nodes.map((id, index) => path.labels?.[index] ?? nameOf(id)).join(" → ")}
                </div>
                <div className="mt-1.5"><Chips labels={path.chips.slice(0, 8)} tone="info" /></div>
              </button>
            ))}
          </div>
        )}

        {explanation && (
          <div className="glass-inset rounded-xl p-2.5">
            <div className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold">
              <Info className="size-3.5 text-accent-hi" /> Why this path
            </div>
            <div className="text-[10px] text-muted">{explanation.summary} · {explanation.hops} hop(s)</div>
            <div className="mt-1.5 flex flex-col gap-1.5">
              {explanation.steps.map((step, index) => (
                <div key={`${step.from_id}-${step.to_id}-${index}`} className="rounded-lg border border-white/[.08] px-2 py-1.5">
                  <div className="flex gap-1.5 text-[10px]">
                    <span className="text-text/80">{step.chip}</span>
                    <span className={clsx("ml-auto", sourceTone(step.source))}>{step.source}</span>
                  </div>
                  <div className="mt-0.5 text-[9.5px] leading-snug text-muted">{step.evidence}</div>
                  {step.source_url && <div className="truncate text-[9px] text-accent-hi">{step.source_url}</div>}
                  <Chips labels={[step.license, fetchedLabel(0)].filter(Boolean)} />
                </div>
              ))}
            </div>
          </div>
        )}

        {activePath && (
          <div className="flex flex-col gap-2 border-t border-white/[.08] pt-2.5">
            <div className="flex items-center gap-2">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-faint">Path playlist draft</span>
              <span className="ml-auto text-[10px] text-muted">{draft.length} track(s)</span>
            </div>
            <div className="flex flex-wrap gap-1">
              <Button size="sm" variant="subtle" onClick={() => void explainPath()}>Explain</Button>
              <Button size="sm" variant="primary" icon={<Play className="size-3.5" />}
                disabled={!draft.length || !root} onClick={playDraft}>Play path</Button>
            </div>
            <div className="glass-inset scroll max-h-44 overflow-y-auto rounded-xl p-1">
              {draft.length ? draft.map((item, index) => (
                <div key={`${item.path}-${index}`} className="flex items-center gap-1 rounded-lg px-1.5 py-1 hover:bg-white/[.05]">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[10.5px]">{item.title || item.path}</span>
                    <span className="block truncate text-[9px] text-faint">{item.artist} · {formatDuration(item.duration_ms ?? 0)}</span>
                  </span>
                  <Tip text="Move up"><button type="button" aria-label="Move track up" onClick={() => moveDraft(index, -1)}
                    className="cursor-pointer rounded p-0.5 text-faint hover:text-text"><ArrowUp className="size-3" /></button></Tip>
                  <Tip text="Move down"><button type="button" aria-label="Move track down" onClick={() => moveDraft(index, 1)}
                    className="cursor-pointer rounded p-0.5 text-faint hover:text-text"><ArrowDown className="size-3" /></button></Tip>
                  <Tip text="Remove"><button type="button" aria-label="Remove track" onClick={() => setDraft(draft.filter((_, i) => i !== index))}
                    className="cursor-pointer rounded p-0.5 text-faint hover:text-bad"><Trash2 className="size-3" /></button></Tip>
                </div>
              )) : <div className="p-2 text-[10px] text-faint">No local tracks on this path yet.</div>}
            </div>
            <div className="grid grid-cols-2 gap-2">
              <label className="block">
                <span className="mb-0.5 block text-[10px] text-faint">Playlist name</span>
                <input value={playlistName} onChange={(event) => setPlaylistName(event.target.value)}
                  aria-label="Graph playlist name"
                  className="w-full rounded-lg border border-white/10 bg-white/[.04] px-2 py-1.5 text-[11px]" />
              </label>
              <label className="block">
                <span className="mb-0.5 block text-[10px] text-faint">Folder</span>
                <input value={folder} onChange={(event) => setFolder(event.target.value)}
                  aria-label="Graph playlist folder"
                  className="w-full rounded-lg border border-white/10 bg-white/[.04] px-2 py-1.5 text-[11px]" />
              </label>
            </div>
            <Button size="sm" variant="primary" icon={<Save className="size-3.5" />}
              disabled={!draft.length || !playlistName.trim() || !root}
              onClick={() => void saveDraft(false)}>Save path as playlist</Button>
          </div>
        )}
      </Glass>

      <ConfirmDialog open={linkOpen} onOpenChange={setLinkOpen} title="Add a user link"
        confirm="Add link" onConfirm={() => void addLink()}
        body={<div className="flex flex-col gap-2">
          <label className="block"><span className="mb-1 block text-[11px] text-faint">From node</span>
            <input value={linkFrom} onChange={(event) => setLinkFrom(event.target.value)} list="map-node-options"
              className="w-full rounded-lg border border-white/10 bg-black/20 px-2 py-2 text-[12px]" /></label>
          <label className="block"><span className="mb-1 block text-[11px] text-faint">To node</span>
            <input value={linkTo} onChange={(event) => setLinkTo(event.target.value)} list="map-node-options"
              className="w-full rounded-lg border border-white/10 bg-black/20 px-2 py-2 text-[12px]" /></label>
          <label className="block"><span className="mb-1 block text-[11px] text-faint">Relationship</span>
            <select value={linkRelation} onChange={(event) => setLinkRelation(event.target.value)}
              className="w-full rounded-lg border border-white/10 bg-black/20 px-2 py-2 text-[12px]">
              {LINK_RELATIONS.map((relation) => <option key={relation} value={relation}>{relation.replace(/_/g, " ")}</option>)}
            </select></label>
          <label className="block"><span className="mb-1 block text-[11px] text-faint">Why?</span>
            <input value={linkEvidence} onChange={(event) => setLinkEvidence(event.target.value)}
              placeholder="Optional local note"
              className="w-full rounded-lg border border-white/10 bg-black/20 px-2 py-2 text-[12px]" /></label>
          <div className="text-[10px] text-faint">User links are local, attributed to you, and can be hidden later.</div>
        </div>} />

      <ConfirmDialog open={confirmReplace} onOpenChange={setConfirmReplace} title="Replace playlist?"
        confirm="Replace" danger onConfirm={() => void saveDraft(true)}
        body={<>A playlist named <b>{playlistName}</b> already exists. Replace it with this path draft?</>} />
    </div>
  );
}

export function MapPage() {
  return <ReactFlowProvider><MapWorkspace /></ReactFlowProvider>;
}
