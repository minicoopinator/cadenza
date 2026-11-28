import { useVirtualizer } from "@tanstack/react-virtual";
import clsx from "clsx";
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight } from "lucide-react";
import {
  useCallback, useEffect, useMemo, useRef,
  type PointerEvent as ReactPointerEvent, type ReactNode,
} from "react";

export interface Column<T> {
  key: string;
  header: string;
  /** CSS grid track, e.g. "2fr" or "90px" */
  width: string;
  render: (row: T) => ReactNode;
  align?: "left" | "right";
  /** Backend sort value used when the header is clickable. */
  sortKey?: string;
}

export interface RowGroup<T> {
  key: string;
  label: ReactNode;
  rows: T[];
  meta?: ReactNode;
}

interface Props<T> {
  rows: T[];
  columns: Column<T>[];
  rowId: (row: T) => string;
  selected: Set<string>;
  onSelect: (next: Set<string>) => void;
  onActivate?: (row: T) => void;
  rowHeight?: number;
  empty?: ReactNode;
  searchHint?: string;
  /** When supplied, rows are shown under collapsible group headers. */
  groups?: RowGroup<T>[];
  collapsed?: Set<string>;
  onToggleGroup?: (key: string) => void;
  renderGroup?: (group: RowGroup<T>) => ReactNode;
  /** Current backend sort, shown as an arrow in the matching header. */
  sort?: { key: string; direction: "asc" | "desc" };
  onSort?: (key: string) => void;
  /** Pixel overrides for columns the user has resized. */
  columnWidths?: Record<string, number>;
  onColumnResize?: (key: string, width: number) => void;
}

type Item<T> =
  | { kind: "header"; key: string; groupKey: string; label: ReactNode; meta?: ReactNode; actions?: ReactNode; count: number }
  | { kind: "row"; key: string; row: T; index: number };

