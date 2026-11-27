import { useVirtualizer } from "@tanstack/react-virtual";
import clsx from "clsx";
import { ChevronDown, ChevronRight, Folder, FolderOpen, Music2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

interface FolderNode<T> {
  name: string;
  path: string;
  folders: Map<string, FolderNode<T>>;
  files: { name: string; item: T }[];
  allPaths: string[];
}

type FlatRow<T> =
  | { kind: "folder"; node: FolderNode<T>; depth: number }
  | { kind: "file"; item: T; path: string; name: string; depth: number };

interface Props<T> {
  items: T[];
  getPath: (item: T) => string;
  selected: Set<string>;
  onSelect: (next: Set<string>) => void;
  onActivate?: (item: T) => void;
  onAddFolder?: (paths: string[]) => void;
  renderLabel?: (item: T, filename: string) => ReactNode;
  renderMeta?: (item: T) => ReactNode;
  forceExpand?: boolean;
  empty?: ReactNode;
  rowHeight?: number;
}

function buildTree<T>(items: T[], getPath: (item: T) => string): FolderNode<T> {
  const root: FolderNode<T> = { name: "", path: "", folders: new Map(), files: [], allPaths: [] };
  for (const item of items) {
    const rel = getPath(item);
    const parts = rel.split("/").filter(Boolean);
    const filename = parts.pop() ?? rel;
    let cur = root;
    cur.allPaths.push(rel);
    for (const part of parts) {
      let child = cur.folders.get(part);
      if (!child) {
        child = {
          name: part,
          path: cur.path ? `${cur.path}/${part}` : part,
          folders: new Map(),
          files: [],
          allPaths: [],
        };
        cur.folders.set(part, child);
      }
      child.allPaths.push(rel);
      cur = child;
    }
    cur.files.push({ name: filename, item });
  }
  return root;
}

export function DirectoryTree<T>({
  items,
  getPath,
  selected,
  onSelect,
  onActivate,
  onAddFolder,
  renderLabel,
  renderMeta,
  forceExpand = false,
  empty,
  rowHeight = 36,
}: Props<T>) {
  const parent = useRef<HTMLDivElement>(null);
  const anchor = useRef<number>(-1);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const tree = useMemo(() => buildTree(items, getPath), [items, getPath]);

  const allFolderPaths = useMemo(() => {
    const out: string[] = [];
    const walk = (n: FolderNode<T>) => {
      for (const child of n.folders.values()) {
        out.push(child.path);
        walk(child);
      }
    };
    walk(tree);
    return out;
  }, [tree]);

  const flat = useMemo<FlatRow<T>[]>(() => {
    const rows: FlatRow<T>[] = [];
    const walk = (node: FolderNode<T>, depth: number) => {
      const sortedFolders = [...node.folders.values()].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
      for (const folder of sortedFolders) {
        rows.push({ kind: "folder", node: folder, depth });
        if (forceExpand || expanded.has(folder.path)) {
          walk(folder, depth + 1);
        }
      }
      const sortedFiles = [...node.files].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
      for (const file of sortedFiles) {
        rows.push({ kind: "file", item: file.item, path: getPath(file.item), name: file.name, depth });
      }
    };
    walk(tree, 0);
    return rows;
  }, [tree, expanded, forceExpand, getPath]);

  const virtualizer = useVirtualizer({
    count: flat.length,
    getScrollElement: () => parent.current,
    estimateSize: () => rowHeight,
    overscan: 12,
  });

  const toggleFolder = useCallback((folderPath: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(folderPath)) next.delete(folderPath);
      else next.add(folderPath);
      return next;
    });
  }, []);

  const selectRow = useCallback((index: number, e: { shiftKey: boolean; metaKey: boolean; ctrlKey: boolean }) => {
    const row = flat[index];
    if (!row) return;
    if (row.kind === "folder") {
      const folderPaths = row.node.allPaths;
      if (e.metaKey || e.ctrlKey) {
        const next = new Set(selected);
        const allSelected = folderPaths.every((p) => next.has(p));
        for (const p of folderPaths) {
          if (allSelected) next.delete(p);
          else next.add(p);
        }
        onSelect(next);
      } else {
        onSelect(new Set(folderPaths));
      }
      anchor.current = index;
      return;
    }
    const id = row.path;
    if (e.shiftKey && anchor.current >= 0) {
      const [a, b] = [anchor.current, index].sort((x, y) => x - y);
      const next = new Set<string>();
      for (let i = a; i <= b; i++) {
        const r = flat[i];
        // A range over tracks selects tracks only; folders must be clicked explicitly.
        if (r?.kind === "file") next.add(r.path);
      }
      onSelect(next);
    } else if (e.metaKey || e.ctrlKey) {
      const next = new Set(selected);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      onSelect(next);
      anchor.current = index;
    } else {
      onSelect(new Set([id]));
      anchor.current = index;
    }
  }, [flat, selected, onSelect]);

  const onKeyDown = (e: React.KeyboardEvent) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "a") {
      e.preventDefault();
      onSelect(new Set(items.map(getPath)));
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const current = anchor.current < 0 ? (e.key === "ArrowDown" ? -1 : flat.length) : anchor.current;
      const next = Math.min(flat.length - 1, Math.max(0, current + (e.key === "ArrowDown" ? 1 : -1)));
      if (flat[next]) {
        selectRow(next, e);
        virtualizer.scrollToIndex(next, { align: "auto" });
      }
    } else if (e.key === "Enter" && anchor.current >= 0) {
      const row = flat[anchor.current];
      if (row?.kind === "file") onActivate?.(row.item);
      else if (row?.kind === "folder") toggleFolder(row.node.path);
    }
  };

  useEffect(() => { if (selected.size === 0) anchor.current = -1; }, [selected]);

  return (
    <div className="flex min-h-0 flex-1 flex-col" onKeyDown={onKeyDown} tabIndex={0} role="tree" aria-multiselectable>
      {allFolderPaths.length > 0 && (
        <div className="mb-1.5 flex items-center justify-end gap-2 text-[11.5px] text-muted">
          <button type="button" className="cursor-pointer hover:text-text" onClick={() => setExpanded(new Set(allFolderPaths))}>
            Expand all
          </button>
          <span className="opacity-40">·</span>
          <button type="button" className="cursor-pointer hover:text-text" onClick={() => setExpanded(new Set())}>
            Collapse all
          </button>
        </div>
      )}
      <div ref={parent} className="scroll relative min-h-0 flex-1 overflow-y-auto rounded-xl">
        {flat.length === 0 ? empty : (
          <div style={{ height: virtualizer.getTotalSize(), position: "relative" }}>
            {virtualizer.getVirtualItems().map((v) => {
              const row = flat[v.index];
              if (row.kind === "folder") {
                const isOpen = forceExpand || expanded.has(row.node.path);
                const count = row.node.allPaths.length;
                const selCount = row.node.allPaths.filter((p) => selected.has(p)).length;
                const allSel = count > 0 && selCount === count;
                const someSel = selCount > 0 && !allSel;
                return (
                  <div
                    key={`d:${row.node.path}`}
                    role="treeitem"
                    aria-expanded={isOpen}
                    aria-selected={allSel}
                    onClick={(e) => selectRow(v.index, e)}
                    onDoubleClick={() => toggleFolder(row.node.path)}
                    className={clsx(
                      "group absolute left-0 right-0 flex cursor-default items-center gap-2 rounded-lg pr-3 transition-colors",
                      allSel
                        ? "bg-accent/45 shadow-[inset_0_0_0_1px_rgba(120,175,255,.35)]"
                        : someSel
                          ? "bg-accent/20"
                          : "hover:bg-white/[.06]",
                    )}
                    style={{ top: 0, height: rowHeight, transform: `translateY(${v.start}px)`, paddingLeft: `${row.depth * 18 + 8}px` }}
                  >
                    <button
                      type="button"
                      aria-label={isOpen ? "Collapse folder" : "Expand folder"}
                      onClick={(e) => { e.stopPropagation(); toggleFolder(row.node.path); }}
                      className="grid size-5 shrink-0 cursor-pointer place-items-center rounded text-muted hover:bg-white/10 hover:text-text"
                    >
                      {isOpen ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
                    </button>
                    {isOpen ? <FolderOpen className="size-4 shrink-0 text-accent-hi" /> : <Folder className="size-4 shrink-0 text-accent-hi/80" />}
                    <span className="min-w-0 flex-1 truncate text-[13px] font-medium">{row.node.name}</span>
                    <span className="shrink-0 text-[11.5px] tabular-nums text-muted">
                      {selCount > 0 ? `${selCount}/${count}` : `${count}`}
                    </span>
                    {onAddFolder && (
                      <button
                        type="button"
                        onClick={(e) => { e.stopPropagation(); onAddFolder(row.node.allPaths); }}
                        className="cursor-pointer rounded-md bg-white/10 px-2 py-0.5 text-[11px] text-text opacity-0 transition hover:bg-accent/50 group-hover:opacity-100"
                      >
                        Add
                      </button>
                    )}
                  </div>
                );
              }
              const isSel = selected.has(row.path);
              return (
                <div
                  key={`f:${row.path}`}
                  role="treeitem"
                  aria-selected={isSel}
                  onClick={(e) => selectRow(v.index, e)}
                  onDoubleClick={() => onActivate?.(row.item)}
                  className={clsx(
                    "absolute left-0 right-0 flex cursor-default items-center gap-2 rounded-lg pr-3 transition-colors",
                    isSel ? "bg-accent/55 shadow-[inset_0_0_0_1px_rgba(120,175,255,.35)]" : "hover:bg-white/[.06]",
                  )}
                  style={{ top: 0, height: rowHeight, transform: `translateY(${v.start}px)`, paddingLeft: `${row.depth * 18 + 30}px` }}
                >
                  <Music2 className="size-3.5 shrink-0 text-faint" />
                  <div className="min-w-0 flex-1 truncate text-[13px]">
                    {renderLabel ? renderLabel(row.item, row.name) : row.name}
                  </div>
                  {renderMeta && <div className="shrink-0 truncate text-[11.5px] text-muted">{renderMeta(row.item)}</div>}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
