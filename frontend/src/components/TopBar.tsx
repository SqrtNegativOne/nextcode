import { RefreshCw, RotateCcw, Terminal } from "lucide-react";
import type { ModuleLayoutEntry } from "../hooks/useWorkspaceLayout";
import { PRESETS } from "../services";
import type { EngineSource, ModuleDefinition, SyncStatus, UserConfig } from "../types/domain";

interface TopBarProps {
  config: UserConfig;
  engineSource: EngineSource;
  onSwitchSource: (source: EngineSource) => void;
  onSelectPreset: (presetId: string) => void;
  modules: ModuleDefinition[];
  layout: ModuleLayoutEntry[];
  onToggleModule: (id: string) => void;
  onResetLayout: () => void;
  syncStatus: SyncStatus | null;
  onOpenSync: () => void;
  apiError: string | null;
}

function formatRelativeTime(iso?: string): string {
  if (!iso) return "never";
  const diffMin = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60_000));
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin}m`;
  const hrs = Math.round(diffMin / 60);
  if (hrs < 24) return `${hrs}h`;
  return `${Math.round(hrs / 24)}d`;
}

/**
 * Single 40px top command bar. Zero marketing fluff.
 */
export function TopBar({
  config,
  engineSource,
  onSwitchSource,
  onSelectPreset,
  modules,
  layout,
  onToggleModule,
  onResetLayout,
  syncStatus,
  onOpenSync,
  apiError,
}: TopBarProps) {
  const layoutById = new Map(layout.map((l) => [l.id, l]));

  return (
    <header className="h-10 shrink-0 border-b border-zinc-800/90 bg-[#0d0d10] px-2.5 flex items-center justify-between gap-2 overflow-x-auto">
      {/* Left: Wordmark + Source switch + Username */}
      <div className="flex items-center gap-2 shrink-0">
        <div className="flex items-center gap-1.5 text-zinc-100 font-semibold tracking-tight text-[13px]">
          <Terminal className="h-3.5 w-3.5 text-indigo-400" />
          <span>NextCode</span>
        </div>

        <span className="h-3.5 w-px bg-zinc-800" />

        <div className="inline-flex items-center rounded-[3px] border border-zinc-800 bg-zinc-950 p-0.5 text-[10px] font-mono">
          <button
            type="button"
            onClick={() => onSwitchSource("demo")}
            className={`px-1.5 py-0.5 rounded-[2px] cursor-pointer transition-colors ${
              engineSource === "demo"
                ? "bg-indigo-500/20 text-indigo-300 font-semibold"
                : "text-zinc-500 hover:text-zinc-300"
            }`}
          >
            DEMO
          </button>
          <button
            type="button"
            onClick={() => onSwitchSource("api")}
            className={`px-1.5 py-0.5 rounded-[2px] cursor-pointer transition-colors ${
              engineSource === "api"
                ? apiError
                  ? "bg-rose-500/20 text-rose-300 font-semibold"
                  : "bg-emerald-500/20 text-emerald-300 font-semibold"
                : "text-zinc-500 hover:text-zinc-300"
            }`}
          >
            API
          </button>
        </div>

        <span className="text-[11px] font-mono text-zinc-400 hidden sm:inline">
          @{syncStatus?.username || config.username}
        </span>

        {apiError && engineSource === "api" && (
          <span
            title={apiError}
            className="text-[10px] font-mono text-rose-400 bg-rose-950/60 border border-rose-800/60 px-1.5 py-0.5 rounded-[3px] max-w-44 truncate"
          >
            API offline
          </span>
        )}
      </div>

      {/* Center: Quick Preset Pills */}
      <div className="flex items-center gap-1 shrink-0">
        {PRESETS.map((preset) => {
          const active = config.preset === preset.id;
          return (
            <button
              key={preset.id}
              type="button"
              title={preset.description}
              onClick={() => onSelectPreset(preset.id)}
              className={`h-6 px-2 rounded-[3px] text-[11px] font-medium border transition-colors cursor-pointer ${
                active
                  ? "bg-zinc-800 text-zinc-100 border-zinc-600"
                  : "bg-transparent text-zinc-400 border-zinc-800/80 hover:text-zinc-200 hover:border-zinc-700"
              }`}
            >
              {preset.label}
            </button>
          );
        })}
      </div>

      {/* Right: Compact Module Visibility Toggles + Sync Pill */}
      <div className="flex items-center gap-1.5 shrink-0">
        <div className="flex items-center gap-0.5 rounded-[3px] border border-zinc-800/90 bg-zinc-950/70 p-0.5">
          {modules.map((mod) => {
            const visible = layoutById.get(mod.id)?.visible ?? mod.defaultVisible;
            return (
              <button
                key={mod.id}
                type="button"
                onClick={() => onToggleModule(mod.id)}
                title={`${visible ? "Hide" : "Show"} ${mod.title}`}
                className={`h-5 px-1.5 rounded-[2px] text-[10px] font-medium transition-colors cursor-pointer ${
                  visible
                    ? "bg-zinc-800 text-zinc-200"
                    : "text-zinc-500 hover:text-zinc-300"
                }`}
              >
                {mod.shortTitle ?? mod.title}
              </button>
            );
          })}
          <button
            type="button"
            onClick={onResetLayout}
            title="Reset module visibility & order"
            className="h-5 px-1 rounded-[2px] text-zinc-500 hover:text-zinc-200 cursor-pointer"
          >
            <RotateCcw className="h-2.5 w-2.5" />
          </button>
        </div>

        <button
          type="button"
          onClick={onOpenSync}
          title="Open LeetCode Sync & DB Status"
          className="h-6 px-2 rounded-[3px] border border-zinc-800 bg-zinc-900/90 hover:bg-zinc-800 hover:border-zinc-700 text-[11px] text-zinc-300 flex items-center gap-1.5 transition-colors cursor-pointer"
        >
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              apiError && engineSource === "api" ? "bg-rose-500" : "bg-emerald-400"
            }`}
          />
          <RefreshCw className="h-3 w-3 text-zinc-400" />
          <span className="font-mono tabular-nums text-[10px] text-zinc-300">
            {syncStatus ? `${syncStatus.uniqueSolved} · ${formatRelativeTime(syncStatus.lastSyncedAt)}` : "Sync"}
          </span>
        </button>
      </div>
    </header>
  );
}
