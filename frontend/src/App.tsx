import { useCallback, useEffect, useMemo, useState } from "react";
import { ModuleShell } from "./components/ModuleShell";
import { SyncModal } from "./components/SyncModal";
import { TopBar } from "./components/TopBar";
import { useWorkspaceLayout } from "./hooks/useWorkspaceLayout";
import { MODULE_REGISTRY } from "./modules/registry";
import { DEFAULT_USER_CONFIG, getEngineAdapter, PRESETS } from "./services";
import type {
  EngineSource,
  ModuleDefinition,
  PatternState,
  ProblemCandidate,
  ProblemNote,
  QueueFilters,
  ReviewGrade,
  SyncOptions,
  SyncStatus,
  UserConfig,
  WorkspaceModuleProps,
} from "./types/domain";

const CONFIG_STORAGE_KEY = "nextcode.user.config.v1";
const SOURCE_STORAGE_KEY = "nextcode.engine.source.v1";

function loadUserConfig(): UserConfig {
  try {
    const raw = localStorage.getItem(CONFIG_STORAGE_KEY);
    if (!raw) return DEFAULT_USER_CONFIG;
    return { ...DEFAULT_USER_CONFIG, ...(JSON.parse(raw) as Partial<UserConfig>) };
  } catch {
    return DEFAULT_USER_CONFIG;
  }
}

function loadEngineSource(): EngineSource {
  try {
    const raw = localStorage.getItem(SOURCE_STORAGE_KEY);
    if (raw === "api" || raw === "demo") return raw;
    return window.location.port === "8765" ? "api" : "demo";
  } catch {
    return "demo";
  }
}

function spanToClass(span: ModuleDefinition["defaultSpan"]): string {
  switch (span) {
    case 4:
      return "col-span-12 lg:col-span-4";
    case 5:
      return "col-span-12 lg:col-span-5";
    case 6:
      return "col-span-12 lg:col-span-6";
    case 7:
      return "col-span-12 lg:col-span-7";
    case 8:
      return "col-span-12 lg:col-span-8";
    default:
      return "col-span-12";
  }
}

