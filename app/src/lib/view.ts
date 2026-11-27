import { useState } from "react";

export type ViewMode = "list" | "grid";
export type GridColumns = 3 | 4;

/** Remember list/grid choice and grid width per page without involving the core. */
export function useViewMode(key: string) {
  const [view, setViewState] = useState<ViewMode>(() => {
    try { return localStorage.getItem(key) === "grid" ? "grid" : "list"; }
    catch { return "list"; }
  });
  const [columns, setColumnsState] = useState<GridColumns>(() => {
    try { return localStorage.getItem(`${key}-columns`) === "3" ? 3 : 4; }
    catch { return 4; }
  });

  const setView = (next: ViewMode) => {
    setViewState(next);
    try { localStorage.setItem(key, next); } catch { /* storage unavailable */ }
  };
  const setColumns = (next: GridColumns) => {
    setColumnsState(next);
    try { localStorage.setItem(`${key}-columns`, String(next)); } catch { /* storage unavailable */ }
  };
  const cycleColumns = () => setColumns(columns === 3 ? 4 : 3);

  return { view, setView, columns, setColumns, cycleColumns };
}
