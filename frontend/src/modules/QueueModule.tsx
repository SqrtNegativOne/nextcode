import { useEffect, useRef, useState } from "react";
import { Check, ExternalLink, Pin, Search, X } from "lucide-react";
import { ScoreBar } from "../components/ScoreBar";
import type {
  Difficulty,
  ProblemCandidate,
  QueueStatusFilter,
  ReviewGrade,
  WorkspaceModuleProps,
} from "../types/domain";

const STATUS_TABS: { id: QueueStatusFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "new", label: "New" },
  { id: "review", label: "Review" },
  { id: "pinned", label: "Pinned" },
];

const GRADE_OPTIONS: { grade: ReviewGrade; label: string; tone: string }[] = [
  { grade: 1, label: "1 Fail", tone: "text-rose-300 hover:bg-rose-500/20 border-rose-500/30" },
  { grade: 3, label: "2 Pass", tone: "text-emerald-300 hover:bg-emerald-500/20 border-emerald-500/30" },
];

function diffDotClass(diff: Difficulty): string {
  if (diff === "Easy") return "bg-emerald-400";
  if (diff === "Medium") return "bg-amber-400";
  return "bg-rose-500";
}

function statusPill(status: ProblemCandidate["status"]) {
  switch (status) {
    case "due":
      return { label: "DUE", cls: "text-amber-300 bg-amber-500/15 border-amber-500/30" };
    case "solved":
      return { label: "AC", cls: "text-emerald-300 bg-emerald-500/15 border-emerald-500/30" };
    case "attempted":
      return { label: "TRY", cls: "text-rose-300 bg-rose-500/15 border-rose-500/30" };
    default:
      return null;
  }
}

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  if (target.isContentEditable) return true;
  return false;
}

