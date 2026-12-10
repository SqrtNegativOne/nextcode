import { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Minus, Plus } from "lucide-react";
import type { PatternState, WorkspaceModuleProps } from "../types/domain";

type SortKey = "name" | "effectiveElo" | "retention" | "stabilityDays" | "weight";

function retentionBarColor(ret: number): string {
  if (ret >= 0.85) return "bg-emerald-500";
  if (ret >= 0.68) return "bg-amber-400";
  return "bg-rose-500";
}

export function PatternMatrixModule({
  patterns,
  filters,
  setFilters,
  updateConfig,
}: WorkspaceModuleProps) {
  const [sortKey, setSortKey] = useState<SortKey>("effectiveElo");
  const [sortAsc, setSortAsc] = useState<boolean>(true);

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortAsc((prev) => !prev);
    } else {
      setSortKey(key);
      setSortAsc(key === "name" || key === "effectiveElo" || key === "retention");
    }
  };

  const sorted = useMemo(() => {
    return patterns.slice().sort((a: PatternState, b: PatternState) => {
      const dir = sortAsc ? 1 : -1;
      if (sortKey === "name") return a.name.localeCompare(b.name) * dir;
      return (a[sortKey] - b[sortKey]) * dir;
    });
  }, [patterns, sortKey, sortAsc]);

  const adjustWeight = (slug: string, currentWeight: number, delta: number) => {
    const next = Math.max(0.5, Math.min(2.0, Number((currentWeight + delta).toFixed(2))));
    updateConfig((prev) => ({
      ...prev,
      topicWeights: {
        ...prev.topicWeights,
        [slug]: next,
      },
    }));
  };

  const renderSortIcon = (key: SortKey) => {
    if (sortKey !== key) return null;
    return sortAsc ? (
      <ArrowUp className="h-2.5 w-2.5 inline ml-0.5 text-indigo-400" />
    ) : (
      <ArrowDown className="h-2.5 w-2.5 inline ml-0.5 text-indigo-400" />
    );
  };

  return (
    <div className="flex flex-col h-full min-h-[260px] max-h-[420px]">
      {/* Sortable compact header */}
      <div className="grid grid-cols-[minmax(110px,1fr)_96px_84px_44px_76px] items-center gap-1.5 px-2 h-6 border-b border-zinc-800/80 bg-[#121216] text-[10px] font-medium uppercase tracking-wider text-zinc-500 select-none shrink-0">
        <button
          type="button"
          onClick={() => handleSort("name")}
          className="text-left hover:text-zinc-200 cursor-pointer"
        >
          Pattern{renderSortIcon("name")}
        </button>
        <button
          type="button"
          onClick={() => handleSort("effectiveElo")}
          className="text-right hover:text-zinc-200 cursor-pointer"
        >
          Eff / Peak{renderSortIcon("effectiveElo")}
        </button>
        <button
          type="button"
          onClick={() => handleSort("retention")}
          className="text-right hover:text-zinc-200 cursor-pointer"
        >
          Ret{renderSortIcon("retention")}
        </button>
        <button
          type="button"
          onClick={() => handleSort("stabilityDays")}
          className="text-right hover:text-zinc-200 cursor-pointer"
        >
          Stab{renderSortIcon("stabilityDays")}
        </button>
        <button
          type="button"
          onClick={() => handleSort("weight")}
          className="text-right hover:text-zinc-200 cursor-pointer"
        >
          Wt{renderSortIcon("weight")}
        </button>
      </div>

      {/* Rows */}
      <div className="flex-1 overflow-y-auto divide-y divide-zinc-800/50">
        {sorted.map((pat) => {
          const isActive = filters.pattern === pat.slug;
          const rust = pat.peakElo - pat.effectiveElo;
          const retPct = Math.round(pat.retention * 100);

          return (
            <div
              key={pat.slug}
              onClick={() => setFilters({ pattern: isActive ? null : pat.slug })}
              className={`grid grid-cols-[minmax(110px,1fr)_96px_84px_44px_76px] items-center gap-1.5 px-2 h-7 text-[11px] cursor-pointer transition-colors ${
                isActive
                  ? "bg-indigo-500/15 border-l-2 border-l-indigo-400 pl-[6px]"
                  : "hover:bg-zinc-900/80"
              }`}
            >
              {/* Pattern Name */}
              <div className="flex items-center gap-1 min-w-0">
                <span
                  className={`truncate font-medium ${
                    isActive ? "text-indigo-200" : "text-zinc-200"
                  }`}
                  title={`${pat.name} (${pat.solvedCount} solved)`}
                >
                  {pat.name}
                </span>
              </div>

              {/* Effective / Peak Elo */}
              <div
                className="text-right font-mono tabular-nums text-[11px]"
                title={`Effective ${pat.effectiveElo} / Peak ${pat.peakElo} (−${rust} rust)`}
              >
                <span className={rust >= 90 ? "text-amber-300" : "text-zinc-200"}>
                  {pat.effectiveElo}
                </span>
                <span className="text-zinc-600"> / </span>
                <span className="text-zinc-400">{pat.peakElo}</span>
              </div>

              {/* Retention mini bar + % */}
              <div className="flex items-center justify-end gap-1.5">
                <div className="w-10 h-1.5 rounded-[1px] bg-zinc-800 overflow-hidden">
                  <div
                    className={`h-full ${retentionBarColor(pat.retention)}`}
                    style={{ width: `${retPct}%` }}
                  />
                </div>
                <span className="font-mono tabular-nums text-[10px] text-zinc-300 w-7 text-right">
                  {retPct}%
                </span>
              </div>

              {/* Stability */}
              <div className="text-right font-mono tabular-nums text-[10px] text-zinc-400">
                {Math.round(pat.stabilityDays)}d
              </div>

              {/* Inline compact weight stepper (0.5x - 2.0x) */}
              <div
                className="flex items-center justify-end gap-0.5"
                onClick={(e) => e.stopPropagation()}
              >
                <button
                  type="button"
                  disabled={pat.weight <= 0.5}
                  onClick={() => adjustWeight(pat.slug, pat.weight, -0.1)}
                  className="h-4 w-4 flex items-center justify-center rounded-[2px] border border-zinc-800 bg-zinc-950 text-zinc-400 hover:text-zinc-100 hover:border-zinc-600 disabled:opacity-30 cursor-pointer"
                  title="Decrease pattern weight"
                >
                  <Minus className="h-2.5 w-2.5" />
                </button>
                <span className="font-mono tabular-nums text-[10px] text-zinc-200 w-7 text-center">
                  {pat.weight.toFixed(1)}×
                </span>
                <button
                  type="button"
                  disabled={pat.weight >= 2.0}
                  onClick={() => adjustWeight(pat.slug, pat.weight, 0.1)}
                  className="h-4 w-4 flex items-center justify-center rounded-[2px] border border-zinc-800 bg-zinc-950 text-zinc-400 hover:text-zinc-100 hover:border-zinc-600 disabled:opacity-30 cursor-pointer"
                  title="Increase pattern weight"
                >
                  <Plus className="h-2.5 w-2.5" />
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
