import { useEffect, useState } from "react";
import { ExternalLink, Pin, Save, Zap } from "lucide-react";
import { resolveFactorColor } from "../components/ScoreBar";
import type { ProblemNote, ReviewGrade, WorkspaceModuleProps } from "../types/domain";

const EMPTY_NOTE: ProblemNote = {
  approach: "",
  complexity: "",
  gotchas: "",
};

const GRADES: { grade: ReviewGrade; label: string; keyHint: string; cls: string }[] = [
  {
    grade: 1,
    label: "Fail",
    keyHint: "1",
    cls: "border-rose-500/40 bg-rose-500/10 text-rose-300 hover:bg-rose-500/20",
  },
  {
    grade: 3,
    label: "Pass",
    keyHint: "2",
    cls: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20",
  },
];

export function InspectorModule({
  selectedProblem,
  patterns,
  setFilters,
  onReview,
  onTogglePin,
  onSaveNote,
  getNote,
}: WorkspaceModuleProps) {
  const [note, setNote] = useState<ProblemNote>(EMPTY_NOTE);
  const [dirty, setDirty] = useState(false);
  const [savedFlag, setSavedFlag] = useState(false);
  const [grading, setGrading] = useState<ReviewGrade | null>(null);

  const patternNameBySlug = new Map(patterns.map((p) => [p.slug, p.name]));

  useEffect(() => {
    let active = true;
    if (!selectedProblem) {
      setNote(EMPTY_NOTE);
      setDirty(false);
      return;
    }
    void getNote(selectedProblem.slug).then((loaded) => {
      if (!active) return;
      setNote(loaded ?? EMPTY_NOTE);
      setDirty(false);
      setSavedFlag(false);
    });
    return () => {
      active = false;
    };
  }, [selectedProblem?.slug, getNote]);

  if (!selectedProblem) {
    return (
      <div className="p-4 text-[11px] text-zinc-500">
        Select a problem from the queue to inspect score factors, knockouts, and notes.
      </div>
    );
  }

  const handleSave = async () => {
    await onSaveNote(selectedProblem.slug, note);
    setDirty(false);
    setSavedFlag(true);
    setTimeout(() => setSavedFlag(false), 1500);
  };

  const handleGrade = async (grade: ReviewGrade) => {
    setGrading(grade);
    try {
      await onReview(selectedProblem.slug, grade, dirty ? note : undefined);
      if (dirty) setDirty(false);
    } finally {
      setGrading(null);
    }
  };

  const diffTone =
    selectedProblem.difficulty === "Easy"
      ? "text-emerald-400"
      : selectedProblem.difficulty === "Medium"
        ? "text-amber-400"
        : "text-rose-400";

  return (
    <div className="p-2.5 space-y-2.5 text-[11px] overflow-y-auto">
      {/* Compact Header */}
      <div className="flex items-start justify-between gap-2 pb-2 border-b border-zinc-800/80">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <span className="font-mono tabular-nums text-zinc-500">
              #{selectedProblem.frontendId}
            </span>
            <h2 className="font-semibold text-[12px] text-zinc-100 truncate">
              {selectedProblem.title}
            </h2>
          </div>
          <div className="flex flex-wrap items-center gap-2 mt-1 font-mono tabular-nums text-[10px] text-zinc-400">
            <span className={diffTone}>{selectedProblem.difficulty}</span>
            <span>
              Elo{" "}
              <strong className="text-zinc-200">
                {selectedProblem.eloSource === "calibrated" ? "~" : ""}
                {selectedProblem.elo}
              </strong>
            </span>
            <span>AC {Math.round(selectedProblem.acRate * 100)}%</span>
            <span>Likes {Math.round(selectedProblem.likesRatio * 100)}%</span>
            <span>Solves {selectedProblem.solveCount}</span>
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => void onTogglePin(selectedProblem.slug)}
            title={selectedProblem.pinned ? "Unpin" : "Pin"}
            className={`h-6 w-6 flex items-center justify-center rounded-[3px] border cursor-pointer ${
              selectedProblem.pinned
                ? "border-amber-500/40 bg-amber-500/15 text-amber-300"
                : "border-zinc-800 bg-zinc-950 text-zinc-400 hover:text-zinc-100"
            }`}
          >
            <Pin className="h-3 w-3" />
          </button>
          <a
            href={selectedProblem.url}
            target="_blank"
            rel="noopener noreferrer"
            className="h-6 px-2 flex items-center gap-1 rounded-[3px] border border-zinc-800 bg-zinc-950 hover:bg-zinc-800 text-[10px] font-mono text-zinc-200"
          >
            <span>LC</span>
            <ExternalLink className="h-2.5 w-2.5" />
          </a>
        </div>
      </div>

      {/* Dynamic ScoreFactor[] Horizontal Breakdown */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
            Score Factors
          </span>
          <span className="font-mono tabular-nums text-[11px] font-semibold text-zinc-100">
            {selectedProblem.score.toFixed(1)}
          </span>
        </div>

        <div className="space-y-1.5">
          {selectedProblem.scoreFactors.map((factor, idx) => {
            const color = resolveFactorColor(factor, idx);
            const pct = Math.max(0, Math.min(100, Math.round(factor.value * 100)));
            return (
              <div key={factor.key} className="space-y-0.5">
                <div className="flex items-center justify-between text-[10px]">
                  <span className="text-zinc-200 font-medium">{factor.label}</span>
                  <span className="font-mono tabular-nums text-zinc-300">{pct}%</span>
                </div>
                <div className="h-1.5 w-full rounded-[1px] bg-zinc-800/90 overflow-hidden">
                  <div
                    className="h-full transition-all duration-150"
                    style={{ width: `${pct}%`, backgroundColor: color }}
                  />
                </div>
                <p className="text-[10px] text-zinc-500 leading-snug">{factor.detail}</p>
              </div>
            );
          })}
        </div>
      </div>

      {/* Knockout / Encompassed Patterns */}
      <div className="space-y-1 pt-2 border-t border-zinc-800/80">
        <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
          <Zap className="h-3 w-3 text-indigo-400" />
          <span>FIRe Knockouts &amp; Patterns</span>
        </div>
        <div className="flex flex-wrap gap-1">
          {selectedProblem.patterns.map((slug) => {
            const isPrimary = slug === selectedProblem.primaryPattern;
            const isKnockout = selectedProblem.knockoutPatterns.includes(slug);
            return (
              <button
                key={slug}
                type="button"
                onClick={() => setFilters({ pattern: slug })}
                className={`px-1.5 py-0.5 rounded-[2px] border text-[10px] cursor-pointer transition-colors ${
                  isPrimary
                    ? "border-indigo-500/50 bg-indigo-500/15 text-indigo-200 font-medium"
                    : isKnockout
                      ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                      : "border-zinc-800 bg-zinc-950 text-zinc-400 hover:text-zinc-200"
                }`}
              >
                {patternNameBySlug.get(slug) ?? slug}
                {isKnockout && " ⚡"}
              </button>
            );
          })}
          {selectedProblem.knockoutPatterns
            .filter((k) => !selectedProblem.patterns.includes(k))
            .map((slug) => (
              <button
                key={slug}
                type="button"
                onClick={() => setFilters({ pattern: slug })}
                className="px-1.5 py-0.5 rounded-[2px] border border-emerald-500/40 bg-emerald-500/10 text-emerald-300 text-[10px] cursor-pointer"
              >
                {patternNameBySlug.get(slug) ?? slug} ⚡
              </button>
            ))}
        </div>
      </div>

      {/* Inline Binary Pass/Fail Grading */}
      <div className="space-y-1 pt-2 border-t border-zinc-800/80">
        <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
          Log Review (Pass / Fail)
        </div>
        <div className="grid grid-cols-2 gap-1.5">
          {GRADES.map((g) => (
            <button
              key={g.grade}
              type="button"
              disabled={grading !== null}
              onClick={() => void handleGrade(g.grade)}
              className={`h-7 rounded-[3px] border font-medium text-[11px] flex items-center justify-center gap-1 transition-colors disabled:opacity-50 cursor-pointer ${g.cls}`}
            >
              <span>{g.label}</span>
              <span className="font-mono text-[9px] opacity-70">({g.keyHint})</span>
            </button>
          ))}
        </div>
      </div>

      {/* Structured Notes Editor */}
      <div className="space-y-1.5 pt-2 border-t border-zinc-800/80">
        <div className="flex items-center justify-between">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
            Structured Notes
          </span>
          <button
            type="button"
            disabled={!dirty}
            onClick={() => void handleSave()}
            className={`h-5 px-2 rounded-[2px] text-[10px] font-medium flex items-center gap-1 transition-colors cursor-pointer ${
              dirty
                ? "bg-indigo-600 hover:bg-indigo-500 text-white"
                : savedFlag
                  ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                  : "bg-zinc-900 text-zinc-500 border border-zinc-800 disabled:pointer-events-none"
            }`}
          >
            <Save className="h-2.5 w-2.5" />
            <span>{savedFlag ? "Saved" : dirty ? "Save" : "Synced"}</span>
          </button>
        </div>

        <div className="space-y-1.5">
          <div>
            <label className="block text-[10px] text-zinc-500 mb-0.5">Approach</label>
            <textarea
              rows={2}
              value={note.approach}
              onChange={(e) => {
                setNote((prev) => ({ ...prev, approach: e.target.value }));
                setDirty(true);
              }}
              placeholder="Key invariant, state transition, or data structure..."
              className="w-full rounded-[3px] border border-zinc-800 bg-zinc-950 px-2 py-1 text-[11px] text-zinc-200 placeholder:text-zinc-600 focus:border-indigo-500 focus:outline-none resize-none"
            />
          </div>
          <div className="grid grid-cols-1 gap-1.5">
            <div>
              <label className="block text-[10px] text-zinc-500 mb-0.5">Complexity</label>
              <input
                type="text"
                value={note.complexity}
                onChange={(e) => {
                  setNote((prev) => ({ ...prev, complexity: e.target.value }));
                  setDirty(true);
                }}
                placeholder="O(n log n) time · O(n) space"
                className="w-full h-6 rounded-[3px] border border-zinc-800 bg-zinc-950 px-2 font-mono text-[11px] text-zinc-200 placeholder:text-zinc-600 focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-[10px] text-zinc-500 mb-0.5">Gotchas</label>
              <textarea
                rows={2}
                value={note.gotchas}
                onChange={(e) => {
                  setNote((prev) => ({ ...prev, gotchas: e.target.value }));
                  setDirty(true);
                }}
                placeholder="Edge cases, off-by-one, empty inputs, sentinel values..."
                className="w-full rounded-[3px] border border-zinc-800 bg-zinc-950 px-2 py-1 text-[11px] text-zinc-200 placeholder:text-zinc-600 focus:border-indigo-500 focus:outline-none resize-none"
              />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
