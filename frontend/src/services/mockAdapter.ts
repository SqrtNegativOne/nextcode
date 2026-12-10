import type {
  CompanyWindow,
  PatternState,
  ProblemCandidate,
  ProblemNote,
  QueueFilters,
  ReviewGrade,
  ScoreFactor,
  SyncOptions,
  SyncStatus,
  UserConfig,
} from "../types/domain";
import type { EngineAdapter } from "./engineAdapter";
import { SEED_PATTERNS, SEED_PROBLEMS, type SeedPattern, type SeedProblem } from "./mockData";

const W_DECAY = 0.5;
const FACTOR = Math.pow(0.9, -1 / W_DECAY) - 1; // 19/81 ~= 0.234568
const DELTA_RUST = 350;
const SIGMA_ZPD = 165;
const MS_PER_DAY = 86_400_000;

const WINDOW_RANK: Record<CompanyWindow, number> = {
  "30d": 1,
  "3m": 2,
  "6m": 3,
  all: 4,
};

interface MutablePattern extends Omit<SeedPattern, "daysSinceLast"> {
  lastSolvedAtMs: number;
}

interface MutableProblem extends Omit<SeedProblem, "daysSinceSolved" | "defaultNote"> {
  lastSolvedAtMs?: number;
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function retention(daysSince: number, stabilityDays: number): number {
  const t = Math.max(0, daysSince);
  const s = Math.max(1, stabilityDays);
  return Math.pow(1 + FACTOR * (t / s), -W_DECAY);
}

function effectiveElo(peakElo: number, ret: number): number {
  return Math.round(peakElo - DELTA_RUST * (1 - ret));
}

function solveProbability(problemElo: number, effElo: number): number {
  return 1 / (1 + Math.pow(10, (problemElo - effElo) / 400));
}

/**
 * Interactive in-memory EngineAdapter implementing the NextCode v2 math
 * (Time-Decaying Elo + FIRe Implicit Transfer + Unified 4-Factor Scoring).
 * Every slider, company picker, pattern weight, pin, grade (1-4), and Anti-Trap
 * toggle immediately recomputes live scores and pattern state.
 */
export class MockEngineAdapter implements EngineAdapter {
  readonly source = "demo" as const;
  readonly label = "Demo Engine";

  private patterns = new Map<string, MutablePattern>();
  private problems = new Map<string, MutableProblem>();
  private notes = new Map<string, ProblemNote>();
  private syncStatus: SyncStatus;

  constructor() {
    const now = Date.now();

    for (const p of SEED_PATTERNS) {
      this.patterns.set(p.slug, {
        ...p,
        encompasses: p.encompasses.map((e) => ({ ...e })),
        lastSolvedAtMs: now - p.daysSinceLast * MS_PER_DAY,
      });
    }

    for (const prob of SEED_PROBLEMS) {
      const { daysSinceSolved, defaultNote, ...rest } = prob;
      this.problems.set(prob.slug, {
        ...rest,
        patterns: [...prob.patterns],
        companies: prob.companies.map((c) => ({ ...c })),
        curatedLists: [...prob.curatedLists],
        lastSolvedAtMs:
          daysSinceSolved !== undefined ? now - daysSinceSolved * MS_PER_DAY : undefined,
      });
      if (defaultNote) {
        this.notes.set(prob.slug, {
          ...defaultNote,
          updatedAt: new Date(now - 3 * MS_PER_DAY).toISOString(),
        });
      }
    }

    const solvedCount = Array.from(this.problems.values()).filter((p) => p.solveCount > 0).length;
    this.syncStatus = {
      connected: true,
      source: "demo",
      username: "alex_dev",
      lastSyncedAt: new Date(now - 18 * 60_000).toISOString(),
      totalSubmissions: 412,
      uniqueSolved: 184 + solvedCount,
      catalogCount: 3420,
      zerotracCount: 2418,
      message: "Interactive v2 simulation engine active (local memory)",
    };
  }

  private computePatternStates(config: UserConfig): Map<string, PatternState> {
    const now = Date.now();
    const out = new Map<string, PatternState>();

    for (const pat of this.patterns.values()) {
      const days = (now - pat.lastSolvedAtMs) / MS_PER_DAY;
      const ret = retention(days, pat.stabilityDays);
      const eff = effectiveElo(pat.peakElo, ret);
      const weight = config.topicWeights[pat.slug] ?? pat.baseWeight;

      out.set(pat.slug, {
        slug: pat.slug,
        name: pat.name,
        peakElo: Math.round(pat.peakElo),
        effectiveElo: eff,
        retention: ret,
        stabilityDays: Number(pat.stabilityDays.toFixed(1)),
        solvedCount: pat.solvedCount,
        lastSolvedAt: new Date(pat.lastSolvedAtMs).toISOString(),
        weight: Number(weight.toFixed(2)),
        encompasses: pat.encompasses,
      });
    }

    return out;
  }