export function VirtualTable<T>({
  rows, columns, rowId, selected, onSelect, onActivate, rowHeight = 38, empty,
  groups, collapsed, onToggleGroup, renderGroup,
  sort, onSort, columnWidths, onColumnResize,
}: Props<T>) {
  const parent = useRef<HTMLDivElement>(null);
  const anchor = useRef<number>(-1);
  const template = columns.map((c) => {
    const width = columnWidths?.[c.key];
    return width ? `${Math.round(width)}px` : c.width;
  }).join(" ");
  const headerHeight = 42;

  const items = useMemo<Item<T>[]>(() => {
    if (groups) {
      let index = 0;
      return groups.flatMap((group) => {
        const header: Item<T> = {
          kind: "header", key: `group:${group.key}`, groupKey: group.key,
          label: group.label, meta: group.meta, actions: renderGroup?.(group), count: group.rows.length,
        };
        if (collapsed?.has(group.key)) return [header];
        return [header, ...group.rows.map((row): Item<T> => ({ kind: "row", key: rowId(row), row, index: index++ }))];
      });
    }
    return rows.map((row, index): Item<T> => ({ kind: "row", key: rowId(row), row, index }));
  }, [groups, collapsed, renderGroup, rows, rowId]);

  const dataRows = useMemo(() => items.filter((item): item is Extract<Item<T>, { kind: "row" }> =>
    item.kind === "row"), [items]);
  const itemForRow = useMemo(() => {
    const map: number[] = [];
    items.forEach((item, i) => { if (item.kind === "row") map[item.index] = i; });
    return map;
  }, [items]);

  const virtualizer = useVirtualizer({
    count: items.length,
    getScrollElement: () => parent.current,
    estimateSize: (index) => items[index]?.kind === "header" ? headerHeight : rowHeight,
    overscan: 12,
    getItemKey: (index) => items[index]?.key ?? index,
  });

  const select = useCallback((itemIndex: number, e: { shiftKey: boolean; metaKey: boolean; ctrlKey: boolean }) => {
    const item = items[itemIndex];
    if (item?.kind !== "row") return;
    const index = item.index;
    const id = rowId(item.row);
    if (e.shiftKey && anchor.current >= 0) {
      const [a, b] = [anchor.current, index].sort((x, y) => x - y);
      onSelect(new Set(dataRows.slice(a, b + 1).map((row) => rowId(row.row))));
    } else if (e.metaKey || e.ctrlKey) {
      const next = new Set(selected);
      if (next.has(id)) next.delete(id); else next.add(id);
      onSelect(next);
      anchor.current = index;
    } else {
      onSelect(new Set([id]));
      anchor.current = index;
    }
  }, [items, dataRows, rowId, selected, onSelect]);

  const onKeyDown = (e: React.KeyboardEvent) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "a") {
      e.preventDefault();
      onSelect(new Set(dataRows.map((item) => rowId(item.row))));
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const current = anchor.current < 0 ? (e.key === "ArrowDown" ? -1 : dataRows.length) : anchor.current;
      const next = Math.min(dataRows.length - 1, Math.max(0, current + (e.key === "ArrowDown" ? 1 : -1)));
      const itemIndex = itemForRow[next];
      if (itemIndex !== undefined) {
        select(itemIndex, e);
        virtualizer.scrollToIndex(itemIndex, { align: "auto" });
      }
    } else if (e.key === "Enter" && anchor.current >= 0 && dataRows[anchor.current]) {
      onActivate?.(dataRows[anchor.current].row);
    }
  };

  useEffect(() => { if (selected.size === 0) anchor.current = -1; }, [selected]);

  const beginResize = (event: ReactPointerEvent<HTMLDivElement>, key: string) => {
    if (!onColumnResize) return;
    event.preventDefault();
    event.stopPropagation();
    const cell = event.currentTarget.parentElement;
    const startWidth = cell?.getBoundingClientRect().width ?? 120;
    const startX = event.clientX;
    const onMove = (move: PointerEvent) => {
      onColumnResize(key, Math.max(48, Math.min(800, startWidth + move.clientX - startX)));
    };
    const onEnd = () => {
      document.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerup", onEnd);
      document.removeEventListener("pointercancel", onEnd);
      document.body.style.cursor = "";
    };
    document.addEventListener("pointermove", onMove);
    document.addEventListener("pointerup", onEnd);
    document.addEventListener("pointercancel", onEnd);
    document.body.style.cursor = "col-resize";
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col" onKeyDown={onKeyDown}
      onMouseDown={(event) => {
        // Clicking a row should arm keyboard selection without stealing focus from inline controls.
        if (!(event.target as HTMLElement).closest("button, input, select, textarea")) event.currentTarget.focus();
      }}
      tabIndex={0} role="grid" aria-multiselectable>
      <div className="grid px-3 pb-2 pt-1 text-[11.5px] font-semibold uppercase tracking-wide text-muted" style={{ gridTemplateColumns: template }}>
        {columns.map((c) => {
          const sorted = sort?.key === c.sortKey;
          return (
            <div key={c.key} className={clsx("group relative flex min-w-0 items-center px-2",
              c.align === "right" && "justify-end text-right")}>
              {onSort && c.sortKey ? (
                <button type="button" onClick={() => onSort(c.sortKey as string)}
                  title={`Sort by ${c.header}${sorted ? ` (${sort?.direction === "asc" ? "A–Z" : "Z–A"})` : ""}`}
                  className="flex min-w-0 cursor-pointer items-center gap-1 truncate text-left uppercase tracking-wide transition hover:text-text">
                  <span className="truncate">{c.header}</span>
                  {sorted && (sort?.direction === "asc"
                    ? <ArrowUp className="size-3 shrink-0 text-accent-hi" />
                    : <ArrowDown className="size-3 shrink-0 text-accent-hi" />)}
                </button>
              ) : <span className="truncate">{c.header}</span>}
              {onColumnResize && (
                <div role="separator" aria-orientation="vertical" aria-label={`Resize ${c.header} column`}
                  title="Drag to resize column" onPointerDown={(event) => beginResize(event, c.key)}
                  className="absolute -right-1 top-0 z-10 h-full w-2 cursor-col-resize touch-none">
                  <span className="absolute right-0 top-1/2 h-4 w-px -translate-y-1/2 bg-white/10 transition group-hover:bg-accent-hi/80" />
                </div>
              )}
            </div>
          );
        })}
      </div>
      <div ref={parent} className="scroll relative min-h-0 flex-1 overflow-y-auto rounded-xl">
        {items.length === 0 ? empty : (
          <div style={{ height: virtualizer.getTotalSize(), position: "relative" }}>
            {virtualizer.getVirtualItems().map((v) => {
              const item = items[v.index];
              if (item.kind === "header") {
                const isCollapsed = collapsed?.has(item.groupKey) ?? false;
                return (
                  <div key={v.key} role="rowgroup" aria-label={typeof item.label === "string" ? item.label : undefined}
                    className="absolute left-0 right-0 flex items-center gap-2 rounded-lg bg-white/[.045] px-2"
                    style={{ top: 0, height: headerHeight, transform: `translateY(${v.start}px)` }}>
                    {onToggleGroup && (
                      <button type="button" aria-label={isCollapsed ? "Expand album" : "Collapse album"}
                        onClick={() => onToggleGroup(item.groupKey)}
                        className="grid size-6 shrink-0 cursor-pointer place-items-center rounded-md text-muted hover:bg-white/10 hover:text-text">
                        {isCollapsed ? <ChevronRight className="size-3.5" /> : <ChevronDown className="size-3.5" />}
                      </button>
                    )}
                    <div className="min-w-0 flex-1 truncate text-[12px] font-semibold text-text">{item.label}</div>
                    {item.meta && <span className="shrink-0 text-[11px] text-muted">{item.meta}</span>}
                    <span className="shrink-0 text-[11px] tabular-nums text-faint">{item.count} track{item.count === 1 ? "" : "s"}</span>
                    {item.actions}
                  </div>
                );
              }
              const isSel = selected.has(rowId(item.row));
              return (
                <div
                  key={v.key} role="row" aria-selected={isSel}
                  onClick={(e) => select(v.index, e)} onDoubleClick={() => onActivate?.(item.row)}
                  className={clsx(
                    "absolute left-0 right-0 grid cursor-default items-center rounded-lg px-3 transition-colors",
                    groups && "ml-3",
                    isSel ? "bg-accent/55 shadow-[inset_0_0_0_1px_rgba(120,175,255,.35)]" : "hover:bg-white/[.06]",
                  )}
                  style={{ top: 0, height: rowHeight, transform: `translateY(${v.start}px)`, gridTemplateColumns: template }}
                >
                  {columns.map((c) => (
                    <div key={c.key} className={clsx("truncate px-2", c.align === "right" && "text-right tabular-nums")}>{c.render(item.row)}</div>
                  ))}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
