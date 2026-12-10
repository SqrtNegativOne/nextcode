import { useCallback, useEffect, useState } from "react";
import type { ModuleDefinition } from "../types/domain";

const STORAGE_KEY = "nextcode.workspace.layout.v1";

export interface ModuleLayoutEntry {
  id: string;
  visible: boolean;
  collapsed: boolean;
  order: number;
}

function buildDefaultLayout(modules: ModuleDefinition[]): ModuleLayoutEntry[] {
  return modules
    .slice()
    .sort((a, b) => a.defaultOrder - b.defaultOrder)
    .map((m, idx) => ({
      id: m.id,
      visible: m.defaultVisible,
      collapsed: false,
      order: idx,
    }));
}

function loadLayout(modules: ModuleDefinition[]): ModuleLayoutEntry[] {
  const defaults = buildDefaultLayout(modules);
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw) as ModuleLayoutEntry[];
    if (!Array.isArray(parsed)) return defaults;

    const validIds = new Set(modules.map((m) => m.id));
    const merged: ModuleLayoutEntry[] = parsed
      .filter((entry) => entry && typeof entry.id === "string" && validIds.has(entry.id))
      .map((entry, idx) => ({
        id: entry.id,
        visible: Boolean(entry.visible),
        collapsed: Boolean(entry.collapsed),
        order: typeof entry.order === "number" ? entry.order : idx,
      }));

    // Append any newly registered modules not yet persisted
    const seen = new Set(merged.map((e) => e.id));
    for (const def of defaults) {
      if (!seen.has(def.id)) {
        merged.push({ ...def, order: merged.length });
      }
    }

    return merged
      .sort((a, b) => a.order - b.order)
      .map((e, idx) => ({ ...e, order: idx }));
  } catch {
    return defaults;
  }
}

export function useWorkspaceLayout(modules: ModuleDefinition[]) {
  const [layout, setLayout] = useState<ModuleLayoutEntry[]>(() => loadLayout(modules));

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(layout));
    } catch {
      // Ignore storage quota / private mode errors
    }
  }, [layout]);

  const toggleVisible = useCallback((id: string) => {
    setLayout((prev) =>
      prev.map((entry) => (entry.id === id ? { ...entry, visible: !entry.visible } : entry)),
    );
  }, []);

  const toggleCollapsed = useCallback((id: string) => {
    setLayout((prev) =>
      prev.map((entry) => (entry.id === id ? { ...entry, collapsed: !entry.collapsed } : entry)),
    );
  }, []);

  const moveModule = useCallback((id: string, direction: -1 | 1) => {
    setLayout((prev) => {
      const sorted = prev.slice().sort((a, b) => a.order - b.order);
      const idx = sorted.findIndex((e) => e.id === id);
      const targetIdx = idx + direction;
      if (idx < 0 || targetIdx < 0 || targetIdx >= sorted.length) return prev;
      const [item] = sorted.splice(idx, 1);
      sorted.splice(targetIdx, 0, item);
      return sorted.map((e, i) => ({ ...e, order: i }));
    });
  }, []);

  const reorderModule = useCallback((sourceId: string, targetId: string) => {
    if (sourceId === targetId) return;
    setLayout((prev) => {
      const sorted = prev.slice().sort((a, b) => a.order - b.order);
      const fromIdx = sorted.findIndex((e) => e.id === sourceId);
      const toIdx = sorted.findIndex((e) => e.id === targetId);
      if (fromIdx < 0 || toIdx < 0) return prev;
      const [item] = sorted.splice(fromIdx, 1);
      sorted.splice(toIdx, 0, item);
      return sorted.map((e, i) => ({ ...e, order: i }));
    });
  }, []);

  const resetLayout = useCallback(() => {
    setLayout(buildDefaultLayout(modules));
  }, [modules]);

  return {
    layout,
    toggleVisible,
    toggleCollapsed,
    moveModule,
    reorderModule,
    resetLayout,
  };
}