  async getPatterns(config: UserConfig): Promise<PatternState[]> {
    const map = this.computePatternStates(config);
    return Array.from(map.values());
  }

  async getQueue(config: UserConfig, filters: QueueFilters): Promise<ProblemCandidate[]> {
    const now = Date.now();
    const patternMap = this.computePatternStates(config);
    const activeCompanies = Object.entries(config.companyWeights).filter(([, w]) => w > 0);
    const totalCompanyWeight = activeCompanies.reduce((acc, [, w]) => acc + w, 0);

    const candidates: ProblemCandidate[] = [];

    for (const prob of this.problems.values()) {
      // Apply quick filters
      if (filters.pattern) {
        const matchesPattern =
          prob.primaryPattern === filters.pattern || prob.patterns.includes(filters.pattern);
        if (!matchesPattern) continue;
      }

      if (filters.status === "new" && prob.status !== "new" && prob.status !== "attempted") {
        continue;
      }
      if (filters.status === "review" && prob.status !== "due" && prob.status !== "solved") {
        continue;
      }
      if (filters.status === "pinned" && !prob.pinned) {
        continue;
      }

      if (filters.search.trim().length > 0) {
        const q = filters.search.trim().toLowerCase();
        const hay = `${prob.frontendId} ${prob.title} ${prob.slug} ${prob.primaryPattern} ${prob.patterns.join(" ")} ${prob.companies.map((c) => c.name).join(" ")} ${prob.curatedLists.join(" ")}`.toLowerCase();
        if (!hay.includes(q)) continue;
      }

      const primary = patternMap.get(prob.primaryPattern);
      const effElo = primary?.effectiveElo ?? 1600;
      const topicWeight = primary?.weight ?? 1.0;

      // 1. Unified Need + FIRe knockout
      const primaryDeficit = Math.max(0, config.targetElo - effElo);
      const baseNeed = clamp(primaryDeficit / 550, 0, 1);

      const encompassedTargets = new Map<string, number>();
      if (primary) {
        for (const edge of primary.encompasses) {
          encompassedTargets.set(edge.target, edge.weight);
        }
      }
      for (const secondary of prob.patterns) {
        if (secondary !== prob.primaryPattern) {
          const prev = encompassedTargets.get(secondary) ?? 0;
          encompassedTargets.set(secondary, Math.max(prev, 0.45));
        }
      }

      let knockoutBonus = 0;
      const knockoutPatterns: string[] = [];
      for (const [targetSlug, edgeWeight] of encompassedTargets.entries()) {
        const targetState = patternMap.get(targetSlug);
        if (!targetState) continue;
        const tDeficit = Math.max(0, config.targetElo - targetState.effectiveElo);
        const contrib =
          config.fireTransfer * edgeWeight * clamp(tDeficit / 550, 0, 1) * targetState.weight * 0.45;
        if (contrib > 0.03) {
          knockoutBonus += contrib;
          knockoutPatterns.push(targetSlug);
        }
      }

      const pinBoost = prob.pinned && prob.status === "due" ? 0.25 : 0;
      const uNeed = clamp(baseNeed * topicWeight * 0.85 + knockoutBonus + pinBoost, 0.06, 1.0);

      // 2. ZPD Difficulty Match
      const sigmaD = prob.eloSource === "zerotrac" ? 50 : 130;
      const desiredElo = effElo + config.stretchElo;
      const diffDelta = prob.elo - desiredElo;
      const zpd = Math.exp(
        -(diffDelta * diffDelta) / (2 * (SIGMA_ZPD * SIGMA_ZPD + sigmaD * sigmaD)),
      );

      // 3. Company Frequency + Relevance + Anti-Trap
      const winLimit = WINDOW_RANK[config.companyWindow];
      const eligibleCompanies = prob.companies.filter((c) => WINDOW_RANK[c.window] <= winLimit);
      let companyScore = 0;
      if (totalCompanyWeight > 0) {
        for (const [compName, compWeight] of activeCompanies) {
          const hit = eligibleCompanies.find(
            (c) => c.name.toLowerCase() === compName.toLowerCase(),
          );
          if (hit) {
            companyScore += (compWeight / totalCompanyWeight) * hit.freq;
          }
        }
      } else if (eligibleCompanies.length > 0) {
        companyScore = Math.max(...eligibleCompanies.map((c) => c.freq)) * 0.45;
      }

      const curatedBonus = prob.curatedLists.length > 0 ? 0.28 : 0.0;
      const quality = clamp((prob.likesRatio - 0.5) / 0.48, 0.2, 1.0);
      const isTrap = (prob.trapTags?.length ?? 0) > 0;
      const trapExempt = companyScore >= 0.35 || prob.curatedLists.length > 0 || !config.antiTrap;
      const trapMult = isTrap && !trapExempt ? 0.2 : 1.0;

      const vRel = clamp(
        trapMult *
          quality *
          (0.32 * clamp(topicWeight / 1.5, 0.35, 1.2) + 0.52 * companyScore + curatedBonus),
        0.05,
        1.0,
      );

      // 4. Novelty / Exposure Policy
      let mNovel = 1.0;
      let novelDetail = "Unsolved sibling (fresh transfer)";
      if (prob.status === "attempted") {
        mNovel = 0.96;
        novelDetail = "Previously attempted, unfinished";
      } else if (prob.status === "due") {
        const days = prob.lastSolvedAtMs ? Math.round((now - prob.lastSolvedAtMs) / MS_PER_DAY) : 20;
        mNovel = clamp(0.45 + 0.55 * config.freshVsRepeat + (prob.pinned ? 0.15 : 0), 0.35, 1.0);
        novelDetail = `Due for review (${days}d ago${prob.pinned ? ", pinned" : ""})`;
      } else if (prob.status === "solved") {
        const days = prob.lastSolvedAtMs ? Math.round((now - prob.lastSolvedAtMs) / MS_PER_DAY) : 4;
        mNovel = clamp(0.08 + 0.28 * config.freshVsRepeat, 0.06, 0.42);
        novelDetail = `Recently solved (${days}d ago — cooldown)`;
      } else {
        mNovel = clamp(1.0 - 0.32 * config.freshVsRepeat, 0.65, 1.0);
      }

      const rawScore = (0.1 + uNeed) * zpd * vRel * mNovel;
      const score = Number((clamp(rawScore * 135, 1, 99.9)).toFixed(1));

      const trapLabel =
        isTrap && !trapExempt
          ? `Anti-Trap ×0.20 (${prob.trapTags?.join(", ")})`
          : isTrap && !config.antiTrap
            ? `Trap allowed (${prob.trapTags?.join(", ")})`
            : null;

      const topComp = eligibleCompanies
        .slice()
        .sort((a, b) => b.freq - a.freq)[0];

      const scoreFactors: ScoreFactor[] = [
        {
          key: "need",
          label: "Need & FIRe",
          value: Number(uNeed.toFixed(2)),
          color: "#6366f1",
          detail: `Deficit ${primaryDeficit} Elo on ${primary?.name ?? prob.primaryPattern} (eff ${effElo} vs target ${config.targetElo})${
            knockoutPatterns.length > 0
              ? ` + ${knockoutPatterns.length} FIRe knockout${knockoutPatterns.length > 1 ? "s" : ""}`
              : ""
          }`,
        },
        {
          key: "zpd",
          label: "ZPD Match",
          value: Number(zpd.toFixed(2)),
          color: "#10b981",
          detail: `Problem ${prob.elo}${prob.eloSource === "calibrated" ? "~" : ""} vs desired ${desiredElo} (eff ${effElo} ${config.stretchElo >= 0 ? "+" : ""}${config.stretchElo})`,
        },
        {
          key: "relevance",
          label: "Relevance",
          value: Number(vRel.toFixed(2)),
          color: "#f59e0b",
          detail: [
            topComp ? `${topComp.name} ${Math.round(topComp.freq * 100)}% (${topComp.window})` : "No company match",
            prob.curatedLists.length > 0 ? prob.curatedLists.join("/") : null,
            trapLabel,
          ]
            .filter(Boolean)
            .join(" · "),
        },
        {
          key: "novelty",
          label: "Freshness",
          value: Number(mNovel.toFixed(2)),
          color: "#38bdf8",
          detail: novelDetail,
        },
      ];

      candidates.push({
        slug: prob.slug,
        frontendId: prob.frontendId,
        title: prob.title,
        difficulty: prob.difficulty,
        elo: prob.elo,
        eloSource: prob.eloSource,
        acRate: prob.acRate,
        likesRatio: prob.likesRatio,
        primaryPattern: prob.primaryPattern,
        patterns: prob.patterns,
        companies: eligibleCompanies.length > 0 ? eligibleCompanies : prob.companies,
        curatedLists: prob.curatedLists,
        status: prob.status,
        pinned: prob.pinned,
        lastSolvedAt: prob.lastSolvedAtMs ? new Date(prob.lastSolvedAtMs).toISOString() : undefined,
        solveCount: prob.solveCount,
        score,
        scoreFactors,
        knockoutPatterns,
        url: `https://leetcode.com/problems/${prob.slug}/`,
      });
    }

    candidates.sort((a, b) => b.score - a.score);
    return candidates;
  }