export function QueueModule({
  queue,
  patterns,
  filters,
  setFilters,
  selectedSlug,
  selectProblem,
  onReview,
  onTogglePin,
}: WorkspaceModuleProps) {
  const [gradeMenuSlug, setGradeMenuSlug] = useState<string | null>(null);
  const [flashSlug, setFlashSlug] = useState<string | null>(null);
  const rowRefs = useRef<Map<string, HTMLDivElement>>(new Map());

  const patternNameBySlug = new Map(patterns.map((p) => [p.slug, p.name]));

  // Keyboard shortcuts: j/k navigate, o open on LeetCode, 1 fail / 2 pass selected
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (isEditableElement(e.target)) return;
      if (queue.length === 0) return;

      const currentIdx = queue.findIndex((p) => p.slug === selectedSlug);

      if (e.key === "j") {
        e.preventDefault();
        const nextIdx = currentIdx < 0 ? 0 : Math.min(queue.length - 1, currentIdx + 1);
        const next = queue[nextIdx];
        if (next) {
          selectProblem(next.slug);
          rowRefs.current.get(next.slug)?.scrollIntoView({ block: "nearest" });
        }
      } else if (e.key === "k") {
        e.preventDefault();
        const prevIdx = currentIdx < 0 ? 0 : Math.max(0, currentIdx - 1);
        const prev = queue[prevIdx];
        if (prev) {
          selectProblem(prev.slug);
          rowRefs.current.get(prev.slug)?.scrollIntoView({ block: "nearest" });
        }
      } else if (e.key === "o") {
        const active = currentIdx >= 0 ? queue[currentIdx] : queue[0];
        if (active) {
          e.preventDefault();
          window.open(active.url, "_blank", "noopener,noreferrer");
        }
      } else if (e.key === "1" || e.key === "2") {
        const active = currentIdx >= 0 ? queue[currentIdx] : queue[0];
        if (active) {
          e.preventDefault();
          const grade: ReviewGrade = e.key === "1" ? 1 : 3;
          setFlashSlug(active.slug);
          setTimeout(() => setFlashSlug(null), 500);
          void onReview(active.slug, grade);
        }
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [queue, selectedSlug, selectProblem, onReview]);

  const handleQuickGrade = async (slug: string, grade: ReviewGrade) => {
    setGradeMenuSlug(null);
    setFlashSlug(slug);
    setTimeout(() => setFlashSlug(null), 500);
    await onReview(slug, grade);
  };

  return (
    <div className="flex flex-col h-full min-h-[360px] max-h-[560px]">
      {/* Compact inline filter bar */}
      <div className="flex flex-wrap items-center justify-between gap-1.5 px-2 py-1.5 border-b border-zinc-800/80 bg-[#0e0e11] shrink-0">
        <div className="flex items-center gap-1.5 flex-1 min-w-[160px]">
          <div className="relative flex-1 max-w-56">
            <Search className="h-3 w-3 text-zinc-500 absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={filters.search}
              onChange={(e) => setFilters({ search: e.target.value })}
              placeholder="Filter #id, title, tag, company..."
              className="w-full h-6 pl-6 pr-5 rounded-[3px] border border-zinc-800 bg-zinc-950 text-[11px] text-zinc-200 placeholder:text-zinc-600 focus:border-indigo-500/80 focus:outline-none"
            />
            {filters.search && (
              <button
                type="button"
                onClick={() => setFilters({ search: "" })}
                className="absolute right-1.5 top-1/2 -translate-y-1/2 text-zinc-500 hover:text-zinc-200 cursor-pointer"
              >
                <X className="h-3 w-3" />
              </button>
            )}
          </div>

          <div className="inline-flex items-center rounded-[3px] border border-zinc-800 bg-zinc-950 p-0.5">
            {STATUS_TABS.map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setFilters({ status: tab.id })}
                className={`h-5 px-1.5 rounded-[2px] text-[10px] font-medium transition-colors cursor-pointer ${
                  filters.status === tab.id
                    ? "bg-zinc-800 text-zinc-100"
                    : "text-zinc-500 hover:text-zinc-300"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {filters.pattern && (
            <span className="inline-flex items-center gap-1 h-5 px-1.5 rounded-[3px] border border-indigo-500/40 bg-indigo-500/15 text-[10px] text-indigo-200 font-medium">
              <span>{patternNameBySlug.get(filters.pattern) ?? filters.pattern}</span>
              <button
                type="button"
                onClick={() => setFilters({ pattern: null })}
                className="hover:text-white cursor-pointer"
                title="Clear pattern filter"
              >
                <X className="h-2.5 w-2.5" />
              </button>
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 text-[10px] font-mono text-zinc-500 shrink-0">
          <span className="tabular-nums text-zinc-400">{queue.length} rows</span>
          <span className="hidden md:inline text-zinc-600">j/k nav · o open · 1 fail · 2 pass</span>
        </div>
      </div>

      {/* Column header strip */}
      <div className="grid grid-cols-[minmax(180px,1fr)_68px_112px_118px_104px_76px] items-center gap-2 px-2 h-6 border-b border-zinc-800/70 bg-[#121216] text-[10px] font-medium uppercase tracking-wider text-zinc-500 select-none shrink-0">
        <span>Problem</span>
        <span className="text-right">Elo</span>
        <span>Pattern</span>
        <span>Signal</span>
        <span className="text-right">Score</span>
        <span className="text-right">Actions</span>
      </div>

      {/* Dense rows */}
      <div className="flex-1 overflow-y-auto divide-y divide-zinc-800/50">
        {queue.length === 0 ? (
          <div className="p-6 text-center text-[11px] text-zinc-500">
            No problems match current filters.
          </div>
        ) : (
          queue.map((prob) => {
            const isSelected = prob.slug === selectedSlug;
            const isFlashed = prob.slug === flashSlug;
            const pill = statusPill(prob.status);
            const topCompany = prob.companies
              .slice()
              .sort((a, b) => b.freq - a.freq)[0];
            const patternLabel = patternNameBySlug.get(prob.primaryPattern) ?? prob.primaryPattern;

            return (
              <div
                key={prob.slug}
                ref={(el) => {
                  if (el) rowRefs.current.set(prob.slug, el);
                  else rowRefs.current.delete(prob.slug);
                }}
                onClick={() => selectProblem(prob.slug)}
                className={`group relative grid grid-cols-[minmax(180px,1fr)_68px_112px_118px_104px_76px] items-center gap-2 px-2 h-[34px] text-[12px] cursor-pointer transition-colors ${
                  isFlashed
                    ? "bg-emerald-500/15"
                    : isSelected
                      ? "bg-indigo-500/12 border-l-2 border-l-indigo-400 pl-[6px]"
                      : "hover:bg-zinc-900/80"
                }`}
              >
                {/* #ID + Title + status */}
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className="font-mono tabular-nums text-[11px] text-zinc-500 w-9 shrink-0">
                    #{prob.frontendId}
                  </span>
                  <span
                    className={`truncate font-medium ${
                      isSelected ? "text-zinc-50" : "text-zinc-200 group-hover:text-zinc-50"
                    }`}
                    title={prob.title}
                  >
                    {prob.title}
                  </span>
                  {pill && (
                    <span
                      className={`shrink-0 px-1 py-px rounded-[2px] border text-[9px] font-mono leading-none ${pill.cls}`}
                    >
                      {pill.label}
                    </span>
                  )}
                </div>

                {/* Diff dot + Elo */}
                <div
                  className="flex items-center justify-end gap-1.5 font-mono tabular-nums text-[11px]"
                  title={`${prob.difficulty} · ${prob.elo} Elo (${prob.eloSource})`}
                >
                  <span className={`h-1.5 w-1.5 rounded-full shrink-0 ${diffDotClass(prob.difficulty)}`} />
                  <span className="text-zinc-200">
                    {prob.eloSource === "calibrated" && (
                      <span className="text-zinc-500 mr-px">~</span>
                    )}
                    {prob.elo}
                  </span>
                </div>

                {/* Primary Pattern badge */}
                <div className="min-w-0">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setFilters({
                        pattern: filters.pattern === prob.primaryPattern ? null : prob.primaryPattern,
                      });
                    }}
                    title={`Filter by ${patternLabel}`}
                    className="max-w-full truncate px-1.5 py-0.5 rounded-[2px] border border-zinc-800 bg-zinc-900/90 hover:border-zinc-600 text-[10px] text-zinc-300 cursor-pointer"
                  >
                    {patternLabel}
                  </button>
                </div>

                {/* Top Company + Curated tag */}
                <div className="flex items-center gap-1 min-w-0 overflow-hidden">
                  {topCompany ? (
                    <span className="truncate px-1 py-px rounded-[2px] bg-zinc-900 border border-zinc-800 text-[10px] font-mono tabular-nums text-zinc-300">
                      {topCompany.name} {Math.round(topCompany.freq * 100)}%
                    </span>
                  ) : (
                    <span className="text-[10px] text-zinc-600">—</span>
                  )}
                  {prob.curatedLists[0] && (
                    <span className="shrink-0 px-1 py-px rounded-[2px] bg-indigo-950/60 border border-indigo-800/50 text-[9px] font-mono text-indigo-300">
                      {prob.curatedLists[0]}
                    </span>
                  )}
                </div>

                {/* Dynamic multi-segment ScoreBar */}
                <div className="flex justify-end">
                  <ScoreBar score={prob.score} factors={prob.scoreFactors} />
                </div>

                {/* Quick Actions: Pin, 1/2/3/4 popover, LC link */}
                <div
                  className="flex items-center justify-end gap-0.5 relative"
                  onClick={(e) => e.stopPropagation()}
                >
                  <button
                    type="button"
                    onClick={() => void onTogglePin(prob.slug)}
                    title={prob.pinned ? "Unpin problem" : "Pin problem"}
                    className={`p-1 rounded-[2px] transition-colors cursor-pointer ${
                      prob.pinned
                        ? "text-amber-400 bg-amber-500/15"
                        : "text-zinc-600 hover:text-zinc-200 hover:bg-zinc-800"
                    }`}
                  >
                    <Pin className="h-3 w-3" />
                  </button>

                  <div className="relative">
                    <button
                      type="button"
                      onClick={() =>
                        setGradeMenuSlug((cur) => (cur === prob.slug ? null : prob.slug))
                      }
                      title="Quick grade (1 Fail / 2 Pass)"
                      className="p-1 rounded-[2px] text-zinc-500 hover:text-emerald-300 hover:bg-zinc-800 cursor-pointer"
                    >
                      <Check className="h-3 w-3" />
                    </button>

                    {gradeMenuSlug === prob.slug && (
                      <div className="absolute right-0 top-full mt-1 z-40 flex items-center gap-0.5 p-1 rounded-[3px] border border-zinc-700 bg-zinc-950 shadow-xl">
                        {GRADE_OPTIONS.map((opt) => (
                          <button
                            key={opt.grade}
                            type="button"
                            onClick={() => void handleQuickGrade(prob.slug, opt.grade)}
                            className={`px-1.5 py-0.5 rounded-[2px] border text-[10px] font-mono whitespace-nowrap cursor-pointer ${opt.tone}`}
                          >
                            {opt.label}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  <a
                    href={prob.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    title="Open on LeetCode (o)"
                    className="p-1 rounded-[2px] text-zinc-500 hover:text-zinc-100 hover:bg-zinc-800"
                  >
                    <ExternalLink className="h-3 w-3" />
                  </a>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
