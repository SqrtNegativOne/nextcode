import { ShieldAlert, ShieldCheck } from "lucide-react";
import { SUPPORTED_COMPANIES } from "../services/mockData";
import type { CompanyWindow, WorkspaceModuleProps } from "../types/domain";

const WINDOWS: CompanyWindow[] = ["30d", "3m", "6m", "all"];

export function ControlsModule({ config, updateConfig }: WorkspaceModuleProps) {
  const toggleCompany = (name: string) => {
    updateConfig((prev) => {
      const next = { ...prev.companyWeights };
      if (next[name] && next[name] > 0) {
        delete next[name];
      } else {
        next[name] = 0.85;
      }
      return { ...prev, companyWeights: next, preset: "custom" };
    });
  };

  const setCompanyWeight = (name: string, value: number) => {
    updateConfig((prev) => ({
      ...prev,
      companyWeights: {
        ...prev.companyWeights,
        [name]: value,
      },
      preset: "custom",
    }));
  };

  const activeCompanies = Object.entries(config.companyWeights).filter(([, w]) => w > 0);

  return (
    <div className="p-2.5 space-y-2.5 text-[11px]">
      {/* Companies & Timeframe */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
            Target Companies
          </span>
          <div className="inline-flex items-center rounded-[3px] border border-zinc-800 bg-zinc-950 p-0.5 font-mono text-[10px]">
            {WINDOWS.map((w) => (
              <button
                key={w}
                type="button"
                onClick={() => updateConfig({ companyWindow: w, preset: "custom" })}
                className={`px-1.5 py-px rounded-[2px] cursor-pointer transition-colors ${
                  config.companyWindow === w
                    ? "bg-zinc-800 text-zinc-100 font-semibold"
                    : "text-zinc-500 hover:text-zinc-300"
                }`}
              >
                {w}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap gap-1">
          {SUPPORTED_COMPANIES.map((company) => {
            const active = (config.companyWeights[company] ?? 0) > 0;
            return (
              <button
                key={company}
                type="button"
                onClick={() => toggleCompany(company)}
                className={`h-5 px-1.5 rounded-[3px] border text-[10px] font-medium transition-colors cursor-pointer ${
                  active
                    ? "border-indigo-500/60 bg-indigo-500/15 text-indigo-200"
                    : "border-zinc-800 bg-zinc-950 text-zinc-400 hover:text-zinc-200 hover:border-zinc-700"
                }`}
              >
                {company}
              </button>
            );
          })}
        </div>

        {activeCompanies.length > 0 && (
          <div className="space-y-1 pt-0.5 border-t border-zinc-800/70">
            {activeCompanies.map(([name, weight]) => (
              <div key={name} className="grid grid-cols-[68px_1fr_34px] items-center gap-2">
                <span className="text-[10px] text-zinc-300 truncate">{name}</span>
                <input
                  type="range"
                  min={0.1}
                  max={1.0}
                  step={0.05}
                  value={weight}
                  onChange={(e) => setCompanyWeight(name, Number(e.target.value))}
                  className="nc-range w-full"
                />
                <span className="font-mono tabular-nums text-[10px] text-zinc-400 text-right">
                  {Math.round(weight * 100)}%
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 4 Core Numeric Sliders */}
      <div className="space-y-2 pt-2 border-t border-zinc-800/80">
        {/* Target Elo */}
        <div className="space-y-0.5">
          <div className="flex items-center justify-between">
            <label htmlFor="nc-target-elo" className="text-[10px] text-zinc-400">
              Target Elo
            </label>
            <span className="font-mono tabular-nums text-[11px] font-medium text-zinc-100">
              {config.targetElo}
            </span>
          </div>
          <input
            id="nc-target-elo"
            type="range"
            min={1200}
            max={2500}
            step={25}
            value={config.targetElo}
            onChange={(e) => updateConfig({ targetElo: Number(e.target.value), preset: "custom" })}
            className="nc-range w-full"
          />
        </div>

        {/* Stretch Delta Elo */}
        <div className="space-y-0.5">
          <div className="flex items-center justify-between">
            <label htmlFor="nc-stretch-elo" className="text-[10px] text-zinc-400">
              Stretch Δ Elo
            </label>
            <span className="font-mono tabular-nums text-[11px] font-medium text-zinc-100">
              {config.stretchElo >= 0 ? `+${config.stretchElo}` : config.stretchElo}
            </span>
          </div>
          <input
            id="nc-stretch-elo"
            type="range"
            min={-150}
            max={200}
            step={10}
            value={config.stretchElo}
            onChange={(e) => updateConfig({ stretchElo: Number(e.target.value), preset: "custom" })}
            className="nc-range w-full"
          />
        </div>

        {/* Fresh <-> Repeat */}
        <div className="space-y-0.5">
          <div className="flex items-center justify-between">
            <label htmlFor="nc-fresh-repeat" className="text-[10px] text-zinc-400">
              Fresh ↔ Repeat
            </label>
            <span className="font-mono tabular-nums text-[11px] font-medium text-zinc-100">
              {Math.round((1 - config.freshVsRepeat) * 100)}% / {Math.round(config.freshVsRepeat * 100)}%
            </span>
          </div>
          <input
            id="nc-fresh-repeat"
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={config.freshVsRepeat}
            onChange={(e) =>
              updateConfig({ freshVsRepeat: Number(e.target.value), preset: "custom" })
            }
            className="nc-range w-full"
          />
        </div>

        {/* FIRe Transfer lambda */}
        <div className="space-y-0.5">
          <div className="flex items-center justify-between">
            <label htmlFor="nc-fire-lambda" className="text-[10px] text-zinc-400">
              FIRe Transfer λ
            </label>
            <span className="font-mono tabular-nums text-[11px] font-medium text-zinc-100">
              {config.fireTransfer.toFixed(2)}
            </span>
          </div>
          <input
            id="nc-fire-lambda"
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={config.fireTransfer}
            onChange={(e) =>
              updateConfig({ fireTransfer: Number(e.target.value), preset: "custom" })
            }
            className="nc-range w-full"
          />
        </div>
      </div>

      {/* Anti-Trap Toggle */}
      <div className="flex items-center justify-between pt-2 border-t border-zinc-800/80">
        <div className="flex items-center gap-1.5 min-w-0">
          {config.antiTrap ? (
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
          ) : (
            <ShieldAlert className="h-3.5 w-3.5 text-amber-400 shrink-0" />
          )}
          <div className="min-w-0">
            <div className="text-[11px] font-medium text-zinc-200 leading-tight">Anti-Trap</div>
            <div className="text-[10px] text-zinc-500 truncate">
              Downweight game-theory / brainteaser
            </div>
          </div>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={config.antiTrap}
          onClick={() => updateConfig({ antiTrap: !config.antiTrap, preset: "custom" })}
          className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors cursor-pointer ${
            config.antiTrap
              ? "bg-emerald-600/80 border-emerald-500"
              : "bg-zinc-800 border-zinc-700"
          }`}
        >
          <span
            className={`inline-block h-3.5 w-3.5 rounded-full bg-zinc-100 transition-transform ${
              config.antiTrap ? "translate-x-4" : "translate-x-0.5"
            }`}
          />
        </button>
      </div>
    </div>
  );
}