  async getSyncStatus(): Promise<SyncStatus> {
    return { ...this.syncStatus };
  }

  async submitReview(slug: string, grade: ReviewGrade, note?: ProblemNote): Promise<void> {
    const prob = this.problems.get(slug);
    if (!prob) return;

    const now = Date.now();
    if (note) {
      this.notes.set(slug, { ...note, updatedAt: new Date(now).toISOString() });
    }

    const pat = this.patterns.get(prob.primaryPattern);
    if (pat) {
      const days = (now - pat.lastSolvedAtMs) / MS_PER_DAY;
      const r0 = retention(days, pat.stabilityDays);
      const eff0 = effectiveElo(pat.peakElo, r0);
      const p0 = solveProbability(prob.elo, eff0);

      const yMap: Record<ReviewGrade, number> = { 1: 0.0, 2: 0.55, 3: 0.85, 4: 1.0 };
      const y = yMap[grade];
      const k = Math.max(20, 48 - pat.solvedCount * 1.2);

      // Update A: Peak Elo
      pat.peakElo = clamp(pat.peakElo + k * (y - p0), 1100, 2800);

      // Update B: Stability
      const alpha = clamp(1.0 + 0.5 * ((prob.elo - eff0) / 400), 0.45, 1.6);
      if (grade >= 2) {
        const mG = grade === 2 ? 0.65 : grade === 3 ? 1.0 : 1.3;
        const deltaS =
          pat.stabilityDays *
          (2.2 * Math.pow(pat.stabilityDays, -0.22) * (Math.exp(2.0 * (1 - r0)) - 1) * mG);
        pat.stabilityDays = clamp(pat.stabilityDays + alpha * Math.max(1.2, deltaS), 2, 180);
        pat.solvedCount += 1;
        pat.lastSolvedAtMs = now;

        // FIRe fractional credit propagation to encompassed patterns
        for (const edge of pat.encompasses) {
          const target = this.patterns.get(edge.target);
          if (!target) continue;
          const tDays = (now - target.lastSolvedAtMs) / MS_PER_DAY;
          const rJ = retention(tDays, target.stabilityDays);
          const wEff = Math.min(1.0, 0.7 * edge.weight * alpha);
          const deltaSJ =
            target.stabilityDays *
            (2.0 * Math.pow(target.stabilityDays, -0.22) * (Math.exp(2.0 * (1 - rJ)) - 1) * mG);
          target.stabilityDays = clamp(target.stabilityDays + wEff * deltaSJ, 2, 180);

          const rTarget = Math.min(0.995, rJ + wEff * (1 - rJ));
          const tEffDays =
            (target.stabilityDays / FACTOR) * (Math.pow(rTarget, -1 / W_DECAY) - 1);
          target.lastSolvedAtMs = now - Math.max(0, tEffDays) * MS_PER_DAY;
        }
      } else {
        pat.stabilityDays = Math.max(2, pat.stabilityDays * 0.45 * Math.pow(r0, 0.2));
        pat.lastSolvedAtMs = now;
      }
    }

    // Update problem status
    if (grade === 1) {
      prob.status = "due";
    } else {
      prob.status = "solved";
      prob.solveCount += 1;
      prob.lastSolvedAtMs = now;
    }

    this.syncStatus = {
      ...this.syncStatus,
      totalSubmissions: this.syncStatus.totalSubmissions + 1,
      uniqueSolved:
        grade >= 2 && prob.solveCount === 1
          ? this.syncStatus.uniqueSolved + 1
          : this.syncStatus.uniqueSolved,
    };
  }

  async togglePin(slug: string): Promise<void> {
    const prob = this.problems.get(slug);
    if (!prob) return;
    prob.pinned = !prob.pinned;
  }

  async saveNote(slug: string, note: ProblemNote): Promise<void> {
    this.notes.set(slug, {
      ...note,
      updatedAt: new Date().toISOString(),
    });
  }

  async getNote(slug: string): Promise<ProblemNote | null> {
    const existing = this.notes.get(slug);
    return existing ? { ...existing } : null;
  }

  async triggerSync(options: SyncOptions): Promise<SyncStatus> {
    await new Promise((resolve) => setTimeout(resolve, 420));
    const mode = options.catalogOnly
      ? "Catalog + Zerotrac refreshed"
      : options.full
        ? "Full submission resync complete"
        : "Incremental sync complete (+2 new submissions)";

    this.syncStatus = {
      ...this.syncStatus,
      lastSyncedAt: new Date().toISOString(),
      totalSubmissions: options.catalogOnly
        ? this.syncStatus.totalSubmissions
        : this.syncStatus.totalSubmissions + (options.full ? 5 : 2),
      message: `${mode} (Demo mode)`,
    };
    return { ...this.syncStatus };
  }
}
