import { useState } from "react";
import type { ScoreFactor } from "../types/domain";

const FALLBACK_PALETTE = [
  "#6366f1", // indigo
  "#10b981", // emerald
  "#f59e0b", // amber
  "#38bdf8", // sky
  "#ec4899", // pink
  "#a855f7", // purple
];

export function resolveFactorColor(factor: ScoreFactor, index: number): string {
  if (factor.color && factor.color.trim().length > 0) return factor.color;
  return FALLBACK_PALETTE[index % FALLBACK_PALETTE.length];
}

interface ScoreBarProps {
  score: number;
  factors: ScoreFactor[];
  compact?: boolean;
}

/**
 * Algorithm-agnostic inline multi-segment score bar.
 * Renders any number of ScoreFactor entries proportionally with a crisp breakdown tooltip.
 */
export function ScoreBar({ score, factors, compact = true }: ScoreBarProps) {
  const [hovered, setHovered] = useState(false);

  const positiveValues = factors.map((f) => Math.max(0.02, f.value));
  const total = positiveValues.reduce((sum, v) => sum + v, 0) || 1;

  return (
    <div
      className="relative inline-flex items-center gap-1.5 select-none"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <span className="font-mono tabular-nums text-[11px] font-medium text-zinc-200 w-8 text-right">
        {score.toFixed(1)}
      </span>
      <div
        className={`flex overflow-hidden rounded-[2px] bg-zinc-800/90 border border-zinc-700/60 ${
          compact ? "h-2 w-16" : "h-2.5 w-24"
        }`}
      >
        {factors.map((factor, idx) => {
          const pct = (Math.max(0.02, factor.value) / total) * 100;
          const color = resolveFactorColor(factor, idx);
          return (
            <div
              key={factor.key}
              style={{
                width: `${pct}%`,
                backgroundColor: color,
                opacity: 0.35 + Math.min(1, Math.max(0, factor.value)) * 0.65,
              }}
              className="h-full border-r border-zinc-950/60 last:border-r-0 transition-all duration-150"
            />
          );
        })}
      </div>

      {hovered && factors.length > 0 && (
        <div
          role="tooltip"
          className="pointer-events-none fixed sm:absolute right-0 bottom-full mb-1.5 z-50 w-72 rounded border border-zinc-700 bg-zinc-950/95 p-2 shadow-xl backdrop-blur-sm text-left"
        >
          <div className="flex items-center justify-between border-b border-zinc-800 pb-1 mb-1.5">
            <span className="text-[10px] font-medium uppercase tracking-wider text-zinc-400">
              Score Breakdown
            </span>
            <span className="font-mono tabular-nums text-[11px] font-semibold text-zinc-100">
              {score.toFixed(1)}
            </span>
          </div>
          <div className="space-y-1.5">
            {factors.map((factor, idx) => {
              const color = resolveFactorColor(factor, idx);
              return (
                <div key={factor.key} className="space-y-0.5">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="flex items-center gap-1.5 text-zinc-200 font-medium">
                      <span
                        className="inline-block h-1.5 w-1.5 rounded-full shrink-0"
                        style={{ backgroundColor: color }}
                      />
                      {factor.label}
                    </span>
                    <span className="font-mono tabular-nums text-zinc-300">
                      {Math.round(factor.value * 100)}%
                    </span>
                  </div>
                  <p className="text-[10px] leading-snug text-zinc-400 pl-3">{factor.detail}</p>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
