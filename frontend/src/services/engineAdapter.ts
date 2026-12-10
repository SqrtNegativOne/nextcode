import type {
  EngineSource,
  PatternState,
  ProblemCandidate,
  ProblemNote,
  QueueFilters,
  ReviewGrade,
  SyncOptions,
  SyncStatus,
  UserConfig,
} from "../types/domain";

/**
 * Strict, algorithm-agnostic backend contract.
 * Swap between HttpEngineAdapter (FastAPI), MockEngineAdapter (in-memory demo),
 * or a future in-browser IndexedDB/WASM engine without touching any UI component.
 */
export interface EngineAdapter {
  readonly source: EngineSource;
  readonly label: string;

  getQueue(config: UserConfig, filters: QueueFilters): Promise<ProblemCandidate[]>;
  getPatterns(config: UserConfig): Promise<PatternState[]>;
  getSyncStatus(): Promise<SyncStatus>;

  submitReview(slug: string, grade: ReviewGrade, note?: ProblemNote): Promise<void>;
  togglePin(slug: string): Promise<void>;
  saveNote(slug: string, note: ProblemNote): Promise<void>;
  getNote(slug: string): Promise<ProblemNote | null>;

  triggerSync(options: SyncOptions): Promise<SyncStatus>;
}
