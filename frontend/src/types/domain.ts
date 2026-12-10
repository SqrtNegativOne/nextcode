import type { ComponentType } from "react";

export type Difficulty = "Easy" | "Medium" | "Hard";
export type EloSource = "zerotrac" | "calibrated";
export type ProblemStatus = "new" | "due" | "solved" | "attempted";
export type CompanyWindow = "30d" | "3m" | "6m" | "all";
export type ReviewGrade = 1 | 2 | 3 | 4;
export type QueueStatusFilter = "all" | "new" | "review" | "pinned";
export type EngineSource = "demo" | "api";

/**
 * Algorithm-agnostic score factor returned by any EngineAdapter.
 * The UI renders these dynamically without hardcoding formula fields.
 */
export interface ScoreFactor {
  key: string;
  label: string;
  /** Normalized contribution/magnitude (typically 0..1, rendered proportionally). */
  value: number;
  /** Plain-text explanation shown in tooltips and the Inspector. */
  detail: string;
  /** Optional semantic color token or hex string (e.g. "indigo", "emerald", "#6366f1"). */
  color?: string;
}

export interface CompanyFrequency {
  name: string;
  /** Normalized frequency 0..1 (e.g. 0.94 -> 94%). */
  freq: number;
  window: CompanyWindow;
}

export interface ProblemCandidate {
  slug: string;
  frontendId: number;
  title: string;
  difficulty: Difficulty;
  elo: number;
  eloSource: EloSource;
  /** Acceptance rate as 0..1 float. */
  acRate: number;
  /** Like ratio as 0..1 float. */
  likesRatio: number;
  primaryPattern: string;
  patterns: string[];
  companies: CompanyFrequency[];
  curatedLists: string[];
  status: ProblemStatus;
  pinned: boolean;
  lastSolvedAt?: string;
  solveCount: number;
  /** Final composite score (typically 0..100 for display clarity). */
  score: number;
  scoreFactors: ScoreFactor[];
  knockoutPatterns: string[];
  url: string;
}

export interface PatternEdge {
  target: string;
  weight: number;
}

export interface PatternState {
  slug: string;
  name: string;
  peakElo: number;
  effectiveElo: number;
  /** Power-law retention fraction 0..1. */
  retention: number;
  stabilityDays: number;
  solvedCount: number;
  lastSolvedAt?: string;
  weight: number;
  encompasses: PatternEdge[];
}

export interface UserConfig {
  username: string;
  targetElo: number;
  stretchElo: number;
  companyWindow: CompanyWindow;
  companyWeights: Record<string, number>;
  /** 0 = strongly prefer fresh unsolved siblings, 1 = strongly prefer overdue repeats. */
  freshVsRepeat: number;
  /** FIRe implicit transfer lambda 0..1. */
  fireTransfer: number;
  antiTrap: boolean;
  topicWeights: Record<string, number>;
  preset: string;
}

export interface QueueFilters {
  search: string;
  status: QueueStatusFilter;
  pattern: string | null;
}

export interface ProblemNote {
  approach: string;
  complexity: string;
  gotchas: string;
  updatedAt?: string;
}

export interface SyncOptions {
  username?: string;
  authInput?: string;
  full?: boolean;
  catalogOnly?: boolean;
}

export interface SyncStatus {
  connected: boolean;
  source: EngineSource;
  username: string;
  lastSyncedAt?: string;
  totalSubmissions: number;
  uniqueSolved: number;
  catalogCount: number;
  zerotracCount?: number;
  message?: string;
}

export interface PresetDefinition {
  id: string;
  label: string;
  description: string;
  patch: Partial<UserConfig>;
}

/**
 * Shared workspace state passed to every pluggable module component.
 */
export interface WorkspaceModuleProps {
  config: UserConfig;
  updateConfig: (patch: Partial<UserConfig> | ((prev: UserConfig) => UserConfig)) => void;
  queue: ProblemCandidate[];
  patterns: PatternState[];
  filters: QueueFilters;
  setFilters: (patch: Partial<QueueFilters> | ((prev: QueueFilters) => QueueFilters)) => void;
  selectedSlug: string | null;
  selectProblem: (slug: string | null) => void;
  selectedProblem: ProblemCandidate | null;
  onReview: (slug: string, grade: ReviewGrade, note?: ProblemNote) => Promise<void>;
  onTogglePin: (slug: string) => Promise<void>;
  onSaveNote: (slug: string, note: ProblemNote) => Promise<void>;
  getNote: (slug: string) => Promise<ProblemNote | null>;
  loading: boolean;
  engineSource: EngineSource;
}

export interface ModuleDefinition {
  id: string;
  title: string;
  shortTitle?: string;
  defaultVisible: boolean;
  defaultOrder: number;
  /** Preferred layout span hint on wide viewports (12-col grid). */
  defaultSpan: 4 | 5 | 6 | 7 | 8 | 12;
  component: ComponentType<WorkspaceModuleProps>;
}