export function App() {
  const [engineSource, setEngineSource] = useState<EngineSource>(loadEngineSource);
  const [config, setConfig] = useState<UserConfig>(loadUserConfig);
  const [filters, setFiltersState] = useState<QueueFilters>({
    search: "",
    status: "all",
    pattern: null,
  });

  const [queue, setQueue] = useState<ProblemCandidate[]>([]);
  const [patterns, setPatterns] = useState<PatternState[]>([]);
  const [syncStatus, setSyncStatus] = useState<SyncStatus | null>(null);
  const [selectedSlug, setSelectedSlug] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);
  const [syncModalOpen, setSyncModalOpen] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);

  const [draggedModuleId, setDraggedModuleId] = useState<string | null>(null);
  const [dragTargetId, setDragTargetId] = useState<string | null>(null);

  const { layout, toggleVisible, toggleCollapsed, moveModule, reorderModule, resetLayout } =
    useWorkspaceLayout(MODULE_REGISTRY);

  const adapter = useMemo(() => getEngineAdapter(engineSource), [engineSource]);

  useEffect(() => {
    try {
      localStorage.setItem(CONFIG_STORAGE_KEY, JSON.stringify(config));
    } catch {
      // Ignore storage errors
    }
  }, [config]);

  useEffect(() => {
    try {
      localStorage.setItem(SOURCE_STORAGE_KEY, engineSource);
    } catch {
      // Ignore storage errors
    }
  }, [engineSource]);

  // Fetch queue + patterns + sync status via EngineAdapter
  useEffect(() => {
    let cancelled = false;
    setLoading(true);

    Promise.all([
      adapter.getQueue(config, filters),
      adapter.getPatterns(config),
      adapter.getSyncStatus(),
    ])
      .then(([nextQueue, nextPatterns, nextSync]) => {
        if (cancelled) return;
        setQueue(nextQueue);
        setPatterns(nextPatterns);
        setSyncStatus(nextSync);
        setApiError(null);
        setSelectedSlug((prev) => {
          if (prev && nextQueue.some((p) => p.slug === prev)) return prev;
          return nextQueue[0]?.slug ?? null;
        });
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setApiError(err instanceof Error ? err.message : "Failed to reach engine");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [adapter, config, filters, refreshTick]);

  const updateConfig = useCallback(
    (patch: Partial<UserConfig> | ((prev: UserConfig) => UserConfig)) => {
      setConfig((prev) => (typeof patch === "function" ? patch(prev) : { ...prev, ...patch }));
    },
    [],
  );

  const setFilters = useCallback(
    (patch: Partial<QueueFilters> | ((prev: QueueFilters) => QueueFilters)) => {
      setFiltersState((prev) =>
        typeof patch === "function" ? patch(prev) : { ...prev, ...patch },
      );
    },
    [],
  );

  const handleSelectPreset = useCallback((presetId: string) => {
    const preset = PRESETS.find((p) => p.id === presetId);
    if (!preset) return;
    setConfig((prev) => ({
      ...prev,
      ...preset.patch,
      preset: preset.id,
    }));
  }, []);

  const handleReview = useCallback(
    async (slug: string, grade: ReviewGrade, note?: ProblemNote) => {
      await adapter.submitReview(slug, grade, note);
      setRefreshTick((t) => t + 1);
    },
    [adapter],
  );

  const handleTogglePin = useCallback(
    async (slug: string) => {
      await adapter.togglePin(slug);
      setRefreshTick((t) => t + 1);
    },
    [adapter],
  );

  const handleSaveNote = useCallback(
    async (slug: string, note: ProblemNote) => {
      await adapter.saveNote(slug, note);
    },
    [adapter],
  );

  const handleGetNote = useCallback(
    async (slug: string) => {
      return adapter.getNote(slug);
    },
    [adapter],
  );

  const handleTriggerSync = useCallback(
    async (options: SyncOptions) => {
      const nextStatus = await adapter.triggerSync(options);
      setSyncStatus(nextStatus);
      if (nextStatus.username && nextStatus.source === "api") {
        setConfig((prev) =>
          prev.username === nextStatus.username ? prev : { ...prev, username: nextStatus.username },
        );
      }
      setRefreshTick((t) => t + 1);
    },
    [adapter],
  );

  const selectedProblem = useMemo(
    () => queue.find((p) => p.slug === selectedSlug) ?? null,
    [queue, selectedSlug],
  );

  const moduleMap = useMemo(
    () => new Map(MODULE_REGISTRY.map((m) => [m.id, m])),
    [],
  );

  const visibleEntries = useMemo(
    () =>
      layout
        .filter((entry) => entry.visible && moduleMap.has(entry.id))
        .sort((a, b) => a.order - b.order),
    [layout, moduleMap],
  );

  const sharedModuleProps: WorkspaceModuleProps = {
    config,
    updateConfig,
    queue,
    patterns,
    filters,
    setFilters,
    selectedSlug,
    selectProblem: setSelectedSlug,
    selectedProblem,
    onReview: handleReview,
    onTogglePin: handleTogglePin,
    onSaveNote: handleSaveNote,
    getNote: handleGetNote,
    loading,
    engineSource,
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#09090b] text-zinc-100">
      <TopBar
        config={config}
        engineSource={engineSource}
        onSwitchSource={setEngineSource}
        onSelectPreset={handleSelectPreset}
        modules={MODULE_REGISTRY}
        layout={layout}
        onToggleModule={toggleVisible}
        onResetLayout={resetLayout}
        syncStatus={syncStatus}
        onOpenSync={() => setSyncModalOpen(true)}
        apiError={apiError}
      />

      <main className="flex-1 p-2">
        {visibleEntries.length === 0 ? (
          <div className="h-40 rounded-[4px] border border-dashed border-zinc-800 flex items-center justify-center gap-3 text-[12px] text-zinc-500">
            <span>All modules are hidden.</span>
            <button
              type="button"
              onClick={resetLayout}
              className="px-2 py-1 rounded-[3px] border border-zinc-700 bg-zinc-900 text-zinc-200 hover:bg-zinc-800 text-[11px] cursor-pointer"
            >
              Reset Layout
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-12 gap-2 items-start">
            {visibleEntries.map((entry, idx) => {
              const def = moduleMap.get(entry.id)!;
              const ModComponent = def.component;

              return (
                <ModuleShell
                  key={def.id}
                  id={def.id}
                  title={def.title}
                  collapsed={entry.collapsed}
                  canMoveUp={idx > 0}
                  canMoveDown={idx < visibleEntries.length - 1}
                  spanClass={spanToClass(def.defaultSpan)}
                  onToggleCollapse={() => toggleCollapsed(def.id)}
                  onHide={() => toggleVisible(def.id)}
                  onMoveUp={() => moveModule(def.id, -1)}
                  onMoveDown={() => moveModule(def.id, 1)}
                  onDragStart={setDraggedModuleId}
                  onDropOn={(targetId) => {
                    if (draggedModuleId && draggedModuleId !== targetId) {
                      reorderModule(draggedModuleId, targetId);
                    }
                    setDraggedModuleId(null);
                  }}
                  isDragTarget={dragTargetId === def.id && draggedModuleId !== def.id}
                  onDragOverModule={setDragTargetId}
                >
                  <ModComponent {...sharedModuleProps} />
                </ModuleShell>
              );
            })}
          </div>
        )}
      </main>

      <SyncModal
        open={syncModalOpen}
        onClose={() => setSyncModalOpen(false)}
        status={syncStatus}
        onTriggerSync={handleTriggerSync}
      />
    </div>
  );
}
export default App;
