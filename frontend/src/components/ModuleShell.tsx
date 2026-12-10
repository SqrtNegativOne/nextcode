import type { DragEvent, ReactNode } from "react";
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, GripVertical, X } from "lucide-react";

interface ModuleShellProps {
  id: string;
  title: string;
  collapsed: boolean;
  canMoveUp: boolean;
  canMoveDown: boolean;
  spanClass: string;
  onToggleCollapse: () => void;
  onHide: () => void;
  onMoveUp: () => void;
  onMoveDown: () => void;
  onDragStart: (id: string) => void;
  onDropOn: (targetId: string) => void;
  isDragTarget?: boolean;
  onDragOverModule: (id: string | null) => void;
  children: ReactNode;
}

/**
 * Minimal, crisp 1px-bordered module frame with zero wasted padding.
 * Supports drag-and-drop + one-click reorder, collapse/expand, and hide.
 */
export function ModuleShell({
  id,
  title,
  collapsed,
  canMoveUp,
  canMoveDown,
  spanClass,
  onToggleCollapse,
  onHide,
  onMoveUp,
  onMoveDown,
  onDragStart,
  onDropOn,
  isDragTarget = false,
  onDragOverModule,
  children,
}: ModuleShellProps) {
  const handleDragStart = (e: DragEvent<HTMLDivElement>) => {
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", id);
    onDragStart(id);
  };

  const handleDragOver = (e: DragEvent<HTMLElement>) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    onDragOverModule(id);
  };

  const handleDrop = (e: DragEvent<HTMLElement>) => {
    e.preventDefault();
    onDropOn(id);
    onDragOverModule(null);
  };

  return (
    <section
      onDragOver={handleDragOver}
      onDragLeave={() => onDragOverModule(null)}
      onDrop={handleDrop}
      className={`${spanClass} flex flex-col rounded-[4px] border bg-[#111114] overflow-hidden transition-colors ${
        isDragTarget ? "border-indigo-500/80 ring-1 ring-indigo-500/30" : "border-zinc-800/90"
      }`}
    >
      <header
        draggable
        onDragStart={handleDragStart}
        onDragEnd={() => onDragOverModule(null)}
        className="flex items-center justify-between h-7 px-2 border-b border-zinc-800/80 bg-[#141418] select-none shrink-0"
      >
        <div className="flex items-center gap-1 min-w-0">
          <span
            title="Drag to reorder module"
            className="text-zinc-600 hover:text-zinc-400 cursor-grab active:cursor-grabbing p-0.5 -ml-0.5"
          >
            <GripVertical className="h-3 w-3" />
          </span>
          <button
            type="button"
            onClick={onToggleCollapse}
            className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-zinc-300 hover:text-zinc-100 truncate cursor-pointer"
          >
            {collapsed ? (
              <ChevronRight className="h-3 w-3 text-zinc-500 shrink-0" />
            ) : (
              <ChevronDown className="h-3 w-3 text-zinc-500 shrink-0" />
            )}
            <span className="truncate">{title}</span>
          </button>
        </div>

        <div className="flex items-center gap-0.5 shrink-0">
          <button
            type="button"
            disabled={!canMoveUp}
            onClick={onMoveUp}
            title="Move module earlier"
            className="p-0.5 rounded text-zinc-500 hover:text-zinc-200 hover:bg-zinc-800 disabled:opacity-25 disabled:pointer-events-none cursor-pointer"
          >
            <ArrowUp className="h-3 w-3" />
          </button>
          <button
            type="button"
            disabled={!canMoveDown}
            onClick={onMoveDown}
            title="Move module later"
            className="p-0.5 rounded text-zinc-500 hover:text-zinc-200 hover:bg-zinc-800 disabled:opacity-25 disabled:pointer-events-none cursor-pointer"
          >
            <ArrowDown className="h-3 w-3" />
          </button>
          <button
            type="button"
            onClick={onHide}
            title="Hide module (re-enable in top bar)"
            className="p-0.5 rounded text-zinc-500 hover:text-zinc-200 hover:bg-zinc-800 cursor-pointer"
          >
            <X className="h-3 w-3" />
          </button>
        </div>
      </header>

      {!collapsed && <div className="flex-1 min-h-0 flex flex-col">{children}</div>}
    </section>
  );
}
